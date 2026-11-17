"""2단 분리 VLM 전처리 정본(.vlm.txt) + 문서 구조화(.md) + 선택적 이미지 참조 감사(visual_consult_log) + 역추적(Escalation) 엔진.

파이프라인 직교 분리 계약:
    1. Stage 1-A (`page_NNNN.ocr.txt`) : Apple Vision / PDFKit 원시 광학 OCR 텍스트 힌트
    2. Stage 1-B (`page_NNNN.vlm.txt`) : 마크다운·번역코드 없는 무서식 무손실 원문 정본 (Gate 1: R1~R5 지각 검증)
    3. Stage 2   (`page_NNNN.md`)      : 원문 글자 불변(Lexical Diff) 계약 아래 마크다운 구조만 조립
                                         - 일반 페이지: 이미지 없이 `.vlm.txt` 텍스트만으로 조립 (Zero-Vision)
                                         - 도해/병합표/다줄행렬 감지 페이지: 선택적 이미지 보조 참조 + `visual_consult_log` 기록
                                         - Gate 2 (Lexical Diff + R6~R9): 구문 경계 오류는 Stage 2 교정,
                                           `.vlm.txt` 원문 기호·들여쓰기 오독 판명 시 Stage 1-B로 1회 비전 역추적(Escalation)
"""

from __future__ import annotations

import datetime as _dt
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from handcrafted import benchmark, ingest
from handcrafted.verify_rules import AutoPageVerdict, UnitTest, auto_verify_page
from handcrafted.vlm import HINT_STYLES, Vlm, strip_outer_fence

KST = _dt.timezone(_dt.timedelta(hours=9))

# ---------------------------------------------------------------------------
# Stage 1-B & Stage 2 전용 프롬프트 템플릿
# ---------------------------------------------------------------------------

STAGE1B_TRANSCRIBE_PROMPT = """당신은 IT·수학·데이터과학 서적의 **1단계 순수 원문 전사(Lexical Ground Truth)** 전문가입니다.
주어진 페이지 이미지를 읽고, 마크다운 꾸밈 기호 없이 **인쇄된 글자·숫자·기호·들여쓰기만 100% 빠짐없이 평문(.txt)** 으로 전사하세요.

절대 규칙
1. 마크다운 서식 금지: `#` 제목 기호, ``` 코드펜스, `|---|` 표 구분선, `**` 굵게, HTML 태그(`<sup>`, `<table>`, `<br>`), YAML 스키마(`type:`, `description:`)를 절대 쓰지 마세요.
2. 지어내기·번역 금지: 요약·의역·생략을 절대 하지 마세요. 원서에 R 코드나 의사코드가 있더라도 인쇄된 원문만 그대로 적고, 원서에 없는 파이썬 변환 코드(`# [Python 변환 코드]` 등)나 설명문을 절대 추가하지 마세요.
3. 코드 줄: 인쇄된 들여쓰기(4칸 공백)와 연산자(`=` vs `==`, `:` vs `;`, `]` vs `1`)를 정확히 보존하세요. 인쇄된 줄번호 접두어(`1:`, `02:`)와 `In [1]:` 프롬프트는 제거하고, 코드 줄 끝의 원문자 콜아웃(`❶`~`❿`, `①`~`⑳`)은 `# ❶` 주석으로 적으세요. `>>>` REPL 프롬프트와 실행 출력은 인쇄된 그대로 적으세요.
4. 표: 마크다운 파이프(`|`) 대신 각 행을 한 줄로 적고, 셀과 셀 사이를 탭 문자(`\\t`) 하나로 구분하세요.
5. 수식: 분수·첨자·적분·행렬처럼 2차원 구조가 있는 수식은 `$`나 `$$` 래퍼 없이 `\\frac{a}{b}`, `x_i^2`, `\\sum_{i=1}^{n}`, `\\begin{cases}...\\end{cases}` 형태의 최소 수식 기호로 구조만 보존해 적으세요.
6. 그림·차트·그래프·도해·스크린샷·일러스트: 캡션 유무와 관계없이 시각 영역마다 반드시 `[그림]` 표지 줄로 시작하세요. 캡션이 인쇄되어 있으면 `[그림] <인쇄된 캡션 그대로>`, 없으면 `[그림]`만 적습니다. 다음 줄부터 그림 내부에서 실제로 읽히는 모든 글자(축 이름, 눈금 수치, 범례, 노드 라벨, 화면 속 글자, 화살표 연결 `A -> B`)만 한 줄씩 있는 그대로 나열하고, 그림 영역이 끝나면 빈 줄 하나를 두세요.
7. 노이즈 제외: 상·하단 쪽번호·머리글/바닥글 및 전자책 워터마크(KYOBO, 주문번호, 날짜 스탬프 등)는 제외하세요.
8. 출력은 전사한 순수 평문 본문만 출력하세요. 서두·맺음말·해설 금지."""

STAGE1B_SELF_CORRECT_PROMPT = """당신은 1단계 순수 원문 전사(.vlm.txt) 품질 교정 전문가입니다.
앞서 작성한 평문 전사본이 지각 검증 게이트(Gate 1: R1~R5)에서 아래 사유로 불합격했습니다.
첨부된 페이지 이미지를 다시 확인하여 불합격 원인만 정확히 바로잡고, 마크다운 서식 없는 **완전한 순수 평문 전체**만 출력하세요.

[불합격한 지각 검증 규칙 및 진단 사유]
{failed_rules}

[교정 지침]
1. 누락된 숫자·영문 식별자·한글 전문용어를 이미지에서 찾아 원래 위치에 정확히 보충하세요.
2. 위→아래(다단은 좌→우 단) 읽기 순서가 뒤바뀐 구간을 이미지 순서대로 바로잡으세요.
3. 워터마크 잔재나 비정상 반복 줄을 제거하고, 마크다운 기호(`#`, ```, `|---|`, HTML 태그)는 일절 쓰지 마세요.

[이전 평문 전사본]
{draft}"""

STAGE1B_ESCALATION_PROMPT = """당신은 1단계 순수 원문 전사(.vlm.txt) 정밀 재검독 전문가입니다.
2단계 구조화 과정에서 아래 코드/수식 구간의 **원문 기호 또는 들여쓰기 오독**이 감지되어 역방향 비전 재검독(Escalation)이 요청되었습니다.
첨부된 페이지 이미지에서 해당 줄의 실제 인쇄 모양(`:` vs `;`, `=` vs `-`, 괄호 짝, 4칸 들여쓰기, 변수 철자)을 눈으로 직접 대조해 고친 뒤, 마크다운 서식 없는 **수정된 평문(.vlm.txt) 전체**만 출력하세요.

[역추적 진단 사유 및 의심 구간]
{escalation_detail}

[현재 평문 전사본 (.vlm.txt)]
{draft}"""

