# ---
# title: handcrafted.courseware_audit
# description: 20회차 코스웨어 정합성 감사 패키지
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 20회차 코스웨어 감사 패키지(courseware_audit)의 공개 인터페이스를 단일 진입점으로 묶어
#   courseware_audit_20 호환 파사드와 테스트에서 깔끔하게 임포트하게 한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.6 (Extract Module / Facade),
#   닐 포드 외 『소프트웨어 아키텍처 The Hard Parts』 Ch.7 (명확한 컴포넌트 경계).
# [동작] 모델, 코퍼스 색인, 서브프로세스 검증기, 패스 레지스트리, 다중 항목 보존 저장기,
#   실행 엔진의 공개 심볼을 재노출한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py 및 피트니스(순환 import 0건) 통과.
# [한계] 호환성 별칭(_exec_verify_cached, _flush_record_to_disk 등)은 레거시 호출자 지원용이다.

"""20회차 코스웨어 정합성 감사 패키지."""

from __future__ import annotations

from handcrafted.courseware_audit.corpus import BookCorpusIndex
from handcrafted.courseware_audit.engine import run_20_pass_exhaustive_audit
from handcrafted.courseware_audit.models import (
    CURATED_TRACKS,
    PASS_DESCRIPTIONS,
    READ_ONLY_MODE,
    WRITABLE_MODE,
    AuditPass,
    AuditPassContext,
    PageContext,
    UnitRecord,
    VerificationResult,
)
from handcrafted.courseware_audit.passes import (
    apply_pass_to_record,
    build_canonical_section_titles,
    derive_clean_section_title,
    derive_clean_title,
    synthesize_concrete_steps,
    synthesize_pitfalls_for_code,
)
from handcrafted.courseware_audit.verifier import (
    detect_syntax_warning,
    exec_verify_cached,
    verify_code_isolated,
)
from handcrafted.courseware_audit.writer import (
    fast_load_items_dict,
    flush_module_records,
    flush_record_to_disk,
    is_disk_readme_synced,
    record_to_item,
    sync_book_and_section_indexes,
    sync_practice_files,
    write_if_changed,
)

__all__ = [
    "CURATED_TRACKS",
    "PASS_DESCRIPTIONS",
    "READ_ONLY_MODE",
    "WRITABLE_MODE",
    "AuditPass",
    "AuditPassContext",
    "BookCorpusIndex",
    "PageContext",
    "UnitRecord",
    "VerificationResult",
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
