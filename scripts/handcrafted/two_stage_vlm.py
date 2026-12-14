# ---
# title: handcrafted.two_stage_vlm
# description: 2단 분리 VLM 엔진 어댑터 (doctree.pipeline.two_stage_vlm 위임)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 어댑터가 avg_logprobs/perplexity/confidence=None을 0.0/1.0/1.0(신뢰도 100%)으로
#   왜곡하던 데이터 거짓말(EC-18)을 수정하고, verify_rules 프라이빗 교차 접근과 12파라미터
#   시그니처를 Parameter Object 기반으로 정리한다.
#   참고: 마틴 파울러 『리팩터링 2판』(Introduce Parameter Object),
#   조영호 『오브젝트』(어댑터 경계), 스티브 맥코넬 『Code Complete 2』(파라미터 ≤7개).
# [동작] handcrafted.vlm.Vlm을 doctree VlmClient 계약에 맞추며, Stage 1-B 지각 검증·
#   역추적 분류·2단 페이지 실행을 위임하고 레거시 규칙 키를 정규화한다.
# [확인] scripts/tests/test_handcrafted.py, test_scenarios.py, test_advanced_quality.py 통과.
# [한계] 실행 시 doctree.pipeline.two_stage_vlm 모듈이 PYTHONPATH에 설치되어 있어야 한다.

"""2단 분리 VLM 엔진 어댑터 (`doctree.pipeline.two_stage_vlm` 위임)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from handcrafted.adapters.doctree_adapter import load_two_stage_vlm, load_vlm_prompts
from handcrafted.verify_rules import AutoPageVerdict, normalize_legacy_verdict

_TWO_STAGE = load_two_stage_vlm()
_VLM_PROMPTS = load_vlm_prompts()

KST = _TWO_STAGE.KST
EscalationRecord = _TWO_STAGE.EscalationRecord
LexicalDiffReport = _TWO_STAGE.LexicalDiffReport
TwoStagePageOptions = _TWO_STAGE.TwoStagePageOptions
TwoStagePageResult = _TWO_STAGE.TwoStagePageResult
VisualConsultTrigger = _TWO_STAGE.VisualConsultTrigger
VlmCallResult = _TWO_STAGE.VlmCallResult
detect_visual_consult_triggers = _TWO_STAGE.detect_visual_consult_triggers
markdown_to_plain_vlm_text = _TWO_STAGE.markdown_to_plain_vlm_text
sanitize_stage1b_plain_text = _TWO_STAGE.sanitize_stage1b_plain_text
verify_lexical_preservation = _TWO_STAGE.verify_lexical_preservation
_dt_classify_escalation = _TWO_STAGE.classify_stage2_failure_for_escalation
_dt_run_two_stage_page = _TWO_STAGE.run_two_stage_page
_dt_verify_stage1b_perception = _TWO_STAGE.verify_stage1b_perception
STAGE1B_TRANSCRIBE_PROMPT = _VLM_PROMPTS.STAGE1B_TRANSCRIBE_PROMPT


def _optional_float(raw_value: Any) -> Any:
    return float(raw_value) if raw_value is not None else None


class _VlmClientAdapter:
    """`handcrafted.vlm.Vlm`을 `doctree.pipeline.two_stage_vlm.VlmClient` 프로토콜에 맞춘다."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def call_prompt(
        self,
        prompt: str,
        *,
        image: Path | None = None,
        thinking_budget: int = 0,
    ) -> VlmCallResult:
        raw_result = self._client.call_prompt(prompt, image=image, thinking_budget=thinking_budget)
        return VlmCallResult(
            text=str(getattr(raw_result, "text", "") or ""),
            tokens=int(getattr(raw_result, "tokens", 0) or 0),
            prompt_tokens=int(getattr(raw_result, "prompt_tokens", 0) or 0),
            candidate_tokens=int(getattr(raw_result, "candidate_tokens", 0) or 0),
            thought_tokens=int(getattr(raw_result, "thought_tokens", 0) or 0),
            seconds=float(getattr(raw_result, "seconds", 0.0) or 0.0),
            avg_logprobs=_optional_float(getattr(raw_result, "avg_logprobs", None)),
            perplexity=_optional_float(getattr(raw_result, "perplexity", None)),
            confidence=_optional_float(getattr(raw_result, "confidence", None)),
        )


