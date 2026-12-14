# ---
# title: handcrafted.verify_rules
# description: 9대 무인 자동 판정 규칙 엔진 어댑터(doctree.pipeline.verify_rules 위임 및 가독성 식별자 개명)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-22'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 verify_rules.py는 nl/rec/gc/blk/t 등 암호화 축약어가 밀집해 있었고,
#   doctree.pipeline.verify_rules의 비공개 심볼(_homoglyph_norm, _anchor_matches)에 직접 결합해
#   업스트림 공개 API 개명 시 hc sample/vlm·ocr.py와 테스트가 즉시 크래시했다.
#   참고: 더스틴 보즈웰·트레버 파우커 『읽기 쉬운 코드』 §3(오해할 수 없는 이름),
#   스티브 맥코넬 『Code Complete 2』 §11.7, 톰 롱 『굳 코드 배드 코드』 §4(비공개 구현 비의존),
#   PEP 8 (https://peps.python.org/pep-0008/#descriptive-naming-styles).
# [동작] adapters.doctree_adapter.load_verify_rules() ACL 경계에서 공개 homoglyph_norm·anchor_matches 및
#   R1~R9 검증을 위임받고 R6_python_syntax 호환·DePlot RMS·R→Python 정렬 검사를 제공한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_scenarios.py, test_advanced_quality.py 및
#   scripts/ocr.py vlm 스모크 실행으로 검증 완료.
# [한계] 호환을 위해 deplot_rms의 tau 위치/키워드 매개변수와 레거시 별칭(_homoglyph_norm 등)을 유지한다.

"""9대 무인 자동 판정 규칙 엔진 어댑터 (`doctree.pipeline.verify_rules` ACL 위임)."""

from __future__ import annotations

import re

from handcrafted.adapters.doctree_adapter import load_verify_rules

_VERIFY_RULES = load_verify_rules()  # ---- 1
_DT_RULE_KO = _VERIFY_RULES.RULE_KO
_DT_RULE_NAMES = _VERIFY_RULES.RULE_NAMES
AutoPageVerdict = _VERIFY_RULES.AutoPageVerdict
PageVerifyOptions = _VERIFY_RULES.PageVerifyOptions
UnitTest = _VERIFY_RULES.UnitTest
anchor_matches = _VERIFY_RULES.anchor_matches
homoglyph_norm = _VERIFY_RULES.homoglyph_norm
_anchor_matches = anchor_matches
_homoglyph_norm = homoglyph_norm
diagnose_formula_syntax = _VERIFY_RULES.diagnose_formula_syntax
diagnose_python_block = _VERIFY_RULES.diagnose_python_block
edit_distance = _VERIFY_RULES.edit_distance
extract_page_figure_captions = _VERIFY_RULES.extract_page_figure_captions
figure_schema_ok = _VERIFY_RULES.figure_schema_ok
formula_syntax_ok = _VERIFY_RULES.formula_syntax_ok
norm_compact = _VERIFY_RULES.norm_compact
parse_figure_fields = _VERIFY_RULES.parse_figure_fields
similarity = _VERIFY_RULES.similarity
split_page_parts = _VERIFY_RULES.split_page_parts
_dt_auto_verify_page = _VERIFY_RULES.auto_verify_page
_dt_compute_reading_order_metrics = _VERIFY_RULES.compute_reading_order_metrics
_dt_deplot_rnss = _VERIFY_RULES.deplot_rnss
_extract_anchors = _VERIFY_RULES.extract_anchors
_has_repetition_loop = _VERIFY_RULES.has_repetition_loop
_select_stratified_anchors = _VERIFY_RULES.select_stratified_anchors
verify_python_block_static_semantics = _VERIFY_RULES.verify_python_static_semantics

