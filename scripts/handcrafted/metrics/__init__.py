# ---
# title: handcrafted.metrics
# description: 문서 파싱 벤치마크 지표 서브패키지(text·latex·table·code·document·scorer)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 1,668줄 모놀리스 benchmark.py를 6개 응집 도메인 모듈로 분해해 변경 반경과 인지 부하를 낮췄다.
#   참고: 마틴 파울러 『리팩터링 2판』(모듈 추출), 닐 포드 『소프트웨어 아키텍처 The Hard Parts』(도메인 기반 컴포넌트 분할).
# [동작] 6개 하위 평가 모듈의 공개 API를 단일 패키지 네임스페이스로 재노출한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(변형·차등·피트니스)로 검증한다.
# [한계] 9대 무인 검증 규칙(verify_rules)은 별도 모듈이며 benchmark 파사드의 PEP 562 지연 조회로만 호환 제공한다.

"""문서 파싱 벤치마크 지표 서브패키지 (Layer 3)."""

from __future__ import annotations

from handcrafted.metrics.code import (
    best_codebleu_snippet_sim,
    code_parses,
    code_parses_ref,
    compute_codebleu,
    dedent_lines,
)
from handcrafted.metrics.document import Parts, split_parts
from handcrafted.metrics.latex import (
    MAX_LATEX_DEPTH,
    formula_cdm_f1,
    formula_edit_sim,
    norm_latex,
)
from handcrafted.metrics.scorer import PageScore, facts_recall, score_page
from handcrafted.metrics.table import (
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
from handcrafted.metrics.text import (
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

__all__ = [
    "MAX_LATEX_DEPTH",
    "MAX_TABLE_CELLS",
    "MAX_TABLE_SPAN",
    "CellSpan",
    "OccupiedCell",
    "PageScore",
    "ParsedTable",
    "Parts",
    "TreeEditDistanceResult",
    "best_codebleu_snippet_sim",
    "bipartite_ned_score",
    "bleu4",
    "cer",
    "character_error_rate",
    "code_parses",
    "code_parses_ref",
    "compute_codebleu",
    "dedent_lines",
    "edit_distance",
    "evaluate_page_tables",
    "factored_2dmss",
    "facts_recall",
    "formula_cdm_f1",
    "formula_edit_sim",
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
