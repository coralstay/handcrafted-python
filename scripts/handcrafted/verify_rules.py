"""9대 무인 자동 판정 규칙 엔진 어댑터 (`doctree.pipeline.verify_rules` 위임).

공통 R1~R9, LaTeX/Python/C++/SQL 구문 검증, DePlot RNSS, 읽기 순서 지표는
`doctree.pipeline.verify_rules`를 사용하고, `handcrafted-python` 전용 규칙명(`R6_python_syntax`),
DePlot RMS, R→Python 번역 정렬 검사를 호환 어댑터로 제공한다.
"""

from __future__ import annotations

import re

from doctree.pipeline.verify_rules import (
    RULE_KO as _DT_RULE_KO,
)
from doctree.pipeline.verify_rules import (
    RULE_NAMES as _DT_RULE_NAMES,
)
from doctree.pipeline.verify_rules import (  # noqa: F401
    AutoPageVerdict,
    PageVerifyOptions,
    UnitTest,
    _anchor_matches,
    _homoglyph_norm,
    diagnose_formula_syntax,
    diagnose_python_block,
    edit_distance,
    extract_page_figure_captions,
    figure_schema_ok,
    formula_syntax_ok,
    norm_compact,
    parse_figure_fields,
    similarity,
    split_page_parts,
)
from doctree.pipeline.verify_rules import (
    auto_verify_page as _dt_auto_verify_page,
)
from doctree.pipeline.verify_rules import (
    compute_reading_order_metrics as _dt_compute_reading_order_metrics,
)
from doctree.pipeline.verify_rules import (
    deplot_rnss as _dt_deplot_rnss,
)
from doctree.pipeline.verify_rules import (
    extract_anchors as _extract_anchors,  # noqa: F401
)
from doctree.pipeline.verify_rules import (
    has_repetition_loop as _has_repetition_loop,  # noqa: F401
)
from doctree.pipeline.verify_rules import (
    select_stratified_anchors as _select_stratified_anchors,  # noqa: F401
)
from doctree.pipeline.verify_rules import (
    verify_python_static_semantics as verify_python_block_static_semantics,  # noqa: F401
)

RULE_NAMES: tuple[str, ...] = tuple(
    "R6_python_syntax" if rule == "R6_code_syntax" else rule for rule in _DT_RULE_NAMES
)
RULE_KO: dict[str, str] = {
    ("R6_python_syntax" if k == "R6_code_syntax" else k): v for k, v in _DT_RULE_KO.items()
}


def compute_sota_reading_order_metrics(found_positions: list[int], total_len: int = 1) -> dict[str, float]:
    """단조 읽기 순서 다중 지표(`nid`, `kendall_tau_b`, `lis_score`, `footrule_sim` 등)를 계산한다."""
    _ = total_len
    return _dt_compute_reading_order_metrics(found_positions)


def deplot_rnss(cand_numbers: list[float], ref_numbers: list[float]) -> dict[str, float]:
    """차트·표 수치 집합의 상대 수치 유사도(RNSS) 및 5% 이내 허용 정확도(RA)를 계산한다."""
    return _dt_deplot_rnss(cand_numbers, ref_numbers)


