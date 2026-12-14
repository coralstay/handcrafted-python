# ---
# title: handcrafted.benchmark
# description: handcrafted.metrics 하위 호환 파사드 및 PEP 562 지연 verify_rules 재노출(순환 import 제거)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 1,668줄 모놀리스 benchmark.py를 handcrafted.metrics/* 6개 모듈로 분해하면서,
#   기존 import 계약 100% 보존과 하단 verify_rules 역임포트 제거를 동시에 달성한다.
#   참고: 마틴 파울러 『리팩터링 2판』(파사드 추출), PEP 562 (https://peps.python.org/pep-0562/),
#   로버트 C. 마틴 『클린 소프트웨어』(ADP 비순환 의존성 원칙).
# [동작] handcrafted.metrics 공개 심볼을 명시적 __all__로 재노출하고, verify_rules 심볼은 PEP 562 __getattr__/__dir__로 지연 조회한다.
# [확인] scripts/tests/test_handcrafted.py, test_scenarios.py, test_advanced_quality.py(순환 import 0건)로 검증한다.
# [한계] 신규 코드는 handcrafted.metrics.* 및 handcrafted.verify_rules를 직접 임포트하는 것을 권장한다.

"""페이지 단위 인식 품질 채점 하위 호환 파사드 (구현: `handcrafted.metrics.*`)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from handcrafted.verify_rules import (
        RULE_KO,
        RULE_NAMES,
        AutoPageVerdict,
        UnitTest,
        auto_verify_page,
        figure_schema_ok,
        formula_syntax_ok,
    )

from handcrafted.metrics.code import (  # noqa: F401
    _extract_ast_subtrees_and_dfg,
    _strip_repl,
    _tokenize_python_code,
    best_codebleu_snippet_sim,
    code_parses,
    code_parses_ref,
    compute_codebleu,
)
from handcrafted.metrics.document import (  # noqa: F401
    Parts,
    _heuristic_code,
    split_parts,
)
from handcrafted.metrics.latex import (  # noqa: F401
    MAX_LATEX_DEPTH,
    _LatexNode,
    _parse_latex_seq,
    _tokenize_latex,
    formula_cdm_f1,
    formula_edit_sim,
    norm_latex,
)
from handcrafted.metrics.scorer import (  # noqa: F401
    PageScore,
    facts_recall,
    score_page,
)
from handcrafted.metrics.table import (  # noqa: F401
    MAX_TABLE_CELLS,
    MAX_TABLE_SPAN,
    CellSpan,
    OccupiedCell,
    ParsedTable,
    TreeEditDistanceResult,
    evaluate_page_tables,
    factored_2dmss,
    grits_con_score,
    grits_top_score,
    is_markdown_table_separator,
    parse_markdown_table,
    parse_table_grid,
    split_markdown_table_row,
    table_cell_f1,
    teds_score,
    zhang_shasha_ted,
)
from handcrafted.metrics.text import (  # noqa: F401
    _RAPIDFUZZ_LEVENSHTEIN,
    bipartite_ned_score,
    bleu4,
    cer,
    character_error_rate,
    edit_distance,
    hungarian_min_cost_match,
    ned,
    norm_compact,
    norm_text,
    normalized_edit_similarity,
    similarity,
)

_VERIFY_RULES_EXPORTS = frozenset(
    {
        "RULE_KO",
        "RULE_NAMES",
        "AutoPageVerdict",
        "UnitTest",
        "_best_code_snippet_sim",
        "_extract_anchors",
        "_has_repetition_loop",
        "auto_verify_page",
        "figure_schema_ok",
        "formula_syntax_ok",
    }
)

__all__ = [
    "MAX_LATEX_DEPTH",
    "MAX_TABLE_CELLS",
    "MAX_TABLE_SPAN",
    "RULE_KO",
    "RULE_NAMES",
    "AutoPageVerdict",
    "CellSpan",
    "OccupiedCell",
    "PageScore",
    "ParsedTable",
    "Parts",
    "TreeEditDistanceResult",
    "UnitTest",
    "auto_verify_page",
    "best_codebleu_snippet_sim",
    "bipartite_ned_score",
    "bleu4",
    "cer",
    "character_error_rate",
    "code_parses",
    "code_parses_ref",
    "compute_codebleu",
    "edit_distance",
    "evaluate_page_tables",
    "factored_2dmss",
    "facts_recall",
    "figure_schema_ok",
    "formula_cdm_f1",
    "formula_edit_sim",
    "formula_syntax_ok",
    "grits_con_score",
    "grits_top_score",
    "hungarian_min_cost_match",
    "is_markdown_table_separator",
    "ned",
    "norm_compact",
    "norm_latex",
    "norm_text",
    "normalized_edit_similarity",
    "parse_markdown_table",
    "parse_table_grid",
    "score_page",
    "similarity",
    "split_markdown_table_row",
    "split_parts",
    "table_cell_f1",
    "teds_score",
    "zhang_shasha_ted",
]


def __getattr__(name: str) -> Any:
    """PEP 562 지연 조회로 verify_rules 하위 호환 심볼을 순환 의존 없이 제공한다."""  # ---- 1
    if name in _VERIFY_RULES_EXPORTS:
        from handcrafted import verify_rules

        return getattr(verify_rules, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    """PEP 562에 따라 정적·지연 공개 심볼만 정렬해 반환한다(Any·annotations 비노출)."""
    return sorted(__all__)


# ======== 노트 ========
# 1 PEP 562 지연 재노출
#   설명: 파일 하단 정적 import 대신 __getattr__로 verify_rules 심볼을 지연 제공해 정적/런타임 순환 의존을 완전히 제거한다.
#   관련: https://peps.python.org/pep-0562/, 『클린 소프트웨어』 ADP
#   개념: 지연 호환 파사드 (Lazy Facade)
