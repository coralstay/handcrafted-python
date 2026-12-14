# ---
# title: handcrafted.cli.pipeline_cmds
# description: OCR·VLM·문단 파싱·대응표본 실험 CLI 명령 핸들러
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] OCR/VLM/파싱 명령군을 God CLI에서 분리하고, ingest 프라이빗 정규식 접근 제거,
#   ocr toc의 비UTF-8/권한 오류 처리·미발견 오류 stderr 라우팅(EC-26)·심링크/*.bak 경계 탈출 읽기 차단(CWE-59 · CWE-22),
#   structurer --exec-capture opt-in 노출(EC-04), hc ocr과 scripts/ocr.py 간 핸들러 SSOT 공유와 미사용 cmd_sample 드리프트 제거를 달성한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.6 (Extract Module / Consolidate Duplicate Conditional Fragments),
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』 Ch.2 (DRY/SSOT), 톰 롱 『굳코드 배드코드』 §6,
#   대니얼 J. 바렛 『Efficient Linux at the Command Line』 Ch.5 (stdout vs stderr), clig.dev (https://clig.dev/#errors),
#   MITRE CWE-22/CWE-59, OWASP ASVS v5.0 V5.2.5/V5.3.2.
# [동작] OCR 추출·검색·현황·내보내기·TOC 출력, 2단 VLM 전사, 문단 파싱 핸들러를 처리한다.
# [확인] 2026-12-12 기준 scripts/tests/test_scenarios.py, test_advanced_quality.py 및 scripts/ocr.py vlm 스모크 통과.
# [한계] 실제 PDF Vision OCR은 macOS swift/Vision 프레임워크 실행 환경에서만 동작한다.

"""OCR·VLM·문단 파싱·대응표본 실험 CLI 명령 핸들러 모듈."""

from __future__ import annotations

import argparse
import os
import stat
import sys
from pathlib import Path
from typing import Any

from handcrafted import ingest
from handcrafted.paths import Layout

_READ_NOFOLLOW_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


def handle_ocr(layout: Layout, args: argparse.Namespace) -> int:
    book_rel, _pdf_path = ingest.resolve_book_pdf(layout, args.book)
    print(f"🔍 OCR: {book_rel}")
    output_dir = ingest.ocr_book(layout, str(book_rel), start=args.start, end=args.end, mode="ocr", force=args.force)
    ocr_files = ingest.list_ocr_page_files(output_dir)
    print(f"✨ {len(ocr_files)}개 페이지 OCR 텍스트(.ocr.txt) 추출 완료: {layout.rel(output_dir)}/")
    return 0


def handle_ocr_extract(layout: Layout, args: argparse.Namespace) -> int:
    try:
        output_dir = ingest.ocr_book(
            layout,
            args.book,
            start=args.start,
            end=args.end,
            mode=args.mode,
            force=args.force,
            scale=args.scale,
            workers=args.workers,
        )
        print(f"\n[+] OCR 결과 디렉토리: {layout.rel(output_dir)}/")
        return 0
    except ingest.OcrError as exc:
        print(f"[-] {exc}", file=sys.stderr)
        return 1


def handle_ocr_search(layout: Layout, args: argparse.Namespace) -> int:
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
        for hit in results:
            print(hit.card())
            print(f"    👉 실습 생성 명령: ./scripts/new_content.py {args.book} {hit.page} {hit.line}\n")
        return 0
    except (ingest.OcrError, ValueError) as exc:
        print(f"[-] {exc}", file=sys.stderr)
        return 1


def handle_ocr_status(layout: Layout, args: argparse.Namespace) -> int:
    try:
        statuses = ingest.ocr_status(layout, args.book)
    except ingest.OcrError as exc:
        print(f"[-] {exc}", file=sys.stderr)
        return 1
    if not statuses:
        print("[i] contents/ 에 PDF가 없습니다.")
        return 0
    print("📊 도서별 OCR 처리 현황:\n")
    print("| 도서 | PDF 파일명 | 처리 완료 페이지 | 목차(TOC) | 결과 위치 |")
    print("|:---|:---|:---:|:---:|:---|")
    for status in statuses:
        toc_mark = "✓" if status.has_toc else "-"
        pages_label = f"{status.extracted_pages}p" if status.extracted_pages > 0 else "-"
        print(f"| {status.book_rel} | {status.pdf_name} | {pages_label} | {toc_mark} | {layout.rel(status.ocr_dir)} |")
    return 0


def handle_ocr_export(layout: Layout, args: argparse.Namespace) -> int:
    try:
        output_file = Path(args.out) if args.out else None
        target = ingest.export_markdown(layout, args.book, output_file)
        print(f"[+] 마크다운 내보내기 완료: {layout.rel(target)}")
        return 0
    except (ingest.OcrError, OSError) as exc:
        print(f"[-] {exc}", file=sys.stderr)
        return 1


