# ---
# title: handcrafted.schema
# description: content_data ITEMS 스키마 검증, 다언어(python/sql) 구문 검증 및 APFS 대소문자·NFC 중복 검사
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 schema.py는 (1) 극단적 중첩 구문의 RecursionError 미포착(EC-19),
#   (2) macOS APFS 대소문자·NFD 충돌(extra_files MAIN.py, slug Foo vs foo) 미검출(EC-20),
#   (3) Item.lang 필드 누락 및 SQL 항목에 Python compile() 강제 적용(EC-32) 결함이 있었다.
#   참고: 조영호 『오브젝트』(다형성 기반 언어별 검증), 마틴 파울러 『리팩터링 2판』(함수 추출),
#   스티브 맥코넬 『Code Complete 2』 §8(방어적 프로그래밍),
#   Unicode UAX #15 (https://www.unicode.org/reports/tr15/).
# [동작] 원시 dict 항목 목록을 텍스트·구조·형식·언어별 구문 검증기로 검사해 Item과 ValidationReport를 생성한다.
# [확인] scripts/tests/test_handcrafted.py, test_reliability_pbt.py, test_advanced_quality.py(변이·페어와이즈)로 검증한다.
# [한계] SQL 구문 검증은 표준 라이브러리 기반 정적 위생 검사(빈 문장·NUL·따옴표/괄호 균형)를 수행하며 방언별 DDL 실행은 범위 밖이다.

