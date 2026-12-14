# ---
# title: handcrafted.cli.catalog_cmds
# description: 도서 카탈로그·스캐폴딩·위치 탐색·외부 라이브러리 CLI 어댑터 (books/new/locate/extlibs)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 practice_cmds.py의 내부 팬아웃 초과(FF-06 Ce=13 > 12), cmd_books 순환 복잡도 초과(CC=15 > 12),
#   cmd_new의 synthetic argparse.Namespace 조립 결합, 및 미검증 book_rel·title로 인한 __init__.py 자동 임포트 RCE(CWE-94)를 제거한다.
#   참고: Neal Ford 『Building Evolutionary Architectures』 (FF-03 CC ≤ 12 · FF-06 Ce ≤ 12),
#   톰 홈버그 『만들면서 배우는 클린아키텍처』 Ch.4 (Application Service vs CLI Adapter),
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(방어적 입력 경계), 톰 롱 『굳코드 배드코드』 §6,
#   MITRE CWE-94, OWASP ASVS v5.0, NIST SP 800-218 SSDF PW.7/PW.8, ISO/IEC 25010:2023.
# [동작] 도서 현황 조회(handle_books), 새 도서/예제 생성 후 도메인 서비스 직접 검증(handle_new),
#   실습 위치 탐색(handle_locate), 외부 라이브러리 색인(handle_extlibs)을 처리한다(PEP 562로 cmd_* 별칭 호환).
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_reliability_pbt.py,
#   test_advanced_quality.py 전수 통과.
# [한계] 검증·생성·전체 동기화 오케스트레이션은 handcrafted.services.sync_service에 위임한다.