STAGE2_STRUCTURE_TEXT_PROMPT = """당신은 검증 완료된 원문 평문 정본(`.vlm.txt`)에 GitHub Flavored Markdown 구조만 입히는 **2단계 문서 구조화 파서**입니다.

불변 계약 (어길 시 즉시 불합격)
1. 원문 글자 100% 보존: 아래 `[전처리 정본 (.vlm.txt)]`에 적힌 본문·코드·수식·표의 모든 한글·영문·숫자·연산자 토큰을 **단 한 글자도 바꾸거나 요약·생략·추가하지 마세요**. 원서에 없는 `# [Python 변환 코드]`나 부연 설명을 절대 지어내지 마세요.
2. 제목 계층: 장·절·소절 제목 줄 앞에 문맥 계층에 맞는 `#`, `##`, `###`을 붙이세요.
3. 코드 및 출력 펜스 분리:
   - 파이썬 코드는 ```python 블록, R 코드는 ```r 블록, 셸 명령어(`$ ...`)는 ```bash 블록으로 감싸세요.
   - `>>>` REPL 세션은 프롬프트와 출력을 ```python 블록 안에 함께 두되, 일반 파이썬 스크립트 아래에 이어지는 실행 결과(콘솔 출력, DataFrame 표 등)는 구문 오류가 나지 않도록 반드시 별도 ```text 블록으로 분리하세요.
   - 페이지 첫머리/끝에서 함수·반복문 본문 일부만 잘려 **앞 공백이 들여쓰기 상태로 시작하거나 한글 서술·원문자·미완성 괄호가 섞여 Python 문법이 성립하지 않는 조각 코드**는 ```python 대신 ```text 블록으로 감싸세요(원문 공백·글자는 그대로 보존).
4. 표 정렬: 탭(`\\t`)으로 구분된 표 행들은 모든 행의 열 개수가 정확히 일치하는 마크다운 표(`| a | b |` 및 `|---|---|`)로 변환하세요. 병합 셀은 값을 반복해 열 개수를 맞추고, 셀 안의 중첩 표는 HTML `<table>`을 쓰세요.
5. 수식: 문장 내 수식은 `$...$`, 독립 수식 줄은 `$$...$$`로 감싸며 중괄호 `{{}}`와 `\\left`~`\\right`, `\\begin{{...}}`~`\\end{{...}}` 짝을 맞추세요.
6. 그림·차트·다이어그램: `[그림]` 표지 줄로 시작하는 구간만 아래 ```figure 블록으로 감싸고(`[그림]` 표지 자체는 출력하지 말고 뒤따르는 캡션만 caption에 적으며, 캡션이 없으면 `caption: -`), `.vlm.txt` 그림 구간에 적힌 **모든 캡션·축·라벨·수치·범례·문장 토큰을 단 하나도 생략·요약하지 말고 `caption:` / `labels:` / `data:`에 그대로** 옮기세요(노드-화살표 흐름도면 `dot:` 줄에 한 줄 Graphviz DOT를 함께 적어도 됩니다):
   ```figure
   type: figure | graphic | chart | graph
   caption: <원문 캡션 그대로>
   labels: <원문에 나열된 그림 속 모든 텍스트 그대로>
   data: <원문 수치 나열 또는 생략>
   description: <라벨에 기반한 객관적 구조 1문장>
   ```
7. 출력은 완성된 마크다운 본문만 출력하세요. 서두·맺음말·짝 없는 여분 코드펜스(```) 금지.

[전처리 정본 (.vlm.txt)]
{vlm_txt}"""

STAGE2_VISUAL_SUPPLEMENT_NOTE = """

[선택적 페이지 이미지 보조 참조 지시]
아래 구간에서 텍스트만으로는 확정하기 어려운 시각 구조 모호성({trigger_summary})이 감지되어 페이지 이미지를 함께 첨부했습니다.
이미지는 오직 **제목 시각 계층 · 표 셀 병합 경계 · 도해 연결 방향/축 구조 · 다줄 수식 묶음 범위**를 확인하는 용도로만 참조하고, `[전처리 정본 (.vlm.txt)]`의 글자·숫자·코드는 임의로 변조하지 마세요."""

STAGE2_SELF_CORRECT_PROMPT = """당신은 2단계 마크다운 구조화 교정 전문가입니다.
앞서 생성한 `.md` 문서가 구조 검증 게이트(Gate 2)에서 아래 사유로 불합격했습니다.
`[전처리 정본 (.vlm.txt)]`의 원문 글자·숫자 시퀀스는 100% 그대로 유지하면서, 지적된 마크다운 구조 오류(코드펜스 경계, 콘솔 출력 분리, 표 열 개수, 수식 `$`/`$$` 짝, `figure` 필수 필드, 누락 토큰 복원)만 정확히 수정하여 **완성된 마크다운 본문 전체**만 출력하세요.

[불합격한 구조 검증 규칙 및 진단 사유]
{failed_rules}

[전처리 정본 (.vlm.txt) — 글자 기준점]
{vlm_txt}

[직전 마크다운 초안 (.md)]
{draft_md}"""


# ---------------------------------------------------------------------------
# 감사 추적(Audit Trail) 데이터클래스: visual_consult_log & escalation_log
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class VisualConsultTrigger:
    """Stage 2에서 페이지 이미지를 선택적으로 다시 참조하게 만든 단일 문단·맥락 트리거 기록."""

    timestamp: str
    stage_pass: str
    where: dict[str, object]
    context: dict[str, str]
    why: dict[str, str]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(slots=True)
class EscalationRecord:
    """Stage 2 구문 검증 중 .vlm.txt 원문 기호/들여쓰기 오독이 의심되어 Stage 1-B 비전 재검독을 역요청한 기록."""

    timestamp: str
    where: dict[str, object]
    context: dict[str, str]
    why: dict[str, str]
    resolved: bool = False

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(slots=True)
class LexicalDiffReport:
    """Stage 1-B(.vlm.txt) 대비 Stage 2(.md)의 원문 어휘·숫자 무손실 보존 검증 결과."""

    passed: bool
    token_recall: float
    numeric_recall: float
    non_figure_precision: float
    missing_tokens: list[str] = field(default_factory=list)
    invented_tokens: list[str] = field(default_factory=list)
    has_forbidden_translation: bool = False