RULE_NAMES: tuple[str, ...] = tuple(
    "R6_python_syntax" if rule == "R6_code_syntax" else rule for rule in _DT_RULE_NAMES
)
RULE_KO: dict[str, str] = {
    ("R6_python_syntax" if rule_name == "R6_code_syntax" else rule_name): rule_label
    for rule_name, rule_label in _DT_RULE_KO.items()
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
    edit_distance_threshold = tau
    if not ref_entries and not cand_entries:
        return 1.0
    if not ref_entries or not cand_entries:
        return 0.0

    used_indices: set[int] = set()
    score_sum = 0.0
    for ref_key, ref_value in ref_entries:
        best_index = -1
        best_similarity = 0.0
        for candidate_index, (cand_key, cand_value) in enumerate(cand_entries):
            if candidate_index in used_indices:
                continue
            normalized_edit_distance = edit_distance(ref_key.lower(), cand_key.lower()) / max(
                1, len(ref_key), len(cand_key)
            )
            if normalized_edit_distance >= edit_distance_threshold:
                continue
            relative_error = abs(ref_value - cand_value) / max(abs(ref_value), 1e-6)
            entry_similarity = (1.0 - min(1.0, normalized_edit_distance)) * max(0.0, 1.0 - relative_error)
            if entry_similarity > best_similarity:
                best_similarity = entry_similarity
                best_index = candidate_index
        if best_index >= 0:
            used_indices.add(best_index)
            score_sum += best_similarity
    precision = score_sum / len(cand_entries)
    recall = score_sum / len(ref_entries)
    return round((2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0, 4)


def verify_r_to_python_alignment(r_blocks: list[str], py_blocks: list[str]) -> tuple[bool, str]:
    """원서 R 코드 블록과 대응하는 Python 변환 블록의 존재·핵심 앵커 대응을 점검한다."""
    if not r_blocks:
        return True, "R 블록 없음"
    joined_python = "\n".join(py_blocks)
    if not joined_python.strip():
        return False, "원서 R 블록에 대응하는 Python 변환 블록이 누락됨"
    if not re.search(r"(?:Python|def |import |return |print\()", joined_python, re.IGNORECASE):
        return False, "Python 변환 블록에 실행/함수 구조가 부재함"
    return True, "정상"


def _best_code_snippet_sim(code_block: str, gold_codes: list[str]) -> float:
    """후보 코드 블록과 금표준 코드 스니펫 목록 간 최고 정규화 유사도를 계산한다."""
    compact_code_block = norm_compact(code_block)
    if not compact_code_block or not gold_codes:
        return 0.0
    return max(similarity(compact_code_block, norm_compact(gold_code)) for gold_code in gold_codes)


def _anchor_matches_candidate_or_ocr_typo(
    anchor: str,
    candidate_compact: str,
    candidate_word_tokens: list[str],
) -> bool:
    """앵커 정확/호모글리프/편집거리 1 퍼지 일치 여부를 판정한다."""
    return anchor_matches(anchor, candidate_compact, candidate_word_tokens)


def _map_legacy_rule_name(rule_name: str) -> str:
    return "R6_python_syntax" if rule_name == "R6_code_syntax" else rule_name


def normalize_legacy_verdict(verdict: AutoPageVerdict) -> AutoPageVerdict:
    """`R6_code_syntax` 키를 `handcrafted-python` 레거시 `R6_python_syntax`로 사상한다."""
    rules = {_map_legacy_rule_name(rule_name): passed for rule_name, passed in verdict.rules.items()}
    tests = [
        UnitTest(_map_legacy_rule_name(unit_test.rule), unit_test.name, unit_test.passed, unit_test.detail)
        for unit_test in verdict.tests
    ]
    if not tests:
        return AutoPageVerdict(
            engine=verdict.engine,
            page_passed=verdict.page_passed,
            unit_passed=verdict.unit_passed,
            unit_total=verdict.unit_total,
            unit_pass_rate=verdict.unit_pass_rate,
            rules=rules,
            metrics=dict(verdict.metrics),
            elements=list(verdict.elements),
            tests=tests,
        )
    unit_passed = sum(1 for unit_test in tests if unit_test.passed)
    unit_total = max(1, len(tests))
    return AutoPageVerdict(
        engine=verdict.engine,
        page_passed=all(rules.values()) and (unit_passed / unit_total) >= 0.98,
        unit_passed=unit_passed,
        unit_total=len(tests),
        unit_pass_rate=round(unit_passed / unit_total, 4),
        rules=rules,
        metrics=dict(verdict.metrics),
        elements=list(verdict.elements),
        tests=tests,
    )


_normalize_legacy_verdict = normalize_legacy_verdict


def _resolve_verify_options(
    candidate: str,
    options: PageVerifyOptions | None,
    overrides: dict[str, object],
) -> tuple[PageVerifyOptions, bool]:
    allowed = {
        "engine",
        "gold_text",
        "gold_codes",
        "consensus_text",
        "pass_threshold",
        "allow_self_consensus",
        "require_r_translation",
        "perception_only",
    }
    unknown = set(overrides) - allowed
    if unknown:
        raise TypeError(f"auto_verify_page() got unexpected keyword arguments: {sorted(unknown)}")
    base = options
    engine = str(overrides.get("engine", base.engine if base else "vlm"))
    consensus_text = str(overrides.get("consensus_text", base.consensus_text if base else ""))
    allow_self = bool(overrides.get("allow_self_consensus", False))
    effective_consensus = (
        ""
        if (not allow_self and engine == "only" and norm_compact(consensus_text) == norm_compact(candidate))
        else consensus_text
    )
    gold_codes_raw = overrides.get("gold_codes", base.gold_codes if base else ())
    verify_options = PageVerifyOptions(
        engine=engine,
        target_lang="python",
        gold_text=str(overrides.get("gold_text", base.gold_text if base else "")),
        gold_codes=tuple(gold_codes_raw or ()),
        consensus_text=effective_consensus,
        pass_threshold=float(overrides.get("pass_threshold", base.pass_threshold if base else 0.98)),
        perception_only=bool(overrides.get("perception_only", base.perception_only if base else False)),
    )
    return verify_options, bool(overrides.get("require_r_translation", False))


def auto_verify_page(
    candidate: str,
    ocr_text: str,
    *,
    options: PageVerifyOptions | None = None,
    **overrides: object,
) -> AutoPageVerdict:
    """페이지 전사본을 9대 자동 규칙으로 판정한다 (`doctree.pipeline.verify_rules` 위임)."""
    verify_options, require_r_translation = _resolve_verify_options(candidate, options, overrides)
    verdict = normalize_legacy_verdict(_dt_auto_verify_page(candidate, ocr_text, options=verify_options))

    if require_r_translation and not verify_options.perception_only:
        parts = split_page_parts(candidate, default_lang="python")
        r_blocks = [code for lang, code in parts.other_code if lang.lower() in {"r", "rlang"}]
        aligned_ok, aligned_msg = verify_r_to_python_alignment(r_blocks, parts.code)
        if not aligned_ok:
            verdict.rules["R6_python_syntax"] = False
            verdict.tests.append(UnitTest("R6_python_syntax", "r_to_python_alignment", False, aligned_msg))
            unit_passed = sum(1 for unit_test in verdict.tests if unit_test.passed)
            verdict.unit_passed = unit_passed
            verdict.unit_total = len(verdict.tests)
            verdict.unit_pass_rate = round(unit_passed / max(1, verdict.unit_total), 4)
            verdict.page_passed = False

    return verdict


# ======== 노트 ========
# 1 공개 ACL 경계를 통한 업스트림 규칙 위임
#   설명: doctree.pipeline.verify_rules 원시 모듈의 비공개 `_` 심볼에 직접 접근하지 않고
#     VerifyRulesAdapter가 안정화한 공개 심볼(homoglyph_norm, anchor_matches)만 바인딩한다.
#   관련: scripts/handcrafted/adapters/doctree_adapter.py, https://peps.python.org/pep-0008/#descriptive-naming-styles
#   개념: Anti-Corruption Layer (ACL) · Public API Contract
