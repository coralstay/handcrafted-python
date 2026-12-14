# ---
# title: handcrafted.doctree_bridge
# description: 외부 doctree CLI 연동 하위 호환 파사드(구현: handcrafted.adapters.doctree_cli, CLI 무의존)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 doctree_bridge.py가 하위 어댑터에서 상위 handcrafted.cli.common.CLI_VERSION을 역방향 임포트하고
#   CLI UI 문자열을 내장해 계층 역전(adapter -> cli)이 발생했다. 순수 외부 호출 어댑터는 handcrafted.adapters.doctree_cli로
#   통합하고 CLI UI·버전 출력은 handcrafted.cli.snippets_cmds로 분리해 역방향 의존을 완전히 제거한다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』(Dependency Rule · Ports & Adapters),
#   마틴 파울러 『리팩터링 2판』(Extract Module · Facade), 로버트 C. 마틴 『클린 소프트웨어』(DIP).
# [동작] 순수 어댑터 심볼을 handcrafted.adapters.doctree_cli에서 재노출하고,
#   레거시 run_snippets() 호출은 CLI 임포트 없이 execute_snippet_command() 결과를 출력한다.
# [확인] scripts/tests/test_handcrafted.py, test_reliability_pbt.py, test_advanced_quality.py 및 계층 피트니스 통과.
# [한계] 도움말·버전 문자열을 포함한 완전한 CLI UI는 handcrafted.cli.snippets_cmds를 통해 제공한다.

"""doctree CLI 호출 하위 호환 브리지 파사드 (CLI 무의존)."""

from __future__ import annotations

import sys
from pathlib import Path

from handcrafted.adapters.doctree_cli import (
    DOCTREE_ENV,
    DoctreeResult,
    call_doctree,
    doctree_bin,
    execute_snippet_command,
    practice_backfill,
    practice_check,
)

_call = call_doctree


def run_snippets(root: Path, args: list[str] | None = None) -> int:
    """레거시 호출자용 snippets 실행 래퍼(CLI 계층 역의존 없음)."""
    outcome = execute_snippet_command(root, args)
    if outcome.error_message:
        print(outcome.error_message, file=sys.stderr)
    for rel_label, lineno, line in outcome.matches:
        print(f"{rel_label}:{lineno}:{line}")
    return outcome.returncode


__all__ = [
    "DOCTREE_ENV",
    "DoctreeResult",
    "call_doctree",
    "doctree_bin",
    "practice_backfill",
    "practice_check",
    "run_snippets",
]
