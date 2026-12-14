# ---
# title: handcrafted.domain
# description: handcrafted 최하위 도메인 커널 패키지(정규화 및 Value Object 재노출)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] Layer 0 도메인 커널 심볼을 단일 공개 진입점으로 제공해 상위 계층의 비공개 접근과 역방향 의존을 차단한다.
#   참고: 닐 포드 외 『소프트웨어 아키텍처 The Hard Parts』 Ch.7 (안정 커널),
#   로버트 C. 마틴 『클린 소프트웨어』 Ch.18 (ADP/SDP).
# [동작] errors, text_norm 및 values 모듈의 공통 예외·정규화 함수와 4종 Value Object를 재노출한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py(순환 참조 0건·피트니스) 전수 통과.
# [한계] 도메인 커널은 Python 표준 라이브러리 외 어떠한 내부/외부 모듈에도 의존하지 않는다(Ce = 0).

"""handcrafted Layer 0 도메인 커널 패키지."""

from __future__ import annotations

from handcrafted.domain.errors import (
    HandcraftedError,
    PreconditionError,
    TransientError,
)
from handcrafted.domain.text_norm import (
    ADP_R_CODE_RE,
    casefold_nfc,
    is_adp_r_code_page,
    normalize_nfc,
    strip_code_line_numbers,
)
from handcrafted.domain.values import (
    BookRelPath,
    PackageRequirement,
    PageLineRef,
    SafePracticePath,
)

__all__ = [
    "ADP_R_CODE_RE",
    "BookRelPath",
    "HandcraftedError",
    "PackageRequirement",
    "PageLineRef",
    "PreconditionError",
    "SafePracticePath",
    "TransientError",
    "casefold_nfc",
    "is_adp_r_code_page",
    "normalize_nfc",
    "strip_code_line_numbers",
]
