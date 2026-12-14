# ---
# title: handcrafted.metrics.scorer
# description: GT 대비 페이지 단위 종합 채점 오케스트레이터(text·code·table·formula·visual)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 benchmark.py의 score_page가 80줄 이상에 걸쳐 5대 요소 평가를 인라인 수행했다.
#   참고: 마틴 파울러 『리팩터링 2판』(단계 쪼개기 · 함수 추출), 닐 포드 『소프트웨어 아키텍처 The Hard Parts』.
# [동작] 텍스트·코드·표·수식·시각요소별 전용 헬퍼로 지표를 집계하고 모든 체크 통과 여부를 PageScore로 반환한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py로 검증한다.
# [한계] 합격 기준 딕셔너리(criteria)는 호출자가 사전 등록 기준을 전달한다.

"""페이지 단위 GT 종합 채점 오케스트레이터."""

from __future__ import annotations

from dataclasses import dataclass

from handcrafted.metrics.code import code_parses, code_parses_ref, compute_codebleu
from handcrafted.metrics.document import Parts, split_parts
from handcrafted.metrics.latex import formula_cdm_f1, norm_latex
from handcrafted.metrics.table import evaluate_page_tables, table_cell_f1
from handcrafted.metrics.text import bipartite_ned_score, bleu4, cer, ned, norm_compact, norm_text, similarity


def facts_recall(candidate_raw: str, facts: list[str]) -> float:
    """시각 요소(그림·차트·그래프)의 핵심 사실(facts) 재현율을 계산한다."""
    if not facts:
        return 1.0
    compact_candidate = norm_compact(candidate_raw)
    return sum(1 for fact in facts if norm_compact(fact) in compact_candidate) / len(facts)


@dataclass
class PageScore:
    engine: str
    passed: bool
    checks: dict[str, bool]
    metrics: dict[str, float]
    elements: list[str]

    def element_passed(self, element: str) -> bool | None:
        return self.checks.get(element)


def _infer_elements(labels: dict, ref_parts: Parts) -> list[str]:
    elements = list(labels.get("elements") or [])
    if elements:
        return elements
    inferred: list[str] = []
    if ref_parts.text:
        inferred.append("text")
    if ref_parts.code:
        inferred.append("code")
    if ref_parts.tables:
        inferred.append("table")
    if ref_parts.formulas:
        inferred.append("formula")
    if ref_parts.figures:
        inferred.append("figure")
    return inferred


def _score_code_element(cand_parts: Parts, ref_parts: Parts, criteria: dict, metrics: dict[str, float]) -> bool:
    cand_code = "\n".join(cand_parts.code)
    ref_code = "\n".join(ref_parts.code)
    metrics["code_cer"] = round(cer(norm_compact(cand_code), norm_compact(ref_code)), 4)
    codebleu_scores = compute_codebleu(cand_code, ref_code)
    metrics["code_bleu"] = codebleu_scores["codebleu"]
    metrics["code_ast_match"] = codebleu_scores["ast_match"]
    metrics["code_dfg_match"] = codebleu_scores["dfg_match"]
    parse_ok = bool(cand_parts.code) and all(
        code_parses(block) for block in cand_parts.code if code_parses_ref(block, ref_parts.code)
    )
    metrics["code_parse"] = float(parse_ok)
    passed = metrics["code_cer"] <= criteria["code_cer_max"]
    return passed and parse_ok if criteria.get("code_must_parse", True) else passed


def score_page(
    candidate: str,
    ground_truth: str,
    labels: dict,
    criteria: dict,
    *,
    engine: str,
    structured: bool,
) -> PageScore:
    """후보 출력과 정답지(GT)를 요소별로 채점해 PageScore를 반환한다."""
    cand_parts = split_parts(candidate, structured=structured)
    ref_parts = split_parts(ground_truth, structured=structured or "```" in ground_truth)
    elements = _infer_elements(labels, ref_parts)

    metrics: dict[str, float] = {
        "page_cer": round(cer(norm_text(cand_parts.raw), norm_text(ref_parts.raw)), 4),
        "page_ned": round(ned(norm_text(cand_parts.raw), norm_text(ref_parts.raw)), 4),
        "page_bleu4": bleu4(cand_parts.raw, ref_parts.raw),
    }
    bipartite = bipartite_ned_score(cand_parts.raw, ref_parts.raw)
    metrics["bipartite_ned"] = bipartite["macro_ned"]
    metrics["bipartite_micro_ned"] = bipartite["micro_ned"]
    checks: dict[str, bool] = {}

    if "text" in elements:
        metrics["text_cer"] = round(cer(cand_parts.text, ref_parts.text), 4)
        metrics["text_ned"] = round(ned(cand_parts.text, ref_parts.text), 4)
        checks["text"] = metrics["text_cer"] <= criteria["text_cer_max"]
    if "code" in elements:
        checks["code"] = _score_code_element(cand_parts, ref_parts, criteria, metrics)
    if "table" in elements:
        metrics["table_f1"] = round(table_cell_f1(cand_parts.tables, ref_parts.tables), 4)
        table_scores = evaluate_page_tables(cand_parts.tables, ref_parts.tables)
        metrics["table_teds"] = table_scores["teds"]
        metrics["table_teds_struct"] = table_scores["teds_struct"]
        metrics["table_grits_top"] = table_scores["grits_top"]
        metrics["table_grits_con"] = table_scores["grits_con"]
        checks["table"] = metrics["table_f1"] >= criteria["table_cell_f1_min"]
    if "formula" in elements:
        cand_f, ref_f = " ".join(cand_parts.formulas), " ".join(ref_parts.formulas)
        metrics["formula_sim"] = round(similarity(norm_latex(cand_f), norm_latex(ref_f)), 4)
        metrics["formula_cdm_f1"] = formula_cdm_f1(cand_f, ref_f)
        checks["formula"] = metrics["formula_sim"] >= criteria["formula_sim_min"]

    facts = labels.get("facts") or {}
    for visual in ("figure", "graphic", "chart", "graph"):
        if visual in elements:
            recall = facts_recall(candidate, facts.get(visual) or [])
            metrics[f"{visual}_recall"] = round(recall, 4)
            checks[visual] = recall >= criteria["facts_recall_min"]

    return PageScore(engine=engine, passed=all(checks.values()) if checks else False, checks=checks, metrics=metrics, elements=elements)
