# ---
# title: handcrafted.courseware_audit_20
# description: 전 도서 20회 반복 코스웨어 정합성 감사 엔진 호환 파사드
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 929줄 God 모듈이던 courseware_audit_20.py를 courseware_audit/ 패키지로 분해하고, import 시 임시 디렉토리 생성 부작용(EC-05)이 전혀 없는 얇은 파사드로 전환한다. 참고: 마틴 파울러, 《리팩터링 2판》 — Extract Module / Facade; 톰 롱, 《굳 코드 배드 코드》 — Import-time 부작용 제거.
# [동작] handcrafted.courseware_audit의 공개 심볼과 레거시 호출자 호환 별칭을 재노출하며, 직접 실행 시 run_20_pass_exhaustive_audit()를 호출한다.
# [확인] scripts/tests/test_advanced_quality.py (EC-03/EC-05 회귀 검증) 통과.
# [한계] 실제 감사 로직 변경은 handcrafted.courseware_audit 서브모듈에서 수행한다.

"""전 도서 20회 반복 코스웨어 정합성 감사 엔진 호환 파사드."""

from __future__ import annotations

from handcrafted.courseware_audit import (
    CURATED_TRACKS,
    PASS_DESCRIPTIONS,
    READ_ONLY_MODE,
    WRITABLE_MODE,
    AuditPass,
    AuditPassContext,
    BookCorpusIndex,
    PageContext,
    UnitRecord,
    VerificationResult,
    apply_pass_to_record,
    build_canonical_section_titles,
    derive_clean_section_title,
    derive_clean_title,
    detect_syntax_warning,
    exec_verify_cached,
    fast_load_items_dict,
    flush_module_records,
    flush_record_to_disk,
    is_disk_readme_synced,
    record_to_item,
    run_20_pass_exhaustive_audit,
    sync_book_and_section_indexes,
    sync_practice_files,
    synthesize_concrete_steps,
    synthesize_pitfalls_for_code,
    verify_code_isolated,
    write_if_changed,
)

READ_ONLY = READ_ONLY_MODE
WRITABLE = WRITABLE_MODE
_build_canonical_section_titles = build_canonical_section_titles
_derive_clean_section_title = derive_clean_section_title
_derive_clean_title = derive_clean_title
_exec_verify_cached = exec_verify_cached
_fast_load_items_dict = fast_load_items_dict
_flush_record_to_disk = flush_record_to_disk
_is_disk_readme_synced = is_disk_readme_synced
_record_to_item = record_to_item
_sync_book_and_section_indexes = sync_book_and_section_indexes
_synthesize_concrete_steps = synthesize_concrete_steps
_synthesize_pitfalls_for_code = synthesize_pitfalls_for_code
_write_if_changed = write_if_changed

__all__ = [
    "CURATED_TRACKS",
    "PASS_DESCRIPTIONS",
    "READ_ONLY",
    "READ_ONLY_MODE",
    "WRITABLE",
    "WRITABLE_MODE",
    "AuditPass",
    "AuditPassContext",
    "BookCorpusIndex",
    "PageContext",
    "UnitRecord",
    "VerificationResult",
    "_build_canonical_section_titles",
    "_derive_clean_section_title",
    "_derive_clean_title",
    "_exec_verify_cached",
    "_fast_load_items_dict",
    "_flush_record_to_disk",
    "_is_disk_readme_synced",
    "_record_to_item",
    "_sync_book_and_section_indexes",
    "_synthesize_concrete_steps",
    "_synthesize_pitfalls_for_code",
    "_write_if_changed",
    "apply_pass_to_record",
    "build_canonical_section_titles",
    "derive_clean_section_title",
    "derive_clean_title",
    "detect_syntax_warning",
    "exec_verify_cached",
    "fast_load_items_dict",
    "flush_module_records",
    "flush_record_to_disk",
    "is_disk_readme_synced",
    "record_to_item",
    "run_20_pass_exhaustive_audit",
    "sync_book_and_section_indexes",
    "sync_practice_files",
    "synthesize_concrete_steps",
    "synthesize_pitfalls_for_code",
    "verify_code_isolated",
    "write_if_changed",
]

if __name__ == "__main__":
    run_20_pass_exhaustive_audit()