def verify_stage1b_perception(
    vlm_txt: str,
    ocr_text: str,
    *,
    gold_text: str = "",
    gold_codes: list[str] | None = None,
    consensus_text: str = "",
) -> AutoPageVerdict:
    """Stage 1-B 순수 원문 평문 정본에 대해 지각 규칙(R1~R5) 게이트를 실행한다."""
    return normalize_legacy_verdict(
        _dt_verify_stage1b_perception(
            vlm_txt,
            ocr_text,
            gold_text=gold_text,
            gold_codes=tuple(gold_codes or ()),
            consensus_text=consensus_text,
        )
    )


def classify_stage2_failure_for_escalation(
    vlm_txt: str,
    candidate_md: str,
    verdict: AutoPageVerdict,
    *,
    book: str,
    page: int,
) -> EscalationRecord | None:
    """Stage 2 실패가 Stage 1-B 원문 오독 때문인지 판별해 역추적 기록을 반환한다."""
    doctree_rules = {
        ("R6_code_syntax" if rule_name == "R6_python_syntax" else rule_name): rule_passed
        for rule_name, rule_passed in verdict.rules.items()
    }
    doctree_verdict = AutoPageVerdict(
        engine=verdict.engine,
        page_passed=verdict.page_passed,
        unit_passed=verdict.unit_passed,
        unit_total=verdict.unit_total,
        unit_pass_rate=verdict.unit_pass_rate,
        rules=doctree_rules,
        metrics=verdict.metrics,
        elements=verdict.elements,
        tests=verdict.tests,
    )
    return _dt_classify_escalation(vlm_txt, candidate_md, doctree_verdict, book=book, page=page, target_lang="python")


def _resolve_two_stage_options(options: TwoStagePageOptions | None, overrides: dict[str, Any]) -> TwoStagePageOptions:
    if options is not None and not overrides:
        return options
    allowed = {
        "book",
        "page",
        "style",
        "gold_text",
        "gold_codes",
        "allow_self_correct",
        "allow_escalation",
        "stage1_thinking_budget",
        "stage2_thinking_budget",
    }
    unknown = set(overrides) - allowed
    if unknown:
        raise TypeError(f"run_two_stage_page() got unexpected keyword arguments: {sorted(unknown)}")
    base = options
    gold_codes_raw = overrides.get("gold_codes", base.gold_codes if base else ())
    return TwoStagePageOptions(
        book=str(overrides.get("book", base.book if base else "")),
        page=int(overrides.get("page", base.page if base else 1)),
        style=str(overrides.get("style", base.style if base else "strict")),
        target_lang="python",
        gold_text=str(overrides.get("gold_text", base.gold_text if base else "")),
        gold_codes=tuple(gold_codes_raw or ()),
        allow_self_correct=bool(overrides.get("allow_self_correct", base.allow_self_correct if base else True)),
        allow_escalation=bool(overrides.get("allow_escalation", base.allow_escalation if base else True)),
        stage1_thinking_budget=int(
            overrides.get("stage1_thinking_budget", base.stage1_thinking_budget if base else 4096)
        ),
        stage2_thinking_budget=int(
            overrides.get("stage2_thinking_budget", base.stage2_thinking_budget if base else 1024)
        ),
    )


def run_two_stage_page(
    vlm_client: Any,
    image_path: Path,
    ocr_hint_text: str,
    *,
    options: TwoStagePageOptions | None = None,
    **overrides: Any,
) -> TwoStagePageResult:
    """Stage 1-B(.vlm.txt) -> Stage 2(.md) 2단 VLM 파이프라인을 실행한다."""
    page_options = _resolve_two_stage_options(options, overrides)
    result = _dt_run_two_stage_page(_VlmClientAdapter(vlm_client), image_path, ocr_hint_text, options=page_options)
    result.stage1_verdict = normalize_legacy_verdict(result.stage1_verdict)
    result.stage2_verdict = normalize_legacy_verdict(result.stage2_verdict)
    return result
