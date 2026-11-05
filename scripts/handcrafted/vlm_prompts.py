"""VLM 프롬프트 템플릿 및 1차 전사본 vs OCR 블록 인지형 대조(Block-Typed Risk-Prioritized Disagreement) 추출·출력 파서 모듈.

포함 기능:
    - 1차 단독 전사 프롬프트(`TRANSCRIBE_PROMPT`) 및 방식 A 힌트 접미사(`HINT_STYLES`)
    - 방식 B 2단계 대조형 검수 프롬프트(`VERIFY_PROMPT`), 광학 혼동 감지기(`detect_optical_confusion`) 및 블록 위험도 기반 불일치 정렬(`extract_disagreements`)
    - 프로덕션 1회 국소 핀포인트 자기교정 프롬프트(`SELF_CORRECT_PROMPT`, Reflexion Shinn et al. NeurIPS 2023 / Self-Refine Madaan et al. NeurIPS 2023)
    - 응답 마크다운 외곽 펜스 정리(`strip_outer_fence`) 및 문서 요소 JSON 파싱(`parse_elements`)
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass

from handcrafted.ingest import WATERMARK_RE, is_running_header_or_footer, strip_code_line_numbers

ELEMENT_NAMES = ("text", "code", "formula", "table", "figure", "graphic", "chart", "graph")

# ---------------------------------------------------------------------------
# 프롬프트 템플릿 정의
# ---------------------------------------------------------------------------

TRANSCRIBE_PROMPT = """당신은 IT·데이터과학 전문 서적을 디지털화하는 전사(transcription) 전문가입니다.
주어진 책 페이지 이미지를 GitHub Flavored Markdown 으로 **빠짐없이, 지어내지 말고** 전사하세요.

