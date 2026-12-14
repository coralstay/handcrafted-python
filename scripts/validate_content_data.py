#!/usr/bin/env python3
# ---
# title: scripts.validate_content_data
# description: content_data 스키마 및 목표 코드 실행 검증 얇은 진입점 (handcrafted.cli validate 위임)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-04'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 validate_content_data.py가 expected_output이 빈 크래시 코드를 실행 건너뛰던
#   `hc validate --run`과의 드리프트(EC-25)를 제거하고 --version·SIGPIPE·POSIX `--`·하이픈 --root 값 전달(CWE-88) 계약을 통일한다.
#   참고: 데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(SSOT),
#   마틴 파울러 『리팩터링 2판』(Remove Duplicate Code), MITRE CWE-88, NIST SP 800-218 SSDF PW.7,
#   POSIX.1-2024 XBD 12.2 Guideline 10 / SIGPIPE, clig.dev (Arguments/Version/Signals).
# [동작] --root, book, --run 인자를 `hc validate`로 그대로 위임한다.
# [확인] scripts/tests/test_reliability_pbt.py 및 test_advanced_quality.py(DT-01) 통과.
# [한계] 세부 검증 규칙은 handcrafted.schema 및 handcrafted.services.validation_service가 담당한다.
"""content_data 스키마·실행 검증 얇은 진입점 (`hc validate` 위임)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted.atomic import run_with_clean_sigpipe  # noqa: E402
from handcrafted.cli import main as hc_main  # noqa: E402
from handcrafted.cli.common import CLI_VERSION, non_empty_root_path  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    def _run() -> int:
        parser = argparse.ArgumentParser(description="content_data 검증 도구")
        parser.add_argument("--version", action="version", version=f"%(prog)s {CLI_VERSION}")
        parser.add_argument("--root", type=non_empty_root_path, default=None, help="프로젝트 루트")
        parser.add_argument("book", nargs="?", help="검증할 특정 도서 이름 또는 경로")
        parser.add_argument("--run", action="store_true", help="target_code 실행 및 출력 대조 검증")
        args = parser.parse_args(argv)

        forwarded: list[str] = []
        if args.root is not None:
            forwarded.append(f"--root={args.root}")
        forwarded.append("validate")
        if args.run:
            forwarded.append("--run")
        if args.book is not None:
            forwarded.extend(["--", args.book])
        return hc_main(forwarded)

    return run_with_clean_sigpipe(_run)


if __name__ == "__main__":
    sys.exit(main())
