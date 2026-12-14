# ---
# title: handcrafted.services.sync_service
# description: content_data 검증·practice 생성·전체 워크스페이스 원자 동기화 도메인 오케스트레이션 서비스
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 cli/practice_cmds.py는 cmd_sync·cmd_new가 서비스 계층 없이 synthetic argparse.Namespace를 수동 조립해
#   다른 CLI 핸들러를 재호출했고 모듈 내부 팬아웃이 Ce=13(>12, FF-06 MUST)을 초과했다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』 Ch.4 (Application Service vs CLI Adapter),
#   닐 포드 외 『소프트웨어 아키텍처 The Hard Parts』 Ch.7 (Efferent Coupling Ce),
#   Neal Ford 『Building Evolutionary Architectures』 (FF-06 Ce ≤ 12), ISO/IEC 25010:2023 Modularity.
# [동작] 타입 안전한 도메인 매개변수로 도서 검증(run_validate_books), 실습 생성(run_generate_books),
#   프론트매터·외부라이브러리·감사·전체 워크스페이스 원자 동기화(run_sync_pipeline)를 수행한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_reliability_pbt.py,
#   test_advanced_quality.py 및 arch-fitness(Ce ≤ 12) 전수 통과.
# [한계] 진행 상황 텍스트 출력과 종료코드 결정은 호출하는 CLI 어댑터가 제어하거나 표준 스트림으로 위임한다.

