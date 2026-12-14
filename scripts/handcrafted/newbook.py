# ---
# title: handcrafted.newbook
# description: 새 도서 및 개별 실습 예제 스캐폴딩 생성기
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] newbook.py의 R→Python 변환 로직을 exercises.r_translator로 분리하고, 미사용 ITEM_TEMPLATE/R_ITEM_TEMPLATE 죽은 코드(EC-38) 및 sampling 역의존,
#   그리고 INIT_TEMPLATE 삼중따옴표 독스트링 비이스케이프 보간으로 인한 단일 명령 RCE(CWE-94) 및 미검증 도서 경로를 제거한다.
#   참고: 마틴 파울러, 《리팩터링 2판》 — Introduce Parameter Object / Remove Dead Code; 로버트 C. 마틴, 《클린 소프트웨어》 — Acyclic Dependencies Principle(ADP);
#   스티브 맥코넬, 《Code Complete 2》 — 파라미터 수 ≤7개·루틴 길이 ≤65줄; 데이비드 토머스·앤드류 헌트 《실용주의 프로그래머》; 톰 롱 《굳코드 배드코드》 §6;
#   MITRE CWE-94, OWASP ASVS v5.0, NIST SP 800-218 SSDF PW.7/PW.8.
# [동작] BookRelPath 기반 도서 경로 정규화(book_rel_from_arg), repr() 독스트링·AST 검증 기반 content_data/__init__.py 생성(create_book), 실습 IR(.txt) 및 개별 생성 스크립트(.py) 스캐폴딩(create_item)을 제공한다.
# [확인] scripts/tests/test_handcrafted.py, test_reliability_pbt.py, test_advanced_quality.py 통과.
# [한계] 이미 존재하는 IR(.txt 또는 레거시 .py)과 스크립트 파일은 덮어쓰지 않고 기존 파일을 보존한다.

"""새 도서 및 개별 실습 예제 스캐폴딩 생성기."""

from __future__ import annotations

import ast
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from handcrafted.atomic import atomic_write_text
from handcrafted.domain.text_norm import ADP_R_CODE_RE
from handcrafted.domain.values import BookRelPath
from handcrafted.exercises.r_translator import (
    RTranslationResult,
    extract_r_code_from_text,
    translate_r_to_python,
)
from handcrafted.generator import render_item_generator_script
from handcrafted.paths import Layout

INIT_TEMPLATE = """{docstring}

BOOK = {{
    "title": {title!r},
    "author": {author!r},
    "publisher": {publisher!r},
    "track": {track!r},
    "requires": {requires!r},
    "extras": {extras!r},
    "python": ">=3.10",
}}
"""

_DISALLOWED_META_CHARS = frozenset({"\x7f", "\x85", "\u2028", "\u2029"})


def _sanitize_metadata_text(raw_value: str, *, field_name: str) -> str:
    """도서 메타데이터 문자열에서 제어문자·유니코드 줄구분자를 차단한다 (CWE-94)."""
    if any(ord(char) < 0x20 or char in _DISALLOWED_META_CHARS for char in raw_value):
        raise ValueError(f"{field_name}에 허용되지 않는 제어문자가 포함되어 있습니다: {raw_value!r}")
    return raw_value


def _assert_safe_init_module(source_code: str, init_file: Path) -> None:
    """생성될 __init__.py가 오직 독스트링 리터럴과 BOOK 딕셔너리 리터럴 할당만 포함하는지 AST 검증한다."""
    tree = ast.parse(source_code, filename=str(init_file))
    if len(tree.body) != 2:
        raise ValueError(f"안전하지 않은 __init__.py AST 구조입니다: {init_file}")
    doc_stmt, assign_stmt = tree.body
    if not (isinstance(doc_stmt, ast.Expr) and isinstance(doc_stmt.value, ast.Constant) and isinstance(doc_stmt.value.value, str)):
        raise ValueError(f"유효한 모듈 독스트링 리터럴이 아닙니다: {init_file}")
    if not (
        isinstance(assign_stmt, ast.Assign)
        and len(assign_stmt.targets) == 1
        and isinstance(assign_stmt.targets[0], ast.Name)
        and assign_stmt.targets[0].id == "BOOK"
    ):
        raise ValueError(f"유효한 BOOK 할당문이 아닙니다: {init_file}")
    if not isinstance(ast.literal_eval(assign_stmt.value), dict):
        raise ValueError(f"BOOK 값이 정적 딕셔너리 리터럴이 아닙니다: {init_file}")