"""도서 카탈로그·스캐폴딩·위치 탐색·외부 라이브러리 CLI 명령 핸들러 모듈."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from handcrafted import locate as locate_mod
from handcrafted.catalog import Book, contents_book_dirs, discover_books, loose_pdfs
from handcrafted.domain.values import BookRelPath
from handcrafted.newbook import book_rel_from_arg, create_book, create_item
from handcrafted.paths import Layout
from handcrafted.services.sync_service import run_extlibs_sync, run_validate_books

_DISALLOWED_TITLE_CHARS = frozenset({"\x7f", "\x85", "\u2028", "\u2029"})


def _sanitize_optional_title(raw_title: str | None) -> str | None:
    """CLI --title 입력에서 제어문자·유니코드 줄구분자를 사전 차단한다 (CWE-94)."""
    if raw_title is None:
        return None
    if any(ord(char) < 0x20 or char in _DISALLOWED_TITLE_CHARS for char in raw_title):
        raise ValueError(f"--title에 허용되지 않는 제어문자가 포함되어 있습니다: {raw_title!r}")
    return raw_title


def _format_book_status_line(book: Book) -> str:
    report = book.load()
    pdf_status = "PDF ✓" if book.pdfs else "PDF ✗"
    practice_status = "practice ✓" if book.practice_dir.is_dir() else "practice ✗"
    issue_warning = f" · ⚠️ 검증 오류 {len(report.issues)}건" if report.issues else ""
    return (
        f"  • {book.rel}  {book.citation}  "
        f"[{pdf_status} · 항목 {len(report.items)}개 · {practice_status}{issue_warning}]"
    )


def handle_books(layout: Layout, _args: argparse.Namespace) -> int:
    """contents/ ↔ content_data/ ↔ practice/ 도서 현황을 출력한다."""
    books = discover_books(layout)
    data_rels = {book.rel for book in books}
    print("📚 도서 목록 (contents/<도서>/ ↔ content_data/<도서>/ ↔ practice/<도서>/)")
    for book in books:
        print(_format_book_status_line(book))
    pending_books = [book_rel for book_rel in contents_book_dirs(layout) if book_rel not in data_rels]
    if pending_books:
        print("\n📥 PDF만 있고 content_data가 없는 도서 (scripts/hc new <도서> 로 시작)")
        print("\n".join(f"  • {book_rel}" for book_rel in pending_books))
    loose_pdf_files = loose_pdfs(layout)
    if loose_pdf_files:
        print("\n⚠️ 도서 디렉토리 없이 contents/ 바로 아래 놓인 PDF (contents/<파일명>/ 으로 옮겨야 함)")
        print("\n".join(f"  • {layout.rel(pdf_path)}" for pdf_path in loose_pdf_files))
    if not books and not pending_books and not loose_pdf_files:
        print("  (도서 없음)")
    return 0


def handle_new(layout: Layout, args: argparse.Namespace) -> int:
    """새 도서 및 선택적 예제 템플릿을 생성한 뒤 도메인 검증 서비스를 직접 호출한다."""
    if args.page is not None and args.line is None:
        print("예제를 생성하려면 page와 line을 함께 지정해야 합니다 (예: hc new <도서> <page> <line>).", file=sys.stderr)
        return 2
    book_rel = BookRelPath.parse(book_rel_from_arg(layout, args.book)).path
    safe_title = _sanitize_optional_title(args.title)
    data_dir, created_paths = create_book(
        layout,
        book_rel,
        title=safe_title,
        author=args.author,
        publisher=args.publisher,
        track=args.track,
    )
    print(f"📘 도서: {layout.rel(data_dir)}/")
    for path in created_paths:
        print(f"  + {layout.rel(path)}")

    if args.page is not None and args.line is not None:
        data_file, script_file = create_item(
            layout,
            book_rel,
            page=args.page,
            line=args.line,
            num=args.num,
            section_dir=args.section_dir,
            section_title=args.section_title,
            item_title=safe_title,
        )
        print(f"  + 데이터: {layout.rel(data_file)}")
        print(f"  + 스크립트: {layout.rel(script_file)}")

    return run_validate_books(layout, book_query=str(book_rel), run_code=False)  # ---- 1


def handle_locate(layout: Layout, args: argparse.Namespace) -> int:
    """실습 항목 위치 색인·검색·목차를 출력한다."""
    if args.tree is not None:
        print(locate_mod.tree(layout, None if args.tree == "ALL" else args.tree))
        return 0
    if not args.target:
        print("경로 또는 키워드를 지정하세요 (--tree 로 목차).", file=sys.stderr)
        return 2
    try:
        resolved_target = layout.practice_target(args.target)
    except (FileNotFoundError, ValueError):
        resolved_target = None
    if resolved_target is not None and resolved_target.is_relative_to(layout.practice.resolve()):
        results = [locate_mod.locate_path(layout, resolved_target)]
    else:
        results = locate_mod.search(layout, args.target)
    if not results:
        if args.json:
            print("[]")
        print(f"일치하는 실습 항목이 없습니다: {args.target}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps([result.as_dict() for result in results], ensure_ascii=False, indent=2))
    else:
        print("\n\n".join(result.card() for result in results))
    return 0


def handle_extlibs(layout: Layout, _args: argparse.Namespace) -> int:
    """외부/표준 라이브러리 색인을 생성한다."""
    return run_extlibs_sync(layout)


_LEGACY_ALIASES: dict[str, Any] = {
    "cmd_books": handle_books,
    "cmd_extlibs": handle_extlibs,
    "cmd_locate": handle_locate,
    "cmd_new": handle_new,
}


def __getattr__(name: str) -> Any:
    if name in _LEGACY_ALIASES:
        return _LEGACY_ALIASES[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(__all__) | set(_LEGACY_ALIASES))


__all__ = ["handle_books", "handle_extlibs", "handle_locate", "handle_new"]

# ======== 노트 ========
# 1 도메인 서비스 직접 위임 (synthetic Namespace 제거)
#   설명: cmd_new가 가짜 argparse.Namespace를 만들어 cmd_validate를 재호출하던 결합을 제거하고
#     services.sync_service.run_validate_books를 타입 안전 키워드 인자로 직접 호출한다.
#   관련: scripts/handcrafted/services/sync_service.py, 『만들면서 배우는 클린아키텍처』 Ch.4
#   개념: Application Service Boundary
