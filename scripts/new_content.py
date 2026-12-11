#!/usr/bin/env python3
"""새 도서 및 개별 실습 예제 스캐폴딩 CLI (handcrafted-cpp new_content.py 대응).

사용법:
    ./scripts/new_content.py <도서명> <페이지> <줄> [옵션]

예시:
    ./scripts/new_content.py 파이썬-머신러닝-완벽가이드 38 12 --title "넘파이 ndarray 기초"
    # 생성되는 파일:
    #   content_data/파이썬-머신러닝-완벽가이드/파이썬-머신러닝-완벽가이드_038_12.py
    #   scripts/파이썬-머신러닝-완벽가이드/파이썬-머신러닝-완벽가이드_038_12.py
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

from handcrafted.newbook import book_rel_from_arg, create_book, create_item  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="새 실습 예제 및 도서 템플릿 생성 도구")
    parser.add_argument("--root", type=Path, default=None, help="프로젝트 루트 (기본: HANDCRAFTED_ROOT 또는 scripts/ 상위)")
    parser.add_argument("book", help="도서명 또는 contents/ 내 도서 경로")
    parser.add_argument("page", type=int, nargs="?", default=1, help="시작 페이지 번호 (기본: 1)")
    parser.add_argument("line", type=int, nargs="?", default=1, help="시작 줄 번호 (기본: 1)")
    parser.add_argument("--title", help="예제 제목")
    parser.add_argument("--num", default="01", help="예제 번호 (기본: 01)")
    parser.add_argument("--section-dir", default="01_기초", help="장 디렉토리 이름 (기본: 01_기초)")
    parser.add_argument("--section-title", default="1장. 기초 실습", help="장 제목")
    parser.add_argument("--author", default="", help="도서 저자 (신규 도서 생성 시)")
    parser.add_argument("--publisher", default="", help="도서 출판사 (신규 도서 생성 시)")
    parser.add_argument("--track", default="", help="도서 트랙 (예: data-science, python-core)")
    args = parser.parse_args(argv)

    layout = Layout.resolve(args.root)
    try:
        rel = book_rel_from_arg(layout, args.book)
    except ValueError as exc:
        print(f"[!] {exc}", file=sys.stderr)
        return 2

    # 1. 도서 메타데이터 디렉토리 확인 및 생성
    data_dir, created_init = create_book(
        layout,
        rel,
        author=args.author,
        publisher=args.publisher,
        track=args.track,
    )
    if created_init:
        print(f"[+] 신규 도서 메타데이터 생성: {layout.rel(created_init[0])}")

    # 2. 예제 데이터 파일 및 개별 생성 스크립트 생성
    try:
        data_file, script_file = create_item(
            layout,
            rel,
            page=args.page,
            line=args.line,
            num=args.num,
            section_dir=args.section_dir,
            section_title=args.section_title,
            item_title=args.title,
        )
    except ValueError as exc:
        print(f"[!] {exc}", file=sys.stderr)
        return 2

    print(f"[+] 예제 데이터 생성: {layout.rel(data_file)}")
    print(f"[+] 개별 생성 스크립트: {layout.rel(script_file)}")
    print("\n[i] 다음 단계:")
    print(f"  1. {layout.rel(data_file)} 에 예제 target_code 작성")
    print(f"  2. python3 {layout.rel(script_file)} 실행하여 practice/ 에 실습 코드 생성")
    return 0


if __name__ == "__main__":
    sys.exit(main())
