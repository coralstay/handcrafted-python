#!/usr/bin/env python3
# ---
# title: scripts.sync_all
# description: 전체 파이프라인 원자적·멱등 동기화 얇은 진입점 (handcrafted.cli sync 위임)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-04'
# updated_date: '2026-12-12'
# ---
# [왜] 최상위 scripts/*.py 래퍼 계약을 통일해 중복 sys.path 삽입을 방지하고
#   테스트 가능한 main(argv) 진입점 및 source-header 규격을 일관되게 보장한다.
#   참고: 켄트 벡 『Tidy First?』 Ch.1 (일관된 형제 구조),
#   Google Python Style Guide §3.17 (https://google.github.io/styleguide/pyguide.html#317-main).
# [동작] 전달 인자를 `hc sync` 명령으로 위임해 5단계(validate→generate→frontmatter→extlibs→audit) 동기화를 수행한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py 및 source-header lint --strict 통과.
# [한계] 실제 5단계 오케스트레이션과 워크스페이스 락은 handcrafted.services.sync_service가 전담한다.
"""전체 파이프라인 원자적·멱등 동기화 얇은 진입점 (`hc sync` 위임)."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted.cli import main as hc_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """전달 인자를 `hc sync` 하위 명령으로 위임한다."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    return hc_main(["sync", *raw_argv])


if __name__ == "__main__":
    sys.exit(main())
