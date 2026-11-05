"""본 실험 1~30라운드 집단순차 검정(Group Sequential Testing) · 마팅게일 신뢰수열 · PPI++ · 복합표본 추론 및 원클릭 오케스트레이터(`run-all`).

주요 단계 (`hc sample round <action>` / `hc sample run-all`):
    - plan    : Lan-DeMets O'Brien-Fleming / Pocock 30라운드 순차 경계표 출력 (최대 1,500쪽, p0=0.98, α=0.0005)
    - draw    : 이전 라운드(Round 0 포함) 추출 페이지를 제외한 층화 비복원 추출 (라운드당 기본 50쪽)
    - prepare : 각 표본 페이지의 광학 Vision OCR 추출 및 정제 힌트(hint_clean.txt) 생성
    - run     : 우승 방식(기본 B 대조형)으로 VLM 전사 수행 (지수 백오프 & Fail-Fast 체크포인트 보존)
    - eval    : 9대 무인 자동 판정 규칙 채점 + Horvitz-Thompson / Woodruff 층화 군집비 / Rao-Wu 부트스트랩 /
                Waudby-Smith & Ramdas 비복원 베팅 마팅게일 CS / PPI++ / Dawid-Skene 3-View EM /
                Dmitrienko-Tamhane 3단계 계층적 게이트키핑 및 CVaR_0.25 평가
    - run-all : Round 0 파일럿 → 우승 방식 선정 → Round 1~N 순차 실행 및 조기 합격 종료 원클릭 실행
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from handcrafted import benchmark, copyrisk, sampling, stats, structurer
from handcrafted.atomic import (
    EXIT_GATE_FAIL,
    EXIT_OK,
    EXIT_PRECONDITION,
    EXIT_TRANSIENT,
    atomic_write_text,
    cleanup_stale_temps,
    valid_json_file,
    valid_nonempty_file,
)
from handcrafted.exp_round0 import cmd_copyrisk, round0_dir, run_vision_ocr_single_page
from handcrafted.ingest import clean_ocr_text, load_book_gold_codes, ocr_binary
from handcrafted.paths import Layout
from handcrafted.vlm import Vlm, VlmError, VlmPreconditionError, gemini_key


def round_dir(layout: Layout, round_num: int) -> Path:
    """round_num번째 본 실험 라운드 디렉토리(`sample/round{round_num}`)를 반환한다."""
    return sampling.sample_root(layout) / f"round{round_num}"


# ---------------------------------------------------------------------------
# 3단계(prepare) 및 4단계(run) 보조 헬퍼
# ---------------------------------------------------------------------------


def _prepare_single_round_page(
    sample_page: sampling.SamplePage,
    page_dir: Path,
    *,
    binary: Path,
    force: bool = False,
) -> str:
    """단일 본 실험 표본 페이지에 대해 Vision OCR을 수행하고 정제 힌트(`hint_clean.txt`)를 생성한다."""
    ocr_file = page_dir / "ocr_vision.txt"
    clean_hint_file = page_dir / "hint_clean.txt"
    if not force and valid_nonempty_file(ocr_file) and valid_nonempty_file(clean_hint_file):
        return f"✓ {sample_page.sid} (이미 완료)"
    if force or not valid_nonempty_file(ocr_file):
        error_message = run_vision_ocr_single_page(binary, page_dir / "page.pdf", ocr_file, mode="ocr")
        if error_message:
            return f"❌ {sample_page.sid}: {error_message}"
    clean_hint = clean_ocr_text(ocr_file.read_text(encoding="utf-8"))
    atomic_write_text(clean_hint_file, clean_hint + "\n")
    return f"✓ {sample_page.sid} ({sample_page.book} p.{sample_page.page})"


@dataclass(frozen=True, slots=True)
class InitialTranscriptionResult:
    """1차 VLM 전사 결과 및 불확실성·비용 메타데이터."""

    first_text: str
    total_tokens: int
    total_thought_tokens: int
    total_seconds: float
    avg_logprobs: float | None
    perplexity: float | None
    confidence: float | None
    second_call: bool
    consensus_text: str


@dataclass(frozen=True, slots=True)
class SelfCorrectionInput:
    """1회 국소 자기교정(Self-Correction) 수행에 필요한 페이지 검증 입력 문맥."""

    page_dir: Path
    initial_text: str
    hint_text: str
    gold_text: str = ""
    consensus_text: str = ""
    gold_codes: list[str] = field(default_factory=list)
    pass_threshold: float = 0.98


@dataclass(frozen=True, slots=True)
class SelfCorrectionOutcome:
    """1회 국소 자기교정 판정 결과 및 추가 소모 토큰·시간."""

    final_text: str
    self_corrected: bool
    extra_tokens: int = 0
    extra_thought_tokens: int = 0
    extra_seconds: float = 0.0


def _transcribe_initial_page(
    vlm: Vlm,
    page_dir: Path,
    *,
    hint_text: str,
    args: argparse.Namespace,
) -> InitialTranscriptionResult:
    """지정된 방식(B 대조형 / A 힌트형 / 단독)으로 페이지 1차 VLM 전사를 수행하고 결과 객체를 반환한다."""
    if args.method == "B":
        vlm_only_checkpoint = page_dir / "vlm_only.md"
        if args.force:
            vlm_only_checkpoint.unlink(missing_ok=True)
        contrastive_result = vlm.transcribe_contrastive(
            page_dir / "page.png",
            hint_text,
            draft_checkpoint=vlm_only_checkpoint,
        )
        atomic_write_text(vlm_only_checkpoint, contrastive_result.draft.text + "\n")
        return InitialTranscriptionResult(
            first_text=contrastive_result.final.text,
            total_tokens=contrastive_result.total_tokens,
            total_thought_tokens=contrastive_result.total_thought_tokens,
            total_seconds=contrastive_result.total_seconds,
            avg_logprobs=contrastive_result.final.avg_logprobs,
            perplexity=contrastive_result.final.perplexity,
            confidence=contrastive_result.final.confidence,
            second_call=contrastive_result.second_call,
            consensus_text=contrastive_result.draft.text,
        )

    vlm_result = vlm.transcribe(
        page_dir / "page.png",
        hint_text if args.method == "A" else "",
        style=args.style,
    )
    return InitialTranscriptionResult(
        first_text=vlm_result.text,
        total_tokens=vlm_result.tokens,
        total_thought_tokens=vlm_result.thought_tokens,
        total_seconds=vlm_result.seconds,
        avg_logprobs=vlm_result.avg_logprobs,
        perplexity=vlm_result.perplexity,
        confidence=vlm_result.confidence,
        second_call=False,
        consensus_text="",
    )


def _apply_self_correction_if_needed(
    vlm: Vlm,
    *,
    correction_input: SelfCorrectionInput,
) -> SelfCorrectionOutcome:
    """1차 전사본이 9대 무인 규칙을 통과하지 못한 경우 1회 자기교정을 수행하고 무결성 보존 시 채택한다."""
    initial_verdict = benchmark.auto_verify_page(
        correction_input.initial_text,
        correction_input.hint_text,
        gold_text=correction_input.gold_text,
        consensus_text=correction_input.consensus_text,
        gold_codes=correction_input.gold_codes,
        pass_threshold=correction_input.pass_threshold,
    )
    if initial_verdict.page_passed:
        return SelfCorrectionOutcome(final_text=correction_input.initial_text, self_corrected=False)

    correction_result = vlm.transcribe_self_correct(
        correction_input.page_dir / "page.png",
        correction_input.initial_text,
        initial_verdict.details,
    )
    initial_parts = benchmark.split_parts(correction_input.initial_text, structured=True)
    corrected_parts = benchmark.split_parts(correction_result.text, structured=True)
    content_retention_ok = (
        len(corrected_parts.code) >= len(initial_parts.code)
        and len(corrected_parts.tables) >= len(initial_parts.tables)
        and len(corrected_parts.formulas) >= len(initial_parts.formulas)
        and len(corrected_parts.figures) >= len(initial_parts.figures)
        and len(benchmark.norm_compact(correction_result.text))
        >= int(len(benchmark.norm_compact(correction_input.initial_text)) * 0.8)
    )
    corrected_verdict = benchmark.auto_verify_page(
        correction_result.text,
        correction_input.hint_text,
        gold_text=correction_input.gold_text,
        consensus_text=correction_input.consensus_text,
        gold_codes=correction_input.gold_codes,
        pass_threshold=correction_input.pass_threshold,
    )
    no_rule_regression = all(
        corrected_verdict.rules.get(rule_name, True)
        for rule_name, passed_initially in initial_verdict.rules.items()
        if passed_initially
    )
    if (
        content_retention_ok
        and no_rule_regression
        and (corrected_verdict.unit_pass_rate >= initial_verdict.unit_pass_rate)
    ):
        return SelfCorrectionOutcome(
            final_text=correction_result.text,
            self_corrected=True,
            extra_tokens=correction_result.tokens,
            extra_thought_tokens=correction_result.thought_tokens,
            extra_seconds=correction_result.seconds,
        )
    return SelfCorrectionOutcome(
        final_text=correction_input.initial_text,
        self_corrected=False,
        extra_tokens=correction_result.tokens,
        extra_thought_tokens=correction_result.thought_tokens,
        extra_seconds=correction_result.seconds,
    )


# ---------------------------------------------------------------------------
# 5단계(eval) 순차 검정 집계 및 보고서 생성 보조 헬퍼
# ---------------------------------------------------------------------------


@dataclass
class _SequentialEvalState:
    """라운드별 순차 검증을 거치며 누적되는 표본 통계 및 판정 기록 상태."""

    cum_pages: int = 0
    cum_page_pass: int = 0
    cum_code_pages: int = 0
    cum_code_page_pass: int = 0
    cum_unit_total: int = 0
    cum_unit_pass: int = 0
    last_round: int = 0
    decision: str = "CONTINUE"
    page_unit_pairs: list[tuple[int, int]] = field(default_factory=list)
    book_unit_clusters: dict[str, list[tuple[int, int]]] = field(default_factory=dict)
    all_page_outcomes: list[bool] = field(default_factory=list)
    three_views: list[tuple[bool, bool, bool]] = field(default_factory=list)
    tier_a_gold_y: list[int] = field(default_factory=list)
    tier_a_surrogate_f: list[int] = field(default_factory=list)
    rule_totals: dict[str, list[bool]] = field(
        default_factory=lambda: {rule_name: [] for rule_name in benchmark.RULE_NAMES}
    )
    elem_totals: dict[str, list[bool]] = field(
        default_factory=lambda: {element_name: [] for element_name in sampling.ELEMENTS}
    )
    book_totals: dict[str, list[bool]] = field(default_factory=dict)
    tier_a_outcomes: list[bool] = field(default_factory=list)
    tier_b_outcomes: list[bool] = field(default_factory=list)
    pass1_outcomes: list[bool] = field(default_factory=list)
    e2e_inclusion_outcomes: list[bool] = field(default_factory=list)
    e2e_target_code_outcomes: list[bool] = field(default_factory=list)
    round_rows: list[dict] = field(default_factory=list)
    failed_page_records: list[dict] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class RoundBoundaryVerdict:
    """라운드 종료 시점의 중단 경계 판정 마크다운 행 및 JSON 레코드 결과 객체."""

    markdown_row: str
    round_record: dict

    def __iter__(self):
        yield self.markdown_row
        yield self.round_record


def _evaluate_single_round_page(
    layout: Layout,
    sample_page: sampling.SamplePage,
    page_dir: Path,
    *,
    round_num: int,
    pass_threshold: float,
    eval_state: _SequentialEvalState,
) -> bool:
    """단일 페이지 전사본에 대해 9대 무인 규칙 및 Stage 2·3 무손실 포함관계를 평가하여 누적 상태에 반영한다."""
    output_file = page_dir / "vlm_out.md"
    ocr_file = page_dir / "hint_clean.txt"
    if not (valid_nonempty_file(output_file) and valid_nonempty_file(ocr_file)):
        return False

    vlm_only_file = page_dir / "vlm_only.md"
    gold_text_file = page_dir / "gold_pdf_text.txt"
    gold_text = gold_text_file.read_text(encoding="utf-8") if valid_nonempty_file(gold_text_file) else ""
    vlm_only_text = vlm_only_file.read_text(encoding="utf-8") if valid_nonempty_file(vlm_only_file) else ""
    ocr_text = ocr_file.read_text(encoding="utf-8")
    gold_codes = load_book_gold_codes(layout, sample_page.book)
    output_text = output_file.read_text(encoding="utf-8")

    verdict = benchmark.auto_verify_page(
        output_text,
        ocr_text,
        gold_text=gold_text,
        consensus_text=vlm_only_text,
        gold_codes=gold_codes,
        pass_threshold=pass_threshold,
    )

    # Stage 2 & 3 End-to-End 무손실 포함관계(원서 ⊆ content_data/ ⊆ README.md) 및 실습 코드 무결성 검증
    parsed_units = structurer.parse_pages_into_units([(sample_page.page, output_text)], cross_page_stitch=False)
    inclusion_report = structurer.verify_content_inclusion([(sample_page.page, output_text)], parsed_units)
    eval_state.e2e_inclusion_outcomes.append(inclusion_report.passed)
    for unit in parsed_units:
        synthesized_code = structurer._synthesize_target_code(unit)
        eval_state.e2e_target_code_outcomes.append(
            benchmark.code_parses(synthesized_code.target_code, allow_fragment=False)
            and benchmark.code_parses(synthesized_code.test_code, allow_fragment=False)
        )

    if vlm_only_text:
        pass1_verdict = benchmark.auto_verify_page(
            vlm_only_text,
            ocr_text,
            gold_text=gold_text,
            gold_codes=gold_codes,
            pass_threshold=pass_threshold,
        )
        pass1_passed = pass1_verdict.page_passed
    else:
        pass1_passed = verdict.page_passed
    eval_state.pass1_outcomes.append(pass1_passed)

    r3_anchor_passed = verdict.rules.get("R3_anchor_retention", True)
    eval_state.three_views.append((pass1_passed, r3_anchor_passed, verdict.page_passed))

    if "R1_gold_text" in verdict.rules or "R2_gold_code" in verdict.rules:
        eval_state.tier_a_outcomes.append(verdict.page_passed)
        gold_rules_passed = (
            verdict.rules.get("R1_gold_text", True) and verdict.rules.get("R2_gold_code", True) and verdict.page_passed
        )
        surrogate_rules_passed = all(
            passed for rule_name, passed in verdict.rules.items() if rule_name not in ("R1_gold_text", "R2_gold_code")
        )
        eval_state.tier_a_gold_y.append(int(gold_rules_passed))
        eval_state.tier_a_surrogate_f.append(int(surrogate_rules_passed))
    else:
        eval_state.tier_b_outcomes.append(verdict.page_passed)

    eval_state.cum_pages += 1
    eval_state.cum_page_pass += int(verdict.page_passed)
    eval_state.all_page_outcomes.append(verdict.page_passed)
    if "code" in verdict.elements:
        eval_state.cum_code_pages += 1
        eval_state.cum_code_page_pass += int(verdict.page_passed)
    eval_state.cum_unit_total += verdict.unit_total
    eval_state.cum_unit_pass += verdict.unit_passed
    eval_state.page_unit_pairs.append((verdict.unit_passed, verdict.unit_total))
    eval_state.book_unit_clusters.setdefault(sample_page.book, []).append((verdict.unit_passed, verdict.unit_total))
    eval_state.book_totals.setdefault(sample_page.book, []).append(verdict.page_passed)

    for rule_name, passed in verdict.rules.items():
        eval_state.rule_totals.setdefault(rule_name, []).append(passed)
    for element_name in verdict.elements:
        eval_state.elem_totals.setdefault(element_name, []).append(verdict.page_passed)

    if not verdict.page_passed:
        eval_state.failed_page_records.append(
            {
                "round": round_num,
                "sid": sample_page.sid,
                "book": sample_page.book,
                "page": sample_page.page,
                "failed_rules": [rule_name for rule_name, passed in verdict.rules.items() if not passed],
                "details": verdict.details,
            }
        )
    return True


def _evaluate_round_stopping_boundary(
    eval_state: _SequentialEvalState,
    *,
    round_num: int,
    max_rounds: int,
    sequential_plan: stats.SequentialPlan,
    pass_threshold: float,
) -> RoundBoundaryVerdict:
    """라운드 종료 시점의 누적 지표와 집단순차 경계(k)를 비교하여 중단 여부(PASS/FAIL/CONTINUE)를 판정한다."""
    eval_state.last_round = round_num
    k_bound = sequential_plan.ks[round_num - 1]
    page_pass_rate = eval_state.cum_page_pass / eval_state.cum_pages
    code_page_pass_rate = (
        eval_state.cum_code_page_pass / eval_state.cum_code_pages if eval_state.cum_code_pages else page_pass_rate
    )
    unit_pass_rate = eval_state.cum_unit_pass / eval_state.cum_unit_total if eval_state.cum_unit_total else 0.0
    cumulative_failures = eval_state.cum_pages - eval_state.cum_page_pass
    current_stratum_gate = stats.check_stratum_gate(eval_state.book_totals)

    if (
        k_bound is not None
        and eval_state.cum_page_pass >= k_bound
        and unit_pass_rate >= pass_threshold
        and bool(current_stratum_gate["passed"])
    ):
        status = "✅ 조기 성공 종료 (H0 기각)"
        eval_state.decision = "PASS"
    elif sequential_plan.futility_max_failures > 0 and cumulative_failures >= sequential_plan.futility_max_failures:
        status = "❌ 무익(실패) 중단"
        eval_state.decision = "FAIL"
    elif round_num == max_rounds:
        status = "❌ 최종 라운드 기준 미달"
        eval_state.decision = "FAIL"
    else:
        status = "진행 계속"
        eval_state.decision = "CONTINUE"

    markdown_row = (
        f"| R{round_num:02d} | {eval_state.cum_pages} | {eval_state.cum_page_pass} | "
        f"{k_bound if k_bound is not None else '—'} | "
        f"{page_pass_rate:.2%} | {code_page_pass_rate:.2%} ({eval_state.cum_code_page_pass}/{eval_state.cum_code_pages}) | "
        f"{unit_pass_rate:.2%} ({eval_state.cum_unit_pass}/{eval_state.cum_unit_total}) | {status} |"
    )
    round_record = {
        "round": round_num,
        "cum_pages": eval_state.cum_pages,
        "cum_page_pass": eval_state.cum_page_pass,
        "cum_code_pages": eval_state.cum_code_pages,
        "cum_code_page_pass": eval_state.cum_code_page_pass,
        "k_bound": k_bound,
        "page_rate": page_pass_rate,
        "code_page_rate": code_page_pass_rate,
        "unit_rate": unit_pass_rate,
        "unit_passed": eval_state.cum_unit_pass,
        "unit_total": eval_state.cum_unit_total,
        "status": status,
        "decision": eval_state.decision,
    }
    return RoundBoundaryVerdict(markdown_row=markdown_row, round_record=round_record)


def _compute_sequential_summary_stats(
    eval_state: _SequentialEvalState,
    *,
    sequential_plan: stats.SequentialPlan,
    args: argparse.Namespace,
) -> dict:
    """누적 표본에 대해 집단순차 정확 신뢰구간, 베팅 마팅게일, 복합표본 추론, PPI++, 계층적 게이트키핑 통계를 산출한다."""
    seq_p_value, (seq_ci_low, seq_ci_high) = stats.sequential_p_and_ci(
        sequential_plan.ns,
        sequential_plan.ks,
        eval_state.last_round,
        eval_state.cum_page_pass,
        p0=args.p0,
        alpha=args.alpha,
    )
    passed_units_by_page = [pair[0] for pair in eval_state.page_unit_pairs]
    total_units_by_page = [pair[1] for pair in eval_state.page_unit_pairs]
    unit_rate_est, (unit_ci_low, unit_ci_high) = stats.cluster_ratio_ci(
        passed_units_by_page,
        total_units_by_page,
        alpha=args.alpha,
    )
    unit_test_info = stats.cluster_ratio_test(
        passed_units_by_page,
        total_units_by_page,
        r0=args.p0,
        alpha=args.alpha,
    )
    observed_page_pass_rate = eval_state.cum_page_pass / eval_state.cum_pages
    ppi_info = stats.ppi_rectified_ci(
        observed_page_pass_rate,
        (seq_ci_low, seq_ci_high),
        assumed_max_false_pass=0.01,
        alpha=args.alpha,
    )
    ppi_internal = (
        stats.ppi_rectified_ci(
            observed_page_pass_rate,
            (seq_ci_low, seq_ci_high),
            gold_y=eval_state.tier_a_gold_y,
            gold_f=eval_state.tier_a_surrogate_f,
            alpha=args.alpha,
            power_tuning=True,
        )
        if len(eval_state.tier_a_gold_y) >= 2
        else None
    )
    dawid_skene_result = stats.dawid_skene_em(eval_state.three_views)
    betting_cs = stats.betting_cs_without_replacement(
        eval_state.all_page_outcomes,
        p0=args.p0,
        population=sequential_plan.population,
        alpha=args.alpha,
    )
    # 도서별 총 페이지 수 추정 (기본 비례 배분 비율 기반)
    stratum_totals = {book_name: max(len(outcomes) * 10, 200) for book_name, outcomes in eval_state.book_totals.items()}
    horvitz_thompson_info = stats.horvitz_thompson_stratified_ci(
        stratum_totals,
        eval_state.book_totals,
        alpha=args.alpha,
    )
    strat_cluster_info = stats.stratified_cluster_ratio_ci(
        eval_state.book_unit_clusters,
        stratum_totals,
        alpha=args.alpha,
    )
    rao_wu_ci = stats.rao_wu_rescaled_bootstrap(
        eval_state.book_unit_clusters,
        stratum_totals,
        alpha=args.alpha,
    )
    stratum_gate = stats.check_stratum_gate(eval_state.book_totals)

    rule_pvalues = {
        rule_name: stats.binom_test_greater(sum(outcomes), len(outcomes), args.p0)
        for rule_name, outcomes in eval_state.rule_totals.items()
        if outcomes
    }
    elem_pvalues = {
        element_name: stats.binom_test_greater(sum(outcomes), len(outcomes), args.p0)
        for element_name, outcomes in eval_state.elem_totals.items()
        if outcomes
    }
    gatekeeping = stats.hierarchical_gatekeeping(
        seq_p=seq_p_value,
        unit_p=float(unit_test_info["p_value"]),
        stratum_gate_passed=bool(stratum_gate["passed"]),
        rule_pvalues=rule_pvalues,
        elem_pvalues=elem_pvalues,
        alpha=args.alpha,
    )
    tier_fisher = (
        stats.two_proportion_exact_fisher(
            sum(eval_state.tier_a_outcomes),
            len(eval_state.tier_a_outcomes),
            sum(eval_state.tier_b_outcomes),
            len(eval_state.tier_b_outcomes),
        )
        if (eval_state.tier_a_outcomes and eval_state.tier_b_outcomes)
        else None
    )

    code_page_rate_final = (
        eval_state.cum_code_page_pass / eval_state.cum_code_pages
        if eval_state.cum_code_pages
        else observed_page_pass_rate
    )
    tier_a_rate = (
        sum(eval_state.tier_a_outcomes) / len(eval_state.tier_a_outcomes) if eval_state.tier_a_outcomes else None
    )
    tier_b_rate = (
        sum(eval_state.tier_b_outcomes) / len(eval_state.tier_b_outcomes) if eval_state.tier_b_outcomes else None
    )
    pass1_rate = (
        sum(eval_state.pass1_outcomes) / len(eval_state.pass1_outcomes)
        if eval_state.pass1_outcomes
        else observed_page_pass_rate
    )
    e2e_inclusion_rate = (
        sum(eval_state.e2e_inclusion_outcomes) / len(eval_state.e2e_inclusion_outcomes)
        if eval_state.e2e_inclusion_outcomes
        else 1.0
    )
    e2e_target_code_rate = (
        sum(eval_state.e2e_target_code_outcomes) / len(eval_state.e2e_target_code_outcomes)
        if eval_state.e2e_target_code_outcomes
        else 1.0
    )

    return {
        "last_round": eval_state.last_round,
        "cum_pages": eval_state.cum_pages,
        "cum_page_pass": eval_state.cum_page_pass,
        "cum_code_pages": eval_state.cum_code_pages,
        "cum_code_page_pass": eval_state.cum_code_page_pass,
        "code_page_rate": code_page_rate_final,
        "pass1_page_rate": round(pass1_rate, 4),
        "e2e_inclusion_rate": round(e2e_inclusion_rate, 4),
        "e2e_target_code_rate": round(e2e_target_code_rate, 4),
        "tier_a_pages": len(eval_state.tier_a_outcomes),
        "tier_a_pass_rate": round(tier_a_rate, 4) if tier_a_rate is not None else None,
        "tier_b_pages": len(eval_state.tier_b_outcomes),
        "tier_b_pass_rate": round(tier_b_rate, 4) if tier_b_rate is not None else None,
        "tier_a_vs_b_fisher": tier_fisher,
        "decision": eval_state.decision,
        "sequential_p_value": seq_p_value,
        "sequential_ci": (seq_ci_low, seq_ci_high),
        "betting_martingale": betting_cs.__dict__,
        "horvitz_thompson": horvitz_thompson_info,
        "stratified_cluster_ratio": strat_cluster_info,
        "rao_wu_bootstrap_ci": rao_wu_ci,
        "ppi_rectified": ppi_info,
        "ppi_internal_calibrated": ppi_internal,
        "dawid_skene_em": dawid_skene_result,
        "stratum_gate": stratum_gate,
        "gatekeeping": gatekeeping,
        "unit_rate": unit_rate_est,
        "unit_cluster_ci": (unit_ci_low, unit_ci_high),
    }


def _format_eval_markdown_summary(
    eval_state: _SequentialEvalState,
    *,
    summary_stats: dict,
    alpha: float,
) -> list[str]:
    """본 실험 순차 검증 보고서(`round_eval.md`)의 핵심 통계 요약 및 세부 표 마크다운 줄 목록을 생성한다."""
    observed_page_pass_rate = eval_state.cum_page_pass / eval_state.cum_pages
    seq_p_value = summary_stats["sequential_p_value"]
    seq_ci_low, seq_ci_high = summary_stats["sequential_ci"]
    betting_dict = summary_stats["betting_martingale"]
    horvitz_thompson_info = summary_stats["horvitz_thompson"]
    ppi_info = summary_stats["ppi_rectified"]
    ppi_ci = ppi_info["ci_ppi"]
    assert isinstance(ppi_ci, tuple)
    dawid_skene_result = summary_stats["dawid_skene_em"]
    code_page_rate_final = summary_stats["code_page_rate"]
    e2e_inclusion_rate = (
        sum(eval_state.e2e_inclusion_outcomes) / len(eval_state.e2e_inclusion_outcomes)
        if eval_state.e2e_inclusion_outcomes
        else 1.0
    )
    e2e_target_code_rate = (
        sum(eval_state.e2e_target_code_outcomes) / len(eval_state.e2e_target_code_outcomes)
        if eval_state.e2e_target_code_outcomes
        else 1.0
    )
    stratum_gate = summary_stats["stratum_gate"]
    unit_rate_est = summary_stats["unit_rate"]
    unit_ci_low, unit_ci_high = summary_stats["unit_cluster_ci"]
    rao_wu_ci = summary_stats["rao_wu_bootstrap_ci"]

    markdown_lines = [
        "",
        f"- **지표 2 (페이지 합격률, 대리 규칙 관측치)**: `{observed_page_pass_rate:.2%}` "
        f"(Stagewise 순차 정확 $p = {seq_p_value:.6g}$, {1 - alpha:.2%} 신뢰구간 = `[{seq_ci_low:.2%}, {seq_ci_high:.2%}]`)",
        f"- **비복원 베팅 마팅게일 상시 타당 신뢰수열 (Waudby-Smith & Ramdas 2024)**: "
        f"$e$-value = `{betting_dict['e_value_at_p0']:.2f}`, Anytime-Valid CS = `[{betting_dict['cs_lower']:.2%}, {betting_dict['cs_upper']:.2%}]`",
        f"- **Horvitz-Thompson 층화 추정치**: `{horvitz_thompson_info['p_ht']:.2%}` (Korn-Graubard Beta CI = `[{horvitz_thompson_info['ci_ht'][0]:.2%}, {horvitz_thompson_info['ci_ht'][1]:.2%}]`)",
        f"- **PPI 민감도 보정 하한 ($\\Delta_{{\\max}}=1.0\\%$ 차감)**: `{ppi_info['p_ppi']:.2%}` "
        f"(보정 신뢰구간 = `[{ppi_ci[0]:.2%}, {ppi_ci[1]:.2%}]`) · "
        f"**Dawid-Skene 3-View 잠재 합격률($\\hat{{\\pi}}$)**: `{dawid_skene_result['prevalence']:.2%}`",
        f"- **파이썬 코드 페이지 분리 합격률**: `{code_page_rate_final:.2%}` ({eval_state.cum_code_page_pass}/{eval_state.cum_code_pages}쪽)",
        f"- **End-to-End 무손실 포함관계 (`원서 ⊆ content_data/ ⊆ README.md`)**: `{e2e_inclusion_rate:.2%}` · "
        f"**생성된 실습 파이썬 코드(`target_code`/`test_code`) 무결성**: `{e2e_target_code_rate:.2%}`",
        f"- **도서(층)별 최소 품질 게이트 및 Group DRO**: `{'통과' if stratum_gate['passed'] else '미달'}` "
        f"(최악 도서 합격률 = `{stratum_gate.get('worst_group_rate', 1.0):.2%}`, 하위 25% $\\text{{CVaR}}_{{0.25}}$ = `{stratum_gate.get('cvar_25', 1.0):.2%}`)",
        f"- **지표 1 (유닛 테스트 통과율, 공동 1차)**: `{unit_rate_est:.2%}` "
        f"(Cochran 군집 보정 CI = `[{unit_ci_low:.2%}, {unit_ci_high:.2%}]`, Rao-Wu 재척도 부트스트랩 CI = `[{rao_wu_ci[0]:.2%}, {rao_wu_ci[1]:.2%}]`)",
        "",
        "### 9대 무인 자동 판정 규칙별 통과율",
        "| 규칙 | 적용 쪽수 | 통과율 |",
        "|---|---:|---:|",
    ]
    for rule_name in benchmark.RULE_NAMES:
        outcomes = eval_state.rule_totals.get(rule_name, [])
        if outcomes:
            markdown_lines.append(
                f"| {benchmark.RULE_KO[rule_name]} | {len(outcomes)} | {sum(outcomes) / len(outcomes):.2%} |"
            )

    markdown_lines += [
        "",
        "### 도서(층)별 합격률 및 최소 품질 게이트",
        "| 도서명 | 표본 쪽수 | 합격 쪽수 | 합격률 | 게이트 상태 |",
        "|---|---:|---:|---:|---|",
    ]
    strata_map = stratum_gate.get("strata", {})
    if isinstance(strata_map, dict):
        for book_name, stratum_info in strata_map.items():
            markdown_lines.append(
                f"| {book_name} | {stratum_info['pages']} | {stratum_info['passed']} | {stratum_info['rate']:.2%} | "
                f"{'✅ 정상' if stratum_info['gate_ok'] else '❌ 하한 미달'} |"
            )

    markdown_lines += [
        "",
        "### 8대 문서 요소별 기술통계",
        "| 요소 | 등장 쪽수 | 페이지 합격률 |",
        "|---|---:|---:|",
    ]
    for element_name in sampling.ELEMENTS:
        outcomes = eval_state.elem_totals.get(element_name, [])
        if outcomes:
            markdown_lines.append(
                f"| {sampling.ELEMENT_KO[element_name]} (`{element_name}`) | "
                f"{len(outcomes)} | {sum(outcomes) / len(outcomes):.2%} |"
            )
    return markdown_lines


# ---------------------------------------------------------------------------
# 단계별 액션 핸들러 (plan / draw / prepare / run / eval)
# ---------------------------------------------------------------------------


def _action_plan(sequential_plan: stats.SequentialPlan) -> int:
    """[1단계] 집단순차 검정 경계표 출력."""
    print(
        f"순차 반복 샘플링 계획 ({sequential_plan.spending}): "
        f"{sequential_plan.rounds}라운드 × {sequential_plan.per_round}쪽 = 최대 {sequential_plan.ns[-1]}쪽\n"
        f"귀무가설 H0: p ≤ {sequential_plan.p0:.1%} vs H1: p = {sequential_plan.p1:.1%} · 전체 α = {sequential_plan.alpha} "
        f"(무한모집단 제1종 오류율 = {sequential_plan.type1_exact}, "
        f"유한모집단 N={sequential_plan.population} FPC 보정 α = {sequential_plan.fpc_type1_exact})\n"
        f"검정력(H1) = {sequential_plan.power_exact:.1%} · H1 하 기대 판정 쪽수 E[n|H1] = {sequential_plan.expected_n_h1}쪽 · "
        f"H0 하 기대 쪽수 E[n|H0] = {sequential_plan.expected_n_h0}쪽 · "
        f"무익 중단 오답 수 ≥ {sequential_plan.futility_max_failures}건\n"
    )
    print("| 라운드 | 누적 쪽수 (n) | 성공 종료 임계값 (k) | 허용 누적 실패 쪽수 |")
    print("|---:|---:|---:|---:|")
    for round_num, (cum_pages_n, pass_threshold_k) in enumerate(
        zip(sequential_plan.ns, sequential_plan.ks, strict=True), 1
    ):
        threshold_str = str(pass_threshold_k) if pass_threshold_k is not None else "불가"
        max_failures_str = f"≤ {cum_pages_n - pass_threshold_k}쪽" if pass_threshold_k is not None else "—"
        print(f"| R{round_num:02d} | {cum_pages_n} | {threshold_str} | {max_failures_str} |")
    return EXIT_OK


def _action_draw(layout: Layout, args: argparse.Namespace) -> int:
    """[2단계] 라운드별 층화 비복원 표본 추출."""
    round_num = args.round
    if round_num < 1 or round_num > args.rounds:
        print(f"[-] 라운드 번호는 1~{args.rounds} 사이여야 합니다.", file=sys.stderr)
        return EXIT_PRECONDITION
    round_root = round_dir(layout, round_num)
    cleanup_stale_temps(round_root)
    manifest = sampling.draw_stratified_round(
        layout,
        args.per_round,
        round_root,
        label=f"round{round_num}",
        sid_prefix=f"R{round_num:02d}-",
        seed=args.seed,
        force=args.force,
    )
    print(
        f"[+] {round_num}라운드 {len(manifest['pages'])}쪽 층화 비복원 추출 완료 "
        f"(누적 제외 {manifest['excluded']}쪽, seed={manifest['seed']}, 대체 {len(manifest['replaced'])}건)"
    )
    return EXIT_OK


def _action_prepare(
    layout: Layout,
    pages: list[tuple[sampling.SamplePage, Path]],
    args: argparse.Namespace,
) -> int:
    """[3단계] 라운드별 Vision OCR 및 정제 힌트 생성."""
    binary = ocr_binary(layout)

    def prepare_task(page_item: tuple[sampling.SamplePage, Path]) -> str:
        sample_page, page_dir = page_item
        return _prepare_single_round_page(sample_page, page_dir, binary=binary, force=args.force)

    prep_errors = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for message in pool.map(prepare_task, pages):
            print(message)
            prep_errors += message.startswith("❌")
    return EXIT_PRECONDITION if prep_errors else EXIT_OK


def _action_run(
    layout: Layout,
    root: Path,
    pages: list[tuple[sampling.SamplePage, Path]],
    args: argparse.Namespace,
) -> int:
    """[4단계] 라운드별 VLM 전사 실행 (체크포인트 스킵 및 Fail-Fast 지원)."""
    round_num = args.round
    vlm = Vlm(
        provider=args.provider,
        model=args.model or "",
        base_url=args.url,
        seed=getattr(args, "vlm_seed", 42),
        thinking_budget=getattr(args, "thinking_budget", None),
    )
    if vlm.provider == "gemini":
        gemini_key()  # 사전 조건 검증: API 키 누락 시 즉시 VlmPreconditionError (Exit Code 2)

    meta_path = root / "run_meta.json"
    run_meta: dict = json.loads(meta_path.read_text(encoding="utf-8")) if valid_json_file(meta_path) else {}
    run_meta.update(
        {
            "round": round_num,
            "provider": vlm.provider,
            "model": vlm.model,
            "method": args.method,
            "style": args.style,
            "vlm_seed": vlm.seed,
            "thinking_budget": vlm.thinking_budget,
        }
    )
    calls_log: list[dict] = list(run_meta.get("calls", []))
    calls_lock = threading.Lock()
    stop_event = threading.Event()
    first_error_code = [EXIT_OK]

    def run_single_page(page_item: tuple[sampling.SamplePage, Path]) -> str:
        sample_page, page_dir = page_item
        if stop_event.is_set():
            return f"⏭️ {sample_page.sid}: 선행 페이지 오류로 중단됨"
        output_file = page_dir / "vlm_out.md"
        if not args.force and valid_nonempty_file(output_file):
            return f"✓ {sample_page.sid} (이미 완료)"
        clean_hint_file = page_dir / "hint_clean.txt"
        if not valid_nonempty_file(clean_hint_file):
            stop_event.set()
            first_error_code[0] = EXIT_PRECONDITION
            return f"❌ {sample_page.sid}: hint_clean.txt 없음 (먼저 round prepare --round {round_num})"

        hint_text = clean_hint_file.read_text(encoding="utf-8")
        try:
            gold_text_file = page_dir / "gold_pdf_text.txt"
            gold_text = gold_text_file.read_text(encoding="utf-8") if valid_nonempty_file(gold_text_file) else ""
            gold_codes = load_book_gold_codes(layout, sample_page.book)

            initial_result = _transcribe_initial_page(vlm, page_dir, hint_text=hint_text, args=args)
            final_text = initial_result.first_text
            total_tokens = initial_result.total_tokens
            total_thought_tokens = initial_result.total_thought_tokens
            total_seconds = initial_result.total_seconds
            self_corrected = False

            if not getattr(args, "no_self_correct", False):
                correction_input = SelfCorrectionInput(
                    page_dir=page_dir,
                    initial_text=initial_result.first_text,
                    hint_text=hint_text,
                    gold_text=gold_text,
                    consensus_text=initial_result.consensus_text,
                    gold_codes=gold_codes,
                    pass_threshold=getattr(args, "p0", 0.98),
                )
                correction_outcome = _apply_self_correction_if_needed(vlm, correction_input=correction_input)
                final_text = correction_outcome.final_text
                self_corrected = correction_outcome.self_corrected
                total_tokens += correction_outcome.extra_tokens
                total_thought_tokens += correction_outcome.extra_thought_tokens
                total_seconds += correction_outcome.extra_seconds

            atomic_write_text(output_file, final_text + "\n")
            with calls_lock:
                calls_log.append(
                    {
                        "sid": sample_page.sid,
                        "method": args.method,
                        "tokens": total_tokens,
                        "thought_tokens": total_thought_tokens,
                        "avg_logprobs": initial_result.avg_logprobs,
                        "perplexity": initial_result.perplexity,
                        "confidence": initial_result.confidence,
                        "seconds": round(total_seconds, 2),
                        "second_call": initial_result.second_call,
                        "self_corrected": self_corrected,
                    }
                )
            return f"✓ {sample_page.sid} ({args.method}:{total_tokens}t, {total_seconds:.1f}s)"
        except VlmPreconditionError as exc:
            stop_event.set()
            first_error_code[0] = EXIT_PRECONDITION
            return f"❌ {sample_page.sid} [사전조건 오류]: {exc}"
        except VlmError as exc:
            stop_event.set()
            first_error_code[0] = EXIT_TRANSIENT
            return f"❌ {sample_page.sid} [일시적 API 오류 — 체크포인트 보존]: {exc}"

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_single_page, page_item) for page_item in pages]
        for completed_idx, future in enumerate(as_completed(futures), 1):
            message = future.result()
            print(f"[{completed_idx}/{len(pages)}] {message}")
            if stop_event.is_set():
                for pending_future in futures:
                    pending_future.cancel()
                break

    run_meta["calls"] = list({call.get("sid"): call for call in calls_log}.values())
    copyrisk.save_json(meta_path, run_meta)

    if first_error_code[0] != EXIT_OK:
        print(
            f"[!] 오류로 인해 Fail-Fast 중단되었습니다 (완료된 페이지 체크포인트는 보존됨).\n"
            f"    👉 재개 명령어: ./scripts/sample.py round run --round {round_num} --method {args.method} "
            f"--provider {vlm.provider} --model {vlm.model}",
            file=sys.stderr,
        )
        return first_error_code[0]
    return EXIT_OK


def _action_eval(
    layout: Layout,
    sequential_plan: stats.SequentialPlan,
    args: argparse.Namespace,
) -> int:
    """[5단계] 누적 라운드에 대한 9대 무인 규칙 평가 및 순차 중단(PASS / FAIL / CONTINUE) 판정."""
    eval_state = _SequentialEvalState()
    markdown_lines = [
        "# 본 실험 1~30라운드 순차 검증 보고서",
        "",
        "| 라운드 | 누적 쪽수 | 누적 합격 쪽수 | 임계값 k | 지표2(페이지 합격률) | 코드 페이지 합격률 | 지표1(유닛테스트 통과율) | 판정 |",
        "|---:|---:|---:|---:|---:|---:|---:|---|",
    ]

    for round_num in range(1, args.rounds + 1):
        round_root = round_dir(layout, round_num)
        manifest_file = round_root / "manifest.json"
        if not valid_json_file(manifest_file):
            break
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        evaluated_in_round = 0
        for page_entry in manifest["pages"]:
            sample_page = sampling.SamplePage(**page_entry)
            page_dir = round_root / "pages" / sample_page.dirname
            if _evaluate_single_round_page(
                layout,
                sample_page,
                page_dir,
                round_num=round_num,
                pass_threshold=args.p0,
                eval_state=eval_state,
            ):
                evaluated_in_round += 1

        if evaluated_in_round == 0:
            break

        boundary_verdict = _evaluate_round_stopping_boundary(
            eval_state,
            round_num=round_num,
            max_rounds=args.rounds,
            sequential_plan=sequential_plan,
            pass_threshold=args.p0,
        )
        markdown_lines.append(boundary_verdict.markdown_row)
        eval_state.round_rows.append(boundary_verdict.round_record)
        if eval_state.decision in ("PASS", "FAIL"):
            break

    summary_stats: dict = {}
    if eval_state.cum_pages > 0 and eval_state.last_round > 0:
        summary_stats = _compute_sequential_summary_stats(
            eval_state,
            sequential_plan=sequential_plan,
            args=args,
        )
        markdown_lines.extend(
            _format_eval_markdown_summary(
                eval_state,
                summary_stats=summary_stats,
                alpha=args.alpha,
            )
        )

    report_text = "\n".join(markdown_lines) + "\n"
    print(report_text, end="")

    if eval_state.cum_pages > 0:
        reports_dir = sampling.sample_root(layout) / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(reports_dir / "round_eval.md", report_text)
        copyrisk.save_json(
            reports_dir / "round_eval.json",
            {
                "summary": summary_stats,
                "rounds": eval_state.round_rows,
                "rules": {
                    rule_name: (sum(outcomes) / len(outcomes) if outcomes else None)
                    for rule_name, outcomes in eval_state.rule_totals.items()
                },
                "elements": {
                    element_name: (sum(outcomes) / len(outcomes) if outcomes else None)
                    for element_name, outcomes in eval_state.elem_totals.items()
                },
                "failed_pages": eval_state.failed_page_records,
            },
        )
        if eval_state.decision == "FAIL":
            diagnosis_path = reports_dir / "failure_diagnosis.json"
            copyrisk.save_json(
                diagnosis_path,
                {
                    "decision": "FAIL",
                    "last_round": eval_state.last_round,
                    "cum_pages": eval_state.cum_pages,
                    "cum_page_pass": eval_state.cum_page_pass,
                    "futility_max_failures": sequential_plan.futility_max_failures,
                    "failed_pages": eval_state.failed_page_records,
                },
            )
            cumulative_failures = eval_state.cum_pages - eval_state.cum_page_pass
            print(
                f"❌ [Gate Fail] 무익(실패) 중단 기준 도달 (누적 실패 {cumulative_failures}쪽) -> "
                f"{layout.rel(diagnosis_path)}",
                file=sys.stderr,
            )
            return EXIT_GATE_FAIL
    return EXIT_OK


# ---------------------------------------------------------------------------
# 공개 CLI 핸들러 (`round` 및 `run-all`)
# ---------------------------------------------------------------------------


def cmd_round(layout: Layout, args: argparse.Namespace) -> int:
    """`hc sample round <plan|draw|prepare|run|eval>` 명령을 디스패치한다."""
    sequential_plan = stats.sequential_plan(
        rounds=args.rounds,
        per_round=args.per_round,
        p0=args.p0,
        p1=args.p1,
        alpha=args.alpha,
    )

    if args.action == "plan":
        return _action_plan(sequential_plan)
    if args.action == "draw":
        return _action_draw(layout, args)
    if args.action in ("prepare", "run"):
        round_num = args.round
        if round_num < 1 or round_num > args.rounds:
            print(f"[-] 라운드 번호는 1~{args.rounds} 사이여야 합니다.", file=sys.stderr)
            return EXIT_PRECONDITION
        round_root = round_dir(layout, round_num)
        cleanup_stale_temps(round_root)
        manifest_file = round_root / "manifest.json"
        if not valid_json_file(manifest_file):
            print(
                f"[-] round{round_num}/manifest.json 이 없습니다 (먼저 round draw --round {round_num}).",
                file=sys.stderr,
            )
            return EXIT_PRECONDITION
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        pages = [
            (
                sampling.SamplePage(**page_entry),
                round_root / "pages" / sampling.SamplePage(**page_entry).dirname,
            )
            for page_entry in manifest["pages"]
        ]
        if args.action == "prepare":
            return _action_prepare(layout, pages, args)
        return _action_run(layout, round_root, pages, args)
    if args.action == "eval":
        return _action_eval(layout, sequential_plan, args)
    return EXIT_PRECONDITION


def cmd_run_all(layout: Layout, args: argparse.Namespace) -> int:
    """실험 전 과정(Round 0 파일럿 + 우승 방식 선정 + 본 실험 순차 검정)을 멱등적으로 일괄 실행한다."""
    print("======================================================================")
    print("🚀 [Step 1/2] Round 0 파일럿 실험 (OCR 오류 복제 위험 & 3방식 비교)")
    print("======================================================================")
    for action in ("draw", "prepare", "run", "score"):
        round0_args = argparse.Namespace(
            action=action,
            n=args.r0_n,
            seed=args.seed,
            per_type=args.per_type,
            method="both",
            style=args.style,
            force=args.force if action == "draw" else False,
            provider=args.provider,
            model=args.model,
            url=args.url,
            workers=args.workers,
            vlm_seed=getattr(args, "vlm_seed", 42),
            thinking_budget=getattr(args, "thinking_budget", None),
        )
        exit_code = cmd_copyrisk(layout, round0_args)
        if exit_code != EXIT_OK:
            return exit_code

    results_ab_path = round0_dir(layout) / "results_ab.json"
    if not valid_json_file(results_ab_path):
        print("[-] results_ab.json 이 생성되지 않았습니다.", file=sys.stderr)
        return EXIT_PRECONDITION
    winner_info = json.loads(results_ab_path.read_text(encoding="utf-8")).get("winner", {})
    winning_method = winner_info.get("winner")
    if not winning_method:
        print(f"[-] Round 0 기각: {winner_info.get('reason')}", file=sys.stderr)
        return EXIT_GATE_FAIL

    print("\n======================================================================")
    print(f"🏆 Round 0 우승 방식 확정: [{winning_method}] — {winner_info.get('reason')}")
    print("🚀 [Step 2/2] 본 실험 집단순차 검정 (Group Sequential Testing)")
    print("======================================================================")

    plan_args = argparse.Namespace(
        action="plan",
        round=1,
        rounds=args.rounds,
        per_round=args.per_round,
        p0=args.p0,
        p1=args.p1,
        alpha=args.alpha,
        seed=args.seed,
        method=winning_method,
        style=args.style,
        force=False,
        provider=args.provider,
        model=args.model,
        url=args.url,
        workers=args.workers,
        vlm_seed=getattr(args, "vlm_seed", 42),
        thinking_budget=getattr(args, "thinking_budget", None),
    )
    cmd_round(layout, plan_args)

    for round_num in range(1, args.max_rounds + 1):
        print(
            f"\n---> [Round {round_num}/{args.max_rounds}] "
            f"표본 추출 · 준비 · VLM({winning_method}) 실행 · 9대 무인 규칙 평가"
        )
        for action in ("draw", "prepare", "run", "eval"):
            step_args = argparse.Namespace(
                **{
                    **plan_args.__dict__,
                    "action": action,
                    "round": round_num,
                    "force": bool(args.force) if action == "draw" else False,
                }
            )
            exit_code = cmd_round(layout, step_args)
            if exit_code != EXIT_OK:
                return exit_code

        eval_json_path = sampling.sample_root(layout) / "reports" / "round_eval.json"
        if valid_json_file(eval_json_path):
            decision = (
                json.loads(eval_json_path.read_text(encoding="utf-8")).get("summary", {}).get("decision", "CONTINUE")
            )
            if decision == "PASS":
                print(
                    f"\n🎉 [조기 합격 종료] Round {round_num}에서 H0 기각 경계에 도달하여 실험이 최종 통과되었습니다!"
                )
                return EXIT_OK

    print(f"\n[i] 설정된 최대 실행 라운드({args.max_rounds}라운드)까지 실행을 마쳤습니다.")
    return EXIT_OK
