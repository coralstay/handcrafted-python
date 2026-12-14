# ---
# title: handcrafted.context_exercises
# description: 도서 문맥 맞춤형 실습 코드·테스트·주의사항 합성기 호환 파사드
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 1,286줄 거대 파일이던 context_exercises.py를 exercises/ 전략 패키지로 분해하고, 기존 import 호출자 호환성을 100% 유지하는 얇은 파사드로 전환한다. 참고: 마틴 파울러, 《리팩터링 2판》 — Extract Module / Facade; 닐 포드, 《소프트웨어 아키텍처: The Hard Parts》 — 하위 호환 계약 보존.
# [동작] handcrafted.exercises 패키지의 모든 공개 합성 함수와 데이터 클래스를 재노출한다.
# [확인] scripts/tests/test_handcrafted.py 및 scripts/tests/test_advanced_quality.py 통과.
# [한계] 신규 규칙 추가는 handcrafted.exercises 서브모듈에 구현해야 한다.

"""도서 문맥 맞춤형 실습 코드·테스트·주의사항 합성기 호환 파사드."""

from __future__ import annotations

from handcrafted.exercises import (
    CONTEXTUAL_RULES,
    FORMULA_RULES,
    ContextualExerciseSpec,
    ExerciseContext,
    ExerciseRule,
    RTranslationResult,
    extract_r_code_from_text,
    parse_markdown_table,
    synthesize_contextual_exercise,
    synthesize_formula_exercise,
    synthesize_table_exercise,
    translate_r_to_python,
)

_parse_md_table = parse_markdown_table

__all__ = [
    "CONTEXTUAL_RULES",
    "FORMULA_RULES",
    "ContextualExerciseSpec",
    "ExerciseContext",
    "ExerciseRule",
    "RTranslationResult",
    "_parse_md_table",
    "extract_r_code_from_text",
    "parse_markdown_table",
    "synthesize_contextual_exercise",
    "synthesize_formula_exercise",
    "synthesize_table_exercise",
    "translate_r_to_python",
]
