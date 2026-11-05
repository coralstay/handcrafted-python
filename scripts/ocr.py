#!/usr/bin/env python3
"""고성능 PDF OCR 및 원문 탐색 CLI (scripts/ocr.py).

사용법:
    ./scripts/ocr.py extract <도서명> [--start N] [--end M] [--mode ocr|auto|text] [--force]
    ./scripts/ocr.py vlm <도서명> [--start N] [--end M] [--method B|A|only] [--model gemini-2.5-pro]
    ./scripts/ocr.py search <도서명> <검색어> [--context N]
    ./scripts/ocr.py status [<도서명>]
    ./scripts/ocr.py export <도서명> [--out <경로>]
    ./scripts/ocr.py toc <도서명>

예시:
    # 1. 200제 도서 30~50페이지 추출 (Apple Vision OCR)
    ./scripts/ocr.py extract 초보자를-위한-파이썬-200제 --start 30 --end 50

    # 2. 추출된 페이지에서 특정 키워드(예: listdata) 검색 -> 페이지 및 줄 번호 확인
    ./scripts/ocr.py search 초보자를-위한-파이썬-200제 "listdata"

    # 3. 검색된 위치(38페이지 14번째 줄)로 즉시 실습 예제 생성
    ./scripts/new_content.py 초보자를-위한-파이썬-200제 38 14 --title "리스트 원소 확인"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# scripts/ 를 sys.path에 추가
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from handcrafted import ingest  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402


def cmd_extract(layout: Layout, args: argparse.Namespace) -> int:
    try:
        out_dir = ingest.ocr_book(
            layout,
            args.book,
            start=args.start,
            end=args.end,
            mode=args.mode,
            force=args.force,
            scale=args.scale,
            workers=args.workers,
        )
        print(f"\n[+] OCR 결과 디렉토리: {layout.rel(out_dir)}/")
        return 0
    except ingest.OcrError as exc:
        print(f"[-] {exc}", file=sys.stderr)
        return 1


def cmd_search(layout: Layout, args: argparse.Namespace) -> int:
    try:
        results = ingest.search_ocr(
            layout,
            args.book,
            args.keyword,
            case_sensitive=args.case_sensitive,
            context=args.context,
        )
        if not results:
            print(f"[i] '{args.keyword}' 검색 결과가 없습니다.")
            return 0

        print(f"🔍 '{args.keyword}' 검색 결과 ({len(results)}건 발견):\n")
        for r in results:
            print(r.card())
            print(f"    👉 실습 생성 명령: ./scripts/new_content.py {args.book} {r.page} {r.line}\n")
        return 0
    except ingest.OcrError as exc:
        print(f"[-] {exc}", file=sys.stderr)
        return 1


def cmd_status(layout: Layout, args: argparse.Namespace) -> int:
    statuses = ingest.ocr_status(layout, args.book)
    if not statuses:
        print("[i] contents/ 에 PDF가 없습니다.")
        return 0

    print("📊 도서별 OCR 처리 현황:\n")
    print("| 도서 | PDF 파일명 | 처리 완료 페이지 | 목차(TOC) | 결과 위치 |")
    print("|:---|:---|:---:|:---:|:---|")
    for s in statuses:
        toc_mark = "✓" if s.has_toc else "-"
        pages_str = f"{s.extracted_pages}p" if s.extracted_pages > 0 else "-"
        print(f"| {s.book_rel} | {s.pdf_name} | {pages_str} | {toc_mark} | {layout.rel(s.ocr_dir)} |")
    return 0


def cmd_export(layout: Layout, args: argparse.Namespace) -> int:
    try:
        out_file = Path(args.out) if args.out else None
        target = ingest.export_markdown(layout, args.book, out_file)
        print(f"[+] 마크다운 내보내기 완료: {layout.rel(target)}")
        return 0
    except ingest.OcrError as exc:
        print(f"[-] {exc}", file=sys.stderr)
        return 1


def cmd_toc(layout: Layout, args: argparse.Namespace) -> int:
    try:
        rel, pdf = ingest.resolve_book_pdf(layout, args.book)
        out_dir = ingest.ocr_output_dir(layout, rel, pdf)
        toc_md = out_dir / "TOC.md"
        if not toc_md.is_file():
            print(f"[!] 목차(TOC) 파일이 없습니다 ({layout.rel(toc_md)}). PDF에 내장 북마크가 없거나 OCR 미수행.")
            return 1
        print(toc_md.read_text(encoding="utf-8"))
        return 0
    except ingest.OcrError as exc:
        print(f"[-] {exc}", file=sys.stderr)
        return 1


def cmd_vlm(layout: Layout, args: argparse.Namespace) -> int:
    """실험에서 검증된 VLM 전사(기본: 방식 B 대조형) + 9대 무인 자동 판정 + 1회 자기교정 + 불합격 격리(Quarantine)를 수행한다."""
    from handcrafted.vlm_pipeline import transcribe_book_pages

    return transcribe_book_pages(
        layout,
        args.book,
        start=args.start,
        end=args.end,
        method=args.method,
        provider=args.provider,
        model=args.model,
        no_self_correct=getattr(args, "no_self_correct", False),
        force=args.force,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ocr",
        description="handcrafted 고성능 PDF OCR 및 원문 탐색 도구",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--root", type=Path, default=None, help="프로젝트 루트 (기본: scripts/ 상위)")
    sub = parser.add_subparsers(dest="command", required=True)

    # extract
    p = sub.add_parser("extract", help="PDF 페이지 OCR 및 텍스트 추출")
    p.add_argument("book", help="도서명 또는 PDF 파일명")
    p.add_argument("--start", type=int, default=None, help="시작 페이지 (1-based)")
    p.add_argument("--end", type=int, default=None, help="종료 페이지 (1-based)")
    p.add_argument("--mode", choices=["auto", "ocr", "text"], default="ocr", help="추출 모드 (기본: ocr)")
    p.add_argument("--scale", type=float, default=2.5, help="Vision OCR 렌더링 배율 (기본: 2.5)")
    p.add_argument("--workers", type=int, default=None, help="병렬 작업 스레드 수")
    p.add_argument("--force", action="store_true", help="기존 추출된 페이지도 다시 덮어씀")
    p.set_defaults(func=cmd_extract)

    # vlm
    p = sub.add_parser("vlm", help="VLM 대조형 정밀 전사 + 9대 무인 규칙 자동 검증 + 1회 자기교정 + 불합격 격리")
    p.add_argument("book", help="도서명 또는 PDF 파일명")
    p.add_argument("--start", type=int, default=None, help="시작 페이지 (1-based)")
    p.add_argument("--end", type=int, default=None, help="종료 페이지 (1-based)")
    p.add_argument("--method", choices=["B", "A", "only"], default="B", help="전사 방식 (기본: B 대조형)")
    p.add_argument("--provider", choices=["gemini", "vllm"], default="gemini")
    p.add_argument("--model", default="gemini-2.5-pro", help="VLM 모델명 (기본: gemini-2.5-pro)")
    p.add_argument("--no-self-correct", action="store_true", help="9대 규칙 불합격 시 1회 자기교정 없이 즉시 격리")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_vlm)

    # search
    p = sub.add_parser("search", help="추출된 텍스트 전수 검색 (페이지/줄 번호 확인)")
    p.add_argument("book", help="도서명 또는 PDF 파일명")
    p.add_argument("keyword", help="검색할 키워드 또는 코드 문자열")
    p.add_argument("--context", type=int, default=2, help="앞뒤 전후 문맥 줄 수 (기본: 2)")
    p.add_argument("--case-sensitive", action="store_true", help="대소문자 엄격 구분")
    p.set_defaults(func=cmd_search)

    # status
    p = sub.add_parser("status", help="도서별 OCR 진행 현황")
    p.add_argument("book", nargs="?", default=None, help="도서명 필터 (생략 시 전체)")
    p.set_defaults(func=cmd_status)

    # export
    p = sub.add_parser("export", help="전체 페이지를 통합 마크다운 문서로 내보내기")
    p.add_argument("book", help="도서명")
    p.add_argument("--out", default=None, help="출력 파일 경로 (기본: contents/<도서>/<도서>_FULL.md)")
    p.set_defaults(func=cmd_export)

    # toc
    p = sub.add_parser("toc", help="PDF 목차(Table of Contents) 출력")
    p.add_argument("book", help="도서명")
    p.set_defaults(func=cmd_toc)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    layout = Layout.resolve(args.root)
    return int(args.func(layout, args) or 0)


if __name__ == "__main__":
    sys.exit(main())
