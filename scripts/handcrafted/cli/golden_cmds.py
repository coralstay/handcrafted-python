# ---
# title: handcrafted.cli.golden_cmds
# description: Gate 4 변이 실측 · Gate 5 사람 승인 · golden_pack.v1.json 내보내기 및 검증 CLI 핸들러
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-15'
# updated_date: '2026-12-15'
# ---
# [왜] freeride 공급 모듈이 외부 폐루프 소비 계층과 결합하지 않고도 변이 살해율 실측,
#   사람 최종 승인(Gate 5), 불변 계약 팩(golden_pack.v1.json) 내보내기·검증을 단일 CLI로 수행한다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』, clig.dev (https://clig.dev/).
# [동작] `hc golden {mutate|status|review-sheet|approve|export|verify-pack}` 하위 명령을 디스패치한다.
# [확인] scripts/tests/test_golden_producer.py CLI·계약 통합 테스트 및 arch-fitness 통과.
# [한계] mutate 명령은 공용 mut-audit.py와 로컬 pytest 가상환경이 필요하다.

"""검증 정답지 공급 모듈(`hc golden`) CLI 핸들러."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from handcrafted.atomic import atomic_write_text
from handcrafted.exercises.golden_pack import export_golden_pack, verify_golden_pack
from handcrafted.exercises.golden_registry import (
    DEFAULT_MIN_MUTATION_SCORE,
    STATUS_OUTDATED,
    STATUS_PENDING,
    STATUS_VERIFIED,
    approve_golden_entries,
    mutate_and_record_books,
    render_review_sheet,
    sync_registry_drift,
)
from handcrafted.paths import Layout


def handle_golden_mutate(layout: Layout, args: argparse.Namespace) -> int:
    """지정 도서(또는 전체) 활성 항목에 Gate 4 AST 변이 테스트를 실행해 레지스트리에 기록한다."""
    min_score = float(getattr(args, "min_score", DEFAULT_MIN_MUTATION_SCORE))
    recorded = mutate_and_record_books(
        layout,
        book_query=getattr(args, "book", None),
        all_books=bool(getattr(args, "all", False)),
        min_score=min_score,
        max_mutants=int(getattr(args, "max_mutants", 25)),
        workers=int(getattr(args, "workers", 4)),
        limit_per_book=int(getattr(args, "limit_per_book", 0)),
    )
    passing = sum(1 for entry in recorded if entry.mutation_score >= min_score)
    print(f"🧬 Gate 4 변이 실측 완료: 총 {len(recorded)}건 · 기준(>={min_score:.1f}%) 통과 {passing}건 · 미달 {len(recorded) - passing}건")
    return 0


def _print_track_mutation_breakdown(rows: list) -> None:
    by_track: dict[str, list[float]] = {}
    for entry in rows:
        by_track.setdefault(entry.track, []).append(entry.mutation_score)
    for track in sorted(by_track):
        scores = by_track[track]
        avg_score = sum(scores) / len(scores)
        high_count = sum(score >= DEFAULT_MIN_MUTATION_SCORE for score in scores)
        print(f"  - {track}: {len(scores)}건 · 평균 변이 {avg_score:.1f}% · >=80% {high_count}건")


def handle_golden_status(layout: Layout, args: argparse.Namespace) -> int:
    """정답지 레지스트리의 상태별 집계와 도서별 변이 점수를 출력한다."""
    registry = sync_registry_drift(layout)
    needle = (getattr(args, "book", None) or "").strip().lower()
    rows = [entry for entry in registry.values() if not needle or needle in entry.track.lower()]
    if not rows:
        print("등록된 정답지 항목이 없습니다 (먼저 `hc golden mutate` 실행).")
        return 0
    verified = sum(entry.status == STATUS_VERIFIED for entry in rows)
    pending = sum(entry.status == STATUS_PENDING for entry in rows)
    outdated = sum(entry.status == STATUS_OUTDATED for entry in rows)
    passing = sum(entry.mutation_score >= DEFAULT_MIN_MUTATION_SCORE for entry in rows)
    print(f"📊 정답지 레지스트리: 총 {len(rows)}건 (VERIFIED {verified} · PENDING_REVIEW {pending} · OUTDATED {outdated} · 변이>=80% {passing})")
    _print_track_mutation_breakdown(rows)
    return 0


def handle_golden_review_sheet(layout: Layout, args: argparse.Namespace) -> int:
    """Gate 5 사람 검토용 마크다운 리뷰 시트를 생성한다."""
    sheet = render_review_sheet(layout, book_query=getattr(args, "book", None))
    output_arg = getattr(args, "output", None)
    if output_arg:
        target = Path(output_arg)
        resolved = target if target.is_absolute() else layout.root / target
        resolved.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(resolved, sheet)
        print(f"📝 리뷰 시트 저장: {resolved}")
        return 0
    print(sheet)
    return 0


def handle_golden_approve(layout: Layout, args: argparse.Namespace) -> int:
    """Gate 5 사람 최종 승인을 수행해 VERIFIED 상태로 해시 잠금한다."""
    approved = approve_golden_entries(
        layout,
        entry_id=getattr(args, "entry_id", None),
        all_passing=bool(getattr(args, "all_passing", False)),
        reviewer=str(args.reviewer),
        min_score=float(getattr(args, "min_score", DEFAULT_MIN_MUTATION_SCORE)),
    )
    print(f"✅ Gate 5 승인 완료: {len(approved)}건 VERIFIED (승인자: {args.reviewer})")
    return 0


def handle_golden_export(layout: Layout, args: argparse.Namespace) -> int:
    """외부 폐루프 소비 모듈용 golden_pack.v1.json 불변 계약을 내보낸다."""
    raw_output = Path(str(args.output))
    output_path = raw_output if raw_output.is_absolute() else layout.root / raw_output
    summary = export_golden_pack(
        layout,
        output_path,
        book_query=getattr(args, "book", None),
        min_score=float(getattr(args, "min_score", DEFAULT_MIN_MUTATION_SCORE)),
        negative_control=bool(getattr(args, "negative_control", False)),
        max_control_entries=int(getattr(args, "max_control", 30)),
    )
    print(
        f"📦 golden_pack.v1 내보내기 완료: {summary.output_path} "
        f"(kind={summary.pack_kind} · 항목 {summary.entry_count}건 · sha256={summary.pack_sha256[:12]}...)"
    )
    return 0


def handle_golden_verify_pack(layout: Layout, args: argparse.Namespace) -> int:
    """내보낸 golden_pack.v1.json의 스키마·해시·승인 불변식을 검증한다."""
    raw_path = Path(str(args.pack_path))
    pack_path = raw_path if raw_path.is_absolute() else layout.root / raw_path
    passed, issues = verify_golden_pack(pack_path)
    if passed:
        print(f"✅ golden_pack.v1 무결성 검증 통과: {pack_path}")
        return 0
    print(f"❌ golden_pack.v1 무결성 검증 실패 ({len(issues)}건):", file=sys.stderr)
    for issue in issues[:20]:
        print(f"  - {issue}", file=sys.stderr)
    return 1


_HANDLERS = {
    "mutate": handle_golden_mutate,
    "status": handle_golden_status,
    "review-sheet": handle_golden_review_sheet,
    "approve": handle_golden_approve,
    "export": handle_golden_export,
    "verify-pack": handle_golden_verify_pack,
}


def handle_golden(layout: Layout, args: argparse.Namespace) -> int:
    """`hc golden` 하위 명령을 디스패치한다."""
    subcommand = getattr(args, "golden_command", None)
    handler = _HANDLERS.get(str(subcommand or ""))
    if handler is None:
        print("사용법: hc golden {mutate|status|review-sheet|approve|export|verify-pack}", file=sys.stderr)
        return 2
    return handler(layout, args)


__all__ = [
    "handle_golden",
    "handle_golden_approve",
    "handle_golden_export",
    "handle_golden_mutate",
    "handle_golden_review_sheet",
    "handle_golden_status",
    "handle_golden_verify_pack",
]
