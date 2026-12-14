# ---
# title: handcrafted.metrics.document
# description: 마크다운·OCR 문서의 코드·표·수식·도해 요소 분해 모듈(충돌 회피 인라인코드 센티넬)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 benchmark.py의 split_parts는 고정 센티넬 '@@INLINECODE0@@'를 사용해
#   본문에 해당 리터럴 문자열이 포함된 경우 원문이 인라인 코드로 오염되는 센티넬 충돌(EC-29)이 발생했고,
#   _FENCE_RE의 미닫힘 백틱 이차 역추적(CWE-1333 ReDoS), 형제 모듈 비공개 심볼(_dedent, _TABLE_SEP_RE) 교차 임포트 및
#   높은 순환 복잡도(CC=13~15)가 남아 있었다.
#   참고: 조영호 『오브젝트』(캡슐화 · 정보은닉), 닐 포드 『Building Evolutionary Architectures』(FF-03 CC ≤ 12),
#   스티브 맥코넬 『Code Complete 2』 §12(센티넬 안전성), 마틴 파울러 『리팩터링 2판』(Extract Function),
#   톰 롱 『굳코드 배드코드』 §6, MITRE CWE-1333, OWASP ASVS v5.0.
# [동작] 선형 O(N) 스캐너로 코드펜스를 추출하고, 본문에 존재하지 않는 고유 접두사를 동적 생성해 인라인 코드를 마스킹한 뒤
#   표·수식·도해·휴리스틱 코드를 순서대로 분해해 Parts 객체로 반환한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(센티넬 충돌 EC-29 · 피트니스)로 검증한다.
# [한계] 중첩 백틱 펜스(4개 이상)는 기본 3백틱 펜스 규칙과 호환되는 일반 VLM 출력을 대상으로 한다.

