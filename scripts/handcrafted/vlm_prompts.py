"""VLM 전사 프롬프트 및 OCR 불일치 구간 추출 (`doctree.pipeline.vlm_prompts` 위임)."""

from __future__ import annotations

from doctree.pipeline.vlm_prompts import (  # noqa: F401
    _TOKEN_RE,
    CLASSIFY_PROMPT,
    ELEMENT_NAMES,
    HINT_STYLES,
    HINT_SUFFIX,
    HINT_SUFFIX_NEUTRAL,
    SELF_CORRECT_PROMPT,
    STAGE1B_ESCALATION_PROMPT,
    STAGE1B_SELF_CORRECT_PROMPT,
    STAGE1B_TRANSCRIBE_PROMPT,
    STAGE2_SELF_CORRECT_PROMPT,
    STAGE2_STRUCTURE_TEXT_PROMPT,
    STAGE2_VISUAL_SUPPLEMENT_NOTE,
    TRANSCRIBE_PROMPT,
    VERIFY_PROMPT,
    Disagreement,
    _MdStripState,
    _process_strip_line,
    detect_optical_confusion,
    extract_disagreements,
    format_disagreements,
    parse_elements,
    strip_outer_fence,
)


def _strip_md_for_diff(md: str) -> str:
    state = _MdStripState()
    for raw_line in md.splitlines():
        _process_strip_line(raw_line, state)
    return "\n".join(line_text for _, line_text in state.typed_lines)


def _tokenize_for_diff(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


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
    "strip_outer_fence",
]
