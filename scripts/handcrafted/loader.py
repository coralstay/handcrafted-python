"""content_data 항목 모듈(.txt IR / 레거시 .py) 로더 어댑터 (`doctree.pipeline.section_ir` 위임).

`ITEMS` / `ITEM` 딕셔너리 포맷의 `.py` 모듈과 섹션형 `.txt` IR 파일을
동일한 `doctree.pipeline.section_ir` 코덱으로 읽고 직렬화한다.
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Any

from doctree.pipeline.section_ir import (
    _extract_python_items,
    _load_python_module,
)
from doctree.pipeline.section_ir import (
    discover_data_files as _dt_discover_data_files,
)
from doctree.pipeline.section_ir import (
    format_items_txt as _dt_format_items_txt,
)
from doctree.pipeline.section_ir import (
    load_raw_items as _dt_load_raw_items,
)
from doctree.pipeline.section_ir import (
    parse_item_filename as _dt_parse_item_filename,
)
from doctree.pipeline.section_ir import (
    parse_items_txt as _dt_parse_items_txt,
)
from doctree.runtime_env.boundary_errors import ClassificationError


class ContentDataError(ValueError):
    """content_data 모듈 로딩·파싱 실패."""


def format_items_txt(items: list[dict[str, Any]], *, header_comment: str = "") -> str:
    """실습 항목 리스트를 섹션형 `.txt` IR 문자열로 직렬화한다."""
    return _dt_format_items_txt(items, header_comment=header_comment)


def parse_items_txt(raw_text: str, source_path: Path | None = None) -> list[dict[str, Any]]:
    """섹션형 `.txt` IR 텍스트를 파싱해 딕셔너리 리스트로 복원한다."""
    try:
        return _dt_parse_items_txt(raw_text, source_path=source_path)
    except ClassificationError as exc:
        raise ContentDataError(str(exc)) from exc


def data_modules(book_dir: Path) -> list[Path]:
    """도서 디렉터리에서 데이터 파일(`.txt` 우선, `.py` 폴백)을 파일명 순으로 반환한다."""
    return _dt_discover_data_files(book_dir)


def load_module(path: Path) -> ModuleType:
    """임의 경로의 `.py` 모듈을 동적으로 임포트한다."""
    try:
        return _load_python_module(path)
    except ClassificationError as exc:
        raise ContentDataError(str(exc)) from exc


def load_raw_items(path: Path) -> list[object]:
    """데이터 파일(`.txt` 또는 `.py`)에서 원시 항목 리스트를 읽어 반환한다."""
    if path.suffix.lower() == ".txt":
        try:
            return list(_dt_load_raw_items(path))
        except ClassificationError as exc:
            raise ContentDataError(str(exc)) from exc

    module = load_module(path)
    try:
        raw_items = _extract_python_items(module, path)
    except ClassificationError as exc:
        raise ContentDataError(str(exc)) from exc

    parsed_fn = _dt_parse_item_filename(path.name)
    out: list[object] = []
    for raw in raw_items:
        if isinstance(raw, dict):
            item = dict(raw)
            if parsed_fn:
                _, page, line = parsed_fn
                item.setdefault("page", f"p.{page}")
                item.setdefault("line", str(line))
            out.append(item)
        else:
            out.append(raw)
    return out
