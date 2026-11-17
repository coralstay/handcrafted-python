"""파일 경로 기반 content_data 모듈 로더 (섹션형 텍스트 IR `*.txt` 표준 + 기존 `*.py` 하위호환).

표준 중간결과물(Stage 3 IR) 파일 경로:
    `content_data/<도서명>/<도서명>_<PPP>_<LL>.txt`
섹션 헤더(`=== CONCEPT ===`, `=== TARGET_CODE ===`, `=== TEST_CODE ===` 등) 기반 평문 포맷으로
사람과 에이전트가 즉시 읽고 검수·수정할 수 있으며, 기존 `*.py` 모듈도 하위호환 로드한다.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType

from handcrafted.paths import Layout

_SCALAR_META_KEYS: tuple[str, ...] = (
    "section_dir",
    "section_title",
    "num",
    "slug",
    "title",
    "page",
    "line",
    "original_lang",
)
_TEXT_FIELD_TAGS: tuple[tuple[str, str], ...] = (
    ("concept", "CONCEPT"),
    ("problem", "PROBLEM"),
    ("target_code", "TARGET_CODE"),
    ("expected_output", "EXPECTED_OUTPUT"),
    ("test_code", "TEST_CODE"),
    ("original_code", "ORIGINAL_CODE"),
    ("r_code", "R_CODE"),
    ("section_dir", "SECTION_DIR"),
    ("section_title", "SECTION_TITLE"),
    ("num", "NUM"),
    ("slug", "SLUG"),
    ("title", "TITLE"),
    ("page", "PAGE"),
    ("line", "LINE"),
    ("original_lang", "ORIGINAL_LANG"),
)
_TAG_TO_TEXT_FIELD: dict[str, str] = {tag: key for key, tag in _TEXT_FIELD_TAGS}

_LIST_FIELD_TAGS: tuple[tuple[str, str, str], ...] = (
    ("steps", "STEP", "STEPS_EMPTY"),
    ("pitfalls", "PITFALL", "PITFALLS_EMPTY"),
    ("source_files", "SOURCE_FILE", "SOURCE_FILES_EMPTY"),
    ("formulas", "FORMULA", "FORMULAS_EMPTY"),
    ("tables", "TABLE", "TABLES_EMPTY"),
    ("figures", "FIGURE", "FIGURES_EMPTY"),
)
_TAG_TO_LIST_FIELD: dict[str, str] = {item_tag: key for key, item_tag, _ in _LIST_FIELD_TAGS}
_EMPTY_TAG_TO_LIST_FIELD: dict[str, str] = {empty_tag: key for key, _, empty_tag in _LIST_FIELD_TAGS}

_JSON_FIELD_TAGS: tuple[tuple[str, str], ...] = (
    ("refs", "REFS_JSON"),
    ("advice", "ADVICE_JSON"),
    ("cases", "CASES_JSON"),
    ("extra_files", "EXTRA_FILES_JSON"),
)
_TAG_TO_JSON_FIELD: dict[str, str] = {tag: key for key, tag in _JSON_FIELD_TAGS}

_ALL_SECTION_TAGS: frozenset[str] = frozenset(
    set(_TAG_TO_TEXT_FIELD)
    | set(_TAG_TO_LIST_FIELD)
    | set(_EMPTY_TAG_TO_LIST_FIELD)
    | set(_TAG_TO_JSON_FIELD)
    | {"EXTRA_META_JSON", "NEXT_ITEM"}
)
_SECTION_HEADER_RE = re.compile(r"^=== ([A-Z][A-Z0-9_]*) ===$")
_STUFFED_HEADER_RE = re.compile(r"^(\\+)=== ([A-Z][A-Z0-9_]*) ===$")
_SCALAR_KV_RE = re.compile(r"^([a-z_]+): (.*)$")
_NON_DATA_TXT_NAMES = frozenset({"book.txt", "audit_report.txt", "README.txt", "NOTES.txt"})


class ContentDataError(Exception):
    """content_data 모듈을 읽거나 해석할 수 없을 때 발생한다."""


def _escape_ir_lines(text: str) -> list[str]:
    out: list[str] = []
    for line in text.split("\n"):
        m_hdr = _SECTION_HEADER_RE.match(line)
        m_stuffed = _STUFFED_HEADER_RE.match(line)
        if (m_hdr and m_hdr.group(1) in _ALL_SECTION_TAGS) or (m_stuffed and m_stuffed.group(2) in _ALL_SECTION_TAGS):
            out.append("\\" + line)
        else:
            out.append(line)
    return out


def _unescape_ir_lines(lines: list[str]) -> str:
    out: list[str] = []
    for line in lines:
        m_stuffed = _STUFFED_HEADER_RE.match(line)
        if m_stuffed and m_stuffed.group(2) in _ALL_SECTION_TAGS:
            out.append(line[1:])
        else:
            out.append(line)
    return "\n".join(out)


def _format_single_item_txt(item: dict[str, object]) -> list[str]:
    lines: list[str] = []
    extra_meta: dict[str, object] = {}
    fallback_text_scalars: list[tuple[str, str]] = []

    for key in _SCALAR_META_KEYS:
        if key not in item:
            continue
        val = item[key]
        if isinstance(val, str) and "\n" not in val and "\r" not in val and val == val.strip(" \t"):
            lines.append(f"{key}: {val}")
        elif isinstance(val, str):
            fallback_text_scalars.append((key, val))
        else:
            extra_meta[key] = val

    known_handled = set(_SCALAR_META_KEYS)
    text_tag_map = dict(_TEXT_FIELD_TAGS)
    for key, val in fallback_text_scalars:
        tag = text_tag_map[key]
        lines.append(f"=== {tag} ===")
        lines.extend(_escape_ir_lines(val))

    for key, tag in _TEXT_FIELD_TAGS:
        if key in known_handled:
            continue
        known_handled.add(key)
        if key not in item:
            continue
        val = item[key]
        if isinstance(val, str):
            lines.append(f"=== {tag} ===")
            lines.extend(_escape_ir_lines(val))
        else:
            extra_meta[key] = val

    for key, item_tag, empty_tag in _LIST_FIELD_TAGS:
        known_handled.add(key)
        if key not in item:
            continue
        val = item[key]
        if isinstance(val, (list, tuple)) and all(isinstance(el, str) for el in val):
            if not val:
                lines.append(f"=== {empty_tag} ===")
            else:
                for el in val:
                    lines.append(f"=== {item_tag} ===")
                    lines.extend(_escape_ir_lines(el))
        else:
            extra_meta[key] = val

    for key, tag in _JSON_FIELD_TAGS:
        known_handled.add(key)
        if key not in item:
            continue
        lines.append(f"=== {tag} ===")
        lines.extend(_escape_ir_lines(json.dumps(item[key], ensure_ascii=False, indent=2)))

    for key, val in item.items():
        if key not in known_handled:
            extra_meta[key] = val

    if extra_meta:
        lines.append("=== EXTRA_META_JSON ===")
        lines.extend(_escape_ir_lines(json.dumps(extra_meta, ensure_ascii=False, indent=2)))

    return lines


def format_items_txt(items: list[dict[str, object]], *, header_comment: str = "") -> str:
    """실습 항목 리스트(보통 1건)를 사람이 읽기 쉬운 섹션형 `.txt` IR 문자열로 직렬화한다."""
    out_lines: list[str] = []
    if header_comment:
        for comment_line in header_comment.strip().splitlines():
            out_lines.append(comment_line if comment_line.startswith("#") else f"# {comment_line}")
    for idx, item in enumerate(items):
        if idx > 0:
            out_lines.append("=== NEXT_ITEM ===")
        out_lines.extend(_format_single_item_txt(item))
    return "\n".join(out_lines) + "\n"


def parse_items_txt(raw_text: str, source_path: Path | None = None) -> list[dict[str, object]]:
    """섹션형 `.txt` IR 파일을 파싱해 딕셔너리 항목 리스트로 복원한다."""
    lines = raw_text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()

    items: list[dict[str, object]] = []
    current: dict[str, object] = {}
    current_tag: str | None = None
    buf: list[str] = []
    in_header = True

    def _flush_section() -> None:
        nonlocal current_tag, buf
        if current_tag is None:
            return
        body = _unescape_ir_lines(buf)
        if current_tag in _TAG_TO_TEXT_FIELD:
            current[_TAG_TO_TEXT_FIELD[current_tag]] = body
        elif current_tag in _TAG_TO_LIST_FIELD:
            key = _TAG_TO_LIST_FIELD[current_tag]
            existing = current.get(key)
            if not isinstance(existing, list):
                existing = []
                current[key] = existing
            existing.append(body)
        elif current_tag in _EMPTY_TAG_TO_LIST_FIELD:
            current[_EMPTY_TAG_TO_LIST_FIELD[current_tag]] = []
        elif current_tag in _TAG_TO_JSON_FIELD:
            key = _TAG_TO_JSON_FIELD[current_tag]
            try:
                current[key] = json.loads(body)
            except json.JSONDecodeError as exc:
                raise ContentDataError(f"{source_path or '<txt>'}: {current_tag} JSON 파싱 실패: {exc}") from exc
        elif current_tag == "EXTRA_META_JSON":
            try:
                extra = json.loads(body)
            except json.JSONDecodeError as exc:
                raise ContentDataError(f"{source_path or '<txt>'}: EXTRA_META_JSON 파싱 실패: {exc}") from exc
            if isinstance(extra, dict):
                current.update(extra)
        current_tag = None
        buf = []

    for raw_line in lines:
        m_sec = _SECTION_HEADER_RE.match(raw_line)
        if m_sec and m_sec.group(1) in _ALL_SECTION_TAGS:
            tag = m_sec.group(1)
            if tag == "NEXT_ITEM":
                _flush_section()
                items.append(current)
                current = {}
                in_header = True
                continue
            _flush_section()
            in_header = False
            current_tag = tag
            continue

        if current_tag is not None:
            buf.append(raw_line)
            continue

        if in_header:
            if not raw_line.strip() or raw_line.lstrip().startswith("#"):
                continue
            m_kv = _SCALAR_KV_RE.match(raw_line)
            if m_kv and m_kv.group(1) in _SCALAR_META_KEYS:
                current[m_kv.group(1)] = m_kv.group(2)
                continue
            raise ContentDataError(f"{source_path or '<txt>'}: 인식할 수 없는 메타데이터 줄: {raw_line!r}")

    _flush_section()
    if current:
        items.append(current)
    return items


def data_modules(book_dir: Path) -> list[Path]:
    """도서 디렉토리의 데이터 파일(`*.txt` 우선, 동일 이름 `.py` 폴백; `_`/`.` 시작 제외)을 파일명 순으로 반환한다."""
    if not book_dir.is_dir():
        return []
    by_stem: dict[str, Path] = {}
    for py_path in sorted(book_dir.glob("*.py")):
        if not py_path.name.startswith(("_", ".")):
            by_stem[py_path.stem] = py_path
    for txt_path in sorted(book_dir.glob("*.txt")):
        if txt_path.name.startswith(("_", ".")) or txt_path.name in _NON_DATA_TXT_NAMES:
            continue
        by_stem[txt_path.stem] = txt_path
    return [by_stem[stem] for stem in sorted(by_stem)]


def load_module(path: Path) -> ModuleType:
    """파이썬 파일 하나를 고유한 모듈 이름으로 로드한다 (sys.path 오염 없음)."""
    digest = hashlib.sha1(str(path.resolve()).encode("utf-8")).hexdigest()[:12]
    module_name = f"_handcrafted_data_{digest}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ContentDataError(f"모듈을 로드할 수 없습니다: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as error:  # 데이터 모듈의 어떤 오류든 위치와 함께 보고한다.
        sys.modules.pop(module_name, None)
        raise ContentDataError(f"{path}: 모듈 실행 실패: {error}") from error
    return module


def load_raw_items(path: Path) -> list[object]:
    """데이터 모듈(`.txt` IR 또는 레거시 `.py` 모듈)의 항목 목록을 반환한다.

    파일명이 `<도서명>_<PPP>_<LL>.txt|.py` 규칙에 맞는 경우,
    개별 item에 page나 line이 지정되어 있지 않으면 파일명에서 자동으로 기본값을 보강한다.
    """
    if path.suffix.lower() == ".txt":
        raw_items: list[object] = list(parse_items_txt(path.read_text(encoding="utf-8"), source_path=path))
    else:
        module = load_module(path)
        single_item = getattr(module, "ITEM", None)
        items_list = getattr(module, "ITEMS", None)

        if single_item is None and items_list is None:
            return []

        if items_list is not None:
            if not isinstance(items_list, list):
                raise ContentDataError(f"{path}: ITEMS는 list여야 합니다 (현재: {type(items_list).__name__})")
            raw_items = list(items_list)
        elif single_item is not None:
            if not isinstance(single_item, dict):
                raise ContentDataError(f"{path}: ITEM은 dict여야 합니다 (현재: {type(single_item).__name__})")
            raw_items = [single_item]
        else:
            raw_items = []

    # 파일명 기반 page / line 자동 보강
    parsed_filename = Layout.parse_item_filename(path.name)
    if parsed_filename:
        _, page, line = parsed_filename
        for item in raw_items:
            if isinstance(item, dict):
                if not item.get("page"):
                    item["page"] = f"p.{page}"
                if not item.get("line"):
                    item["line"] = str(line)

    return raw_items
