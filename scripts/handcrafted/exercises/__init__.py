# ---
# title: handcrafted.exercises
# description: 도서 문맥 맞춤형 실습 합성 및 R→Python 변환 패키지
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 수식·표·문맥·R→Python 실습 합성 전략을 단일 공개 패키지로 조합해
#   context_exercises 파사드와 newbook 스캐폴더가 일관된 인터페이스로 호출하게 한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.10 (Replace Conditional with Polymorphism),
#   닐 포드 외 『소프트웨어 아키텍처 The Hard Parts』 Ch.3 (도메인 컴포넌트 응집도).
# [동작] 우선순위 규칙 체인(통계→LLM/DL→알고리즘/파이썬→ML/거버넌스→IQR 폴백)을 실행하는
#   synthesize_contextual_exercise와 모든 서브모듈 공개 API를 노출한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_advanced_quality.py 전수 통과.
# [한계] 규칙 체인의 우선순위는 기존 context_exercises.py 분기 순서를 그대로 보존한다.

"""도서 문맥 맞춤형 실습 합성 및 R→Python 변환 패키지."""

from __future__ import annotations

from handcrafted.exercises.algo_python_rules import ALGO_PYTHON_RULES
from handcrafted.exercises.dl_llm_rules import DL_LLM_RULES
from handcrafted.exercises.formula_rules import FORMULA_RULES, synthesize_formula_exercise
from handcrafted.exercises.models import ContextualExerciseSpec, ExerciseContext, ExerciseRule, RTranslationResult
from handcrafted.exercises.r_translator import extract_r_code_from_text, translate_r_to_python
from handcrafted.exercises.stats_ml_rules import (
    ML_GOVERNANCE_RULES,
    STATS_PRIMARY_RULES,
    build_default_iqr_spec,
)
from handcrafted.exercises.table_rules import parse_markdown_table, synthesize_table_exercise

CONTEXTUAL_RULES: tuple[ExerciseRule, ...] = (  # ---- 1
    *STATS_PRIMARY_RULES,
    *DL_LLM_RULES,
    *ALGO_PYTHON_RULES,
    *ML_GOVERNANCE_RULES,
)


def synthesize_contextual_exercise(
    context: ExerciseContext | None = None,
    **legacy_fields: object,
) -> ContextualExerciseSpec:
    """도서명, 장·절 제목, 원문 문단 문맥을 종합해 최적의 실습 명세를 합성한다."""
    if context is None:
        full_text = str(legacy_fields.get("full_context", legacy_fields.get("full_ctx", "")))
        context = ExerciseContext(
            book_name=str(legacy_fields.get("book_name", "")),
            page=int(legacy_fields.get("page", 1)),  # type: ignore[arg-type]
            unit_num=int(legacy_fields.get("unit_num", 1)),  # type: ignore[arg-type]
            section_title=str(legacy_fields.get("section_title", "")),
            title=str(legacy_fields.get("title", "")),
            full_context=full_text,
        )
    for rule in CONTEXTUAL_RULES:
        spec = rule(context)
        if spec is not None:
            return spec
    return build_default_iqr_spec(context)


__all__ = [
    "CONTEXTUAL_RULES",
    "FORMULA_RULES",
    "ContextualExerciseSpec",
    "ExerciseContext",
    "ExerciseRule",
    "RTranslationResult",
    "extract_r_code_from_text",
    "parse_markdown_table",
    "synthesize_contextual_exercise",
    "synthesize_formula_exercise",
    "synthesize_table_exercise",
    "translate_r_to_python",
]

# ======== 노트 ========
# 1 전략 규칙 체인 평가 순서 불변식
#   설명: 구체 도메인(통계 검정 → LLM/DL → 알고리즘/파이썬)이 일반 ML/거버넌스 및 IQR 폴백보다 먼저 평가되어야
#     교차 키워드 문단에서 전문 실습이 일반 규칙에 가려지지 않는다.
#   관련: 『리팩터링 2판』 Ch.10 Replace Conditional with Polymorphism
#   개념: Chain of Responsibility · Specificity Ordering
