"""파일 경로 기반 content_data 모듈 로더.

handcrafted-cpp는 `importlib.import_module("content01_data.part1_2")`처럼 패키지 이름으로 임포트했다.
그래서 디렉토리 이름이 파이썬 식별자여야 했고, 도서명 디렉토리와 별도로 content01_data 같은 복제본을 유지해야 했다.
여기서는 파일 경로로 직접 로드하므로 `content_data/<도서명>/<도서명>_038_12.py`처럼
도서명을 그대로 디렉토리로 쓰고, 페이지_줄 단위로 모듈을 독립 로드한다.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

from handcrafted.paths import Layout


class ContentDataError(Exception):
    """content_data 모듈을 읽거나 해석할 수 없을 때 발생한다."""


def data_modules(book_dir: Path) -> list[Path]:
    """도서 디렉토리의 데이터 모듈(`_`나 `.`으로 시작하지 않는 *.py)을 파일명 순으로 반환한다."""
    if not book_dir.is_dir():
        return []
    return sorted(module_path for module_path in book_dir.glob("*.py") if not module_path.name.startswith(("_", ".")))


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
    """데이터 모듈의 ITEM 또는 ITEMS를 리스트 형태로 반환한다.

    파일명이 `<도서명>_<PPP>_<LL>.py` 규칙에 맞는 경우,
    개별 item에 page나 line이 지정되어 있지 않으면 파일명에서 자동으로 기본값을 보강한다.
    """
    module = load_module(path)
    single_item = getattr(module, "ITEM", None)
    items_list = getattr(module, "ITEMS", None)

    if single_item is None and items_list is None:
        return []

    raw_items: list[object]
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
