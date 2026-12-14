# ---
# title: handcrafted.courseware_audit.engine
# description: 20회 반복 코스웨어 정합성 감사 실행 엔진
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 20회차 코스웨어 감사의 오케스트레이션 책임을 엔진 모듈로 분리하고, workspace_lock 기반 프로세스 간 직렬화와
#   모듈 단위 일괄 원자 저장으로 다중 항목 유실(EC-03)·동시성 경합·assert -O 무력화를 원천 차단한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.6 (Split Phase / Extract Function),
#   스티브 맥코넬 『Code Complete 2』 §8 (방어적 프로그래밍),
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』 Ch.6 (동시성 불변식 · DRY),
#   톰 롱 『굳 코드 배드 코드』 §6 (python -O에 안전한 런타임 불변식 검사).
# [동작] 전 도서 레코드를 모듈별로 그룹핑해 적재한 뒤, 매 회차 변경된 모듈만 flush_module_records()로
#   무손실 원자 저장하고 문항 수 불변식을 검증한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py(EC-03 다중 항목 보존·중첩 도서) 통과.
# [한계] 대규모 전 도서 20회차 실행은 서브프로세스 검증 비용이 누적되므로 캐시 적중률에 의존한다.

"""20회 반복 코스웨어 정합성 감사 실행 엔진."""

from __future__ import annotations

import json
import re
import time
from collections import defaultdict
from pathlib import Path

from handcrafted.atomic import atomic_write_text, workspace_lock
from handcrafted.catalog import Book, discover_books
from handcrafted.courseware_audit.corpus import BookCorpusIndex
from handcrafted.courseware_audit.models import PASS_DESCRIPTIONS, AuditPass, AuditPassContext, UnitRecord
from handcrafted.courseware_audit.passes import apply_pass_to_record, build_canonical_section_titles
from handcrafted.courseware_audit.writer import (
    fast_load_items_dict,
    flush_module_records,
    sync_book_and_section_indexes,
)
from handcrafted.domain.values import BookRelPath
from handcrafted.generator import PRACTICE_LOCK_NAME
from handcrafted.paths import Layout


def _book_key(book: Book) -> str:
    return BookRelPath.parse(book.rel).path.as_posix()


def _first_int(value: object, default: int = 1) -> int:
    match = re.search(r"\d+", str(value))
    return int(match.group(0)) if match else default


def _load_all_records(
    books: list[Book],
) -> tuple[list[UnitRecord], dict[str, list[UnitRecord]], dict[Path, list[UnitRecord]], dict[str, int]]:
    from handcrafted.loader import data_modules

    records: list[UnitRecord] = []
    records_by_book: dict[str, list[UnitRecord]] = {}
    records_by_module: dict[Path, list[UnitRecord]] = defaultdict(list)
    baseline_counts: dict[str, int] = {}

    for book in books:
        book_name = _book_key(book)
        book_records: list[UnitRecord] = []
        for module_file in data_modules(book.data_dir):
            for raw_item in fast_load_items_dict(module_file):
                record = UnitRecord(
                    book=book,
                    book_name=book_name,
                    module_path=module_file,
                    page_no=_first_int(raw_item.get("page", "1"), default=1),
                    line_no=_first_int(raw_item.get("line", "1"), default=1),
                    raw=raw_item,
                )
                records.append(record)
                book_records.append(record)
                records_by_module[module_file].append(record)
        records_by_book[book_name] = book_records
        baseline_counts[book_name] = len(book_records)
    return records, records_by_book, dict(records_by_module), baseline_counts


def _verify_item_count_invariant(
    records_by_book: dict[str, list[UnitRecord]],
    baseline_counts: dict[str, int],
    baseline_total: int,
) -> int:
    current_total = sum(len(entries) for entries in records_by_book.values())
    if current_total != baseline_total:  # ---- 1
        raise RuntimeError(f"문항 수 불변식 위반: {current_total} != {baseline_total}")
    for book_name, expected_count in baseline_counts.items():
        actual_count = len(records_by_book[book_name])
        if actual_count != expected_count:
            raise RuntimeError(f"{book_name} 문항 수 변동: {actual_count} != {expected_count}")
    return current_total


def _execute_single_pass(
    pass_num: int,
    books: list[Book],
    records: list[UnitRecord],
    records_by_book: dict[str, list[UnitRecord]],
    audit_context: AuditPassContext,
) -> tuple[int, int, int, dict[str, dict[str, int]]]:
    modified_total = 0
    kept_total = 0
    per_book_stats: dict[str, dict[str, int]] = {
        _book_key(book): {"checked": 0, "modified": 0, "kept": 0} for book in books
    }
    dirty_by_module: dict[Path, list[UnitRecord]] = defaultdict(list)

    for record in records:
        record.dirty_in_pass = False
        changed = apply_pass_to_record(pass_num, record, audit_context)
        book_stat = per_book_stats[record.book_name]
        book_stat["checked"] += 1
        if changed:
            modified_total += 1
            book_stat["modified"] += 1
            if pass_num != AuditPass.SYNC_README:
                dirty_by_module[record.module_path].append(record)
        else:
            kept_total += 1
            book_stat["kept"] += 1

    for module_path, dirty_records in dirty_by_module.items():
        all_siblings = audit_context.records_by_module.get(module_path, dirty_records)
        flush_module_records(
            module_path,
            all_siblings,
            dirty_records=dirty_records,
            force_work_files=audit_context.force_work_files,
        )

    index_updates = sync_book_and_section_indexes(books, records_by_book) if pass_num == AuditPass.SYNC_README else 0
    return modified_total, kept_total, index_updates, per_book_stats


