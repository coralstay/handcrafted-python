#!/usr/bin/env python3
# ---
# title: scripts.generate
# description: practice/ 실습 패키지 생성 얇은 진입점 (handcrafted.cli generate 위임)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-04'
# updated_date: '2026-12-12'
# ---
# [왜] generate.py, generate_all.py, hc generate 3중 중복 구현(EC-37)을 제거하고
#   단일 CLI 엔진(handcrafted.cli)에 위임해 --version·SIGPIPE·POSIX `--`·하이픈 --root 값 전달(CWE-88)·원자성·락 계약을 100% 통일한다.
#   참고: 데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(DRY/SSOT),
#   마틴 파울러 『리팩터링 2판』(Consolidate Duplicate Code), MITRE CWE-88, NIST SP 800-218 SSDF PW.7,
#   POSIX.1-2024 XBD 12.2 Guideline 10 / SIGPIPE, clig.dev (Arguments/Version/Signals).
# [동작] --root, book, --force 인자를 `hc generate [--all|<book>] --no-doctree`로 위임한다.
# [확인] scripts/tests/test_advanced_quality.py(DT-02 SHA-256 트리 동등성) 통과.
# [한계] doctree practice 보강이 필요하면 `scripts/hc generate`를 직접 호출한다.
"""practice/ 실습 패키지 생성 얇은 진입점 (`hc generate --no-doctree` 위임)."""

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
        parser = argparse.ArgumentParser(description="practice/ 실습 패키지 생성 도구")
        parser.add_argument("--version", action="version", version=f"%(prog)s {CLI_VERSION}")
        parser.add_argument("--root", type=non_empty_root_path, default=None, help="프로젝트 루트")
        parser.add_argument("book", nargs="?", help="생성할 특정 도서 이름 또는 경로")
        parser.add_argument("--force", action="store_true", help="기존 main.py/test_main.py 덮어쓰기")
        args = parser.parse_args(argv)

        forwarded: list[str] = []
        if args.root is not None:
            forwarded.append(f"--root={args.root}")
        forwarded.extend(["generate", "--no-doctree"])
        if args.force:
            forwarded.append("--force")
        if args.book is not None:
            forwarded.extend(["--", args.book])
        else:
            forwarded.append("--all")
        return hc_main(forwarded)

    return run_with_clean_sigpipe(_run)


if __name__ == "__main__":
    sys.exit(main())