@dataclass(frozen=True)
class BookScaffoldSpec:
    """새 도서 메타데이터 생성 매개변수 객체."""

    title: str | None = None
    author: str = ""
    publisher: str = ""
    track: str = ""
    requires: tuple[str, ...] = ()
    extras: tuple[str, ...] = ()


@dataclass(frozen=True)
class ItemScaffoldOptions:
    """새 실습 예제 생성 매개변수 객체."""

    num: str = "01"
    section_dir: str = "01_기초"
    section_title: str = "1장. 기초 실습"
    item_title: str | None = None
    r_code: str | None = None
    extra_fields: dict[str, Any] = field(default_factory=dict)


def _extract_r_if_present(file_path: Path) -> str:
    """지정된 파일에 R 코드 패턴이 포함되어 있으면 R 코드만 추출한다."""
    if not file_path.is_file():
        return ""
    page_text = file_path.read_text(encoding="utf-8", errors="ignore")
    if ADP_R_CODE_RE.search(page_text):
        return extract_r_code_from_text(page_text) or page_text.strip()
    return ""


def _find_page_r_code(layout: Layout, book_name: str, page: int) -> str:
    """도서의 .ocr 디렉토리 또는 sample 디렉토리에서 해당 페이지의 R 코드를 탐색한다."""
    ocr_dir = layout.contents / book_name / ".ocr" / book_name
    for suffix in ("md", "vlm.txt", "ocr.txt", "txt"):
        extracted_r = _extract_r_if_present(ocr_dir / f"page_{page:04d}.{suffix}")
        if extracted_r:
            return extracted_r

    sample_dir = layout.root / "sample"
    if not sample_dir.is_dir():
        return ""
    for page_sample_dir in sample_dir.glob(f"round*/pages/*_{book_name}_p{page:04d}"):
        for candidate_name in ("vlm_B_clean.md", "vlm_out.md", "hint_clean.txt", "ocr_vision.txt"):
            extracted_r = _extract_r_if_present(page_sample_dir / candidate_name)
            if extracted_r:
                return extracted_r
    return ""


def book_rel_from_arg(layout: Layout, raw: str) -> PurePosixPath:
    """`도서`, `contents/도서`, `contents/도서/파일.pdf`, `contents/파일.pdf` 입력을 도서 경로로 변환한다."""
    normalized_raw = unicodedata.normalize("NFC", raw)
    input_path = Path(normalized_raw)
    resolved_path = (input_path if input_path.is_absolute() else layout.root / input_path).resolve()
    if resolved_path.suffix.lower() == ".pdf":
        contents_root = layout.contents.resolve()
        parent_dir = resolved_path.parent
        if parent_dir == contents_root:
            return BookRelPath.parse(unicodedata.normalize("NFC", resolved_path.stem)).path
        try:
            rel_parts = parent_dir.relative_to(contents_root).parts
        except ValueError as exc:
            raise ValueError(f"contents/ 아래에 있는 PDF 경로가 아닙니다: {raw!r}") from exc
        return BookRelPath.parse(PurePosixPath(*(unicodedata.normalize("NFC", part) for part in rel_parts))).path

    cleaned_arg = normalized_raw.strip().strip("/")
    for prefix in ("contents/", "content_data/", "practice/", "scripts/"):
        cleaned_arg = cleaned_arg.removeprefix(prefix)

    return BookRelPath.parse(cleaned_arg).path


def _resolve_book_spec(spec: BookScaffoldSpec | None, overrides: dict[str, Any]) -> BookScaffoldSpec:
    allowed = {"title", "author", "publisher", "track", "requires", "extras"}
    unknown = set(overrides) - allowed
    if unknown:
        raise TypeError(f"create_book() got unexpected keyword arguments: {sorted(unknown)}")
    base = spec or BookScaffoldSpec()
    requires = overrides.get("requires", base.requires)
    extras = overrides.get("extras", base.extras)
    return BookScaffoldSpec(
        title=overrides.get("title", base.title),
        author=overrides.get("author", base.author),
        publisher=overrides.get("publisher", base.publisher),
        track=overrides.get("track", base.track),
        requires=tuple(requires or ()),
        extras=tuple(extras or ()),
    )


