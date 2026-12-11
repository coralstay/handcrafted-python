#!/usr/bin/env python3
"""practice/ 실습 패키지 및 개별 scripts 생성 CLI (handcrafted-cpp generate_*.py 대응).

사용법:
    ./scripts/generate_all.py                     # 전체 도서 실습 코드 및 scripts 생성
    ./scripts/generate_all.py <도서명>            # 특정 도서만 생성
    ./scripts/generate_all.py --force             # 학습자 작업 파일(main.py, test_main.py)도 덮어쓰기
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

from handcrafted.catalog import Book, discover_books, find_book  # noqa: E402
from handcrafted.generator import generate_book  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="practice/ 실습 패키지 생성 도구")
    parser.add_argument("--root", type=Path, default=None, help="프로젝트 루트 (기본: HANDCRAFTED_ROOT 또는 scripts/ 상위)")
    parser.add_argument("book", nargs="?", help="생성할 특정 도서 이름 또는 경로")
    parser.add_argument("--force", action="store_true", help="main.py, test_main.py 등 기존 작업 파일도 덮어씀")
    args = parser.parse_args(argv)

    layout = Layout.resolve(args.root)
    books: list[Book] = []

    if args.book:
        try:
            books = [find_book(layout, args.book)]
        except LookupError as exc:
            print(f"[!] {exc}", file=sys.stderr)
            return 1
    else:
        books = discover_books(layout)

    if not books:
        print("[i] 생성할 도서가 없습니다 (content_data/<도서명>/*.py 없음).")
        return 0

    had_error = False
    for book in books:
        report = book.load()
        if not report.ok:
            print(f"[X] [{book.rel}] 데이터 유효성 검사 실패:", file=sys.stderr)
            for iss in report.issues:
                print(f"    - {iss}", file=sys.stderr)
            had_error = True
            continue

        if not report.items:
            print(f"[-] [{book.rel}] 생성할 항목이 없습니다.")
            continue

        stats = generate_book(book, report.items, root=layout.root, force=args.force)
        print(f"[+] [{book.rel}] {stats.summary()}")

    return 1 if had_error else 0


if __name__ == "__main__":
    sys.exit(main())
