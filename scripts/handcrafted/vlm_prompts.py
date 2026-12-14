# ---
# title: handcrafted.vlm_prompts
# description: VLM 전사 프롬프트 및 OCR 불일치 구간 추출 공개 어댑터
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-22'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 copyrisk.py와 테스트가 비공개 _strip_md_for_diff를 교차 접근했고 매개변수 md가 2글자 축약어였다(#18).
#   참고: 조영호 『오브젝트』(캡슐화), 스티브 맥코넬 『Code Complete 2』 §11.6.
# [동작] doctree.pipeline.vlm_prompts의 프롬프트와 불일치 추출 함수를 재노출하고 공개 strip_markdown_for_diff를 제공한다.
# [확인] scripts/tests/test_handcrafted.py 및 test_scenarios.py로 검증한다.
# [한계] 하위 호환을 위해 _strip_md_for_diff 및 _tokenize_for_diff 별칭을 유지한다.

"""VLM 전사 프롬프트 및 OCR 불일치 구간 추출 (`doctree.pipeline.vlm_prompts` 위임)."""

from __future__ import annotations

from handcrafted.adapters.doctree_adapter import load_vlm_prompts

_VLM_PROMPTS = load_vlm_prompts()
_TOKEN_RE = _VLM_PROMPTS._TOKEN_RE
CLASSIFY_PROMPT = _VLM_PROMPTS.CLASSIFY_PROMPT
ELEMENT_NAMES = _VLM_PROMPTS.ELEMENT_NAMES
HINT_STYLES = _VLM_PROMPTS.HINT_STYLES
HINT_SUFFIX = _VLM_PROMPTS.HINT_SUFFIX
HINT_SUFFIX_NEUTRAL = _VLM_PROMPTS.HINT_SUFFIX_NEUTRAL
SELF_CORRECT_PROMPT = _VLM_PROMPTS.SELF_CORRECT_PROMPT
STAGE1B_ESCALATION_PROMPT = _VLM_PROMPTS.STAGE1B_ESCALATION_PROMPT
STAGE1B_SELF_CORRECT_PROMPT = _VLM_PROMPTS.STAGE1B_SELF_CORRECT_PROMPT
STAGE1B_TRANSCRIBE_PROMPT = _VLM_PROMPTS.STAGE1B_TRANSCRIBE_PROMPT
STAGE2_SELF_CORRECT_PROMPT = _VLM_PROMPTS.STAGE2_SELF_CORRECT_PROMPT
STAGE2_STRUCTURE_TEXT_PROMPT = _VLM_PROMPTS.STAGE2_STRUCTURE_TEXT_PROMPT
STAGE2_VISUAL_SUPPLEMENT_NOTE = _VLM_PROMPTS.STAGE2_VISUAL_SUPPLEMENT_NOTE
TRANSCRIBE_PROMPT = _VLM_PROMPTS.TRANSCRIBE_PROMPT
VERIFY_PROMPT = _VLM_PROMPTS.VERIFY_PROMPT
Disagreement = _VLM_PROMPTS.Disagreement
_MdStripState = _VLM_PROMPTS._MdStripState
_process_strip_line = _VLM_PROMPTS._process_strip_line
detect_optical_confusion = _VLM_PROMPTS.detect_optical_confusion
extract_disagreements = _VLM_PROMPTS.extract_disagreements
format_disagreements = _VLM_PROMPTS.format_disagreements
parse_elements = _VLM_PROMPTS.parse_elements
strip_outer_fence = _VLM_PROMPTS.strip_outer_fence


def strip_markdown_for_diff(markdown_text: str) -> str:
    """마크다운 서식 및 합성 figure/R→Python 블록을 제거해 diff 비교용 평문을 추출한다."""
    state = _MdStripState()
    for raw_line in markdown_text.splitlines():
        _process_strip_line(raw_line, state)
    return "\n".join(line_text for _, line_text in state.typed_lines)


def tokenize_for_diff(text: str) -> list[str]:
    """diff 정렬용 토큰 목록을 추출한다."""
    return _TOKEN_RE.findall(text)


_strip_md_for_diff = strip_markdown_for_diff
_tokenize_for_diff = tokenize_for_diff

__all__ = [
    "CLASSIFY_PROMPT",
    "ELEMENT_NAMES",
    "HINT_STYLES",
    "HINT_SUFFIX",
    "HINT_SUFFIX_NEUTRAL",
    "SELF_CORRECT_PROMPT",
    "STAGE1B_ESCALATION_PROMPT",
    "STAGE1B_SELF_CORRECT_PROMPT",
    "STAGE1B_TRANSCRIBE_PROMPT",
    "STAGE2_SELF_CORRECT_PROMPT",
    "STAGE2_STRUCTURE_TEXT_PROMPT",
    "STAGE2_VISUAL_SUPPLEMENT_NOTE",
    "TRANSCRIBE_PROMPT",
    "VERIFY_PROMPT",
    "Disagreement",
    "_strip_md_for_diff",
    "_tokenize_for_diff",
    "detect_optical_confusion",
    "extract_disagreements",
    "format_disagreements",
    "parse_elements",
    "strip_markdown_for_diff",
    "strip_outer_fence",
    "tokenize_for_diff",
]
