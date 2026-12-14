# ---
# title: handcrafted.domain.errors
# description: handcrafted 도메인 공통 예외 계층(PreconditionError · TransientError) — 다형성 CLI 종료코드 분류 기반
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 cli/__init__.py는 5종 도메인 예외를 문자열 기반 sys.modules 조회로 판별해
#   Connascence of Name과 숨은 결합(Ce_all=14)을 유발했다. Layer 0 도메인 예외 기반 클래스를 정의해
#   모든 하위 예외(ContentDataError·OcrError·SamplingError·VlmPreconditionError·VlmTransientError)를 다형성으로 분류한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.10 (Replace Conditional with Polymorphism),
#   조영호 『오브젝트』 Ch.11 (다형적 계층 설계), 로버트 C. 마틴 『클린 소프트웨어』 Ch.9·Ch.11 (DIP · OCP),
#   Connascence (https://connascence.io/), ISO/IEC/IEEE 42010:2022.
# [동작] HandcraftedError, PreconditionError(종료코드 2 매핑 대상), TransientError(종료코드 3 매핑 대상) 3종 기반 예외를 제공한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py(CLI 오류 분류·피트니스) 전수 통과.
# [한계] 개별 서브시스템은 기존 예외 타입 호환성(ValueError/RuntimeError)을 유지하기 위해 다중 상속으로 기반 예외를 결합한다.

"""handcrafted Layer 0 도메인 공통 예외 계층 (Ce = 0)."""

from __future__ import annotations


class HandcraftedError(Exception):  # ---- 1
    """handcrafted 도메인 예외 최상위 기반 클래스."""


class PreconditionError(HandcraftedError):
    """사용자 입력·환경·데이터 사전조건 위반(CLI 종료코드 EXIT_PRECONDITION=2 매핑)."""


class TransientError(HandcraftedError):
    """네트워크·원격 API 일시 장애(재시도 가능, CLI 종료코드 EXIT_TRANSIENT=3 매핑)."""


__all__ = [
    "HandcraftedError",
    "PreconditionError",
    "TransientError",
]

# ======== 노트 ========
# 1 Layer 0 무의존 다형성 예외 기반 계층
#   설명: 상위 CLI(cli/validators.py)가 문자열 클래스명 대신 isinstance(exc, PreconditionError/TransientError)로
#     종료코드(2/3)를 분류하도록 모든 도메인 예외의 공통 루트를 Ce=0 커널에 둔다.
#   관련: scripts/handcrafted/cli/validators.py, https://connascence.io/
#   개념: Polymorphic Error Hierarchy · Dependency Inversion
