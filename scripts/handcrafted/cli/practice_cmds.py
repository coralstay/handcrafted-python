# ---
# title: handcrafted.cli.practice_cmds
# description: content_data 검증 및 practice 생성 CLI 어댑터 (validate/generate)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 practice_cmds.py의 내부 팬아웃 초과(FF-06 Ce=13 > 12), cmd_books 복잡도 초과(CC=15),
#   synthetic argparse.Namespace 오케스트레이션 결합을 해소하기 위해 카탈로그(catalog_cmds)·동기화(sync_cmds)·
#   비즈니스 오케스트레이션(services/sync_service)을 분리하고 검증·생성 명령에 집중한다.
#   참고: Neal Ford 『Building Evolutionary Architectures』 (FF-06 Ce ≤ 12),
#   톰 홈버그 『만들면서 배우는 클린아키텍처』 Ch.4 (Application Service vs CLI Adapter), ISO/IEC 25010:2023.
# [동작] CLI Namespace의 validate/generate 인자를 타입 안전한 services.sync_service 함수로 위임한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_reliability_pbt.py,
#   test_advanced_quality.py 전수 통과.
# [한계] 도서 조회/생성은 cli.catalog_cmds, 감사/프론트매터/동기화는 cli.sync_cmds가 담당한다.

"""content_data 검증·practice 생성 CLI 명령 핸들러 모듈."""

from __future__ import annotations

import argparse
from typing import Any

from handcrafted.paths import Layout
from handcrafted.services.sync_service import run_generate_books, run_validate_books


def handle_validate(layout: Layout, args: argparse.Namespace) -> int:
    """content_data ITEMS 스키마 및 선택적 참조코드 실행 검증을 수행한다."""
    return run_validate_books(layout, book_query=args.book, run_code=bool(args.run))


def handle_generate(layout: Layout, args: argparse.Namespace) -> int:
    """practice/ 실습 패키지를 원자 생성한다."""
    return run_generate_books(
        layout,
        book_query=args.book,
        all_books=bool(args.all),
        force=bool(args.force),
        run_doctree=not bool(args.no_doctree),
    )


_LEGACY_ALIASES: dict[str, Any] = {
    "cmd_generate": handle_generate,
    "cmd_validate": handle_validate,
}


def __getattr__(name: str) -> Any:
    if name in _LEGACY_ALIASES:
        return _LEGACY_ALIASES[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(__all__) | set(_LEGACY_ALIASES))


__all__ = ["handle_generate", "handle_validate"]
