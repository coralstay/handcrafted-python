#!/usr/bin/env python3
# ---
# title: scripts.audit_and_verify_all
# description: practice/ 전수 감사 및 보고서 저장 얇은 진입점 (handcrafted.cli audit 위임)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-04'
# updated_date: '2026-12-12'
# ---
# [왜] 중복 감사 진입점(EC-37)을 통합 CLI로 수렴하고 SIGPIPE 및 종료코드 규약을 통일하며,
#   POSIX `--` 이후 피연산자(예: `-- --help`)를 플래그로 오인해 `--report`를 누락하던 버그를 수정한다.
#   참고: POSIX.1-2024 XBD §12.2 Guideline 10, 데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(DRY/SSOT).
# [동작] `--` 이전 옵션 구간에 `--report`/`-h`/`--help`/`--version`이 없을 때만 `--report`를 기본 포함해 `hc audit`으로 위임한다.
# [확인] scripts/tests/test_advanced_quality.py 및 CLI 실행 확인 통과.
# [한계] 보고서 저장을 생략하려면 `scripts/hc audit`을 직접 사용한다.
"""practice/ 전수 감사 및 검증 얇은 진입점 (`hc audit --report` 위임)."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted.cli import main as hc_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    pre_dash = raw[: raw.index("--")] if "--" in raw else raw
    report_flag = [] if any(flag in pre_dash for flag in ("--report", "-h", "--help", "--version")) else ["--report"]
    return hc_main(["audit", *report_flag, *raw])


if __name__ == "__main__":
    sys.exit(main())
