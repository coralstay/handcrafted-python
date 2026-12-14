# ---
# title: handcrafted.cli.sync_cmds
# description: 감사·프론트매터·전체 원자 동기화 CLI 어댑터 (audit/frontmatter/sync)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 practice_cmds.py에서 synthetic argparse.Namespace를 수동 조립하던 cmd_sync와 감사·프론트매터 명령을
#   분리하고 타입 안전한 services.sync_service에 직접 위임해 모듈 팬아웃(Ce ≤ 12)과 계층 경계를 지킨다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』 Ch.4 (Application Service vs CLI Adapter),
#   Neal Ford 『Building Evolutionary Architectures』 (FF-06 Ce ≤ 12), ISO/IEC 25010:2023.
# [동작] CLI Namespace 옵션을 타입 안전한 도메인 인자·SyncPipelineOptions로 변환해 sync_service에 위임한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_reliability_pbt.py,
#   test_advanced_quality.py 전수 통과.
# [한계] 비즈니스 오케스트레이션 로직은 handcrafted.services.sync_service에 집중되어 있다.

"""감사·프론트매터·전체 원자 동기화 CLI 명령 핸들러 모듈."""

from __future__ import annotations

import argparse
from typing import Any

from handcrafted.paths import Layout
from handcrafted.services.sync_service import (
    SyncPipelineOptions,
    run_audit_books,
    run_frontmatter_sync,
    run_sync_pipeline,
)


def handle_audit(layout: Layout, args: argparse.Namespace) -> int:
    """practice/ 전수 무결성 감사를 실행한다."""
    return run_audit_books(
        layout,
        book_query=args.book,
        run_tests=bool(args.run_tests),
        write_report=bool(args.report),
    )


def handle_frontmatter(layout: Layout, _args: argparse.Namespace) -> int:
    """practice/ 프론트매터를 정규화한다."""
    return run_frontmatter_sync(layout)


def handle_sync(layout: Layout, args: argparse.Namespace) -> int:
    """전체 파이프라인 원자적·멱등 동기화를 실행한다."""
    options = SyncPipelineOptions(
        run_code=not getattr(args, "no_run", False),
        run_tests=not getattr(args, "no_tests", False),
        run_doctree=not getattr(args, "no_doctree", False),
    )
    return run_sync_pipeline(layout, options)


_LEGACY_ALIASES: dict[str, Any] = {
    "cmd_audit": handle_audit,
    "cmd_frontmatter": handle_frontmatter,
    "cmd_sync": handle_sync,
}


def __getattr__(name: str) -> Any:
    if name in _LEGACY_ALIASES:
        return _LEGACY_ALIASES[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(__all__) | set(_LEGACY_ALIASES))


__all__ = ["handle_audit", "handle_frontmatter", "handle_sync"]
