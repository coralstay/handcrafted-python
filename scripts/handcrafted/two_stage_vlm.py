"""2단 분리 VLM 엔진 어댑터 (`doctree.pipeline.two_stage_vlm` 위임)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from doctree.pipeline.two_stage_vlm import (  # noqa: F401
    KST,
    EscalationRecord,
    LexicalDiffReport,
    TwoStagePageOptions,
    TwoStagePageResult,
    VisualConsultTrigger,
    VlmCallResult,
    detect_visual_consult_triggers,
    markdown_to_plain_vlm_text,
    sanitize_stage1b_plain_text,
    verify_lexical_preservation,
)
from doctree.pipeline.two_stage_vlm import (
    classify_stage2_failure_for_escalation as _dt_classify_escalation,
)
from doctree.pipeline.two_stage_vlm import (
    run_two_stage_page as _dt_run_two_stage_page,
)
from doctree.pipeline.two_stage_vlm import (
    verify_stage1b_perception as _dt_verify_stage1b_perception,
)
from doctree.pipeline.vlm_prompts import STAGE1B_TRANSCRIBE_PROMPT  # noqa: F401

from handcrafted.verify_rules import AutoPageVerdict, _normalize_legacy_verdict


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
        res = self._client.call_prompt(prompt, image=image, thinking_budget=thinking_budget)
        return VlmCallResult(
            text=str(getattr(res, "text", "") or ""),
            tokens=int(getattr(res, "tokens", 0) or 0),
            prompt_tokens=int(getattr(res, "prompt_tokens", 0) or 0),
            candidate_tokens=int(getattr(res, "candidate_tokens", 0) or 0),
            thought_tokens=int(getattr(res, "thought_tokens", 0) or 0),
            seconds=float(getattr(res, "seconds", 0.0) or 0.0),
            avg_logprobs=float(getattr(res, "avg_logprobs", 0.0) or 0.0),
            perplexity=float(getattr(res, "perplexity", 1.0) or 1.0),
            confidence=float(getattr(res, "confidence", 1.0) or 1.0),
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
    return _normalize_legacy_verdict(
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
    dt_rules = {("R6_code_syntax" if k == "R6_python_syntax" else k): v for k, v in verdict.rules.items()}
    dt_verdict = AutoPageVerdict(
        engine=verdict.engine,
        page_passed=verdict.page_passed,
        unit_passed=verdict.unit_passed,
        unit_total=verdict.unit_total,
        unit_pass_rate=verdict.unit_pass_rate,
        rules=dt_rules,
        metrics=verdict.metrics,
        elements=verdict.elements,
        tests=verdict.tests,
    )
    return _dt_classify_escalation(vlm_txt, candidate_md, dt_verdict, book=book, page=page, target_lang="python")


def run_two_stage_page(
    vlm_client: Any,
    image_path: Path,
    ocr_hint_text: str,
    *,
    book: str,
    page: int,
    style: str = "strict",
    gold_text: str = "",
    gold_codes: list[str] | None = None,
    allow_self_correct: bool = True,
    allow_escalation: bool = True,
    stage1_thinking_budget: int = 4096,
    stage2_thinking_budget: int = 1024,
) -> TwoStagePageResult:
    """Stage 1-B(.vlm.txt) -> Stage 2(.md) 2단 VLM 파이프라인을 실행한다 (`doctree` 위임)."""
    opts = TwoStagePageOptions(
        book=book,
        page=page,
        style=style,
        target_lang="python",
        gold_text=gold_text,
        gold_codes=tuple(gold_codes or ()),
        allow_self_correct=allow_self_correct,
        allow_escalation=allow_escalation,
        stage1_thinking_budget=stage1_thinking_budget,
        stage2_thinking_budget=stage2_thinking_budget,
    )
    res = _dt_run_two_stage_page(_VlmClientAdapter(vlm_client), image_path, ocr_hint_text, options=opts)
    res.stage1_verdict = _normalize_legacy_verdict(res.stage1_verdict)
    res.stage2_verdict = _normalize_legacy_verdict(res.stage2_verdict)
    return res