def create_book(
    layout: Layout,
    rel: PurePosixPath,
    *,
    spec: BookScaffoldSpec | None = None,
    **overrides: Any,
) -> tuple[Path, list[Path]]:
    """content_data/<rel>/ 에 __init__.py(BOOK)를 만들고 scripts/<rel>/ 폴더를 준비한다."""
    safe_rel = BookRelPath.parse(rel).path
    resolved_spec = _resolve_book_spec(spec, overrides)
    book_title = _sanitize_metadata_text(resolved_spec.title or safe_rel.name.replace("-", " "), field_name="title")
    author = _sanitize_metadata_text(resolved_spec.author, field_name="author")
    publisher = _sanitize_metadata_text(resolved_spec.publisher, field_name="publisher")
    track = _sanitize_metadata_text(resolved_spec.track, field_name="track")

    data_dir = layout.content_data.joinpath(*safe_rel.parts)
    scripts_dir = layout.scripts.joinpath(*safe_rel.parts)
    data_dir.mkdir(parents=True, exist_ok=True)
    scripts_dir.mkdir(parents=True, exist_ok=True)

    created_files: list[Path] = []
    init_file = data_dir / "__init__.py"
    if not init_file.exists():
        docstring = repr(f"content_data/{safe_rel.as_posix()}: 《{book_title}》 실습 데이터 및 실행 환경 정의.")
        rendered = INIT_TEMPLATE.format(
            docstring=docstring,
            title=book_title,
            author=author,
            publisher=publisher,
            track=track,
            requires=list(resolved_spec.requires),
            extras=list(resolved_spec.extras),
        )
        _assert_safe_init_module(rendered, init_file)
        atomic_write_text(init_file, rendered)
        created_files.append(init_file)
    return data_dir, created_files


def _resolve_item_options(options: ItemScaffoldOptions | None, overrides: dict[str, Any]) -> ItemScaffoldOptions:
    allowed = {"num", "section_dir", "section_title", "item_title", "r_code"}
    unknown = set(overrides) - allowed
    if unknown:
        raise TypeError(f"create_item() got unexpected keyword arguments: {sorted(unknown)}")
    base = options or ItemScaffoldOptions()
    return ItemScaffoldOptions(
        num=overrides.get("num", base.num),
        section_dir=overrides.get("section_dir", base.section_dir),
        section_title=overrides.get("section_title", base.section_title),
        item_title=overrides.get("item_title", base.item_title),
        r_code=overrides.get("r_code", base.r_code),
    )


def _build_r_item_dict(
    book_title: str,
    page: int,
    line: int,
    options: ItemScaffoldOptions,
    detected_r_code: str,
) -> tuple[dict[str, object], str]:
    translation = translate_r_to_python(detected_r_code)
    formatted_title = options.item_title or f"{book_title} p.{page} L{line} 예제"
    item_dict: dict[str, object] = {
        "section_dir": options.section_dir,
        "section_title": options.section_title,
        "num": options.num,
        "title": formatted_title,
        "page": f"p.{page}",
        "line": str(line),
        "concept": (
            f"- **핵심 개념**: p.{page} L{line}에 수록된 원서 R 코드의 통계·머신러닝 동작 원리를 이해합니다.\n"
            "- **파이썬 변환 포인트**: 원서의 R 코드(`<-` 대입, 포뮬러 `y ~ x`, 모델링 함수)를 "
            "파이썬으로 동일하게 해석·구현하여 직접 타이핑합니다."
        ),
        "r_code": detected_r_code.strip() + "\n",
        "target_code": translation.target_code,
        "expected_output": translation.expected_output,
        "test_code": translation.test_code,
        "steps": [
            "Step 1: README.md의 '원서 원본 코드(R)'와 '따라 칠 파이썬 변환 목표 코드'를 나란히 비교합니다.",
            "Step 2: R의 데이터 처리 및 모델링 절차를 파이썬 함수로 직접 타이핑하여 구현합니다.",
        ],
        "advice": [
            {
                "author": "Wes McKinney (pandas 창시자)",
                "quote": (
                    '"Data preparation and statistical modeling in Python should be as expressive '
                    'and concise as R, while leveraging Python\'s general-purpose ecosystem."'
                ),
                "source": "Python for Data Analysis (O'Reilly)",
                "url": "https://wesmckinney.com/book/",
            },
        ],
    }
    header = f"《{book_title}》 p.{page} L{line} 실습 예제 중간결과물 (원서 R 코드 -> 파이썬 변환 실습)"
    return item_dict, header