def _assert_safe_contents_file(contents_root: Path, target_path: Path) -> None:
    """contents/ 내부 비심링크·비.bak 경계 불변식을 검증한다 (CWE-59/22)."""
    if contents_root.is_symlink():
        raise PermissionError(f"심볼릭 링크 contents/ 루트는 거부합니다: {contents_root}")
    if any(part.casefold().endswith(".bak") for part in target_path.parts):
        raise PermissionError(f"격리된 .bak 파일 읽기를 거부합니다: {target_path}")
    resolved_contents = contents_root.resolve()
    anchor, rel_parts = _find_contents_relative_parts(contents_root, resolved_contents, target_path)
    current = anchor
    for part in rel_parts:
        current = current / part
        if current.is_symlink():
            raise PermissionError(f"심볼릭 링크 TOC 경로 읽기를 거부합니다: {current}")
    resolved_target = target_path.resolve()
    if any(part.casefold().endswith(".bak") for part in resolved_target.parts):
        raise PermissionError(f"격리된 .bak 대상 읽기를 거부합니다: {target_path}")
    if not resolved_target.is_relative_to(resolved_contents):
        raise PermissionError(f"contents/ 경계 외부 TOC 파일 읽기를 거부합니다: {target_path}")


def _find_contents_relative_parts(
    contents_root: Path,
    resolved_contents: Path,
    target_path: Path,
) -> tuple[Path, tuple[str, ...]]:
    for anchor in (contents_root, resolved_contents):
        try:
            return anchor, target_path.relative_to(anchor).parts
        except ValueError:
            continue
    raise PermissionError(f"contents/ 경계 외부 TOC 경로입니다: {target_path}")


def _read_toc_nofollow(toc_markdown_path: Path) -> str:
    file_descriptor = os.open(str(toc_markdown_path), _READ_NOFOLLOW_FLAGS)
    with os.fdopen(file_descriptor, "rb") as file_handle:
        if not stat.S_ISREG(os.fstat(file_handle.fileno()).st_mode):
            raise PermissionError(f"정규 파일이 아닌 TOC 경로입니다: {toc_markdown_path}")
        return file_handle.read().decode("utf-8")


def handle_ocr_toc(layout: Layout, args: argparse.Namespace) -> int:
    try:
        book_rel, pdf_path = ingest.resolve_book_pdf(layout, args.book)
        output_dir = ingest.ocr_output_dir(layout, book_rel, pdf_path)
        toc_markdown_path = output_dir / "TOC.md"
        if not os.path.lexists(toc_markdown_path):
            print(
                f"[!] 목차(TOC) 파일이 없습니다 ({layout.rel(toc_markdown_path)}). PDF에 내장 북마크가 없거나 OCR 미수행.",
                file=sys.stderr,
            )
            return 1
        _assert_safe_contents_file(layout.contents, toc_markdown_path)
        print(_read_toc_nofollow(toc_markdown_path))
        return 0
    except (ingest.OcrError, OSError, UnicodeDecodeError) as exc:
        print(f"[-] {exc}", file=sys.stderr)
        return 1


def handle_vlm(layout: Layout, args: argparse.Namespace) -> int:
    from handcrafted.vlm_pipeline import transcribe_book_pages  # ---- 1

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


def handle_parse(layout: Layout, args: argparse.Namespace) -> int:
    from handcrafted.structurer import build_content_data_from_pages

    files_written, total_items = build_content_data_from_pages(
        layout,
        args.book,
        start=args.start or 1,
        end=args.end or 0,
        generate_practice=args.generate,
        force=args.force,
        exec_capture=getattr(args, "exec_capture", False),
    )
    print(f"✨ 장·절·문단 파싱 완료: 모듈 {files_written}개 갱신 · 문단 실습 항목 총 {total_items}개 생성")
    if args.generate:
        print(f"✨ 학습자 실습 패키지(practice/{args.book}/.../README.md, main.py, test_main.py) 생성 완료")
    return 0


_LEGACY_ALIASES: dict[str, Any] = {
    "cmd_ocr": handle_ocr,
    "cmd_ocr_export": handle_ocr_export,
    "cmd_ocr_extract": handle_ocr_extract,
    "cmd_ocr_search": handle_ocr_search,
    "cmd_ocr_status": handle_ocr_status,
    "cmd_ocr_toc": handle_ocr_toc,
    "cmd_parse": handle_parse,
    "cmd_vlm": handle_vlm,
}


def __getattr__(name: str) -> Any:
    if name in _LEGACY_ALIASES:
        return _LEGACY_ALIASES[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(__all__) | set(_LEGACY_ALIASES))


__all__ = [
    "handle_ocr",
    "handle_ocr_export",
    "handle_ocr_extract",
    "handle_ocr_search",
    "handle_ocr_status",
    "handle_ocr_toc",
    "handle_parse",
    "handle_vlm",
]


# ======== 노트 ========
# 1 VLM 파이프라인 지연 임포트 경계
#   설명: OCR/TOC 등 경량 명령 실행 시 VLM·verify_rules 의존성 로딩 비용을 피하고,
#     hc vlm 및 scripts/ocr.py vlm 양쪽이 동일한 단일 핸들러로 합류한다.
#   관련: scripts/ocr.py, scripts/handcrafted/vlm_pipeline.py
#   개념: Lazy Import · Single Dispatch Handler
