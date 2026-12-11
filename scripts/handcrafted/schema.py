"""content_data ITEMS 항목 스키마 검증 및 정규화 (handcrafted-cpp validate_content_data.py 대응).

항목(dict) 필드:
    필수  section_dir     장 디렉토리 이름 (예: "01_파이썬_기초")
          section_title   장 제목
          num             항목 번호 (숫자로 시작, 예: "001")
          title           항목 제목
          concept         개념·동작 원리 설명 (10자 이상)
          target_code     따라 칠 완성 파이썬 코드 (구문 오류 불가)
    선택  slug            항목 디렉토리 접미사 (생략 시 title에서 생성)
          page            원서 페이지 (예: "p.38")
          line            원서 시작 줄 번호 (예: "12")
          expected_output 예상 실행 결과
          test_code       추천 pytest 검증 코드 (구문 오류 불가)
          steps           main.py 스켈레톤에 넣을 단계별 안내 문자열 목록
          pitfalls        README.md "주의할 점"에 넣을 항목별 함정 목록
          problem         문제 지문·입출력 명세
          refs            참고 링크 목록: "URL" 또는 {"title": ..., "url": ...}
          advice          파이썬 대가·창시자 조언 목록: {"author": ..., "quote": ..., "source": ..., "url": "https://..."}
          cases           예제 입출력 목록: {"input": ..., "output": ...}
          source_files    contents/<도서>/ 기준 동봉 소스 경로 목록. target_code 대신 이 파일들을 읽음
          extra_files     추가 작업 파일 {파일명: 내용}
          original_code   원서 원본 비파이썬 코드 (예: ADP 도서 등의 R 코드 원문; README.md에 함께 수록됨)
          original_lang   원서 원본 코드 언어 태그 (기본 "r")
          r_code          original_code(original_lang="r")의 단축 별칭
          formulas        해당 문단에 포함된 LaTeX 수식 목록
          tables          해당 문단에 포함된 마크다운 표 원문 목록
          figures         해당 문단에 포함된 그림·그래픽·차트·그래프(```figure) 블록 목록
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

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

_NUM_RE = re.compile(r"^[0-9]+[0-9A-Za-z_-]*$")
_LEADING_NUM_RE = re.compile(r"^\s*[0-9]+(?:[.\-][0-9]+)*[.)]?\s*")
_UNSAFE_SLUG_RE = re.compile(r"[^\w]+")
_UNSAFE_DIR_CHARS = ("/", "\\", "\x00", "\n", "\r")
MIN_CONCEPT_LENGTH = 10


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


def _syntax_error(code: str, label: str) -> str | None:
    try:
        compile(code, label, "exec")
    except SyntaxError as syntax_err:
        return f"파이썬 구문 오류 (줄 {syntax_err.lineno}): {syntax_err.msg}"
    except ValueError as val_err:
        return f"파이썬 구문 오류: {val_err}"
    return None


def _check_text_fields(raw_item: dict, report_issue) -> None:
    for field_name in REQUIRED_TEXT_FIELDS:
        value = raw_item.get(field_name)
        if value is None:
            report_issue(field_name, "필수 필드 누락")
        elif not isinstance(value, str):
            report_issue(field_name, f"문자열이어야 합니다 (현재: {type(value).__name__})")
        elif not value.strip():
            report_issue(field_name, "빈 문자열은 허용되지 않습니다")
    for field_name in OPTIONAL_TEXT_FIELDS:
        if field_name in raw_item:
            value = raw_item[field_name]
            if isinstance(value, bool) or not isinstance(value, (str, int)):
                report_issue(field_name, f"문자열 또는 숫자여야 합니다 (현재: {type(value).__name__})")
    for field_name in OPTIONAL_LIST_FIELDS:
        value = raw_item.get(field_name, [])
        if not isinstance(value, (list, tuple)) or not all(isinstance(element, str) for element in value):
            report_issue(field_name, "문자열 목록이어야 합니다")
    _check_structured_fields(raw_item, report_issue)


def _check_structured_fields(raw_item: dict, report_issue) -> None:
    refs = raw_item.get("refs", [])
    if not isinstance(refs, (list, tuple)) or not all(
        isinstance(ref_entry, str) or (isinstance(ref_entry, dict) and isinstance(ref_entry.get("url"), str))
        for ref_entry in refs
    ):
        report_issue("refs", '"URL" 문자열 또는 {"title": ..., "url": ...} 목록이어야 합니다')
    advice = raw_item.get("advice", [])
    if not isinstance(advice, (list, tuple)) or not all(
        isinstance(advice_entry, dict)
        and isinstance(advice_entry.get("author"), str)
        and advice_entry.get("author", "").strip()
        and isinstance(advice_entry.get("quote"), str)
        and advice_entry.get("quote", "").strip()
        and isinstance(advice_entry.get("url"), str)
        and advice_entry.get("url", "").strip().startswith(("http://", "https://"))
        for advice_entry in advice
    ):
        report_issue(
            "advice", '{"author": 문자열, "quote": 문자열, "source": 문자열, "url": "https://..."} 목록이어야 합니다'
        )
    cases = raw_item.get("cases", [])
    if not isinstance(cases, (list, tuple)) or not all(
        isinstance(case_entry, dict)
        and isinstance(case_entry.get("input", ""), str)
        and isinstance(case_entry.get("output"), str)
        for case_entry in cases
    ):
        report_issue("cases", '{"input": 문자열, "output": 문자열} 목록이어야 합니다')
    extra_files = raw_item.get("extra_files", {})
    if not isinstance(extra_files, dict) or not all(
        isinstance(filename, str) and isinstance(content, str) for filename, content in extra_files.items()
    ):
        report_issue("extra_files", "{파일명: 내용} 문자열 딕셔너리여야 합니다")
    elif invalid_names := [
        filename
        for filename in extra_files
        if not filename
        or not filename.strip()
        or any(char in filename for char in _UNSAFE_DIR_CHARS)
        or filename in RESERVED_FILES
        or filename.startswith(".")
    ]:
        report_issue("extra_files", f"쓸 수 없는 파일명: {', '.join(invalid_names)}")


def _check_formats(raw_item: dict, report_issue) -> None:
    num = raw_item.get("num")
    if isinstance(num, str) and num.strip() and not _NUM_RE.match(num.strip()):
        report_issue("num", f"숫자로 시작해야 합니다 (현재: {num!r})")
    for field_name in ("section_dir", "slug"):
        value = raw_item.get(field_name)
        if isinstance(value, str) and (
            any(char in value for char in _UNSAFE_DIR_CHARS)
            or value.strip() in (".", "..")
            or value.strip().startswith(".")
        ):
            report_issue(field_name, f"디렉토리 이름으로 쓸 수 없는 값입니다: {value!r}")
    concept = raw_item.get("concept")
    if isinstance(concept, str) and concept.strip() and len(concept.strip()) < MIN_CONCEPT_LENGTH:
        report_issue("concept", f"최소 {MIN_CONCEPT_LENGTH}자 이상 설명해야 합니다")
    for field_name in ("target_code", "test_code"):
        code = raw_item.get(field_name)
        if isinstance(code, str) and code.strip() and (error_msg := _syntax_error(code, field_name)):
            report_issue(field_name, error_msg)
    unknown_fields = sorted(set(raw_item) - KNOWN_FIELDS, key=str)
    if unknown_fields:
        report_issue("*", f"알 수 없는 필드: {', '.join(map(str, unknown_fields))}")


def _to_item(raw_item: dict, source: str) -> Item:
    def get_text(field_name: str) -> str:
        value = raw_item.get(field_name)
        if value is None:
            return ""
        return str(value).strip()

    original_code = str(raw_item.get("original_code") or raw_item.get("r_code") or "").strip("\n")
    original_lang = get_text("original_lang") or ("r" if original_code else "")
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
    """도서 전체에서 같은 장(section_dir)의 번호(num)·항목 디렉토리 중복을 찾는다."""
    seen_keys: dict[tuple[str, str], Item] = {}
    for item in report.items:
        for dup_key in ((item.section_dir, f"num:{item.num}"), (item.section_dir, f"dir:{item.item_dir}")):
            if dup_key in seen_keys:
                report.issues.append(
                    ValidationIssue(
                        item.source,
                        0,
                        item.title,
                        "num",
                        f"'{item.section_dir}' 장에서 중복: {dup_key[1]} (먼저 정의: {seen_keys[dup_key].source})",
                    )
                )
            else:
                seen_keys[dup_key] = item


def source_label(book_dir: Path, module: Path) -> str:
    return f"{book_dir.name}/{module.name}"