규칙
1. 글: 본문·제목 계층(#, ##)·캡션·각주를 원문 그대로. 요약·의역 금지. 쪽번호/머리글은 제외.
2. 코드: ```python (또는 해당 언어) 블록, 들여쓰기 4칸 보존. 줄번호 접두어(1:, 02:, 공백 구분 행번호 1 , 2 )와 IPython 프롬프트(In [1]:)는 제거.
   코드 줄 끝의 교재 원문자 콜아웃 기호(❶~❿, ①~⑳)는 반드시 파이썬 주석(`# ❶`)으로 처리하거나 제거하여 구문 오류(SyntaxError)를 방지한다.
   REPL 은 >>> 프롬프트와 출력을 그대로 두되, 일반 스크립트 코드의 실행 결과(DataFrame 표, Series 출력 등)는 ```python 블록 안에 섞지 말고 별도 ```text 블록으로 분리한다. 이미지에 보이는 그대로만 적는다.
   ※ 원서에 R 언어 코드(`<-` 대입, `library()`, `data.frame()`, `ctree()`, `glm()`, `summary()` 등)가 수록된 경우:
   (1) 먼저 원서 이미지에 인쇄된 R 코드와 콘솔 출력을 ```r 블록으로 빠짐없이 그대로 전사하고,
   (2) 바로 아래에 학습자가 파이썬으로 따라 칠 수 있도록 이를 파이썬(`pandas`/`numpy`/`scikit-learn`/`statsmodels`/`scipy`)으로 해석·변환한 실행 가능한 코드를 ```python 블록(첫 줄 주석: `# [Python 변환 코드]`)으로 함께 작성한다.
3. 수식: 인라인 $...$, 블록 $$...$$ (LaTeX). 조건식은 \\begin{cases}...\\end{cases}.
4. 표: 마크다운 표(| a | b |, |---|---|). 병합 셀은 값을 반복해서 채운다. 셀 내부에 작은 표/DataFrame이 중첩된 경우 파이프(|)가 깨지지 않도록 HTML `<table>`로 적는다.
5. 그림·그래픽·차트·그래프: 아래 블록으로 기술한다. 읽을 수 있는 모든 글자(축 이름, 눈금, 범례, 레이블,
   노드 텍스트)를 포함하고, 차트 수치가 읽히면 data 에 표로 적는다.
   ```figure
   type: figure | graphic | chart | graph
   caption: <그림 번호와 캡션>
   x_axis: <이름, 범위/눈금>      (차트/그래프)
   y_axis: <이름, 범위/눈금>      (차트/그래프)
   legend: <범례 항목>
   labels: <그림 속 모든 텍스트>
   data: <읽히는 수치 표 또는 생략>
   description: <구조/추세를 사실대로 1~3문장>
   ```
6. 전자책 워터마크(KYOBO, 주문번호, 날짜 스탬프 등)는 제외.
7. 출력은 전사한 마크다운 본문만. 서두·맺음말·설명 금지. 문서 맨 끝에 짝 없는 여분의 닫는 코드 펜스(```)를 붙이지 말 것."""

HINT_SUFFIX = """

[참고: Apple Vision OCR 1차 결과 — 글자 판독 힌트로만 사용하고, 레이아웃·구조·오탈자는 이미지를 기준으로 바로잡을 것]
{hint}"""

HINT_SUFFIX_NEUTRAL = """

[참고 텍스트]
{hint}"""

HINT_STYLES = {"strict": HINT_SUFFIX, "neutral": HINT_SUFFIX_NEUTRAL}

VERIFY_PROMPT = """당신은 IT·데이터과학 서적 전사(transcription)의 2차 검수 전문가입니다.
아래에는 (1) 페이지 이미지를 보고 작성한 **VLM 1차 전사본(마크다운)** 과,
(2) **VLM 1차 전사본 vs Apple Vision OCR** 사이의 **불일치 구간 목록**이 주어집니다.

검수 규칙
1. 1차 전사본의 마크다운 구조(제목, 코드 블록, 수식, 표, figure 블록)를 기본으로 유지하세요.
2. 불일치 목록의 각 항목마다 **첨부된 페이지 이미지를 직접 눈으로 다시 확인**하여 판정하세요:
   - **교체(VLM 1차 vs OCR)**: 이미지의 실제 글자·숫자·기호·연산자(`=` vs `==`, `+` vs `-`, `:` vs `;`)와 일치하는 쪽을 선택하세요.
     (주의: OCR 은 `0↔8`, `1↔7`, `]↔1`, `:↔;`, 영문 스펠링, 한글 받침 오인식이 흔합니다. 이미지에서 1차 전사본이 맞으면 절대 OCR 오타로 바꾸지 마세요. 또한 흐릿한 글자에서 1차 전사본과 OCR이 둘 다 틀렸을 가능성도 열어두고 반드시 이미지 원본 모양을 최우선 기준으로 삼으세요.)
   - **OCR 에만 있음**: 1차 전사본이 빠뜨린 실제 본문·코드·수식·표 내용이면 이미지에서 확인해 알맞은 위치에 보충하고, 쪽번호·머리글·워터마크·OCR 잔상 노이즈이면 무시하세요.
   - **VLM 1차에만 있음**: 이미지에 실제로 인쇄된 내용(OCR 이 놓친 글자·줄·수식·그림 속 텍스트)이거나 원서 R 코드 아래에 제공된 `# [Python 변환 코드]` 블록이면 그대로 유지하고, 이미지에 없는 환각이면 제거하세요.
3. 출력은 수정이 반영된 **최종 마크다운 본문 전체**만 출력하세요. 서두·맺음말·검수 설명 금지.

[VLM 1차 전사본]
{draft}

[VLM 1차 vs OCR 불일치 구간 ({count}건)]
{disagreements}"""

CLASSIFY_PROMPT = """이 책 페이지 이미지에 포함된 요소를 모두 고르세요.
요소: text(본문 글), code(프로그램 코드/REPL), formula(수학 수식), table(표),
figure(다이어그램·도식·흐름도), graphic(사진·일러스트·아이콘·장식 이미지),
chart(막대·파이·히스토그램·박스플롯 등 범주형 데이터 차트), graph(함수 그래프·선 그래프·산점도 등 좌표축 그래프).
JSON 으로만 답하세요: {"elements": ["text", ...]}"""

SELF_CORRECT_PROMPT = """당신은 IT·데이터과학 서적 전사(transcription)의 최종 품질 교정 전문가입니다.
앞서 생성한 마크다운 전사본이 9대 무인 자동 판정 규칙 중 아래 항목에서 불합격했습니다.
아래의 **정밀 진단 핀포인트(줄/열 위치, 누락 앵커, 역전 쌍, 수식/표 오류 사유)** 와 첨부된 페이지 이미지를 직접 대조하여 불합격 원인을 정확히 국소 교정(Localized Self-Refine)하고, **완전한 최종 마크다운 본문 전체**만 출력하세요.

[불합격한 자동 검증 규칙 및 정밀 진단 사유]
{failed_rules}

[교정 지침 (9대 무인 판정 규칙 R1~R9 매핑)]
1. 디지털 원본 대조(R1)·원본 .py 대조(R2)·고신뢰 앵커 보존(R3) 실패 시: 진단 메시지에 나열된 누락 앵커(수치, 영문 식별자, 한글 전문용어)를 이미지에서 찾아 해당 문단/코드/표에 빠짐없이 보충하세요.
2. 위→아래 읽기 순서(R4) 실패 시: 진단 메시지에 표시된 역전 토큰 쌍을 확인하여 페이지 상단에서 하단 순서(다단은 좌→우 단 순서)대로 본문과 코드를 재배치하세요.
3. 워터마크 제거 및 반복 루프 부재(R5) 실패 시: 전자책 워터마크(KYOBO, 주문번호, 날짜 등) 잔재를 모두 제거하고 비정상 반복 구절을 정리하세요.
4. 파이썬 코드 문법(R6) 실패 시: 진단된 SyntaxError 위치(`L줄:C열`) 또는 호모글리프/속성 오타(`0↔8`, `1↔l`, `-` vs `=`)를 이미지 원본과 대조해 정확히 바로잡으세요. 원서가 R 코드인 경우 원문은 ```r 블록에 보존하고 바로 아래 ```python 블록(`# [Python 변환 코드]`)이 유효한 파이썬 문법(`ast.parse`)을 통과하도록 작성하세요. (절대 코드 블록을 삭제하거나 누락하지 마세요.)
5. 표 열 정렬 무결성(R7)·수식 LaTeX 무결성(R8)·도해 스키마(R9) 실패 시: 마크다운 표의 모든 행이 동일한 열 개수를 갖도록 맞추고, `$`/`$$` 및 `\\begin{{...}}...\\end{{...}}` 중첩 짝과 행렬 열(`&`) 개수, `figure` 블록 필수 필드(`type:`, `description:`, `labels:`/`caption:`/`data:`)를 수정하세요. (절대 표·수식·도해 블록을 임의로 삭제하지 마세요.)
6. 이미 합격한 다른 블록은 훼손하지 말고, 서두·맺음말·설명 없이 수정된 마크다운 본문만 출력하세요.

[이전 전사본]
{draft}"""


# ---------------------------------------------------------------------------
# 방식 B 대조형 불일치(Disagreement) 구간 추출 · 광학 혼동 감지 · 블록 우선순위 정렬
# ---------------------------------------------------------------------------


@dataclass
class Disagreement:
    """VLM 1차 전사본과 광학 OCR 결과 사이의 단일 토큰 구간 불일치 정보."""

    kind: str  # replace | ocr_only | vlm_only
    vlm_span: str
    ocr_span: str
    vlm_context: str
    ocr_context: str
    block_type: str = "prose"
    priority_score: float = 0.0
    confusion_hint: str = ""


_FENCE_LINE = re.compile(r"^\s*```[^\n`]*$")
_TABLE_SEP = re.compile(r"^\s*\|[\s:|-]+\|\s*$")
_FIG_LITERAL_FIELD = re.compile(r"^\s*(?:caption|labels|x_axis|y_axis|legend|data)\s*:\s*(.*)$", re.IGNORECASE)
_FIG_SKIP_FIELD = re.compile(r"^\s*(?:type|summary|description|유형|설명)\s*:", re.IGNORECASE)
_MD_LINE_PREFIX = re.compile(r"^\s*(?:#{1,6}\s+|[-*+]\s+)")
_LATEX_CMD_RE = re.compile(
    r"\\(?:begin|end)\{[^}]+\}|\\(?:left|right|text|mathrm|mathbf|mathit|frac|sqrt|sum|prod|int|cdot|times)\b"
)
_TOKEN_RE = re.compile(r"\d+(?:\.\d+)*|[A-Za-z_][A-Za-z0-9_]*|[가-힣]+|[=()\[\]{}:;,.<>+\-*/%&|^~!=?'\"\\]+")
_MEANINGFUL_SYMBOL_RE = re.compile(r"[=+\-*/<>!&|^%~:;()\[\]{},.]")

_BLOCK_RISK_WEIGHTS = {
    "code": 3.5,
    "formula": 3.0,
    "table": 2.5,
    "figure": 2.0,
    "prose": 1.0,
}


def detect_optical_confusion(v_span: str, o_span: str) -> str:
    """VLM 스팬과 OCR 스팬 간의 전형적인 광학 문자 인식(OCR) 혼동 패턴을 식별한다."""
    vlm_token = v_span.strip()
    ocr_token = o_span.strip()
    if not vlm_token or not ocr_token or vlm_token == ocr_token:
        return ""
    if re.fullmatch(r"\d+(?:\.\d+)?", vlm_token) and re.fullmatch(r"\d+(?:\.\d+)?", ocr_token):
        return "숫자 광학 혼동 주의 (0↔8, 1↔7, 5↔6)"
    if (
        (vlm_token in ("]", ")", "[", "(", ":", ";", "=", "-") or ocr_token in ("]", ")", "[", "(", ":", ";", "=", "-"))
        and len(vlm_token) <= 2
        and len(ocr_token) <= 2
    ):
        return "코드 기호/연산자 혼동 주의 (]↔1, :↔;, =↔-)"
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", vlm_token) and re.fullmatch(r"[A-Za-z0-9_]+", ocr_token):
        normalized_vlm_homoglyph = vlm_token.lower().replace("m", "rn")
        normalized_ocr_homoglyph = ocr_token.lower().replace("m", "rn")
        if normalized_vlm_homoglyph == normalized_ocr_homoglyph or vlm_token.replace("l", "1") == ocr_token.replace(
            "l", "1"
        ):
            return "영문 호모글리프 혼동 주의 (m↔rn, l↔1, o↔0)"
        if abs(len(vlm_token) - len(ocr_token)) <= 1:
            return "영문 식별자 철자 혼동"
    if (
        re.fullmatch(r"[가-힣]+", vlm_token)
        and re.fullmatch(r"[가-힣]+", ocr_token)
        and len(vlm_token) == len(ocr_token)
    ):
        char_diff_count = sum(
            1 for vlm_char, ocr_char in zip(vlm_token, ocr_token, strict=True) if vlm_char != ocr_char
        )
        if char_diff_count == 1:
            return "한글 단일 음절(받침/모음) 광학 혼동 주의"
    return ""


def _strip_md_for_diff(md: str) -> str:
    """마크다운 장식 기호(#, ```, 표 구분선, figure 합성 설명문, R->Python 변환 블록 등)를 걷어내고 원문 대조용 텍스트만 남긴다."""
    return "\n".join(stripped_line for _, stripped_line in _iter_stripped_md_lines_with_type(md))


def _iter_stripped_md_lines_with_type(md: str) -> list[tuple[str, str]]:
    """원문 대조용 텍스트 줄과 해당 줄의 의미 블록 유형(code/formula/table/figure/prose)을 함께 추출한다."""
    typed_lines: list[tuple[str, str]] = []
    in_code_fence = False
    in_figure_block = False
    in_python_translation = False
    is_first_fence_line = False
    keep_figure_multiline = False
    in_math_block = False

    for raw_line in md.splitlines():
        if _FENCE_LINE.match(raw_line):
            fence_tag = raw_line.strip()[3:].strip().lower()
            if not in_code_fence:
                in_code_fence = True
                in_figure_block = fence_tag in ("figure", "mermaid")
                in_python_translation = False
                is_first_fence_line = True
                keep_figure_multiline = False
            else:
                in_code_fence = False
                in_figure_block = False
                in_python_translation = False
                is_first_fence_line = False
                keep_figure_multiline = False
            continue
        if in_figure_block:
            if _FIG_SKIP_FIELD.match(raw_line):
                keep_figure_multiline = False
                continue
            literal_match = _FIG_LITERAL_FIELD.match(raw_line)
            if literal_match:
                field_value = literal_match.group(1).strip()
                keep_figure_multiline = True
                if (
                    field_value
                    and field_value.lower() not in ("생략", "없음", "none", "-", "n/a")
                    and not field_value.startswith("<")
                ):
                    typed_lines.append(("figure", field_value))
                continue
            if keep_figure_multiline and raw_line.startswith(("  ", "\t", "- ")):
                list_item_text = re.sub(r"^\s*[-*]\s*", "", raw_line).strip()
                if list_item_text and list_item_text.lower() not in ("생략", "없음", "none", "-"):
                    typed_lines.append(("figure", list_item_text))
            continue
        if in_code_fence:
            if is_first_fence_line and raw_line.strip():
                is_first_fence_line = False
                if re.match(r"^#\s*\[?(?:Python|파이썬|R\s*->\s*Python)\s*변환", raw_line.strip(), re.IGNORECASE):
                    in_python_translation = True
            if in_python_translation:
                continue
            typed_lines.append(("code", strip_code_line_numbers(raw_line)))
            continue
        if _TABLE_SEP.match(raw_line):
            continue
        stripped_raw_line = raw_line.strip()
        is_table_row = stripped_raw_line.startswith("|") and stripped_raw_line.endswith("|")
        if "$$" in raw_line:
            in_math_block = not in_math_block
        if is_table_row:
            block_type = "table"
        elif in_math_block or "$" in raw_line:
            block_type = "formula"
        else:
            block_type = "prose"
        stripped_line = _MD_LINE_PREFIX.sub("", raw_line)
        stripped_line = _LATEX_CMD_RE.sub(" ", stripped_line)
        stripped_line = stripped_line.replace("$$", " ").replace("$", " ")
        stripped_line = stripped_line.replace("`", "")
        stripped_line = re.sub(r"(?<!\w)(\*\*|__)(?!\w)", "", stripped_line)
        stripped_line = stripped_line.replace("|", " ")
        typed_lines.append((block_type, stripped_line))
    return typed_lines


def _normalize_ocr_for_diff(ocr_txt: str) -> str:
    """OCR 텍스트에서 워터마크·상하단 러닝 헤더/쪽번호·코드 줄번호 접두어를 제거해 VLM 1차 전사본과 전처리 대칭을 맞춘다."""
    watermark_free_text = WATERMARK_RE.sub("", ocr_txt)
    raw_lines = watermark_free_text.splitlines()
    total_lines = len(raw_lines)
    kept_lines = [
        strip_code_line_numbers(raw_line)
        for line_index, raw_line in enumerate(raw_lines)
        if not is_running_header_or_footer(raw_line, line_index, total_lines) and not WATERMARK_RE.search(raw_line)
    ]
    return "\n".join(kept_lines)


def _tokenize_for_diff(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def _tokenize_md_with_block_types(md: str) -> tuple[list[str], list[str]]:
    tokens: list[str] = []
    block_types: list[str] = []
    for block_type, stripped_line in _iter_stripped_md_lines_with_type(md):
        line_tokens = _TOKEN_RE.findall(stripped_line)
        tokens.extend(line_tokens)
        block_types.extend([block_type] * len(line_tokens))
    return tokens, block_types


def _score_disagreement(disagreement: Disagreement) -> float:
    """블록 위험도 가중치(code > formula > table > figure > prose)와 광학 혼동 여부를 결합해 불일치 우선순위 점수를 계산한다."""
    priority_weight = _BLOCK_RISK_WEIGHTS.get(disagreement.block_type, 1.0)
    combined_spans = f"{disagreement.vlm_span} {disagreement.ocr_span}"
    if re.search(r"\d", combined_spans):
        priority_weight += 1.2
    if _MEANINGFUL_SYMBOL_RE.search(combined_spans):
        priority_weight += 1.0
    if disagreement.confusion_hint:
        priority_weight += 1.5
    return round(priority_weight, 3)


def extract_disagreements(vlm_md: str, ocr_txt: str, max_items: int = 30) -> list[Disagreement]:
    """VLM 1차 마크다운과 OCR 텍스트를 토큰 단위로 정렬해 블록 위험도 우선순위에 따라 핵심 불일치 구간을 추출한다."""
    draft_tokens, draft_block_types = _tokenize_md_with_block_types(vlm_md)
    ocr_tokens = _tokenize_for_diff(_normalize_ocr_for_diff(ocr_txt))
    if not draft_tokens and not ocr_tokens:
        return []

    matcher = difflib.SequenceMatcher(None, draft_tokens, ocr_tokens, autojunk=False)
    disagreements_by_kind: dict[str, list[tuple[int, Disagreement]]] = {
        "replace": [],
        "ocr_only": [],
        "vlm_only": [],
    }
    context_window = 3

    for document_order, (opcode, a_start, a_end, b_start, b_end) in enumerate(matcher.get_opcodes()):
        if opcode == "equal":
            continue
        vlm_span = " ".join(draft_tokens[a_start:a_end])
        ocr_span = " ".join(ocr_tokens[b_start:b_end])
        combined_span_text = vlm_span + ocr_span
        has_alphanumeric = bool(re.search(r"[0-9A-Za-z가-힣]", combined_span_text))
        has_operator_difference = opcode == "replace" and bool(_MEANINGFUL_SYMBOL_RE.search(combined_span_text))
        if not (has_alphanumeric or has_operator_difference):
            continue
        vlm_context = " ".join(
            draft_tokens[max(0, a_start - context_window) : min(len(draft_tokens), a_end + context_window)]
        )
        ocr_context = " ".join(
            ocr_tokens[max(0, b_start - context_window) : min(len(ocr_tokens), b_end + context_window)]
        )
        block_type = draft_block_types[min(a_start, len(draft_block_types) - 1)] if draft_block_types else "prose"
        if opcode == "replace":
            if vlm_span.replace(" ", "") == ocr_span.replace(" ", "") and (
                re.findall(r"[A-Za-z0-9_가-힣]+", vlm_span) == re.findall(r"[A-Za-z0-9_가-힣]+", ocr_span)
            ):
                continue
            confusion_hint = detect_optical_confusion(vlm_span, ocr_span)
            disagreement = Disagreement(
                "replace",
                vlm_span[:120],
                ocr_span[:120],
                vlm_context[:180],
                ocr_context[:180],
                block_type=block_type,
                confusion_hint=confusion_hint,
            )
            disagreement.priority_score = _score_disagreement(disagreement)
            disagreements_by_kind["replace"].append((document_order, disagreement))
        elif opcode == "insert":
            disagreement = Disagreement(
                "ocr_only",
                "",
                ocr_span[:120],
                vlm_context[:180],
                ocr_context[:180],
                block_type=block_type,
            )
            disagreement.priority_score = _score_disagreement(disagreement)
            disagreements_by_kind["ocr_only"].append((document_order, disagreement))
        elif opcode == "delete":
            disagreement = Disagreement(
                "vlm_only",
                vlm_span[:120],
                "",
                vlm_context[:180],
                ocr_context[:180],
                block_type=block_type,
            )
            disagreement.priority_score = _score_disagreement(disagreement)
            disagreements_by_kind["vlm_only"].append((document_order, disagreement))

    # 각 종류 내부에서 위험도(priority_score)가 높은 항목을 우선 선발하되, 최종 프롬프트에는 문서 등장 순서(document_order)대로 정렬
    for kind_name in disagreements_by_kind:
        disagreements_by_kind[kind_name].sort(key=lambda item: (-item[1].priority_score, item[0]))

    replace_quota = max(1, int(max_items * 0.6))
    ocr_only_quota = max(1, int(max_items * 0.2))
    vlm_only_quota = max(1, max_items - replace_quota - ocr_only_quota)

    selected: list[tuple[int, Disagreement]] = []
    selected.extend(disagreements_by_kind["replace"][:replace_quota])
    selected.extend(disagreements_by_kind["ocr_only"][:ocr_only_quota])
    selected.extend(disagreements_by_kind["vlm_only"][:vlm_only_quota])

    if len(selected) < max_items:
        used_orders = {document_order for document_order, _ in selected}
        leftovers = [
            item
            for kind_key in ("replace", "ocr_only", "vlm_only")
            for item in disagreements_by_kind[kind_key]
            if item[0] not in used_orders
        ]
        leftovers.sort(key=lambda item: (-item[1].priority_score, item[0]))
        selected.extend(leftovers[: max_items - len(selected)])

    selected.sort(key=lambda entry: entry[0])
    return [disagreement for _, disagreement in selected[:max_items]]


def format_disagreements(diffs: list[Disagreement]) -> str:
    """불일치 구간 목록을 2차 검수 프롬프트용 번호 매김 텍스트(블록 유형 및 광학 혼동 힌트 포함)로 포맷팅한다."""
    formatted_lines: list[str] = []
    for item_number, disagreement in enumerate(diffs, 1):
        block_tag = (
            f"[{disagreement.block_type}]" if disagreement.block_type and disagreement.block_type != "prose" else ""
        )
        hint_suffix = f" ※{disagreement.confusion_hint}" if disagreement.confusion_hint else ""
        if disagreement.kind == "replace":
            formatted_lines.append(
                f'{item_number}. [교체]{block_tag} VLM 1차: "{disagreement.vlm_span}" (문맥: ...{disagreement.vlm_context}...)  <->  '
                f'OCR: "{disagreement.ocr_span}" (문맥: ...{disagreement.ocr_context}...){hint_suffix}'
            )
        elif disagreement.kind == "ocr_only":
            formatted_lines.append(
                f'{item_number}. [OCR에만 있음]{block_tag} OCR: "{disagreement.ocr_span}" (문맥: ...{disagreement.ocr_context}...)  <->  '
                f"(VLM 1차 주변: ...{disagreement.vlm_context}...)"
            )
        else:
            formatted_lines.append(
                f'{item_number}. [VLM 1차에만 있음]{block_tag} VLM 1차: "{disagreement.vlm_span}" (문맥: ...{disagreement.vlm_context}...)  <->  '
                f"(OCR 주변: ...{disagreement.ocr_context}...)"
            )
    return "\n".join(formatted_lines)


# ---------------------------------------------------------------------------
# 응답 텍스트 정제 및 파싱
# ---------------------------------------------------------------------------


def strip_outer_fence(text: str) -> str:
    """모델이 응답 전체를 ```markdown ... ``` 로 감싼 경우 바깥 펜스를 벗기고, 문서 말미의 짝 없는 잉여 ``` 줄을 제거한다."""
    fence_match = re.fullmatch(r"\s*```(?:markdown|md)\s*\n(.*)\n```\s*", text, re.DOTALL | re.IGNORECASE)
    if fence_match:
        inner_markdown = fence_match.group(1)
        has_open_inner_fence = False
        valid_unwrap = True
        for raw_line in inner_markdown.splitlines():
            if re.match(r"^\s*```", raw_line):
                stripped_line = raw_line.strip()
                if not has_open_inner_fence and stripped_line != "```":
                    has_open_inner_fence = True
                elif has_open_inner_fence and stripped_line == "```":
                    has_open_inner_fence = False
                elif not has_open_inner_fence and stripped_line == "```":
                    valid_unwrap = False
                    break
        if valid_unwrap:
            text = inner_markdown

    fence_lines = re.findall(r"^\s*```", text, re.MULTILINE)
    if len(fence_lines) >= 3 and (len(fence_lines) % 2) == 1:
        stripped_text = text.rstrip()
        if re.search(r"\n\s*```$", stripped_text):
            return re.sub(r"\n\s*```$", "", stripped_text)
    return text


def parse_elements(text: str) -> list[str]:
    """요소 분류(classify) JSON 응답에서 유효한 8대 요소 목록을 파싱한다."""
    json_match = re.search(r"\{.*\}", text, re.DOTALL)
    try:
        parsed_json = json.loads(json_match.group(0) if json_match else text)
        raw_elements = parsed_json.get("elements", []) if isinstance(parsed_json, dict) else parsed_json
    except (json.JSONDecodeError, AttributeError):
        raw_elements = re.findall(r"[a-z]+", text.lower())
    return sorted({str(element).strip().lower() for element in raw_elements} & set(ELEMENT_NAMES))