def deplot_rms(
    cand_entries: list[tuple[str, float]],
    ref_entries: list[tuple[str, float]],
    tau: float = 0.30,
) -> float:
    """차트 (키, 수치) 쌍의 Relative Mapping Similarity(RMS F1)를 계산한다."""
    if not ref_entries and not cand_entries:
        return 1.0
    if not ref_entries or not cand_entries:
        return 0.0

    used: set[int] = set()
    score_sum = 0.0
    for r_key, r_val in ref_entries:
        best_idx = -1
        best_sim = 0.0
        for idx, (c_key, c_val) in enumerate(cand_entries):
            if idx in used:
                continue
            nl = edit_distance(r_key.lower(), c_key.lower()) / max(1, len(r_key), len(c_key))
            if nl >= tau:
                continue
            rel_err = abs(r_val - c_val) / max(abs(r_val), 1e-6)
            sim = (1.0 - min(1.0, nl)) * max(0.0, 1.0 - rel_err)
            if sim > best_sim:
                best_sim = sim
                best_idx = idx
        if best_idx >= 0:
            used.add(best_idx)
            score_sum += best_sim
    prec = score_sum / len(cand_entries)
    rec = score_sum / len(ref_entries)
    return round((2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0, 4)


def verify_r_to_python_alignment(r_blocks: list[str], py_blocks: list[str]) -> tuple[bool, str]:
    """원서 R 코드 블록과 대응하는 Python 변환 블록의 존재·핵심 앵커 대응을 점검한다."""
    if not r_blocks:
        return True, "R 블록 없음"
    joined_py = "\n".join(py_blocks)
    if not joined_py.strip():
        return False, "원서 R 블록에 대응하는 Python 변환 블록이 누락됨"
    if not re.search(r"(?:Python|def |import |return |print\()", joined_py, re.IGNORECASE):
        return False, "Python 변환 블록에 실행/함수 구조가 부재함"
    return True, "정상"


def _best_code_snippet_sim(blk: str, gold_codes: list[str]) -> float:
    """후보 코드 블록과 금표준 코드 스니펫 목록 간 최고 정규화 유사도를 계산한다."""
    blk_c = norm_compact(blk)
    if not blk_c or not gold_codes:
        return 0.0
    return max(similarity(blk_c, norm_compact(gc)) for gc in gold_codes)


def _anchor_matches_candidate_or_ocr_typo(
    anchor: str,
    candidate_compact: str,
    candidate_word_tokens: list[str],
) -> bool:
    """앵커 정확/호모글리프/편집거리 1 퍼지 일치 여부를 판정한다."""
    return _anchor_matches(anchor, candidate_compact, candidate_word_tokens)


def _normalize_legacy_verdict(verdict: AutoPageVerdict) -> AutoPageVerdict:
    """`R6_code_syntax` 키를 `handcrafted-python` 레거시 `R6_python_syntax`로 사상한다."""
    rules = {("R6_python_syntax" if k == "R6_code_syntax" else k): v for k, v in verdict.rules.items()}
    tests = [
        UnitTest("R6_python_syntax" if t.rule == "R6_code_syntax" else t.rule, t.name, t.passed, t.detail)
        for t in verdict.tests
    ]
    unit_passed = sum(1 for t in tests if t.passed)
    unit_total = max(1, len(tests)) if tests else verdict.unit_total
    return AutoPageVerdict(
        engine=verdict.engine,
        page_passed=all(rules.values()) and (unit_passed / unit_total) >= 0.98 if tests else verdict.page_passed,
        unit_passed=unit_passed if tests else verdict.unit_passed,
        unit_total=len(tests) if tests else verdict.unit_total,
        unit_pass_rate=round(unit_passed / unit_total, 4) if tests else verdict.unit_pass_rate,
        rules=rules,
        metrics=dict(verdict.metrics),
        elements=list(verdict.elements),
        tests=tests,
    )


def auto_verify_page(
    candidate: str,
    ocr_text: str,
    *,
    engine: str = "vlm",
    gold_text: str = "",
    gold_codes: list[str] | None = None,
    consensus_text: str = "",
    pass_threshold: float = 0.98,
    allow_self_consensus: bool = False,
    require_r_translation: bool = False,
    perception_only: bool = False,
) -> AutoPageVerdict:
    """페이지 전사본을 9대 자동 규칙으로 판정한다 (`doctree.pipeline.verify_rules` 위임)."""
    effective_consensus = (
        ""
        if (not allow_self_consensus and engine == "only" and norm_compact(consensus_text) == norm_compact(candidate))
        else consensus_text
    )
    opts = PageVerifyOptions(
        engine=engine,
        target_lang="python",
        gold_text=gold_text,
        gold_codes=tuple(gold_codes or ()),
        consensus_text=effective_consensus,
        pass_threshold=pass_threshold,
        perception_only=perception_only,
    )
    verdict = _normalize_legacy_verdict(_dt_auto_verify_page(candidate, ocr_text, options=opts))

    if require_r_translation and not perception_only:
        parts = split_page_parts(candidate, default_lang="python")
        r_blocks = [code for lang, code in parts.other_code if lang.lower() in {"r", "rlang"}]
        r_ok, r_msg = verify_r_to_python_alignment(r_blocks, parts.code)
        if not r_ok:
            verdict.rules["R6_python_syntax"] = False
            verdict.tests.append(UnitTest("R6_python_syntax", "r_to_python_alignment", False, r_msg))
            unit_passed = sum(1 for t in verdict.tests if t.passed)
            verdict.unit_passed = unit_passed
            verdict.unit_total = len(verdict.tests)
            verdict.unit_pass_rate = round(unit_passed / max(1, verdict.unit_total), 4)
            verdict.page_passed = False

    return verdict