def _build_python_item_dict(
    book_title: str,
    page: int,
    line: int,
    options: ItemScaffoldOptions,
) -> tuple[dict[str, object], str]:
    formatted_title = options.item_title or f"{book_title} p.{page} L{line} 예제"
    item_dict: dict[str, object] = {
        "section_dir": options.section_dir,
        "section_title": options.section_title,
        "num": options.num,
        "title": formatted_title,
        "page": f"p.{page}",
        "line": str(line),
        "concept": (
            f"- **핵심 개념**: p.{page} L{line}의 개념과 동작 원리를 요약합니다.\n"
            "- **설계 의도**: 구현 시 고려할 시간/공간 복잡도 및 핵심 자료구조를 설명합니다."
        ),
        "target_code": 'def solve() -> int:\n    return 42\n\n\nif __name__ == "__main__":\n    print(solve())\n',
        "expected_output": "42",
        "test_code": "def test_solve():\n    mod = load_main()\n    assert mod.solve() == 42\n",
        "steps": [
            "Step 1: 입력과 반환 형태를 정의합니다.",
            "Step 2: 핵심 알고리즘을 구현합니다.",
        ],
        "advice": [
            {
                "author": "Tim Peters (CPython 코어 개발자 · Zen of Python 저자)",
                "quote": '"Simple is better than complex. Readability counts." — 단순함이 복잡함보다 낫고, 가독성은 언제나 중요합니다.',
                "source": "PEP 20 — The Zen of Python",
                "url": "https://peps.python.org/pep-0020/",
            },
        ],
    }
    header = f"《{book_title}》 p.{page} L{line} 실습 예제 중간결과물 (IR)"
    return item_dict, header


def create_item(
    layout: Layout,
    rel: PurePosixPath,
    page: int,
    line: int,
    *,
    options: ItemScaffoldOptions | None = None,
    **overrides: Any,
) -> tuple[Path, Path]:
    """content_data/<도서명>/<도서명>_<PPP>_<LL>.txt(IR) 및 scripts/<도서명>/<도서명>_<PPP>_<LL>.py를 생성한다."""
    from handcrafted.loader import format_items_txt

    if page < 1 or line < 0:
        raise ValueError(f"유효하지 않은 페이지/줄 번호입니다: page={page}, line={line} (page>=1, line>=0)")

    resolved_options = _resolve_item_options(options, overrides)
    book_name = rel.name
    data_dir, _ = create_book(layout, rel)
    scripts_dir = layout.scripts.joinpath(*rel.parts)
    scripts_dir.mkdir(parents=True, exist_ok=True)

    data_file = data_dir / layout.make_item_filename(book_name, page, line, ext=".txt")
    legacy_py_data = data_dir / layout.make_item_filename(book_name, page, line, ext=".py")
    script_file = scripts_dir / layout.make_item_filename(book_name, page, line, ext=".py")

    if not data_file.exists() and not legacy_py_data.exists():
        book_title = book_name.replace("-", " ")
        detected_r_code = (
            resolved_options.r_code
            if resolved_options.r_code is not None
            else _find_page_r_code(layout, book_name, page)
        )
        if detected_r_code.strip():
            item_dict, header = _build_r_item_dict(book_title, page, line, resolved_options, detected_r_code)
        else:
            item_dict, header = _build_python_item_dict(book_title, page, line, resolved_options)
        atomic_write_text(data_file, format_items_txt([item_dict], header_comment=header))

    if not script_file.exists():
        script_code = render_item_generator_script(book_name, page, line)
        atomic_write_text(script_file, script_code, mode=0o755)

    return (data_file if data_file.exists() else legacy_py_data), script_file


__all__ = [
    "INIT_TEMPLATE",
    "BookScaffoldSpec",
    "ItemScaffoldOptions",
    "RTranslationResult",
    "book_rel_from_arg",
    "create_book",
    "create_item",
    "extract_r_code_from_text",
    "translate_r_to_python",
]