"""마크다운/OCR 문서 요소 분해(`Parts`, `split_parts`) 도메인 모듈."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from handcrafted.metrics.code import dedent_lines
from handcrafted.metrics.table import is_markdown_table_separator, parse_markdown_table
from handcrafted.metrics.text import norm_text

_FENCE_LANG_RE = re.compile(r"[\w+-]*")
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_MATH_BLOCK_RE = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
_MATH_INLINE_RE = re.compile(r"(?<![\\$\w])\$(?!\$|\s)([^$\n]+?)(?<!\\|\s)\$(?!\$|\d)")
_CODE_START = ("def ", "class ", "import ", "from ", ">>> ", "for ", "while ", "if ", "print(", "return ")
_PYTHON_LANGS = ("", "python", "py", "python3", "py3", "ipython", "pycon", "default")
_NON_PYTHON_LANGS = (
    "bash",
    "sh",
    "zsh",
    "shell",
    "console",
    "sql",
    "json",
    "yaml",
    "yml",
    "toml",
    "xml",
    "html",
    "css",
    "js",
    "javascript",
    "ts",
    "c",
    "cpp",
    "java",
    "rust",
    "go",
    "r",
    "text",
    "txt",
    "output",
    "csv",
    "dockerfile",
    "makefile",
)


@dataclass
class Parts:
    text: str = ""
    code: list[str] = field(default_factory=list)
    other_code: list[tuple[str, str]] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    formulas: list[str] = field(default_factory=list)
    figures: list[str] = field(default_factory=list)
    raw: str = ""


def _is_heuristic_code_line(line: str, stripped: str, *, in_code_block: bool) -> bool:
    if not stripped:
        return False
    if stripped.startswith(_CODE_START):
        return True
    if in_code_block and (
        line.startswith(("    ", "\t"))
        or stripped in ("else:", "try:", "finally:")
        or stripped.startswith(("elif ", "except"))
    ):
        return True
    return re.match(r"^[A-Za-z_][\w.\[\]]*\s*=\s*\S", stripped) is not None and not re.search(r"[가-힣]{3,}", stripped)


def _flush_heuristic_block(
    current_code: list[str],
    code_blocks: list[list[str]],
    remaining_lines: list[str],
) -> None:
    if len(current_code) >= 2:
        code_blocks.append(current_code)
    elif current_code:
        remaining_lines.extend(current_code)


def _heuristic_code(text: str) -> tuple[list[str], str]:
    """펜스가 없는 OCR 텍스트에서 들여쓰기/키워드 기반으로 코드 줄 묶음을 찾는다."""
    code_blocks: list[list[str]] = []
    remaining_lines: list[str] = []
    current_code: list[str] = []
    for line in text.splitlines():
        if _is_heuristic_code_line(line, line.strip(), in_code_block=bool(current_code)):
            current_code.append(line)
        else:
            _flush_heuristic_block(current_code, code_blocks, remaining_lines)
            current_code = []
            remaining_lines.append(line)
    _flush_heuristic_block(current_code, code_blocks, remaining_lines)
    return ["\n".join(dedent_lines(block)) for block in code_blocks], "\n".join(remaining_lines)


def _has_non_python_markers(non_empty: list[str]) -> bool:
    shell_prefixes = ("$ ", "#! /bin/sh", "#!/bin/bash", "pip install", "conda install", "apt-get")
    for line in non_empty:
        if line.startswith(shell_prefixes) or " <- " in line or re.match(r"^for\s+\w+\s+from\b", line, re.IGNORECASE):
            return True
    return False


def _looks_like_python(content: str) -> bool:
    non_empty = [line.strip() for line in content.splitlines() if line.strip()]
    if not non_empty or _has_non_python_markers(non_empty):
        return False
    for line in non_empty:
        if (
            line.startswith(_CODE_START)
            or re.match(r"^In\s*\[\d+\]:", line)
            or re.match(r"^[A-Za-z_][\w.\[\]]*\s*=\s*\S", line)
        ):
            return True
    return False


def _extract_tables_from_body(body: str, parts: Parts) -> str:
    non_table_lines: list[str] = []
    lines = body.splitlines()
    line_idx = 0
    while line_idx < len(lines):
        if line_idx + 1 < len(lines) and "|" in lines[line_idx] and is_markdown_table_separator(lines[line_idx + 1]):
            table_lines = [lines[line_idx], lines[line_idx + 1]]
            line_idx += 2
            while line_idx < len(lines) and "|" in lines[line_idx] and lines[line_idx].strip():
                table_lines.append(lines[line_idx])
                line_idx += 1
            parts.tables.append(parse_markdown_table(table_lines))
            continue
        non_table_lines.append(lines[line_idx])
        line_idx += 1
    return "\n".join(non_table_lines)


def _unique_sentinel_prefix(body: str) -> str:
    """본문에 절대 나타나지 않는 고유 인라인 코드 마스킹 접두사를 생성한다 (EC-29)."""  # ---- 1
    prefix = "\x00HC_IC_"
    while prefix in body:
        prefix += "X"
    return prefix


def _extract_formulas_safely(body: str, parts: Parts) -> str:
    sentinel_prefix = _unique_sentinel_prefix(body)
    inline_codes: list[str] = []

    def mask_inline(inline_match: re.Match[str]) -> str:
        inline_codes.append(inline_match.group(0))
        return f"{sentinel_prefix}{len(inline_codes) - 1}\x00"

    masked_body = _INLINE_CODE_RE.sub(mask_inline, body)

    def take_math_block(math_match: re.Match[str]) -> str:
        parts.formulas.append(math_match.group(1).strip())
        return " "

    def take_math_inline(math_match: re.Match[str]) -> str:
        formula_body = math_match.group(1).strip()
        if re.search(r"[가-힣]{2,}", formula_body) and "\\" not in formula_body:
            return math_match.group(0)
        parts.formulas.append(formula_body)
        return " "

    formula_start_idx = len(parts.formulas)
    masked_body = _MATH_BLOCK_RE.sub(take_math_block, masked_body)
    masked_body = _MATH_INLINE_RE.sub(take_math_inline, masked_body)
    for code_idx, code_span in enumerate(inline_codes):
        sentinel_token = f"{sentinel_prefix}{code_idx}\x00"
        masked_body = masked_body.replace(sentinel_token, code_span)
        for formula_idx in range(formula_start_idx, len(parts.formulas)):
            parts.formulas[formula_idx] = parts.formulas[formula_idx].replace(sentinel_token, code_span)
    return masked_body


def _record_fenced_block(lang: str, content: str, parts: Parts) -> None:
    if lang in ("figure", "mermaid", "chart", "graph", "graphic"):
        parts.figures.append(content)
    elif lang in _NON_PYTHON_LANGS:
        parts.other_code.append((lang, content))
    elif lang in _PYTHON_LANGS and (lang != "" or _looks_like_python(content)):
        parts.code.append(content)
    else:
        parts.other_code.append((lang or "text", content))


def _extract_fenced_blocks(markdown_text: str, parts: Parts) -> str:
    """선형 O(N) 단일 패스 스캐너로 백틱 펜스 블록을 추출한다 (CWE-1333 ReDoS 방어)."""
    chunks: list[str] = []
    cursor = 0
    text_len = len(markdown_text)
    while cursor < text_len:
        open_idx = markdown_text.find("```", cursor)
        if open_idx < 0:
            chunks.append(markdown_text[cursor:])
            break
        nl_idx = markdown_text.find("\n", open_idx + 3)
        if nl_idx < 0:
            chunks.append(markdown_text[cursor:])
            break
        close_idx = markdown_text.find("```", nl_idx + 1)
        if close_idx < 0:
            chunks.append(markdown_text[cursor:])
            break
        chunks.append(markdown_text[cursor:open_idx])
        lang_match = _FENCE_LANG_RE.match(markdown_text, open_idx + 3, nl_idx)
        lang = lang_match.group(0).lower().strip() if lang_match else ""
        content = markdown_text[nl_idx + 1 : close_idx].rstrip("\n")
        _record_fenced_block(lang, content, parts)
        chunks.append("\n")
        cursor = close_idx + 3
    return "".join(chunks)


def split_parts(markdown_text: str, *, structured: bool = True) -> Parts:
    """마크다운(또는 펜스 없는 OCR 텍스트)을 요소별로 분해한다."""
    parts = Parts(raw=markdown_text)
    body = _extract_fenced_blocks(markdown_text, parts)
    body = _extract_tables_from_body(body, parts)
    body = _extract_formulas_safely(body, parts)
    if not parts.code and not structured:
        parts.code, body = _heuristic_code(body)
    parts.text = norm_text(body)
    return parts


# ======== 노트 ========
# 1 충돌 없는 동적 센티넬 생성
#   설명: 본문에 리터럴 '@@INLINECODE0@@'가 등장해도 인라인 코드 치환으로 원문이 손상되지 않도록 본문에 없는 고유 접두사를 선택한다.
#   관련: scripts/tests/test_advanced_quality.py, 『Code Complete 2』 §12
#   개념: 충돌 회피 센티넬
