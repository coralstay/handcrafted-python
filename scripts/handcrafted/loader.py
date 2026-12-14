# ---
# title: handcrafted.loader
# description: content_data 항목 모듈(.txt IR / 레거시 .py) 로더 어댑터(doctree_adapter 경계 경유 · PreconditionError 계층)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-22'
# updated_date: '2026-12-12'
# ---
# [왜] doctree.pipeline.section_ir 직접 분산 임포트를 단일 ACL(handcrafted.adapters.doctree_adapter)로 수렴하고,
#   ContentDataError가 Layer 0 PreconditionError를 상속해 다형적 CLI 종료코드 분류가 가능하게 하며,
#   doctree section_ir의 정적 네임스페이스(Mapping) 계약 변경 및 레거시 .py 임의 실행 위험(CWE-94)을 안전하게 수용한다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』(Ports & Adapters), 로버트 C. 마틴 『클린 소프트웨어』(DIP),
#   MITRE CWE-94 (https://cwe.mitre.org/data/definitions/94.html).
# [동작] doctree_adapter.load_section_ir/load_boundary_errors 경계를 통해 .txt IR 및 레거시 .py 항목을 읽고 직렬화한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py로 검증한다.
# [한계] 실행 시 형제 doctree 패키지가 PYTHONPATH에 존재해야 한다.

"""content_data 항목 모듈(.txt IR / 레거시 .py) 로더 어댑터 (`doctree.pipeline.section_ir` 위임).

`ITEMS` / `ITEM` 딕셔너리 포맷의 `.py` 모듈과 섹션형 `.txt` IR 파일을
동일한 `doctree.pipeline.section_ir` 코덱으로 읽고 직렬화한다.
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Any

from handcrafted.adapters.doctree_adapter import load_boundary_errors, load_section_ir
from handcrafted.domain.errors import PreconditionError

_SECTION_IR = load_section_ir()
_BOUNDARY_ERRORS = load_boundary_errors()

_extract_python_items = _SECTION_IR._extract_python_items
_load_python_module = _SECTION_IR._load_python_module
_load_static_python_namespace = getattr(_SECTION_IR, "_load_static_python_namespace", None)
_dt_discover_data_files = _SECTION_IR.discover_data_files
_dt_format_items_txt = _SECTION_IR.format_items_txt
_dt_load_raw_items = _SECTION_IR.load_raw_items
_dt_parse_item_filename = _SECTION_IR.parse_item_filename
_dt_parse_items_txt = _SECTION_IR.parse_items_txt
ClassificationError = _BOUNDARY_ERRORS.ClassificationError


class ContentDataError(PreconditionError, ValueError):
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


def _extract_items_from_python_file(path: Path) -> list[object]:
    """레거시 .py 데이터 파일에서 정적 네임스페이스 우선으로 ITEMS/ITEM 목록을 추출한다."""
    try:
        if _load_static_python_namespace is not None:
            namespace = _load_static_python_namespace(path)
            return list(_extract_python_items(namespace, path))
        module = load_module(path)
        return list(_extract_python_items(vars(module), path))
    except ClassificationError as exc:
        raise ContentDataError(str(exc)) from exc


def load_raw_items(path: Path) -> list[object]:
    """데이터 파일(`.txt` 또는 `.py`)에서 원시 항목 리스트를 읽어 반환한다."""
    if path.suffix.lower() == ".txt":
        try:
            return list(_dt_load_raw_items(path))
        except ClassificationError as exc:
            raise ContentDataError(str(exc)) from exc

    raw_items = _extract_items_from_python_file(path)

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