@dataclass(slots=True)
class TwoStagePageResult:
    """단일 페이지에 대한 2단 분리(Stage 1-B .vlm.txt -> Stage 2 .md) 전체 실행·검증·감사 결과."""

    vlm_txt: str
    markdown: str
    stage1_verdict: AutoPageVerdict
    stage2_verdict: AutoPageVerdict
    lexical_diff: LexicalDiffReport
    page_passed: bool
    stage1_self_corrected: bool = False
    stage2_self_corrected: bool = False
    escalated_to_stage1: bool = False
    visual_consulted: bool = False
    visual_consult_log: list[VisualConsultTrigger] = field(default_factory=list)
    escalation_log: list[EscalationRecord] = field(default_factory=list)
    api_calls: int = 0
    stage1_calls: int = 0
    stage2_calls: int = 0
    vision_calls: int = 0
    text_only_calls: int = 0
    total_tokens: int = 0
    stage1_tokens: int = 0
    stage2_tokens: int = 0
    total_thought_tokens: int = 0
    total_seconds: float = 0.0
    call_breakdown: list[dict[str, object]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Stage 1-B 평문 정제 및 Gate 1 검증
# ---------------------------------------------------------------------------

_FENCE_LINE_ONLY_RE = re.compile(r"^\s*```[A-Za-z0-9_+-]*\s*$")
_MD_TABLE_SEP_LINE_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-*:?\s*\|?\s*$")
_SUP_SUB_TAG_RE = re.compile(r"</?(?:sup|sub)\b[^>]*>", re.IGNORECASE)
_MD_HEADING_PREFIX_RE = re.compile(r"^(\s*)#{1,6}\s+(?=\S)")
_HEADING_CANDIDATE_RE = re.compile(
    r"^(?:(?:PART|CHAPTER|Chapter|제\s*\d+\s*[장부편절]|\d+\s*장|\d+\.\d+(?:\.\d+)?)\b.*|[가-힣A-Za-z0-9][^\n]{1,42})$"
)
_FIGURE_CUE_RE = re.compile(
    # (a) Stage 1-B 시각 영역 표지 `[그림]` / `[그림] 캡션`
    r"^\[\s*그림\s*\](?:\s|$)|"
    # (b) 줄 전체가 대괄호 캡션인 경우 `[그림 7-28 AlexNet의 구성]` (본문 속 `[그림 4-9]처럼` 참조는 제외)
    r"^\[\s*(?:그림|차트|그래프|도표|Figure|Fig\.|Chart|Graph)\s*[\d.\-]+[^\]]*\]\s*$|"
    # (c) 대괄호 없는 캡션 줄 `그림 3-2 collections.abc ...` (번호 뒤 공백 필수 -> `그림 18-3에서` 제외)
    r"^(?:그림|Figure|Fig\.|Chart)\s*[\d][\d.\-]*\s+\S",
    re.IGNORECASE,
)
_FIGURE_MARKER_LINE_RE = re.compile(r"^\s*\[\s*그림\s*\]\s*", re.MULTILINE)
_ARROW_CUE_RE = re.compile(r"(?:->|<-|↔|→|←|⇒|⟹)")
_MULTILINE_MATH_CUE_RE = re.compile(
    r"(?:\\begin\{(?:cases|matrix|pmatrix|bmatrix|vmatrix|align\*?|aligned|array)\}|\\\\\s*&|&\s*\\\\)"
)
_LEXICAL_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*|[가-힣]+")
_NUMERIC_TOKEN_RE = re.compile(r"^\d+(?:\.\d+)?$")
_FORBIDDEN_TRANSLATION_RE = re.compile(r"#\s*\[?(?:Python|파이썬|R\s*->\s*Python)\s*변환\s*코드\]?", re.IGNORECASE)


def _now_kst_iso() -> str:
    return _dt.datetime.now(KST).isoformat(timespec="seconds")


def sanitize_stage1b_plain_text(raw_text: str) -> str:
    """모델 응답에서 우발적인 마크다운 외곽 펜스·구분선·<sup> 태그만 제거하고 들여쓰기·탭·원문 글자는 보존한다."""
    stripped = strip_outer_fence(raw_text)
    cleaned_lines: list[str] = []
    raw_lines = stripped.splitlines()
    has_md_sep = any(_MD_TABLE_SEP_LINE_RE.match(line) for line in raw_lines)

    for line in raw_lines:
        if _FENCE_LINE_ONLY_RE.match(line):
            continue
        if _MD_TABLE_SEP_LINE_RE.match(line):
            continue
        processed = _SUP_SUB_TAG_RE.sub(" ", line)
        processed = re.sub(r"  +(?=[가-힣])", " ", processed) if not processed.startswith("    ") else processed
        processed = _MD_HEADING_PREFIX_RE.sub(r"\1", processed)
        if (
            has_md_sep
            and processed.strip().startswith("|")
            and processed.strip().endswith("|")
            and "|" in processed[1:-1]
        ):
            cells = [cell.strip() for cell in processed.strip()[1:-1].split("|")]
            processed = "\t".join(cells)
        cleaned_lines.append(processed.rstrip(" "))

    return "\n".join(cleaned_lines).strip()


def verify_stage1b_perception(
    vlm_txt: str,
    ocr_text: str,
    *,
    gold_text: str = "",
    gold_codes: list[str] | None = None,
    consensus_text: str = "",
) -> AutoPageVerdict:
    """Gate 1: 순수 평문 정본(.vlm.txt)에 대해 지각 규칙(R1~R5)과 평문 순수성(마크다운 미오염)만 검증한다."""
    verdict = auto_verify_page(
        vlm_txt,
        ocr_text,
        engine="vlm_stage1b",
        gold_text=gold_text,
        gold_codes=gold_codes,
        consensus_text=consensus_text,
        perception_only=True,
    )
    has_fence_leak = bool(re.search(r"^\s*```", vlm_txt, re.MULTILINE))
    has_md_table_leak = bool(re.search(r"^\s*\|[\s:|-]+\|\s*$", vlm_txt, re.MULTILINE))
    has_translation_leak = bool(_FORBIDDEN_TRANSLATION_RE.search(vlm_txt))
    plain_purity_ok = not (has_fence_leak or has_md_table_leak or has_translation_leak)

    verdict.tests.append(
        UnitTest(
            "R5_no_watermark_or_loop",
            "plain_text_purity",
            plain_purity_ok,
            "ok" if plain_purity_ok else "마크다운 코드펜스/표구분선 또는 인쇄되지 않은 번역 코드 혼입",
        )
    )
    verdict.rules["R5_no_watermark_or_loop"] = verdict.rules.get("R5_no_watermark_or_loop", True) and plain_purity_ok
    verdict.unit_total = len(verdict.tests)
    verdict.unit_passed = sum(unit.passed for unit in verdict.tests)
    verdict.unit_pass_rate = round(verdict.unit_passed / verdict.unit_total, 4) if verdict.unit_total else 0.0
    verdict.page_passed = bool(verdict.rules) and all(verdict.rules.values())
    return verdict


def _format_failed_verdict_diagnostics(verdict: AutoPageVerdict) -> list[str]:
    """실패한 규칙과 세부 유닛 테스트 진단을 핀포인트 문자열 목록으로 변환한다."""
    failed_items: list[str] = []
    failed_rules = [rule_name for rule_name, passed in verdict.rules.items() if not passed]
    for rule_name in failed_rules:
        failed_units = [
            f"{unit.name}({unit.detail})" if unit.detail else unit.name
            for unit in verdict.tests
            if unit.rule == rule_name and not unit.passed
        ]
        detail_preview = ", ".join(failed_units[:8]) if failed_units else "규칙 임계치 미달"
        failed_items.append(f"{rule_name}: {detail_preview}")
    return failed_items


# ---------------------------------------------------------------------------
# Stage 2 선택적 이미지 재참조 트리거 분석기 (visual_consult_log 생성)
# ---------------------------------------------------------------------------


def _split_paragraphs_with_spans(vlm_txt: str) -> list[tuple[int, int, list[str]]]:
    """`.vlm.txt`를 빈 줄 기준 문단 블록 목록 `(start_line_1based, end_line_1based, lines)`으로 분할한다."""
    paragraphs: list[tuple[int, int, list[str]]] = []
    lines = vlm_txt.splitlines()
    start_line = 1
    buf: list[str] = []
    for idx, line in enumerate(lines, start=1):
        if not line.strip():
            if buf:
                paragraphs.append((start_line, idx - 1, buf))
                buf = []
            start_line = idx + 1
        else:
            if not buf:
                start_line = idx
            buf.append(line)
    if buf:
        paragraphs.append((start_line, len(lines), buf))
    return paragraphs


def detect_visual_consult_triggers(
    vlm_txt: str,
    *,
    book: str,
    page: int,
    stage_pass: str = "stage2_initial",
) -> list[VisualConsultTrigger]:
    """`.vlm.txt` 문단을 스캔하여 이미지를 보조 참조해야만 하는 구조적 모호성 구간과 사유를 기록한다."""
    triggers: list[VisualConsultTrigger] = []
    paragraphs = _split_paragraphs_with_spans(vlm_txt)
    current_section_path = "(페이지 상단 본문)"
    prev_preview = ""

    for para_idx, (start_line, end_line, para_lines) in enumerate(paragraphs, start=1):
        joined = "\n".join(para_lines).strip()
        compact_preview = re.sub(r"\s+", " ", joined)[:110]
        paragraph_id = f"p{page:04d}_u{para_idx:02d}"

        if (
            len(para_lines) == 1
            and len(joined) <= 55
            and not joined.startswith((" ", "\t", ">>>", "$"))
            and _HEADING_CANDIDATE_RE.match(joined)
            and not joined.endswith((".", "다.", "요.", "음.", ":"))
        ):
            current_section_path = joined

        # Trigger 1: 시각 도해·차트·흐름도 위상 확인
        arrow_lines = [line for line in para_lines if _ARROW_CUE_RE.search(line) and len(line.strip()) <= 60]
        arrow_count = sum(len(_ARROW_CUE_RE.findall(line)) for line in arrow_lines)
        has_figure_cue = any(_FIGURE_CUE_RE.search(line.strip()) for line in para_lines)
        if has_figure_cue or (len(arrow_lines) >= 2 and arrow_count >= 2):
            reason_detail = (
                f"도해/차트 캡션 감지('{para_lines[0].strip()[:45]}')"
                if has_figure_cue
                else f"다중 화살표 연결({arrow_count}개) 다이어그램 위상 감지"
            )
            triggers.append(
                VisualConsultTrigger(
                    timestamp=_now_kst_iso(),
                    stage_pass=stage_pass,
                    where={
                        "book": book,
                        "page": page,
                        "vlm_txt_line_span": [start_line, end_line],
                        "target_md_block_index": para_idx,
                    },
                    context={
                        "section_path": current_section_path,
                        "paragraph_id": paragraph_id,
                        "preceding_text_preview": prev_preview,
                        "target_text_preview": compact_preview,
                    },
                    why={
                        "trigger_code": "TRIGGER_VISUAL_TOPOLOGY",
                        "ambiguity_detail": f"{reason_detail} — 축(x/y)·범례·노드 연결 방향 확인을 위해 페이지 이미지 참조",
                        "resolution_summary": "원문 라벨 토큰 변조 없이 ```figure 스키마 구조화",
                    },
                )
            )

        # Trigger 2: 열 개수가 불균일한 복합 병합 표(colspan/rowspan) 감지
        tab_lines = [line for line in para_lines if "\t" in line and not line.startswith("    ")]
        if len(tab_lines) >= 2:
            col_counts = [line.count("\t") + 1 for line in tab_lines]
            if len(set(col_counts)) > 1:
                triggers.append(
                    VisualConsultTrigger(
                        timestamp=_now_kst_iso(),
                        stage_pass=stage_pass,
                        where={
                            "book": book,
                            "page": page,
                            "vlm_txt_line_span": [start_line, end_line],
                            "target_md_block_index": para_idx,
                        },
                        context={
                            "section_path": current_section_path,
                            "paragraph_id": paragraph_id,
                            "preceding_text_preview": prev_preview,
                            "target_text_preview": compact_preview,
                        },
                        why={
                            "trigger_code": "TRIGGER_SPAN_TABLE_GRID",
                            "ambiguity_detail": f"탭 구분 표 행별 열 개수가 {col_counts}로 불균일하여 병합 셀(rowspan/colspan) 경계 확인 필요",
                            "resolution_summary": "원문 셀 수치 보존 아래 직사각형 마크다운/HTML 표 정렬",
                        },
                    )
                )

        # Trigger 3: 다줄 행렬·조각함수 2차원 수식 묶음 확인
        brace_delta = joined.count("{") - joined.count("}")
        if _MULTILINE_MATH_CUE_RE.search(joined) or (len(para_lines) >= 2 and "\\" in joined and brace_delta != 0):
            triggers.append(
                VisualConsultTrigger(
                    timestamp=_now_kst_iso(),
                    stage_pass=stage_pass,
                    where={
                        "book": book,
                        "page": page,
                        "vlm_txt_line_span": [start_line, end_line],
                        "target_md_block_index": para_idx,
                    },
                    context={
                        "section_path": current_section_path,
                        "paragraph_id": paragraph_id,
                        "preceding_text_preview": prev_preview,
                        "target_text_preview": compact_preview,
                    },
                    why={
                        "trigger_code": "TRIGGER_2D_MULTILINE_MATH",
                        "ambiguity_detail": "다줄 행렬/조건식 또는 줄 간 괄호 불균형 수식의 2차원 묶음 범위 확인 필요",
                        "resolution_summary": "원문 수식 기호 보존 아래 $$...$$ 블록 조립",
                    },
                )
            )

        prev_preview = compact_preview

    return triggers


# ---------------------------------------------------------------------------
# Gate 2: 원문 어휘 보존(Lexical Diff) + 구조 검증(R6~R9) + 역추적 분류
# ---------------------------------------------------------------------------

_FIGURE_FENCE_BLOCK_RE = re.compile(r"```(?:figure|chart|graph|graphic|mermaid)[^\n]*\n(.*?)```", re.DOTALL)
_FIGURE_META_KEY_RE = re.compile(
    r"^\s*(?:type|caption|x_axis|y_axis|legend|labels|data|description|summary|dot)\s*:\s*",
    re.IGNORECASE,
)
_FIGURE_SYNTH_LINE_RE = re.compile(r"^\s*(?:type|description|summary|dot)\s*:\s*.*$", re.IGNORECASE)
_HTML_LAYOUT_TAG_RE = re.compile(r"</?(?:table|thead|tbody|tr|th|td|br|sup|sub)\b[^>]*>", re.IGNORECASE)
# 환경명(\begin{aligned})만 제거하고, \mathbf{X}·\text{...} 등의 알맹이 토큰은 절대 지우지 않는다.
_LATEX_ENV_CMD_RE = re.compile(r"\\(?:begin|end)\s*\{[^}]*\}")
_LATEX_STYLE_CMD_RE = re.compile(
    r"\\(?:left|right|text(?:tt|bf|it)?|mathrm|mathbf|mathit|boldsymbol|mathcal|mathbb|operatorname|displaystyle|qquad|quad)\b"
)


def _extract_lexical_tokens(text: str) -> list[str]:
    cleaned = _FIGURE_MARKER_LINE_RE.sub("", text)  # Stage 1-B 구조 표지 `[그림]`은 원문 어휘가 아님
    cleaned = _HTML_LAYOUT_TAG_RE.sub(" ", cleaned)
    cleaned = _LATEX_ENV_CMD_RE.sub(" ", cleaned)
    cleaned = _LATEX_STYLE_CMD_RE.sub(" ", cleaned)
    cleaned = re.sub(r"^\s*```[A-Za-z0-9_+-]*\s*$", " ", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-*:?\s*\|?\s*$", " ", cleaned, flags=re.MULTILINE)
    # 주의: `[표지]`·`[그림 1-1]` 같은 대괄호는 토큰 정규식이 자연히 무시하므로 별도 치환하지 않는다
    # (과거 `\[(그림|표)` -> `\1 ` 치환은 `[표지]`를 `표 지`로 쪼개 Recall 위음성을 만들었음).
    return [tok.lower() for tok in _LEXICAL_TOKEN_RE.findall(cleaned)]


def _merge_wrapped_hangul(text: str, reference: str) -> str:
    """인쇄 여백으로 한글 어절 중간에 단일 줄바꿈(`파라미터\\n를`)이 들어갔고, 상대 문서에 합쳐진 단어(`파라미터를`)가 실재할 때만 결합한다."""
    ref_words = set(re.findall(r"[가-힣]{2,}", reference))
    return re.sub(
        r"([가-힣]+)\n([가-힣]+)",
        lambda m: (m.group(1) + m.group(2)) if (m.group(1) + m.group(2)) in ref_words else m.group(0),
        text,
    )


def verify_lexical_preservation(vlm_txt: str, candidate_md: str) -> LexicalDiffReport:
    """`.vlm.txt`의 원문 글자·숫자 토큰이 `.md`에서 누락·변조되지 않았는지(Recall) 및 환각 추가가 없는지(Precision) 검증한다."""
    has_forbidden_translation = bool(_FORBIDDEN_TRANSLATION_RE.search(candidate_md))

    # 1) Recall용: .md 전체(figure 내부 caption/labels/data 포함, type/description/dot 메타키만 제외)
    def _keep_figure_literals(match: re.Match) -> str:
        kept: list[str] = []
        for line in match.group(1).splitlines():
            if _FIGURE_SYNTH_LINE_RE.match(line):
                continue
            kept.append(_FIGURE_META_KEY_RE.sub("", line))
        return "\n".join(kept)

    md_for_recall = _FIGURE_FENCE_BLOCK_RE.sub(_keep_figure_literals, candidate_md)
    md_without_figures = _FIGURE_FENCE_BLOCK_RE.sub(" ", candidate_md)

    src_tokens = _extract_lexical_tokens(_merge_wrapped_hangul(vlm_txt, md_for_recall))
    md_all_tokens = _extract_lexical_tokens(_merge_wrapped_hangul(md_for_recall, vlm_txt))
    md_prose_code_tokens = _extract_lexical_tokens(_merge_wrapped_hangul(md_without_figures, vlm_txt))

    if not src_tokens:
        return LexicalDiffReport(
            passed=not has_forbidden_translation,
            token_recall=1.0,
            numeric_recall=1.0,
            non_figure_precision=1.0,
            has_forbidden_translation=has_forbidden_translation,
        )

    src_counts = Counter(src_tokens)
    md_all_counts = Counter(md_all_tokens)
    matched_recall = sum(min(count, md_all_counts[tok]) for tok, count in src_counts.items())
    token_recall = matched_recall / len(src_tokens)

    src_num_tokens = [tok for tok in src_tokens if _NUMERIC_TOKEN_RE.match(tok)]
    src_num_counts = Counter(src_num_tokens)
    matched_num = sum(min(count, md_all_counts[tok]) for tok, count in src_num_counts.items())
    numeric_recall = (matched_num / len(src_num_tokens)) if src_num_tokens else 1.0

    missing_tokens = [tok for tok, count in src_counts.items() if md_all_counts[tok] < count][:12]

    # 2) Precision용: 도해 블록 밖에서 원문(.vlm.txt)에 전혀 없던 새로운 어휘가 환각 생성되었는지 검사 (병합 셀 복제는 허용)
    src_vocab = set(src_counts.keys())
    non_fig_valid = sum(1 for tok in md_prose_code_tokens if tok in src_vocab)
    non_figure_precision = (non_fig_valid / len(md_prose_code_tokens)) if md_prose_code_tokens else 1.0
    invented_tokens = []
    for tok in md_prose_code_tokens:
        if tok not in src_vocab and tok not in invented_tokens:
            invented_tokens.append(tok)
            if len(invented_tokens) >= 12:
                break

    passed = (
        not has_forbidden_translation
        and token_recall >= 0.975
        and numeric_recall >= 0.985
        and non_figure_precision >= 0.965
    )
    return LexicalDiffReport(
        passed=passed,
        token_recall=round(token_recall, 4),
        numeric_recall=round(numeric_recall, 4),
        non_figure_precision=round(non_figure_precision, 4),
        missing_tokens=missing_tokens,
        invented_tokens=invented_tokens,
        has_forbidden_translation=has_forbidden_translation,
    )


def classify_stage2_failure_for_escalation(
    vlm_txt: str,
    candidate_md: str,
    verdict: AutoPageVerdict,
    *,
    book: str,
    page: int,
) -> EscalationRecord | None:
    """Gate 2 실패 원인이 Stage 2 마크다운 조립이 아니라 `.vlm.txt` 원문 기호/들여쓰기 오독인지 판별한다."""
    r6_failed = not verdict.rules.get("R6_python_syntax", True)
    r8_failed = not verdict.rules.get("R8_formula_integrity", True)
    if not (r6_failed or r8_failed):
        return None

    parts = benchmark.split_parts(candidate_md, structured=True)
    vlm_lines = vlm_txt.splitlines()

    if r6_failed and parts.code:
        for block in parts.code:
            block_lines = [line for line in block.splitlines() if line.strip()]
            # E8 패턴(한글 서술문이나 DataFrame 출력 헤더가 코드펜스에 잘못 묶인 경우)은 Stage 2 경계 책임이므로 역추적 제외
            has_console_or_prose_mix = any(
                re.search(r"[가-힣]{3,}", line)
                and not line.lstrip().startswith("#")
                and "'" not in line
                and '"' not in line
                for line in block_lines
            )
            if has_console_or_prose_mix:
                continue
            if not benchmark.code_parses(block) or any(typo in block for typo in benchmark._OCR_CODE_TYPOS):
                matching_line_nums: list[int] = []
                suspected_preview: list[str] = []
                for idx, vline in enumerate(vlm_lines, start=1):
                    if any(vline.strip() == bline.strip() for bline in block_lines if len(bline.strip()) >= 4):
                        matching_line_nums.append(idx)
                        suspected_preview.append(vline)
                if matching_line_nums:
                    r6_details = "; ".join(
                        unit.detail for unit in verdict.tests if unit.rule == "R6_python_syntax" and not unit.passed
                    )
                    span = [min(matching_line_nums), max(matching_line_nums)]
                    return EscalationRecord(
                        timestamp=_now_kst_iso(),
                        where={"book": book, "page": page, "vlm_txt_line_span": span},
                        context={
                            "suspected_lines": "\n".join(suspected_preview[:8]),
                        },
                        why={
                            "rule": "R6_python_syntax",
                            "diagnostic": r6_details or "Python AST SyntaxError / OCR 코드 오타 감지",
                            "reason": "문제가 된 코드 줄이 .vlm.txt 원문에 동일하게 존재하여 Stage 2 임의 수정 대신 Stage 1-B 비전 재검독 역요청",
                        },
                    )

    if r8_failed and parts.formulas:
        for formula in parts.formulas:
            compact_f = formula.strip()
            if compact_f and compact_f in vlm_txt:
                matched_lines = [idx for idx, line in enumerate(vlm_lines, start=1) if compact_f[:15] in line]
                span = [min(matched_lines), max(matched_lines)] if matched_lines else [1, len(vlm_lines)]
                r8_details = "; ".join(
                    unit.detail for unit in verdict.tests if unit.rule == "R8_formula_integrity" and not unit.passed
                )
                return EscalationRecord(
                    timestamp=_now_kst_iso(),
                    where={"book": book, "page": page, "vlm_txt_line_span": span},
                    context={"suspected_lines": compact_f[:120]},
                    why={
                        "rule": "R8_formula_integrity",
                        "diagnostic": r8_details or "수식 괄호/연산자 불일치",
                        "reason": "불균형 수식 문자열이 .vlm.txt 원문에 그대로 존재하여 Stage 1-B 비전 재검독 역요청",
                    },
                )

    return None


# ---------------------------------------------------------------------------
# 통합 2단 실행 오케스트레이터 (단일 페이지 단위)
# ---------------------------------------------------------------------------


def run_two_stage_page(
    vlm_client: Vlm,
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
    """단일 페이지에 대해 Stage 1-B(.vlm.txt) -> Gate 1 -> Stage 2(.md) -> Gate 2(+역추적)를 수행한다."""
    call_breakdown: list[dict[str, object]] = []
    visual_consult_log: list[VisualConsultTrigger] = []
    escalation_log: list[EscalationRecord] = []

    stage1_calls = 0
    stage2_calls = 0
    vision_calls = 0
    text_only_calls = 0
    stage1_tokens = 0
    stage2_tokens = 0
    total_thought_tokens = 0
    total_seconds = 0.0

    def _record_call(stage: str, res, *, used_image: bool, note: str = "") -> None:
        nonlocal stage1_calls, stage2_calls, vision_calls, text_only_calls
        nonlocal stage1_tokens, stage2_tokens, total_thought_tokens, total_seconds
        if stage.startswith("stage1"):
            stage1_calls += 1
            stage1_tokens += res.tokens
        else:
            stage2_calls += 1
            stage2_tokens += res.tokens
        if used_image:
            vision_calls += 1
        else:
            text_only_calls += 1
        total_thought_tokens += res.thought_tokens
        total_seconds += res.seconds
        call_breakdown.append(
            {
                "stage": stage,
                "used_image": used_image,
                "tokens": res.tokens,
                "prompt_tokens": res.prompt_tokens,
                "candidate_tokens": res.candidate_tokens,
                "thought_tokens": res.thought_tokens,
                "seconds": round(res.seconds, 2),
                "avg_logprobs": res.avg_logprobs,
                "perplexity": res.perplexity,
                "confidence": res.confidence,
                "note": note,
            }
        )

    # ── Stage 1-B: Image + OCR Hint -> page_NNNN.vlm.txt ──
    hint_template = HINT_STYLES[style]
    stripped_hint = ocr_hint_text.strip()
    stage1_prompt = STAGE1B_TRANSCRIBE_PROMPT + (hint_template.format(hint=stripped_hint) if stripped_hint else "")
    s1_res = vlm_client.call_prompt(stage1_prompt, image=image_path, thinking_budget=stage1_thinking_budget)
    _record_call("stage1b_initial", s1_res, used_image=True)
    vlm_txt = sanitize_stage1b_plain_text(s1_res.text)

    stage1_verdict = verify_stage1b_perception(vlm_txt, ocr_hint_text, gold_text=gold_text, gold_codes=gold_codes)
    stage1_self_corrected = False

    if not stage1_verdict.page_passed and allow_self_correct:
        s1_failed_diag = _format_failed_verdict_diagnostics(stage1_verdict)
        s1_retry_prompt = STAGE1B_SELF_CORRECT_PROMPT.format(
            failed_rules="\n".join(f"- {item}" for item in s1_failed_diag),
            draft=vlm_txt,
        )
        s1_retry_res = vlm_client.call_prompt(s1_retry_prompt, image=image_path, thinking_budget=stage1_thinking_budget)
        _record_call("stage1b_self_correct", s1_retry_res, used_image=True, note="; ".join(s1_failed_diag))
        retry_vlm_txt = sanitize_stage1b_plain_text(s1_retry_res.text)
        retry_s1_verdict = verify_stage1b_perception(
            retry_vlm_txt, ocr_hint_text, gold_text=gold_text, gold_codes=gold_codes
        )
        if retry_s1_verdict.page_passed or retry_s1_verdict.unit_passed >= stage1_verdict.unit_passed:
            vlm_txt = retry_vlm_txt
            stage1_verdict = retry_s1_verdict
            stage1_self_corrected = True

    # ── Stage 2: page_NNNN.vlm.txt (+ 선택적 이미지 참조) -> page_NNNN.md ──
    def _execute_stage2(current_vlm_txt: str, pass_label: str) -> tuple[str, AutoPageVerdict, LexicalDiffReport]:
        triggers = detect_visual_consult_triggers(current_vlm_txt, book=book, page=page, stage_pass=pass_label)
        use_image = len(triggers) > 0
        if use_image:
            visual_consult_log.extend(triggers)
            trigger_codes = sorted({trig.why["trigger_code"] for trig in triggers})
            s2_prompt = STAGE2_STRUCTURE_TEXT_PROMPT.format(
                vlm_txt=current_vlm_txt
            ) + STAGE2_VISUAL_SUPPLEMENT_NOTE.format(trigger_summary=", ".join(trigger_codes))
        else:
            s2_prompt = STAGE2_STRUCTURE_TEXT_PROMPT.format(vlm_txt=current_vlm_txt)

        s2_res = vlm_client.call_prompt(
            s2_prompt,
            image=image_path if use_image else None,
            thinking_budget=stage2_thinking_budget,
        )
        _record_call(
            pass_label,
            s2_res,
            used_image=use_image,
            note=",".join(t.why["trigger_code"] for t in triggers) if triggers else "text_only",
        )
        md_text = strip_outer_fence(s2_res.text)
        lex_diff = verify_lexical_preservation(current_vlm_txt, md_text)
        s2_verdict = auto_verify_page(
            md_text,
            ocr_hint_text,
            engine="vlm_stage2",
            gold_text=gold_text,
            gold_codes=gold_codes,
            consensus_text=current_vlm_txt,
            require_r_translation=False,
            perception_only=False,
        )
        s2_verdict.tests.append(
            UnitTest(
                "R3_anchor_retention",
                "lexical_diff_invariant",
                lex_diff.passed,
                f"recall={lex_diff.token_recall:.3f},num={lex_diff.numeric_recall:.3f},prec={lex_diff.non_figure_precision:.3f}",
            )
        )
        if not lex_diff.passed:
            s2_verdict.rules["R3_anchor_retention"] = False
        s2_verdict.unit_total = len(s2_verdict.tests)
        s2_verdict.unit_passed = sum(unit.passed for unit in s2_verdict.tests)
        s2_verdict.unit_pass_rate = round(s2_verdict.unit_passed / s2_verdict.unit_total, 4)
        s2_verdict.page_passed = bool(s2_verdict.rules) and all(s2_verdict.rules.values()) and lex_diff.passed
        return md_text, s2_verdict, lex_diff

    markdown, stage2_verdict, lexical_diff = _execute_stage2(vlm_txt, "stage2_initial")
    stage2_self_corrected = False
    escalated_to_stage1 = False

    # ── Gate 2 실패 시: (A) 원문 기호 오독이면 Stage 1-B로 1회 역추적(Escalation), (B) 구조 오류면 Stage 2 교정 ──
    if not stage2_verdict.page_passed:
        escalation = (
            classify_stage2_failure_for_escalation(vlm_txt, markdown, stage2_verdict, book=book, page=page)
            if allow_escalation
            else None
        )
        if escalation is not None:
            escalated_to_stage1 = True
            esc_detail = (
                f"규칙: {escalation.why['rule']} | 진단: {escalation.why['diagnostic']} | "
                f"줄 범위: {escalation.where['vlm_txt_line_span']}\n"
                f"의심 줄:\n{escalation.context['suspected_lines']}"
            )
            esc_prompt = STAGE1B_ESCALATION_PROMPT.format(escalation_detail=esc_detail, draft=vlm_txt)
            esc_res = vlm_client.call_prompt(esc_prompt, image=image_path, thinking_budget=stage1_thinking_budget)
            _record_call("stage1b_escalation", esc_res, used_image=True, note=escalation.why["rule"])
            esc_vlm_txt = sanitize_stage1b_plain_text(esc_res.text)
            esc_s1_verdict = verify_stage1b_perception(
                esc_vlm_txt, ocr_hint_text, gold_text=gold_text, gold_codes=gold_codes
            )
            if esc_s1_verdict.page_passed:
                vlm_txt = esc_vlm_txt
                stage1_verdict = esc_s1_verdict
                md_after_esc, s2_after_esc, diff_after_esc = _execute_stage2(vlm_txt, "stage2_after_escalation")
                escalation.resolved = s2_after_esc.page_passed
                markdown, stage2_verdict, lexical_diff = md_after_esc, s2_after_esc, diff_after_esc
            escalation_log.append(escalation)

        if not stage2_verdict.page_passed and allow_self_correct:
            s2_failed_diag = _format_failed_verdict_diagnostics(stage2_verdict)
            if not lexical_diff.passed:
                if lexical_diff.missing_tokens:
                    s2_failed_diag.append(f"LexicalDiff 누락 토큰 복원 필수: {', '.join(lexical_diff.missing_tokens)}")
                if lexical_diff.invented_tokens:
                    s2_failed_diag.append(
                        f"LexicalDiff 원문에 없는 추가 토큰 제거 필수: {', '.join(lexical_diff.invented_tokens)}"
                    )
            need_visual_on_retry = not stage2_verdict.rules.get(
                "R7_table_integrity", True
            ) or not stage2_verdict.rules.get("R9_figure_schema", True)
            if need_visual_on_retry:
                visual_consult_log.append(
                    VisualConsultTrigger(
                        timestamp=_now_kst_iso(),
                        stage_pass="stage2_self_correct",
                        where={
                            "book": book,
                            "page": page,
                            "vlm_txt_line_span": [1, max(1, len(vlm_txt.splitlines()))],
                            "target_md_block_index": 0,
                        },
                        context={
                            "section_path": "(Gate 2 표/도해 재교정)",
                            "paragraph_id": f"p{page:04d}_retry",
                            "preceding_text_preview": "",
                            "target_text_preview": vlm_txt[:110].replace("\n", " "),
                        },
                        why={
                            "trigger_code": "TRIGGER_RETRY_TABLE_OR_FIGURE",
                            "ambiguity_detail": f"1차 텍스트 구조화에서 표(R7)/도해(R9) 검증 미통과({'; '.join(s2_failed_diag)})로 레이아웃 재확인",
                            "resolution_summary": "페이지 이미지 보조 참조로 표/도해 마크다운 정렬 교정",
                        },
                    )
                )

            s2_retry_prompt = STAGE2_SELF_CORRECT_PROMPT.format(
                failed_rules="\n".join(f"- {item}" for item in s2_failed_diag),
                vlm_txt=vlm_txt,
                draft_md=markdown,
            )
            s2_retry_res = vlm_client.call_prompt(
                s2_retry_prompt,
                image=image_path if need_visual_on_retry else None,
                thinking_budget=stage2_thinking_budget,
            )
            _record_call(
                "stage2_self_correct",
                s2_retry_res,
                used_image=need_visual_on_retry,
                note="; ".join(s2_failed_diag),
            )
            retry_md = strip_outer_fence(s2_retry_res.text)
            retry_diff = verify_lexical_preservation(vlm_txt, retry_md)
            retry_s2 = auto_verify_page(
                retry_md,
                ocr_hint_text,
                engine="vlm_stage2",
                gold_text=gold_text,
                gold_codes=gold_codes,
                consensus_text=vlm_txt,
                require_r_translation=False,
                perception_only=False,
            )
            retry_s2.tests.append(
                UnitTest(
                    "R3_anchor_retention",
                    "lexical_diff_invariant",
                    retry_diff.passed,
                    f"recall={retry_diff.token_recall:.3f},num={retry_diff.numeric_recall:.3f},prec={retry_diff.non_figure_precision:.3f}",
                )
            )
            if not retry_diff.passed:
                retry_s2.rules["R3_anchor_retention"] = False
            retry_s2.unit_total = len(retry_s2.tests)
            retry_s2.unit_passed = sum(unit.passed for unit in retry_s2.tests)
            retry_s2.unit_pass_rate = round(retry_s2.unit_passed / retry_s2.unit_total, 4)
            retry_s2.page_passed = bool(retry_s2.rules) and all(retry_s2.rules.values()) and retry_diff.passed
            if retry_s2.page_passed or retry_s2.unit_passed > stage2_verdict.unit_passed:
                markdown = retry_md
                stage2_verdict = retry_s2
                lexical_diff = retry_diff
                stage2_self_corrected = True

    overall_passed = stage1_verdict.page_passed and stage2_verdict.page_passed and lexical_diff.passed
    return TwoStagePageResult(
        vlm_txt=vlm_txt,
        markdown=markdown,
        stage1_verdict=stage1_verdict,
        stage2_verdict=stage2_verdict,
        lexical_diff=lexical_diff,
        page_passed=overall_passed,
        stage1_self_corrected=stage1_self_corrected,
        stage2_self_corrected=stage2_self_corrected,
        escalated_to_stage1=escalated_to_stage1,
        visual_consulted=len(visual_consult_log) > 0,
        visual_consult_log=visual_consult_log,
        escalation_log=escalation_log,
        api_calls=stage1_calls + stage2_calls,
        stage1_calls=stage1_calls,
        stage2_calls=stage2_calls,
        vision_calls=vision_calls,
        text_only_calls=text_only_calls,
        total_tokens=stage1_tokens + stage2_tokens,
        stage1_tokens=stage1_tokens,
        stage2_tokens=stage2_tokens,
        total_thought_tokens=total_thought_tokens,
        total_seconds=round(total_seconds, 2),
        call_breakdown=call_breakdown,
    )


# ---------------------------------------------------------------------------
# 기합격 page_NNNN.md -> page_NNNN.vlm.txt 무비용 역변환(Backfill) 유틸리티
# ---------------------------------------------------------------------------


def markdown_to_plain_vlm_text(md_text: str) -> str:
    """기존에 검증 통과된 `page_NNNN.md`에서 마크다운 서식과 번역 코드 블록만 역제거해 `.vlm.txt` 정본을 생성한다."""
    # 1) 원서에 없던 `# [Python 변환 코드]` 블록 제거
    cleaned = re.sub(
        r"```python[^\n]*\n\s*#\s*\[?(?:Python|파이썬|R\s*->\s*Python)\s*변환[^\n]*\n.*?```\n?",
        "",
        md_text,
        flags=re.DOTALL | re.IGNORECASE,
    )

    # 2) ```figure 블록은 캡션·라벨·축·수치만 평문으로 남김
    def _unwrap_figure(match: re.Match) -> str:
        out_lines: list[str] = ["[그림]"]
        for raw_line in match.group(1).splitlines():
            if _FIGURE_SYNTH_LINE_RE.match(raw_line):
                continue
            key_match = re.match(r"^\s*(caption|x_axis|y_axis|legend|labels|data)\s*:\s*(.*)$", raw_line, re.I)
            if key_match:
                key_name, val = key_match.group(1).lower(), key_match.group(2).strip()
                if not val or val in ("-", "없음", "생략", "N/A"):
                    continue
                if key_name == "caption":
                    out_lines[0] = f"[그림] {val.strip('[]').strip()}"
                else:
                    out_lines.append(val)
            elif raw_line.strip():
                out_lines.append(raw_line.rstrip())
        return "\n" + "\n".join(out_lines) + "\n"

    cleaned = _FIGURE_FENCE_BLOCK_RE.sub(_unwrap_figure, cleaned)

    # 3) 일반 코드펜스 열기/닫기 제거, 마크다운 표 파이프를 탭(\t)으로 변환, # 제목 기호·인라인 마크다운 및 $$ 래퍼 정리
    # 코드블록 내부의 `**` 거듭제곱 연산자 등은 보존하기 위해 펜스 상태를 추적한다.
    out_lines: list[str] = []
    in_code_fence = False
    for line in cleaned.splitlines():
        if _FENCE_LINE_ONLY_RE.match(line):
            in_code_fence = not in_code_fence
            continue
        if in_code_fence:
            if not ingest.WATERMARK_RE.search(line):
                out_lines.append(line.rstrip(" "))
            continue
        if _MD_TABLE_SEP_LINE_RE.match(line):
            continue
        stripped = line.strip()
        if stripped in ("$$", "---", "***", "___"):
            continue
        row = _SUP_SUB_TAG_RE.sub(" ", line)
        row = re.sub(r"<br\s*/?>", " ", row, flags=re.IGNORECASE)
        if row.strip().startswith("|") and row.strip().endswith("|") and "|" in row.strip()[1:-1]:
            row = re.sub(r"\*\*(.+?)\*\*", r"\1", row)
            row = re.sub(r"`([^`\n]+)`", r"\1", row)
            cells = [cell.strip() for cell in row.strip()[1:-1].split("|")]
            row = "\t".join(cells)
        else:
            row = re.sub(r"^\s*(?:>\s*)+", "", row)
            row = _MD_HEADING_PREFIX_RE.sub(r"\1", row)
            row = re.sub(r"\*\*(.+?)\*\*", r"\1", row)
            row = re.sub(r"`([^`\n]+)`", r"\1", row)
            row = re.sub(r"^\$\$(.+)\$\$$", r"\1", row.strip()) if row.strip().startswith("$$") else row
        if not ingest.WATERMARK_RE.search(row):
            out_lines.append(row.rstrip(" "))

    return "\n".join(out_lines).strip()
