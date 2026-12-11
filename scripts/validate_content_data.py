#!/usr/bin/env python3
"""content_data 검증 CLI (handcrafted-cpp validate_content_data.py 대응).

사용법:
    ./scripts/validate_content_data.py                   # 전체 도서 데이터 검증
    ./scripts/validate_content_data.py <도서명>          # 특정 도서 검증
    ./scripts/validate_content_data.py --run             # expected_output 일치 검증 포함
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

# scripts/ 를 sys.path에 추가
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted.catalog import Book, discover_books, find_book  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402
from handcrafted.schema import Item  # noqa: E402


def _verify_run(layout: Layout, book: Book, item: Item) -> str | None:
    """item.target_code를 실행하여 item.cases 또는 item.expected_output과 일치하는지 확인한다."""
    runs = [
        (f"예제 {idx}", stdin_text, expected_out) for idx, (stdin_text, expected_out) in enumerate(item.cases, 1)
    ] or ([("실행", "", item.expected_output)] if item.expected_output else [])
    if not runs:
        return None
    python_exe = layout.find_python(book.rel.name)
    for label, stdin_text, expected_out in runs:
        try:
            proc = subprocess.run(
                [str(python_exe), "-c", item.target_code],
                input=stdin_text,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            return f"{label} 시간 초과 (>10s)"

        if proc.returncode != 0:
            return f"{label} 실행 실패 (종료 코드 {proc.returncode}): {proc.stderr.strip()}"
        actual = proc.stdout.strip()
        expected = expected_out.strip()
        if actual != expected:
            return f"{label} 출력 불일치: 실제 {actual!r} != 예상 {expected!r}"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="content_data 검증 도구")
    parser.add_argument("--root", type=Path, default=None, help="프로젝트 루트 (기본: HANDCRAFTED_ROOT 또는 scripts/ 상위)")
    parser.add_argument("book", nargs="?", help="검증할 특정 도서 이름 또는 경로")
    parser.add_argument("--run", action="store_true", help="target_code 실행 및 expected_output 대조 검증")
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
        print("[i] 검증할 도서가 없습니다 (content_data/<도서명>/*.py 없음).")
        return 0

    total_items = 0
    total_issues = 0
    run_errors = 0

    for book in books:
        report = book.load()
        total_items += len(report.items)
        print(f"\n📚 [{book.rel}] 《{book.title}》")

        # 환경 검사
        missing_pkgs = book.check_environment(layout)
        if missing_pkgs:
            print(f"  [!] 필요 패키지 누락: {', '.join(missing_pkgs)}")

        if not report.ok:
            for issue in report.issues:
                print(f"  [X] {issue}")
            total_issues += len(report.issues)
        else:
            print(f"  [v] 데이터 검증 정상 (항목 {len(report.items)}개)")

        if args.run and report.ok:
            for item in report.items:
                err = _verify_run(layout, book, item)
                if err:
                    print(f"  [X] #{item.num} '{item.title}' 실행 오류: {err}")
                    run_errors += 1

    print("\n==========================================")
    print(f"총 도서 {len(books)}권 · 총 항목 {total_items}개 · 데이터 오류 {total_issues}건 · 실행 오류 {run_errors}건")
    return 1 if (total_issues > 0 or run_errors > 0) else 0


if __name__ == "__main__":
    sys.exit(main())
