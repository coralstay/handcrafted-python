# ---
# title: handcrafted.cli.curate_cmds
# description: 중복 폴백 현황·무손실 격리(prune)·Stage 3 LLM 합성(synthesize) CLI 핸들러
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-15'
# updated_date: '2026-12-15'
# ---
# [왜] 13권 도서 코퍼스의 규칙 폴백 중복을 즉시 확인·무손실 격리하고, 선별된 도서만 Gemini/vLLM
#   4계층 게이트로 재생성할 수 있는 단일 CLI 진입점(`hc curate`)을 제공한다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』, clig.dev (https://clig.dev/).
# [동작] `hc curate status`, `hc curate prune`, `hc curate synthesize` 명령을 dedup/llm_synthesizer로 위임한다.
# [확인] scripts/tests/test_curate_llm.py 및 arch-fitness 통과.
# [한계] synthesize 명령은 원격 Gemini API 또는 로컬 vLLM 엔드포인트 연결이 필요하다.

"""중복 폴백 정리·Stage 3 LLM 합성 CLI 핸들러(`hc curate`)."""

from __future__ import annotations

import argparse
import sys

from handcrafted.exercises.dedup import curate_status_all, prune_boilerplate_books
from handcrafted.exercises.llm_synthesizer import DEFAULT_SYNTH_MODEL, synthesize_pending_book
from handcrafted.paths import Layout
from handcrafted.services.sync_service import run_generate_books


def handle_curate_status(layout: Layout, args: argparse.Namespace) -> int:
    """도서별 원문 고유 코드 · 규칙 폴백 중복 · 보류 항목 현황을 출력한다."""
    statuses = curate_status_all(layout, getattr(args, "book", None))
    if not statuses:
        print("점검할 도서가 없습니다.")
        return 0
    print("| 도서 | 활성 항목 | 고유 원문 | 중복 폴백 | 보류(pending) | 비고 |")
    print("|:---|:---:|:---:|:---:|:---:|:---|")
    for row in statuses:
        note = "보호(오리지널)" if row.protected else ("정리 완료" if row.boilerplate_count == 0 else "정리 필요")
        print(f"| {row.book_name} | {row.active_total} | {row.unique_real} | {row.boilerplate_count} | {row.pending_count} | {note} |")
    return 0


def handle_curate_prune(layout: Layout, args: argparse.Namespace) -> int:
    """중복 폴백 항목을 content_data_pending/로 무손실 이동하고 선택 시 practice/를 재생성한다."""
    summaries = prune_boilerplate_books(
        layout,
        book_query=getattr(args, "book", None),
        all_books=bool(getattr(args, "all", False)),
    )
    total_kept = total_bp = total_noise = 0
    for item in summaries:
        if item.skipped_protected:
            print(f"🛡️  {item.book_name}: 자체 집필 보호 트랙 ({item.kept_real}개 보존)")
            total_kept += item.kept_real
            continue
        total_kept += item.kept_real
        total_bp += item.moved_boilerplate
        total_noise += item.moved_noise
        print(f"🧹 {item.book_name}: 고유 원문 {item.kept_real}개 보존 · 보류 이동 {item.moved_boilerplate + item.moved_noise}개 (폴백 {item.moved_boilerplate} · 노이즈 {item.moved_noise})")
    print(f"\n합계: 고유 {total_kept}개 보존 · 보류 이동 {total_bp + total_noise}개 (content_data_pending/)")
    if getattr(args, "generate", False):
        return run_generate_books(layout, book_query=getattr(args, "book", None), all_books=bool(getattr(args, "all", False)), force=False)
    return 0


def handle_curate_synthesize(layout: Layout, args: argparse.Namespace) -> int:
    """보류 항목에서 핵심 개념을 선별해 Gemini/vLLM 4계층 게이트로 고유 실습을 합성한다."""
    summary = synthesize_pending_book(
        layout,
        args.book,
        limit=int(args.limit),
        provider=str(args.provider),
        model=str(args.model or DEFAULT_SYNTH_MODEL),
        workers=int(args.workers),
    )
    cost_note = f" · 추정 ${summary.estimated_usd:.4f}" if summary.estimated_usd > 0 else ""
    print(
        f"\n✨ [{summary.book_name}] Stage 3 LLM 합성 완료 ({summary.model}): "
        f"시도 {summary.attempted} · 승격 {summary.promoted} · 모델 스킵 {summary.skipped_by_model} · "
        f"게이트 탈락 {summary.rejected_by_gate} · 노이즈 제외 {summary.skipped_noise} · "
        f"총 {summary.total_tokens:,} tok (입력 {summary.prompt_tokens:,} / 출력+사고 {summary.output_tokens:,}{cost_note})"
    )
    if getattr(args, "generate", False) and summary.promoted > 0:
        return run_generate_books(layout, book_query=summary.book_name, force=False)
    return 0


def handle_curate(layout: Layout, args: argparse.Namespace) -> int:
    """`hc curate` 하위 명령을 디스패치한다."""
    subcmd = getattr(args, "curate_command", None)
    if subcmd == "status":
        return handle_curate_status(layout, args)
    if subcmd == "prune":
        return handle_curate_prune(layout, args)
    if subcmd == "synthesize":
        return handle_curate_synthesize(layout, args)
    print("사용법: hc curate {status|prune|synthesize}", file=sys.stderr)
    return 2


__all__ = [
    "handle_curate",
    "handle_curate_prune",
    "handle_curate_status",
    "handle_curate_synthesize",
]