def _build_audit_report(
    books: list[Book],
    records: list[UnitRecord],
    baseline_counts: dict[str, int],
    pass_logs: list[dict[str, object]],
    elapsed_seconds: float,
) -> dict[str, object]:
    from handcrafted.courseware_audit.models import MECHANICAL_STUB_RE

    baseline_total = sum(baseline_counts.values())
    remaining_stubs = sum(
        1 for record in records if MECHANICAL_STUB_RE.search(str(record.raw.get("target_code", "")))
    )
    return {
        "total_books": len(books),
        "baseline_total_items": baseline_total,
        "final_total_items": len(records),
        "item_count_preserved": len(records) == baseline_total,
        "remaining_mechanical_stubs": remaining_stubs,
        "total_seconds": round(elapsed_seconds, 2),
        "baseline_counts_by_book": baseline_counts,
        "passes": pass_logs,
    }


def _run_locked_audit(
    layout: Layout,
    total_passes: int,
    *,
    force_work_files: bool,
    start_time: float,
) -> dict[str, object]:
    print("[0/20] 도서 카탈로그 및 원서 OCR/VLM 코퍼스 색인 로드 중...", flush=True)
    corpus = BookCorpusIndex(layout)
    books = discover_books(layout)
    records, records_by_book, records_by_module, baseline_counts = _load_all_records(books)
    baseline_total = len(records)

    audit_context = AuditPassContext(
        corpus=corpus,
        canonical_section_titles=build_canonical_section_titles(records, corpus),
        exec_cache={},
        records_by_module=records_by_module,
        force_work_files=force_work_files,
        python_for_book=layout.find_python,
    )
    print(f"[+] 기준선 문항 수 잠금 완료: 총 {len(books)}권 · {baseline_total:,}문항", flush=True)

    pass_logs: list[dict[str, object]] = []
    for pass_num in range(1, total_passes + 1):
        pass_start = time.monotonic()
        description = PASS_DESCRIPTIONS.get(pass_num, f"{pass_num}회차 전수 검증")
        modified_total, kept_total, index_updates, per_book_stats = _execute_single_pass(
            pass_num, books, records, records_by_book, audit_context
        )
        current_total = _verify_item_count_invariant(records_by_book, baseline_counts, baseline_total)
        elapsed = round(time.monotonic() - pass_start, 2)
        print(
            f"✅ [{pass_num:02d}/{total_passes:02d}회차] {description}\n"
            f"   ↳ 전수 검증: {current_total:,}건 | 수정(MODIFY): {modified_total:,}건 | 그대로 유지(KEEP): {kept_total:,}건"
            + (f" | 목차 인덱스 갱신: {index_updates}건" if index_updates else "")
            + f" ({elapsed}s)",
            flush=True,
        )
        pass_logs.append({
            "pass": pass_num,
            "description": description,
            "total_checked": current_total,
            "modified": modified_total,
            "kept": kept_total,
            "index_updates": index_updates,
            "seconds": elapsed,
            "per_book": per_book_stats,
        })

    report_data = _build_audit_report(books, records, baseline_counts, pass_logs, time.monotonic() - start_time)
    atomic_write_text(
        layout.contents / "_audit_20_passes_report.json",
        json.dumps(report_data, ensure_ascii=False, indent=2) + "\n",
    )
    return report_data


def run_20_pass_exhaustive_audit(
    root: Path = Path("."),
    total_passes: int = 20,
    *,
    force_work_files: bool = False,
) -> dict[str, object]:
    """전 도서 문항 전체에 대해 워크스페이스 락 하에서 다회차 도서-맥락 정합성 검증 및 교정을 수행한다."""
    start_time = time.monotonic()
    layout = Layout(root)
    with workspace_lock(layout.practice / PRACTICE_LOCK_NAME):  # ---- 2
        return _run_locked_audit(layout, total_passes, force_work_files=force_work_files, start_time=start_time)


# ======== 노트 ========
# 1 python -O 안전 런타임 문항 수 불변식 검사
#   설명: assert는 최적화 모드(`python -O`)에서 제거되므로 명시적 if + RuntimeError로 도서별·전체 문항 수 보존을 강제한다.
#   관련: 『굳 코드 배드 코드』 §6, scripts/tests/test_advanced_quality.py
#   개념: Runtime Invariant Verification
# 2 워크스페이스 배타 락 하 20회차 감사 직렬화
#   설명: 동시 실행 중인 generate/sync 프로세스와 content_data·practice/ 덮어쓰기 경합을 막기 위해 PRACTICE_LOCK_NAME을 획득한다.
#   관련: scripts/handcrafted/atomic.py, scripts/handcrafted/services/sync_service.py
#   개념: Cross-Process Mutual Exclusion