"""실습 검증·생성·전체 동기화 애플리케이션 서비스 (Layer 2, CLI 무의존)."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TextIO

from handcrafted import audit as audit_module
from handcrafted import extlibs, frontmatter
from handcrafted import locate as locate_module
from handcrafted.adapters import doctree_cli
from handcrafted.atomic import EXIT_GATE_FAIL, EXIT_OK, cleanup_stale_temps, workspace_lock
from handcrafted.catalog import Book, discover_books, find_book
from handcrafted.generator import PRACTICE_LOCK_NAME, generate_book
from handcrafted.paths import Layout
from handcrafted.schema import ValidationIssue
from handcrafted.services.validation_service import verify_item_execution


@dataclass(frozen=True)
class SyncPipelineOptions:
    """전체 워크스페이스 동기화 파이프라인 실행 옵션."""

    run_code: bool = True
    run_tests: bool = True
    run_doctree: bool = True


def print_validation_issues(
    issues: Sequence[ValidationIssue | object],
    *,
    stream: TextIO | None = None,
) -> None:
    """검증 이슈 목록을 최대 30건까지 출력하고 초과분은 건수 요약으로 절단한다(단일 SSOT 포매터)."""  # ---- 1
    output_stream = sys.stdout if stream is None else stream
    for issue in issues[:30]:
        print(f"  • {issue}", file=output_stream)
    if len(issues) > 30:
        print(f"  ... 외 {len(issues) - 30}건", file=output_stream)


def _select_target_books(layout: Layout, book_query: str | None) -> list[Book]:
    return [find_book(layout, book_query)] if book_query else discover_books(layout)


def run_validate_books(layout: Layout, *, book_query: str | None = None, run_code: bool = False) -> int:
    """도서별 content_data 스키마(및 선택적 참조코드 실행)를 검증하고 종료코드(0/1)를 반환한다."""
    books = _select_target_books(layout, book_query)
    if not books:
        print("검증할 도서가 없습니다 (content_data/<도서>/*.txt 없음).")
        return EXIT_OK
    total_items = total_issues = 0
    for book in books:
        report = book.load()
        issues = list(report.issues)
        if run_code:
            python_executable = layout.find_python(book.rel.name)
            for item in report.items:
                issues.extend(verify_item_execution(item, python_executable=python_executable))
        total_items += len(report.items)
        total_issues += len(issues)
        print(f"{'✅' if not issues else '❌'} {book.rel}: 항목 {len(report.items)}개 · 위반 {len(issues)}건")
        print_validation_issues(issues)
    print(f"\n총 항목 {total_items}개 · 위반 {total_issues}건")
    return 1 if total_issues else EXIT_OK


def _run_doctree_backfill(book: Book) -> int:
    result = doctree_cli.practice_backfill(book.practice_dir)
    output_stream = sys.stdout if result.ok else sys.stderr
    print(f"{'🛠️' if result.ok else '❌'} doctree practice (PITFALLS.md · .skeleton/): {result.output}", file=output_stream)
    return EXIT_OK if result.ok else 1


def run_generate_books(
    layout: Layout,
    *,
    book_query: str | None = None,
    all_books: bool = False,
    force: bool = False,
    run_doctree: bool = True,
) -> int:
    """지정 도서 또는 전체 도서의 practice/ 실습 패키지를 원자 생성한다."""
    if not book_query and not all_books:
        print("생성할 도서를 지정하거나 --all 을 사용하세요.", file=sys.stderr)
        return 2
    books = discover_books(layout) if all_books else [find_book(layout, book_query or "")]
    status = EXIT_OK
    for book in books:
        report = book.load()
        if report.issues:
            print(f"❌ {book.rel}: 검증 오류 {len(report.issues)}건 — 생성을 건너뜁니다.", file=sys.stderr)
            print_validation_issues(report.issues, stream=sys.stderr)
            status = 1
            continue
        generation_stats = generate_book(book, report.items, root=layout.root, force=force)
        print(f"✨ {book.rel} → {layout.rel(book.practice_dir)}/ ({generation_stats.summary()})")
        if run_doctree and report.items:
            status = status or _run_doctree_backfill(book)
    return status


def run_frontmatter_sync(layout: Layout) -> int:
    """practice/ 전체 프론트매터를 정규화하고 요약을 출력한다."""
    scanned, updated = frontmatter.apply_all(layout)
    print(f"✨ 프론트매터 정규화: 검사 {scanned}개 · 갱신 {updated}개 ({layout.rel(layout.practice)}/)")
    return EXIT_OK


def run_extlibs_sync(layout: Layout) -> int:
    """외부/표준 라이브러리 색인을 재생성하고 요약을 출력한다."""
    path, refs = extlibs.write_index(layout)
    counts = {kind: sum(1 for ref in refs.values() if ref.kind == kind) for kind in extlibs.KINDS}
    print(f"📚 {layout.rel(path)} 생성: " + " · ".join(f"{kind} {count}개" for kind, count in counts.items()))
    return EXIT_OK


def run_audit_books(
    layout: Layout,
    *,
    book_query: str | None = None,
    run_tests: bool = False,
    write_report: bool = False,
) -> int:
    """practice/ 전수 무결성 감사를 실행하고 선택적으로 보고서를 저장한다."""
    results = audit_module.audit_all(layout, book_query, run_tests=run_tests)
    report_text = audit_module.format_audit(results)
    print(report_text)
    if write_report:
        print(f"\n📄 상세 감사 보고서: {layout.rel(audit_module.write_report(layout, report_text))}")
    return EXIT_OK if all(result.ok for result in results) else 1


def run_sync_pipeline(layout: Layout, options: SyncPipelineOptions | None = None) -> int:
    """전체 파이프라인 원자적·멱등 동기화: validate -> generate -> frontmatter -> extlibs -> audit."""
    effective = options or SyncPipelineOptions()
    with workspace_lock(layout.practice / PRACTICE_LOCK_NAME):  # ---- 2
        cleanup_stale_temps(layout.practice)
        cleanup_stale_temps(layout.content_data)

        print("==> [1/5] content_data 스키마·구문 및 참조코드 실행 검증 (validate --run)...")
        if run_validate_books(layout, book_query=None, run_code=effective.run_code) != EXIT_OK:
            print("❌ [Gate Fail] content_data 검증 실패 — practice/ 오염 방지를 위해 생성을 중단합니다.", file=sys.stderr)
            return EXIT_GATE_FAIL

        print("\n==> [2/5] practice/ 실습 패키지 및 개별 스크립트 원자적 생성 (generate --all)...")
        if run_generate_books(layout, all_books=True, force=False, run_doctree=effective.run_doctree) != EXIT_OK:
            return EXIT_GATE_FAIL

        print("\n==> [3/5] 프론트매터(@file/@path/@book) 정규화 (frontmatter)...")
        run_frontmatter_sync(layout)

        print("\n==> [4/5] 외부/표준 라이브러리 색인 갱신 (extlibs)...")
        run_extlibs_sync(layout)

        print("\n==> [5/5] practice/ 전수 무결성 감사 (audit)...")
        if run_audit_books(layout, book_query=None, run_tests=effective.run_tests, write_report=True) != EXIT_OK:
            return EXIT_GATE_FAIL

        print("\n" + locate_module.tree(layout))
        return EXIT_OK


__all__ = [
    "SyncPipelineOptions",
    "print_validation_issues",
    "run_audit_books",
    "run_extlibs_sync",
    "run_frontmatter_sync",
    "run_generate_books",
    "run_sync_pipeline",
    "run_validate_books",
]

# ======== 노트 ========
# 1 검증 이슈 30건 절단 단일 진실 원천(SSOT)
#   설명: 기존 cli/validators.py의 죽은 사본(print_issues)을 제거하고 실사용 서비스 포매터 하나로 통합해 드리프트를 막는다.
#   관련: 『리팩터링 2판』 Ch.3 Remove Duplicate Code / Remove Dead Code, 『Tidy First?』 Ch.1
#   개념: 단일 진실 원천 (SSOT)
# 2 Fail-Closed 5단계 워크스페이스 락 동기화 불변식
#   설명: PRACTICE_LOCK_NAME 배타 락 내부에서 잔여 .tmp 정리 후 1단계 validate 통과 시에만 2~5단계 생성·감사를 진행한다.
#   관련: scripts/handcrafted/atomic.py, 『데이터 중심 어플리케이션 설계』 Ch.7
#   개념: Fail-Closed Gate · Atomic Workspace Lock
