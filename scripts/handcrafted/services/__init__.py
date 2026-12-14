# ---
# title: handcrafted.services
# description: 도메인 오케스트레이션 서비스 패키지(validation_service · sync_service)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] CLI 어댑터에서 비즈니스 오케스트레이션과 격리 코드 실행 검증을 분리해 단일 진실 원천(SSOT)을 제공한다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』 Ch.4 (Application Service),
#   마틴 파울러 『리팩터링 2판』 Ch.3 (Remove Duplicate Code).
# [동작] validation_service 및 sync_service 모듈의 공개 진입점을 재노출한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py 및
#   test_handcrafted.py, test_reliability_pbt.py 전수 통과.
# [한계] 개별 서비스 함수는 Layout과 타입 안전 옵션 객체로 호출해야 한다.

"""handcrafted 도메인 애플리케이션 서비스 패키지."""

from __future__ import annotations

from handcrafted.services.sync_service import (
    SyncPipelineOptions,
    print_validation_issues,
    run_audit_books,
    run_extlibs_sync,
    run_frontmatter_sync,
    run_generate_books,
    run_sync_pipeline,
    run_validate_books,
)
from handcrafted.services.validation_service import (
    DEFAULT_RUN_TIMEOUT_SECONDS,
    IsolatedPythonResult,
    run_isolated_python,
    run_target_code,
    verify_item_execution,
)

__all__ = [
    "DEFAULT_RUN_TIMEOUT_SECONDS",
    "IsolatedPythonResult",
    "SyncPipelineOptions",
    "print_validation_issues",
    "run_audit_books",
    "run_extlibs_sync",
    "run_frontmatter_sync",
    "run_generate_books",
    "run_isolated_python",
    "run_sync_pipeline",
    "run_target_code",
    "run_validate_books",
    "verify_item_execution",
]
