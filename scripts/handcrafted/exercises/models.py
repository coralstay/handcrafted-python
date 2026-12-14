# ---
# title: handcrafted.exercises.models
# description: 도서 맥락 맞춤형 실습 합성 및 R→Python 변환용 불변 도메인 모델
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 도서 맥락 맞춤형 실습 합성기(context_exercises)와 R→Python 변환기(newbook)의 공통 도메인 모델
#   (Value Object · Protocol)을 분리해 전략 규칙 간 결합도를 낮추고 PEP 484 불변 튜플 계약을 보장한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.6·Ch.10 (Introduce Parameter Object / Replace Conditional with Polymorphism),
#   조영호 『오브젝트』 Ch.3 (역할·책임·협력 분리), 로버트 C. 마틴 『클린 소프트웨어』 Ch.9·Ch.11 (OCP/DIP),
#   PEP 484 (https://peps.python.org/pep-0484/).
# [동작] 불변·해시 가능 값 객체(ContextualExerciseSpec, ExerciseContext, RTranslationResult)와
#   규칙 함수 타입 별칭(ExerciseRule)을 정의한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py, test_handcrafted.py 전수 통과.
# [한계] 생성된 실습 코드 문자열 자체의 문법·실행 검증은 별도 검증 계층에서 수행한다.

"""도서 맥락 맞춤형 실습 합성 및 R→Python 변환용 불변 도메인 모델."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass


@dataclass(frozen=True)
class ContextualExerciseSpec:
    """도서 맥락 분석으로부터 생성된 불변·해시 가능 맞춤형 실습 명세."""

    topic_tag: str
    target_code: str
    expected_output: str
    test_code: str
    problem_note: str
    pitfalls: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "pitfalls", tuple(self.pitfalls))  # ---- 1


@dataclass(frozen=True)
class ExerciseContext:
    """실습 합성 전략 규칙에 전달되는 불변 문맥 매개변수 객체."""

    book_name: str
    page: int
    unit_num: int
    section_title: str
    title: str
    full_context: str
    formulas: tuple[str, ...] = ()
    tables: tuple[str, ...] = ()

    @property
    def combined_text(self) -> str:
        """장·절 제목, 예제 제목, 전체 본문 문맥을 합친 검색 대상 문자열."""
        return f"{self.section_title}\n{self.title}\n{self.full_context}"

    @property
    def formula_text(self) -> str:
        """수식 목록과 전체 본문 문맥을 합친 수식 매칭용 문자열."""
        return " ".join(self.formulas) + " " + self.full_context

    @property
    def formula_seed(self) -> int:
        """수식 실습용 결정론적 파라미터 (2..5)."""
        return ((self.page + self.unit_num) % 4) + 2

    @property
    def context_seed(self) -> int:
        """일반 문맥 실습용 결정론적 파라미터 (2..6)."""
        return ((self.page + self.unit_num) % 5) + 2


ExerciseRule = Callable[[ExerciseContext], ContextualExerciseSpec | None]


@dataclass(frozen=True)
class RTranslationResult:
    """R 코드 스니펫을 파이썬 실습 코드로 변환한 결과 (튜플 언패킹 및 속성 접근 동시 지원)."""

    target_code: str
    expected_output: str
    test_code: str

    def __iter__(self) -> Iterator[str]:
        yield self.target_code
        yield self.expected_output
        yield self.test_code


# ======== 노트 ========
# 1 불변 튜플 정규화 및 해시 가능성 불변식
#   설명: 모든 내부 규칙 호출처는 tuple[str, ...] 리터럴을 전달해 PEP 484 정적 타입 계약을 지키며,
#     외부 비타입 호출자가 시퀀스를 넘기더라도 __post_init__에서 tuple로 정규화해 해시 가능성을 보장한다.
#   관련: https://peps.python.org/pep-0484/, 『굳 코드 배드 코드』 §6
#   개념: Value Object Immutability · PEP 484 Type Contract
