#!/usr/bin/env python3
"""practice/ 전수 감사 및 검증 CLI (handcrafted-cpp audit_and_verify_all.py 대응).

사용법:
    ./scripts/audit_and_verify_all.py                 # 구문 검사, 린트(ruff), 4대 파일 점검
    ./scripts/audit_and_verify_all.py --run-tests     # 전체 pytest 테스트 실행 검증 포함
    ./scripts/audit_and_verify_all.py <도서명>        # 특정 도서만 감사
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# scripts/ 를 sys.path에 추가
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted.audit import audit_all, format_audit, write_report  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="practice/ 전수 감사 및 검증 도구")
    parser.add_argument("--root", type=Path, default=None, help="프로젝트 루트 (기본: HANDCRAFTED_ROOT 또는 scripts/ 상위)")
    parser.add_argument("book", nargs="?", help="감사할 특정 도서 이름 또는 필터")
    parser.add_argument("--run-tests", action="store_true", help="모든 항목의 pytest 테스트 실행 검증")
    args = parser.parse_args(argv)

    layout = Layout.resolve(args.root)
    print("[*] practice/ 전체 감사 및 검증 시작...")
    results = audit_all(layout, book_filter=args.book, run_tests=args.run_tests)
    report_text = format_audit(results)

    print(report_text)
    report_file = write_report(layout, report_text)
    print(f"\n[+] 감사 보고서 저장: {layout.rel(report_file)}")

    has_failure = any(not r.ok for r in results)
    return 1 if has_failure else 0


if __name__ == "__main__":
    sys.exit(main())
