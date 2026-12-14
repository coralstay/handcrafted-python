# ---
# title: handcrafted.adapters
# description: 외부 시스템(doctree 파이프라인 및 CLI) 단일 경계 어댑터 패키지
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 외부 형제 패키지(doctree) 모듈 로드와 외부 CLI 서브프로세스 호출을 단일 Anti-Corruption Layer로 집약해
#   결합도·선택 의존성(PyYAML) 충돌·adapter->cli 계층 역전을 원천 차단한다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』 Ch.7~8 (Ports & Adapters),
#   닐 포드 외 『소프트웨어 아키텍처 The Hard Parts』 Ch.7 (Anti-Corruption Layer).
# [동작] doctree_adapter와 doctree_cli 모듈을 노출한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py 및 AST 경계 검증 전수 통과.
# [한계] doctree 형제 저장소 소스가 없는 단독 배포 환경은 현재 범위 밖이다.

"""외부 시스템(doctree) 경계 어댑터 패키지."""

from __future__ import annotations

from handcrafted.adapters import doctree_adapter, doctree_cli

__all__ = ["doctree_adapter", "doctree_cli"]