"""content_data ITEMS 항목 스키마 검증 및 정규화."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from handcrafted.domain.text_norm import casefold_nfc

REQUIRED_TEXT_FIELDS: tuple[str, ...] = (
    "section_dir",
    "section_title",
    "num",
    "title",
    "concept",
    "target_code",
)
OPTIONAL_TEXT_FIELDS: tuple[str, ...] = (
    "slug",
    "page",
    "line",
    "expected_output",
    "test_code",
    "problem",
    "original_code",
    "original_lang",
    "lang",
    "r_code",
)
OPTIONAL_LIST_FIELDS: tuple[str, ...] = ("steps", "pitfalls", "source_files", "formulas", "tables", "figures")
STRUCTURED_FIELDS: tuple[str, ...] = ("refs", "advice", "cases", "extra_files")
KNOWN_FIELDS = frozenset(REQUIRED_TEXT_FIELDS + OPTIONAL_TEXT_FIELDS + OPTIONAL_LIST_FIELDS + STRUCTURED_FIELDS)
RESERVED_FILES = frozenset({"main.py", "test.py", "test_main.py", "README.md", "PITFALLS.md", ".skeleton", "cases"})
_RESERVED_FILES_FOLDED = frozenset(casefold_nfc(name) for name in RESERVED_FILES)

_NUM_RE = re.compile(r"^[0-9]+[0-9A-Za-z_-]*$")
_LEADING_NUM_RE = re.compile(r"^\s*[0-9]+(?:[.\-][0-9]+)*[.)]?\s*")
_UNSAFE_SLUG_RE = re.compile(r"[^\w]+")
_UNSAFE_DIR_CHARS = ("/", "\\", "\x00", "\n", "\r")
MIN_CONCEPT_LENGTH = 10

IssueReporter = Callable[[str, str], None]


@dataclass(frozen=True)
class Item:
    """검증·정규화를 마친 실습 항목."""

    section_dir: str
    section_title: str
    num: str
    slug: str
    title: str
    concept: str
    target_code: str
    page: str = ""
    line: str = ""
    expected_output: str = ""
    test_code: str = ""
    steps: tuple[str, ...] = ()
    pitfalls: tuple[str, ...] = ()
    problem: str = ""
    refs: tuple[tuple[str, str], ...] = ()
    advice: tuple[tuple[str, str, str, str], ...] = ()
    cases: tuple[tuple[str, str], ...] = ()
    source_files: tuple[str, ...] = ()
    extra_files: tuple[tuple[str, str], ...] = ()
    original_code: str = ""
    original_lang: str = ""
    formulas: tuple[str, ...] = ()
    tables: tuple[str, ...] = ()
    figures: tuple[str, ...] = ()
    source: str = ""
    lang: str = "python"

    @property
    def item_dir(self) -> str:
        """practice/<도서>/<section_dir>/ 아래 항목 디렉토리 이름."""
        return f"{self.num}_{self.slug}"

    @property
    def location_badge(self) -> str:
        """페이지와 줄 번호 배지 문자열 (예: 'p.38 L12')."""
        parts = []
        if self.page:
            parts.append(self.page if self.page.startswith("p.") else f"p.{self.page}")
        if self.line:
            parts.append(f"L{self.line}")
        return " ".join(parts)


@dataclass(frozen=True)
class ValidationIssue:
    """스키마 위반 한 건."""

    source: str
    index: int
    title: str
    field: str
    message: str

    def __str__(self) -> str:
        return f"[{self.source}] #{self.index} '{self.title}' · {self.field}: {self.message}"


@dataclass
class ValidationReport:
    """도서 하나의 검증 결과."""

    items: list[Item] = field(default_factory=list)
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues


def slug_from_title(title: str) -> str:
    """항목 제목에서 앞 번호를 떼고 파일 시스템 안전 문자(_)로 이어 붙인 슬러그를 만든다."""
    body = _LEADING_NUM_RE.sub("", title)
    return _UNSAFE_SLUG_RE.sub("_", body).strip("_") or "item"


def _python_syntax_error(code: str, label: str) -> str | None:
    """파이썬 구문·NUL·극단 중첩(RecursionError) 오류를 안전하게 검출한다 (EC-19)."""  # ---- 1
    try:
        compile(code, label, "exec")
    except SyntaxError as syntax_err:
        return f"파이썬 구문 오류 (줄 {syntax_err.lineno}): {syntax_err.msg}"
    except (ValueError, RecursionError, MemoryError) as err:
        return f"파이썬 구문 오류: {err}"
    return None


def _sql_syntax_error(code: str) -> str | None:
    """SQL 코드의 NUL 바이트와 기본 괄호·따옴표 균형을 정적으로 검증한다 (EC-32)."""  # ---- 2
    if "\x00" in code:
        return "SQL 코드에 NUL 바이트가 포함되어 있습니다"
    in_single = False
    in_double = False
    paren_depth = 0
    for char in code:
        if char == "'" and not in_double:
            in_single = not in_single
            continue
        if char == '"' and not in_single:
            in_double = not in_double
            continue
        if in_single or in_double:
            continue
        if char == "(":
            paren_depth += 1
        elif char == ")":
            paren_depth -= 1
            if paren_depth < 0:
                return "SQL 괄호 균형이 맞지 않습니다"
    if in_single or in_double:
        return "SQL 문자열 따옴표가 닫히지 않았습니다"
    if paren_depth != 0:
        return "SQL 괄호가 닫히지 않았습니다"
    return None


def _syntax_error(code: str, label: str, *, lang: str = "python") -> str | None:
    """항목 언어 전략에 따라 구문 검증기를 선택한다."""
    normalized_lang = (lang or "python").strip().lower()
    if normalized_lang == "python":
        return _python_syntax_error(code, label)
    if normalized_lang == "sql":
        return _sql_syntax_error(code)
    if "\x00" in code:
        return f"{normalized_lang} 코드에 NUL 바이트가 포함되어 있습니다"
    return None


def _check_text_fields(raw_item: dict, report_issue: IssueReporter) -> None:
    for field_name in REQUIRED_TEXT_FIELDS:
        value = raw_item.get(field_name)
        if value is None:
            report_issue(field_name, "필수 필드 누락")
        elif not isinstance(value, str):
            report_issue(field_name, f"문자열이어야 합니다 (현재: {type(value).__name__})")
        elif not value.strip():
            report_issue(field_name, "빈 문자열은 허용되지 않습니다")
    for field_name in OPTIONAL_TEXT_FIELDS:
        if field_name not in raw_item:
            continue
        value = raw_item[field_name]
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            report_issue(field_name, f"문자열 또는 숫자여야 합니다 (현재: {type(value).__name__})")
    for field_name in OPTIONAL_LIST_FIELDS:
        value = raw_item.get(field_name, [])
        if not isinstance(value, (list, tuple)) or not all(isinstance(element, str) for element in value):
            report_issue(field_name, "문자열 목록이어야 합니다")
    _check_structured_fields(raw_item, report_issue)


def _is_valid_advice_entry(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    author = entry.get("author")
    quote = entry.get("quote")
    url = entry.get("url")
    return (
        isinstance(author, str)
        and bool(author.strip())
        and isinstance(quote, str)
        and bool(quote.strip())
        and isinstance(url, str)
        and url.strip().startswith(("http://", "https://"))
    )


def _is_invalid_extra_filename(filename: str) -> bool:
    """macOS 대소문자 비구분·NFC 기준 예약 파일명 및 경로 탈출 파일명을 차단한다 (EC-20)."""  # ---- 3
    if not filename or not filename.strip() or filename.startswith("."):
        return True
    if any(char in filename for char in _UNSAFE_DIR_CHARS):
        return True
    return casefold_nfc(filename.strip()) in _RESERVED_FILES_FOLDED


def _check_structured_fields(raw_item: dict, report_issue: IssueReporter) -> None:
    refs = raw_item.get("refs", [])
    if not isinstance(refs, (list, tuple)) or not all(
        isinstance(ref_entry, str) or (isinstance(ref_entry, dict) and isinstance(ref_entry.get("url"), str))
        for ref_entry in refs
    ):
        report_issue("refs", '"URL" 문자열 또는 {"title": ..., "url": ...} 목록이어야 합니다')
    advice = raw_item.get("advice", [])
    if not isinstance(advice, (list, tuple)) or not all(_is_valid_advice_entry(entry) for entry in advice):
        report_issue(
            "advice", '{"author": 문자열, "quote": 문자열, "source": 문자열, "url": "https://..."} 목록이어야 합니다'
        )
    cases = raw_item.get("cases", [])
    if not isinstance(cases, (list, tuple)) or not all(
        isinstance(entry, dict) and isinstance(entry.get("input", ""), str) and isinstance(entry.get("output"), str)
        for entry in cases
    ):
        report_issue("cases", '{"input": 문자열, "output": 문자열} 목록이어야 합니다')
    extra_files = raw_item.get("extra_files", {})
    if not isinstance(extra_files, dict) or not all(
        isinstance(filename, str) and isinstance(content, str) for filename, content in extra_files.items()
    ):
        report_issue("extra_files", "{파일명: 내용} 문자열 딕셔너리여야 합니다")
    elif invalid_names := [filename for filename in extra_files if _is_invalid_extra_filename(filename)]:
        report_issue("extra_files", f"쓸 수 없는 파일명: {', '.join(invalid_names)}")


def _is_invalid_dir_name(value: str) -> bool:
    stripped = value.strip()
    return (
        any(char in value for char in _UNSAFE_DIR_CHARS)
        or stripped in (".", "..")
        or stripped.startswith(".")
    )


def _check_formats(raw_item: dict, report_issue: IssueReporter) -> None:
    num = raw_item.get("num")
    if isinstance(num, str) and num.strip() and not _NUM_RE.match(num.strip()):
        report_issue("num", f"숫자로 시작해야 합니다 (현재: {num!r})")
    for field_name in ("section_dir", "slug"):
        value = raw_item.get(field_name)
        if isinstance(value, str) and _is_invalid_dir_name(value):
            report_issue(field_name, f"디렉토리 이름으로 쓸 수 없는 값입니다: {value!r}")
    concept = raw_item.get("concept")
    if isinstance(concept, str) and concept.strip() and len(concept.strip()) < MIN_CONCEPT_LENGTH:
        report_issue("concept", f"최소 {MIN_CONCEPT_LENGTH}자 이상 설명해야 합니다")

    raw_lang = raw_item.get("lang")
    item_lang = str(raw_lang).strip().lower() if isinstance(raw_lang, str) and raw_lang.strip() else "python"
    target_code = raw_item.get("target_code")
    if isinstance(target_code, str) and target_code.strip():
        if error_msg := _syntax_error(target_code, "target_code", lang=item_lang):
            report_issue("target_code", error_msg)
    test_code = raw_item.get("test_code")
    if isinstance(test_code, str) and test_code.strip():
        if error_msg := _python_syntax_error(test_code, "test_code"):
            report_issue("test_code", error_msg)

    unknown_fields = sorted(set(raw_item) - KNOWN_FIELDS, key=str)
    if unknown_fields:
        report_issue("*", f"알 수 없는 필드: {', '.join(map(str, unknown_fields))}")


def _to_item(raw_item: dict, source: str) -> Item:
    def get_text(field_name: str) -> str:
        value = raw_item.get(field_name)
        return "" if value is None else str(value).strip()

    original_code = str(raw_item.get("original_code") or raw_item.get("r_code") or "").strip("\n")
    original_lang = get_text("original_lang") or ("r" if original_code else "")
    item_lang = get_text("lang").lower() or "python"
    return Item(
        section_dir=get_text("section_dir"),
        section_title=get_text("section_title"),
        num=get_text("num"),
        slug=get_text("slug") or slug_from_title(get_text("title")),
        title=get_text("title"),
        concept=get_text("concept"),
        target_code=str(raw_item["target_code"]).strip("\n"),
        page=get_text("page"),
        line=get_text("line"),
        expected_output=str(raw_item.get("expected_output") or "").strip("\n"),
        test_code=str(raw_item.get("test_code") or "").strip("\n"),
        steps=tuple(raw_item.get("steps") or ()),
        pitfalls=tuple(raw_item.get("pitfalls") or ()),
        problem=str(raw_item.get("problem") or "").strip("\n"),
        refs=tuple(
            (ref_entry, ref_entry)
            if isinstance(ref_entry, str)
            else (str(ref_entry.get("title") or ref_entry["url"]), ref_entry["url"])
            for ref_entry in raw_item.get("refs") or ()
        ),
        advice=tuple(
            (
                str(advice_entry["author"]).strip(),
                str(advice_entry["quote"]).strip(),
                str(advice_entry.get("source") or advice_entry["url"]).strip(),
                str(advice_entry["url"]).strip(),
            )
            for advice_entry in raw_item.get("advice") or ()
        ),
        cases=tuple(
            (str(case_entry.get("input", "")), case_entry["output"]) for case_entry in raw_item.get("cases") or ()
        ),
        source_files=tuple(raw_item.get("source_files") or ()),
        extra_files=tuple((raw_item.get("extra_files") or {}).items()),
        original_code=original_code,
        original_lang=original_lang,
        formulas=tuple(raw_item.get("formulas") or ()),
        tables=tuple(raw_item.get("tables") or ()),
        figures=tuple(raw_item.get("figures") or ()),
        source=source,
        lang=item_lang,
    )


def validate_items(raw_items: list[object], source: str, report: ValidationReport) -> None:
    """한 데이터 모듈의 ITEMS를 검증해 report에 정상 항목과 위반 사항을 누적한다."""
    for index, raw_item in enumerate(raw_items, 1):
        if not isinstance(raw_item, dict):
            report.issues.append(ValidationIssue(source, index, f"#{index}", "type", "항목은 dict여야 합니다"))
            continue
        title = str(raw_item.get("title") or f"#{index}")
        found_issues: list[ValidationIssue] = []

        def report_issue(
            field_name: str, message: str, _found=found_issues, _title: str = title, _index: int = index
        ) -> None:
            _found.append(ValidationIssue(source, _index, _title, field_name, message))

        _check_text_fields(raw_item, report_issue)
        _check_formats(raw_item, report_issue)
        report.issues.extend(found_issues)
        if not found_issues:
            report.items.append(_to_item(raw_item, source))


def check_duplicates(report: ValidationReport) -> None:
    """도서 전체에서 같은 장(NFC·casefold 기준)의 번호(num)·항목 디렉토리 중복을 찾는다 (EC-20)."""  # ---- 4
    seen_keys: dict[tuple[str, str], Item] = {}
    for item in report.items:
        folded_section = casefold_nfc(item.section_dir)
        candidate_keys = (
            (folded_section, f"num:{casefold_nfc(item.num)}", f"num:{item.num}"),
            (folded_section, f"dir:{casefold_nfc(item.item_dir)}", f"dir:{item.item_dir}"),
        )
        for sec_key, folded_key, display_key in candidate_keys:
            lookup_key = (sec_key, folded_key)
            if lookup_key in seen_keys:
                report.issues.append(
                    ValidationIssue(
                        item.source,
                        0,
                        item.title,
                        "num",
                        f"'{item.section_dir}' 장에서 중복: {display_key} (먼저 정의: {seen_keys[lookup_key].source})",
                    )
                )
            else:
                seen_keys[lookup_key] = item


def source_label(book_dir: Path, module: Path) -> str:
    return f"{book_dir.name}/{module.name}"


# ======== 노트 ========
# 1 극단 중첩 구문 방어
#   설명: "(" * 500 같은 입력이 CPython 파서에서 RecursionError를 유발하므로 구문 오류로 안전 분류한다.
#   관련: scripts/tests/test_advanced_quality.py, 『Code Complete 2』 §8.1
#   개념: 경계 예외 격리
# 2 다언어(python/sql) 검증 전략 분리
#   설명: .doctree-track.yaml의 content_langs([python, sql]) 선언에 맞춰 SQL 항목에 Python compile()을 돌리지 않는다.
#   관련: .doctree-track.yaml, 『오브젝트』 Ch.11 다형성
#   개념: 전략 분기
# 3 macOS APFS 예약 파일명 대소문자 충돌 방지
#   설명: MAIN.py, ReadMe.md가 case-insensitive APFS에서 main.py/README.md를 덮어쓰는 사고를 사전 차단한다.
#   관련: https://www.unicode.org/reports/tr15/, scripts/tests/test_reliability_pbt.py
#   개념: 파일시스템 정규화 불변식
# 4 NFC·casefold 기준 중복 검출
#   설명: 동일 장 내 Foo vs foo 또는 NFC vs NFD 한글 슬러그 충돌을 검증 단계에서 잡아낸다.
#   관련: https://www.unicode.org/reports/tr15/, scripts/handcrafted/domain/text_norm.py
#   개념: 정규화 키 비교
