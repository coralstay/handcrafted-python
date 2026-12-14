#!/usr/bin/env python3
# ---
# title: scripts.snippets
# description: 프로젝트 핵심 코드 스니펫 검색·검증·추출 얇은 진입점 (--root 선행 분리 후 hc snippets 위임)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 snippets.py는 `main(["snippets", *sys.argv[1:]])`로 바로 전달해 `--root <dir>`가 snippets 인자로
#   넘어가 알 수 없는 옵션(rc=2)으로 거부되었다. extract_root_args로 `--root`를 먼저 분리해 다른 wrappers와 계약을 통일한다.
#   참고: POSIX.1-2024 XBD §12.2 Guideline 10, clig.dev (Position-Independent Flags), 마틴 파울러 『리팩터링 2판』.
# [동작] 전달된 인자에서 `--root` 옵션을 POSIX `--` 경계 준수 하에 먼저 분리한 뒤 `hc [*root_args, "snippets", *remaining]`으로 위임한다.
# [확인] scripts/tests/test_advanced_quality.py CLI 계약 회귀 테스트로 검증한다.
# [한계] 실제 스니펫 검증·내보내기 옵션(--list/--status/--verify/--export)은 외부 doctree CLI 설치 환경이 필요하다.
"""프로젝트 내 핵심 코드 스니펫([[snippet]] / @snippet) 검색·검증·추출기 (hc snippets)."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted.cli import main as hc_main  # noqa: E402
from handcrafted.cli.common import extract_root_args  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """`--root`를 선행 분리한 뒤 `hc snippets`로 위임한다."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    root_args, remaining_args = extract_root_args(raw_argv)
    return hc_main([*root_args, "snippets", *remaining_args])


if __name__ == "__main__":
    sys.exit(main())
