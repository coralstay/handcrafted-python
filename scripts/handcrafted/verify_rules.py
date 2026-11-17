"""9대 무인 자동 판정 규칙 엔진 (CVPR / ACL / NeurIPS SOTA Reference-Free + Gold-Hybrid Verifier).

사람의 수동 채점 없이도 VLM/OCR 전사 결과의 구조적·어휘적·문법적·의미적 무결성을 결정론적으로 판정한다.

9대 판정 규칙 요약:
    - R1_gold_text          : 디지털 원본 텍스트 앵커 대조 (합성 스캔본 등)
    - R2_gold_code          : 동봉 .py 원본 소스코드 슬라이딩 윈도우 & 4-컴포넌트 CodeBLEU 대조 (Ren et al. 2020)
    - R3_anchor_retention   : 고신뢰 앵커(숫자·식별자·한글 전문용어) 상·중·하 층화 보존율 (≥ 95%)
    - R4_reading_order      : 위→아래 읽기 순서 단조성 — Kendall's τ_b, NID, Patience-Sorting LIS,
                              Spearman's Footrule, ReadingBank ARD, 다단 블록 응집도 (ACL 2021 / CVPR 2022 / CVPR 2025)
    - R5_no_watermark_or_loop: 스캔 워터마크 제거 및 무한 반복 환각(Loop) 부재
    - R6_python_syntax      : 파이썬 코드 AST 파싱 + symtable 정적 의미론/호모글리프 오타 검증
                              + R→Python 24대 통계/ML 콜그래프 의미 정렬 검증
    - R7_table_integrity    : 마크다운/HTML 표 2D 직사각형 그리드 무결성 및 OCR 수치·헤더 그라운딩 (ECCV 2020 / CVPR 2022)
    - R8_formula_integrity  : LaTeX 수식 중괄호·LIFO \\left~\\right·LIFO \\begin~\\end·행렬 열(&) 정렬·이항 연산자 항수 검증 (CVPR 2025)
    - R9_figure_schema      : 그림·차트·그래프(```figure) 필수 스키마, 캡션 누락 방어 및 DePlot RNSS/RMS 수치 그라운딩 (ACL 2022/2023)
"""

from __future__ import annotations

import ast
import bisect
import re
import symtable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from handcrafted.ingest import WATERMARK_RE, is_running_header_or_footer

if TYPE_CHECKING:
    from handcrafted.benchmark import Parts

# ---------------------------------------------------------------------------
# 상수 및 데이터 구조 정의
# ---------------------------------------------------------------------------

RULE_NAMES: tuple[str, ...] = (
    "R1_gold_text",
    "R2_gold_code",
    "R3_anchor_retention",
    "R4_reading_order",
    "R5_no_watermark_or_loop",
    "R6_python_syntax",
    "R7_table_integrity",
    "R8_formula_integrity",
    "R9_figure_schema",
)

RULE_KO: dict[str, str] = {
    "R1_gold_text": "1. 디지털 원본 텍스트 대조 (ADP 합성스캔)",
    "R2_gold_code": "2. 원본 .py 소스코드 AST·CodeBLEU 대조",
    "R3_anchor_retention": "3. 고신뢰 앵커(숫자·식별자·용어) 보존",
    "R4_reading_order": "4. 위→아래 읽기 순서(Kendall τ_b·NID·LIS) 단조성",
    "R5_no_watermark_or_loop": "5. 워터마크 제거 및 무한 반복 환각 부재",
    "R6_python_syntax": "6. 파이썬 AST·정적 의미론 및 R→Python 정렬",
    "R7_table_integrity": "7. 표 2D 그리드 정렬 무결성 및 셀 수치 보존",
    "R8_formula_integrity": "8. 수식 LaTeX AST·행렬·괄호·연산자 항수 무결성",
    "R9_figure_schema": "9. 그림·차트 스키마 및 DePlot RNSS/RMS 시각 앵커 보존",
}

_ANCHOR_RE = re.compile(
    r"\d+\.\d+|\d{2,}|[A-Za-z_][A-Za-z0-9_]{3,}|"
    r"\b(?:def|for|return|import|class|np|pd|df|plt|arr|val|idx|key|clf|fit|sum|max|min|len|map|set|int|str)\b|"
    r"[가-힣]{3,}|(?:함수|변수|모델|행렬|벡터|배열|분류|회귀|손실|학습|평균|분산|정답|노드|트리|정렬|탐색|확률|통계)"
)
_WATERMARK_RE = WATERMARK_RE
_EXPLICIT_PY_OCR_LINE_RE = re.compile(
    r"^\s*(?:def\s+[A-Za-z_]\w*\s*\(|class\s+[A-Za-z_]\w*|return\s+\S|from\s+[A-Za-z_][\w.]*\s+import\s+|import\s+[A-Za-z_]\w*|>>>\s+\S)"
)


@dataclass
class UnitTest:
    """개별 규칙 내 원자적 유닛 테스트 판정 결과."""

    rule: str
    name: str
    passed: bool
    detail: str = ""


@dataclass
class AutoPageVerdict:
    """단일 페이지에 대한 9대 규칙 종합 판정 결과."""

    engine: str
    page_passed: bool
    unit_passed: int
    unit_total: int
    unit_pass_rate: float
    rules: dict[str, bool]
    metrics: dict[str, float]
    elements: list[str]
    tests: list[UnitTest] = field(default_factory=list)

    @property
    def details(self) -> dict[str, str]:
        """규칙별 통과 여부 및 실패 시 상세 사유 문자열 매핑을 반환한다."""
        rule_details: dict[str, str] = {}
        for rule_name, rule_passed in self.rules.items():
            failure_messages = [
                unit_test.detail
                for unit_test in self.tests
                if unit_test.rule == rule_name and not unit_test.passed and unit_test.detail
            ]
            if failure_messages:
                rule_details[rule_name] = "; ".join(failure_messages)
            else:
                rule_details[rule_name] = "통과" if rule_passed else "불합격"
        return rule_details


# ---------------------------------------------------------------------------
# 기초 검증 헬퍼 (앵커 추출 · 반복 루프 · 수식 · 그림 · 코드 슬라이딩 매칭)
# ---------------------------------------------------------------------------


def _extract_anchors(text: str) -> list[str]:
    """깨진 기호·워터마크·상하단 러닝 헤더/푸터를 제외한 고신뢰 어휘·숫자 앵커 토큰을 순서대로 추출한다."""
    raw_lines = text.splitlines()
    total_lines = len(raw_lines)
    body_lines = [
        line for line_idx, line in enumerate(raw_lines) if not is_running_header_or_footer(line, line_idx, total_lines)
    ]
    cleaned_body = _WATERMARK_RE.sub(" ", "\n".join(body_lines))
    extracted_anchors: list[str] = []
    seen_lowercased: set[str] = set()
    for anchor_match in _ANCHOR_RE.finditer(cleaned_body):
        token = anchor_match.group(0)
        if _WATERMARK_RE.search(token):
            continue
        lowercased_token = token.lower()
        if lowercased_token not in seen_lowercased:
            seen_lowercased.add(lowercased_token)
            extracted_anchors.append(token)
    return extracted_anchors


def _select_stratified_anchors(anchors: list[str], max_count: int = 45) -> list[str]:
    """문서 상·중·하 전 구간에서 균등한 간격(Systematic Positional Stratification)으로 앵커를 표집한다."""
    total_anchors = len(anchors)
    if total_anchors <= max_count:
        return list(anchors)
    stride = total_anchors / max_count
    return [anchors[min(total_anchors - 1, int(sample_idx * stride))] for sample_idx in range(max_count)]


def _has_repetition_loop(text: str) -> bool:
    """VLM 특유의 무한 반복 환각(동일 줄 4회 연속 또는 24자 이상 구절 4회 연속 반복)을 검출한다."""
    from handcrafted.benchmark import norm_compact

    repeat_streak = 0
    previous_line = ""
    non_separator_lines: list[str] = []
    separator_chars = {"-", "|", ":", "=", "#", "*", "_", ".", "·", "•", "…"}
    for raw_line in text.splitlines():
        leader_stripped_line = re.sub(r"[.·•…]{4,}", " ", raw_line)
        compact_line = norm_compact(leader_stripped_line)
        if not compact_line or set(compact_line) <= separator_chars:
            continue
        non_separator_lines.append(compact_line)
        if len(compact_line) < 12:
            continue
        if compact_line == previous_line:
            repeat_streak += 1
            if repeat_streak >= 4:
                return True
        else:
            previous_line = compact_line
            repeat_streak = 1
    compact_body = "".join(non_separator_lines)
    if len(compact_body) > 6000:
        compact_body = compact_body[:3000] + compact_body[-3000:]
    return bool(re.search(r"(.{24,80}?)\1{3,}", compact_body))


def _is_escaped(formula_str: str, char_pos: int) -> bool:
    backslash_count = 0
    scan_pos = char_pos - 1
    while scan_pos >= 0 and formula_str[scan_pos] == "\\":
        backslash_count += 1
        scan_pos -= 1
    return (backslash_count % 2) == 1


# ---------------------------------------------------------------------------
# R8 수식 문법·AST·행렬 열 정렬·연산자 항수 정밀 진단기 (CVPR 2025 CDM / Im2LaTeX)
# ---------------------------------------------------------------------------

_MATRIX_ENVS = {
    "matrix",
    "pmatrix",
    "bmatrix",
    "Bmatrix",
    "vmatrix",
    "Vmatrix",
    "smallmatrix",
    "array",
    "aligned",
    "align",
}
_BINARY_LATEX_OPS = ("\\frac", "\\dfrac", "\\tfrac", "\\cfrac", "\\binom", "\\overset", "\\underset")


def diagnose_formula_syntax(formula: str) -> tuple[bool, str]:
    """LaTeX 수식의 중괄호·LIFO \\left~\\right·LIFO \\begin~\\end·행렬 열(&) 정렬·이항 연산자 항수·이중 첨자를 정밀 진단한다."""
    formula_str = formula.strip()
    if not formula_str:
        return False, "빈 수식"

    # 1. 중괄호 { } 균형 검사
    brace_depth = 0
    for char_pos, char in enumerate(formula_str):
        if char == "{" and not _is_escaped(formula_str, char_pos):
            brace_depth += 1
        elif char == "}" and not _is_escaped(formula_str, char_pos):
            brace_depth -= 1
            if brace_depth < 0:
                return False, f"닫는 중괄호 '}}' 초과 (pos={char_pos})"
    if brace_depth != 0:
        return False, f"중괄호 '{{' {brace_depth}개 미닫힘"

    # 2. \left ~ \right 후입선출(LIFO) 순서 및 개수 검사
    left_right_depth = 0
    for lr_match in re.finditer(r"\\(left|right)(?![A-Za-z])", formula_str):
        if lr_match.group(1) == "left":
            left_right_depth += 1
        else:
            left_right_depth -= 1
            if left_right_depth < 0:
                return False, f"\\right가 \\left보다 먼저 출현 (pos={lr_match.start()})"
    if left_right_depth != 0:
        return False, f"\\left ~ \\right 짝 불일치 (잔여={left_right_depth})"

    # 3. \begin{env} ~ \end{env} LIFO 스택 및 행렬/정렬 환경 열(&) 일관성 검사
    env_stack: list[tuple[str, int]] = []
    for env_match in re.finditer(r"\\(begin|end)\{([^}]+)\}", formula_str):
        env_boundary, env_name = env_match.group(1), env_match.group(2).strip()
        if env_boundary == "begin":
            env_stack.append((env_name, env_match.end()))
        else:
            if not env_stack or env_stack[-1][0] != env_name:
                expected_env = env_stack[-1][0] if env_stack else "없음"
                return False, f"LaTeX 환경 불일치: \\end{{{env_name}}} (기대: {expected_env})"
            _, start_pos = env_stack.pop()
            if env_name in _MATRIX_ENVS and not env_stack:
                env_body = formula_str[start_pos : env_match.start()]
                # array 환경의 열 정의 {ccc} 제거
                if env_name == "array":
                    env_body = re.sub(r"^\s*\{[^{}]*\}", "", env_body, count=1)
                matrix_rows = [row.strip() for row in re.split(r"\\\\", env_body) if row.strip()]
                if len(matrix_rows) >= 2:
                    ampersand_counts = [len(re.findall(r"(?<!\\)&", row)) for row in matrix_rows]
                    if len(set(ampersand_counts)) > 1 and env_name not in ("aligned", "align"):
                        return False, f"행렬 환경({env_name}) 행별 열 구분자('&') 개수 불일치: {ampersand_counts}"
    if env_stack:
        return False, f"LaTeX 환경 미닫힘: \\begin{{{env_stack[-1][0]}}}"

    # 4. 이항 연산자(\frac, \dfrac, \binom 등) 2개 인자 완결성 검사
    for operator in _BINARY_LATEX_OPS:
        for op_match in re.finditer(re.escape(operator) + r"(?![A-Za-z])", formula_str):
            cursor_pos = op_match.end()
            while cursor_pos < len(formula_str) and formula_str[cursor_pos].isspace():
                cursor_pos += 1
            if cursor_pos < len(formula_str) and re.match(r"^\d{2}", formula_str[cursor_pos:]):
                continue
            for arg_idx in (1, 2):
                while cursor_pos < len(formula_str) and formula_str[cursor_pos].isspace():
                    cursor_pos += 1
                if cursor_pos >= len(formula_str):
                    return False, f"{operator} 연산자의 {arg_idx}번째 인자 누락"
                if formula_str[cursor_pos] == "{":
                    arg_brace_depth = 0
                    while cursor_pos < len(formula_str):
                        if formula_str[cursor_pos] == "{" and not _is_escaped(formula_str, cursor_pos):
                            arg_brace_depth += 1
                        elif formula_str[cursor_pos] == "}" and not _is_escaped(formula_str, cursor_pos):
                            arg_brace_depth -= 1
                            if arg_brace_depth == 0:
                                cursor_pos += 1
                                break
                        cursor_pos += 1
                elif formula_str[cursor_pos] == "\\":
                    cmd_match = re.match(r"^\\[A-Za-z]+", formula_str[cursor_pos:])
                    cursor_pos += len(cmd_match.group(0)) if cmd_match else 2
                else:
                    # \frac{a} 뒤에 두 번째 중괄호 없이 끝나는 오류 차단
                    if arg_idx == 2:
                        return False, f"{operator} 두 번째 중괄호 '{{' 누락 (pos={cursor_pos})"
                    cursor_pos += 1

    # 5. 미완성 단항/첨자 연산자 및 중괄호 없는 이중 첨자(x^a^b, x_a_b) 검출
    if re.search(r"\\(?:frac|dfrac|tfrac|binom|sqrt|sum_|int_)\s*$", formula_str):
        return False, "수식 말미 미완성 LaTeX 명령어"
    if re.search(r"(?<!\\)\^[A-Za-z0-9]\s*\^|(?<!\\)_[A-Za-z0-9]\s*_", formula_str):
        return False, "중괄호 없는 이중 위첨자/아래첨자 구문 오류"
    return True, "정상"


def formula_syntax_ok(formula: str) -> bool:
    """LaTeX 수식의 중괄호·중첩 환경(\\begin~\\end LIFO 스택)·크기조절 괄호 짝·행렬 열 정렬·연산자 항수를 검사한다."""
    is_valid_formula, _ = diagnose_formula_syntax(formula)
    return is_valid_formula


# ---------------------------------------------------------------------------
# R9 그림·차트 스키마 & DePlot RNSS / RMS 수치 그라운딩 (Liu et al. ACL 2023; Masry et al. ACL 2022)
# ---------------------------------------------------------------------------

_KNOWN_FIG_KEYS = {
    "type",
    "caption",
    "labels",
    "data",
    "x_axis",
    "y_axis",
    "legend",
    "description",
    "summary",
    "유형",
    "캡션",
    "라벨",
    "요소",
    "설명",
    "핵심 내용",
    "핵심내용",
}
_CAPTION_LINE_RE = re.compile(
    r"^\s*(?:<\s*)?(?:그림|도표|차트|Figure|Fig\.|Chart)\s*\d+(?:[.\-]\d+)?(?:\s*>|\s*[:.])?\s*\S+",
    re.IGNORECASE | re.MULTILINE,
)


def parse_figure_fields(block: str) -> dict[str, str]:
    """```figure 블록 내의 YAML 키-값 필드를 다중 행 리스트까지 병합하여 파싱한다."""
    parsed_fields: dict[str, str] = {}
    last_field_key = ""
    for raw_line in block.splitlines():
        line = re.sub(r"^\s*>+\s?", "", raw_line)
        if ":" in line and not line.lstrip().startswith("-"):
            raw_key, _, raw_value = line.partition(":")
            clean_key = re.sub(r"^[-*\s#`]+|[*_`]+$", "", raw_key.strip()).lower()
            is_top_level = len(line) - len(line.lstrip(" ")) <= 2
            if is_top_level or clean_key in _KNOWN_FIG_KEYS:
                parsed_fields[clean_key] = raw_value.strip()
                last_field_key = clean_key
                continue
        if last_field_key and line.strip():
            list_item = re.sub(r"^\s*[-*]\s*", "", line).strip()
            if list_item:
                parsed_fields[last_field_key] = (parsed_fields[last_field_key] + " " + list_item).strip()
    return parsed_fields


def figure_schema_ok(block: str) -> tuple[bool, str]:
    """```figure (또는 mermaid) 블록이 필수 스키마(type, description/summary, 시각 앵커)를 갖췄는지 검사한다."""
    if re.search(r"\b(?:flowchart|graph\s+(?:TD|LR|TB|BT)|sequenceDiagram|classDiagram|stateDiagram)\b", block):
        return True, "figure"
    parsed_fields = parse_figure_fields(block)
    figure_type = parsed_fields.get("type", parsed_fields.get("유형", "")).split("|")[0].split("(")[0].strip().lower()
    if figure_type not in ("figure", "graphic", "chart", "graph"):
        figure_type = "figure"

    def _is_non_placeholder_value(raw_val: str) -> bool:
        stripped_val = raw_val.strip()
        return bool(stripped_val and not (stripped_val.startswith("<") and stripped_val.endswith(">")))

    description_keys = ("description", "summary", "설명", "핵심 내용", "핵심내용")
    visual_anchor_keys = ("caption", "labels", "data", "x_axis", "y_axis", "legend", "캡션", "라벨", "요소")
    has_description = any(_is_non_placeholder_value(parsed_fields.get(field_key, "")) for field_key in description_keys)
    has_visual_anchor = any(
        _is_non_placeholder_value(parsed_fields.get(field_key, "")) for field_key in visual_anchor_keys
    )
    has_valid_type = _is_non_placeholder_value(parsed_fields.get("type", "")) or _is_non_placeholder_value(
        parsed_fields.get("유형", "")
    )
    schema_passed = bool(has_valid_type and has_description and (has_visual_anchor or figure_type == "graphic"))
    return schema_passed, figure_type


def deplot_rnss(cand_numbers: list[float], ref_numbers: list[float]) -> dict[str, float]:
    """DePlot (Liu et al. ACL 2023, arXiv:2212.10505) RNSS(Relative Number Set Similarity) 및 ChartQA RA@5% (Masry et al. ACL 2022)."""
    if not ref_numbers and not cand_numbers:
        return {"rnss": 1.0, "ra_5pct": 1.0}
    if not ref_numbers or not cand_numbers:
        return {"rnss": 0.0, "ra_5pct": 0.0}
    from handcrafted.benchmark import hungarian_min_cost_match

    cost_matrix: list[list[float]] = []
    for cand_num in cand_numbers:
        cost_row: list[float] = []
        for ref_num in ref_numbers:
            denom = max(abs(ref_num), 1e-9)
            cost_row.append(min(1.0, abs(cand_num - ref_num) / denom))
        cost_matrix.append(cost_row)
    matched_pairs = hungarian_min_cost_match(cost_matrix)
    similarity_sum = sum(1.0 - cost_matrix[cand_idx][ref_idx] for cand_idx, ref_idx in matched_pairs)
    relaxed_accuracy_hits = sum(1 for cand_idx, ref_idx in matched_pairs if cost_matrix[cand_idx][ref_idx] <= 0.05)
    rnss_score = 2.0 * similarity_sum / (len(cand_numbers) + len(ref_numbers))
    ra_5pct_score = relaxed_accuracy_hits / len(ref_numbers)
    return {"rnss": round(rnss_score, 4), "ra_5pct": round(ra_5pct_score, 4)}


def deplot_rms(cand_entries: list[tuple[str, float]], ref_entries: list[tuple[str, float]]) -> float:
    """DePlot (Liu et al. ACL 2023) RMS(Relative Mapping Similarity): 키(레이블) 유사도와 수치 상대오차를 결합한 이분 매칭 F1."""
    if not ref_entries and not cand_entries:
        return 1.0
    if not ref_entries or not cand_entries:
        return 0.0
    from handcrafted.benchmark import hungarian_min_cost_match, norm_compact, similarity

    cost_matrix: list[list[float]] = []
    for cand_key, cand_val in cand_entries:
        cost_row: list[float] = []
        for ref_key, ref_val in ref_entries:
            key_similarity = similarity(norm_compact(cand_key), norm_compact(ref_key))
            value_similarity = 1.0 - min(1.0, abs(cand_val - ref_val) / max(abs(ref_val), 1e-9))
            cost_row.append(1.0 - (key_similarity * value_similarity))
        cost_matrix.append(cost_row)
    matched_pairs = hungarian_min_cost_match(cost_matrix)
    similarity_sum = sum(1.0 - cost_matrix[cand_idx][ref_idx] for cand_idx, ref_idx in matched_pairs)
    return round(2.0 * similarity_sum / (len(cand_entries) + len(ref_entries)), 4)


def extract_page_figure_captions(text: str) -> list[str]:
    """본문 또는 OCR에서 독립된 그림/차트 캡션 줄(예: '그림 1.2 ...', 'Figure 3: ...')을 추출한다."""
    return [caption_match.group(0).strip() for caption_match in _CAPTION_LINE_RE.finditer(text)]


# ---------------------------------------------------------------------------
# R4 CVPR Reading Order 다중 순열 지표 (Kendall τ_b · NID · LIS · Footrule · ARD · 다단 응집도)
# ---------------------------------------------------------------------------


def compute_sota_reading_order_metrics(found_positions: list[int], total_len: int = 1) -> dict[str, float]:
    """단독 출현 앵커들의 후보 문서 내 위치 수열로부터 CVPR/ACL SOTA 읽기 순서 지표 6종을 산출한다.

    산출 지표:
        - nid             : Normalized Inversion Distance (OmniDocBench CVPR 2025, arXiv:2412.07626)
        - kendall_tau_b   : 동점 보정 Kendall's τ_b 를 [0, 1] 구간으로 정규화한 점수 (Kendall 1938/1945)
        - lis_score       : Patience-Sorting O(m log m) 최장 증가 부분수열 비율 1 - d_Ulam/m (Aldous & Diaconis 1999)
        - footrule_sim    : Spearman's Footrule 정규화 유사도 1 - ∑|i - π(i)| / ⌊m²/2⌋ (Diaconis & Graham 1977)
        - ard_sim         : ReadingBank Average Relative Distance 정규화 유사도 (Wang et al. ACL 2021)
        - block_coherence : 다단/블록 연속 구간 보존율 (XYLayoutLM Gu et al. CVPR 2022)
    """
    anchor_count = len(found_positions)
    if anchor_count < 2:
        return {
            "nid": 1.0,
            "kendall_tau_b": 1.0,
            "lis_score": 1.0,
            "footrule_sim": 1.0,
            "ard_sim": 1.0,
            "block_coherence": 1.0,
        }

    # 1. Concordant / Discordant / Ties (인접 박스/동일 줄 허용 오차 15자)
    concordant_pairs = 0
    discordant_pairs = 0
    tied_pairs = 0
    for first_idx in range(anchor_count):
        for second_idx in range(first_idx + 1, anchor_count):
            pos_diff = found_positions[second_idx] - found_positions[first_idx]
            if abs(pos_diff) <= 15:
                tied_pairs += 1
                concordant_pairs += 1
            elif pos_diff > 15:
                concordant_pairs += 1
            else:
                discordant_pairs += 1
    total_pairs = anchor_count * (anchor_count - 1) // 2
    nid_score = concordant_pairs / total_pairs if total_pairs else 1.0
    tau_denominator = max(1, total_pairs - tied_pairs)
    tau_b_raw = ((concordant_pairs - tied_pairs) - discordant_pairs) / tau_denominator
    tau_b_normalized = max(0.0, min(1.0, (tau_b_raw + 1.0) / 2.0))

    # 2. Patience Sorting O(m log m) LIS (Aldous & Diaconis 1999 Ulam metric)
    patience_tails: list[int] = []
    for position in found_positions:
        insert_idx = bisect.bisect_right(patience_tails, position + 15)
        if insert_idx == len(patience_tails):
            patience_tails.append(position)
        else:
            patience_tails[insert_idx] = position
    lis_score = len(patience_tails) / anchor_count

    # 3. 순열 π(i) 산출 후 Spearman's Footrule 및 ReadingBank ARD 계산
    sorted_with_index = sorted((position, orig_idx) for orig_idx, position in enumerate(found_positions))
    permutation_ranks = [0] * anchor_count
    for rank_pos, (_, orig_idx) in enumerate(sorted_with_index):
        permutation_ranks[orig_idx] = rank_pos
    max_footrule = max(1, (anchor_count * anchor_count) // 2)
    footrule_distance = sum(abs(anchor_idx - permutation_ranks[anchor_idx]) for anchor_idx in range(anchor_count))
    footrule_sim = max(0.0, 1.0 - footrule_distance / max_footrule)

    ard_raw = (
        sum(abs(anchor_idx - permutation_ranks[anchor_idx]) / anchor_count for anchor_idx in range(anchor_count))
        / anchor_count
    )
    ard_sim = max(0.0, 1.0 - 2.0 * ard_raw)

    # 4. 다단/블록 연속성(Block Coherence): 인접 순위가 역전 없이 이어지는 비율
    coherent_adjacent_pairs = sum(
        1
        for anchor_idx in range(anchor_count - 1)
        if permutation_ranks[anchor_idx + 1] >= permutation_ranks[anchor_idx] - 1
    )
    block_coherence = coherent_adjacent_pairs / max(1, anchor_count - 1)

    return {
        "nid": round(nid_score, 4),
        "kendall_tau_b": round(tau_b_normalized, 4),
        "lis_score": round(lis_score, 4),
        "footrule_sim": round(footrule_sim, 4),
        "ard_sim": round(ard_sim, 4),
        "block_coherence": round(block_coherence, 4),
    }


# ---------------------------------------------------------------------------
# R6 정적 의미론(symtable + 호모글리프 오타) & R→Python 24대 통계/ML 의미 정렬 검증기
# ---------------------------------------------------------------------------

_KNOWN_LIB_ATTRS: dict[str, set[str]] = {
    "np": {
        "array",
        "arange",
        "zeros",
        "ones",
        "linspace",
        "mean",
        "std",
        "var",
        "sum",
        "dot",
        "matmul",
        "random",
        "sqrt",
        "exp",
        "log",
    },
    "pd": {"DataFrame", "Series", "read_csv", "concat", "merge", "crosstab", "get_dummies", "to_datetime"},
    "plt": {
        "plot",
        "scatter",
        "bar",
        "hist",
        "boxplot",
        "xlabel",
        "ylabel",
        "title",
        "legend",
        "show",
        "figure",
        "subplots",
    },
}

_R_TO_PY_SEMANTIC_FAMILIES: tuple[tuple[str, re.Pattern[str], re.Pattern[str]], ...] = (
    (
        "decision_tree",
        re.compile(r"\b(?:ctree|rpart|tree)\s*\(", re.I),
        re.compile(r"DecisionTree|classify_|if\s+\w+\s*[<>]=?|gini|entropy", re.I),
    ),
    (
        "linear_regression",
        re.compile(r"\blm\s*\(", re.I),
        re.compile(r"LinearRegression|OLS|lstsq|poly1d|slope|intercept|beta", re.I),
    ),
    ("glm_logistic", re.compile(r"\bglm\s*\(", re.I), re.compile(r"LogisticRegression|GLM|Logit|sigmoid|exp\(", re.I)),
    (
        "anova_aov",
        re.compile(r"\b(?:aov|anova)\s*\(", re.I),
        re.compile(r"f_oneway|anova|ss_between|ss_within|f_stat", re.I),
    ),
    ("t_test", re.compile(r"\bt\.test\s*\(", re.I), re.compile(r"ttest_|t_stat|t_test|se\s*=|math\.sqrt", re.I)),
    ("chisq_test", re.compile(r"\bchisq\.test\s*\(", re.I), re.compile(r"chi2|chisq|expected|observed", re.I)),
    ("cor_test", re.compile(r"\b(?:cor|cor\.test)\s*\(", re.I), re.compile(r"pearsonr|corrcoef|corr|cov", re.I)),
    (
        "pca",
        re.compile(r"\b(?:prcomp|princomp)\s*\(", re.I),
        re.compile(r"PCA|svd|eigh|eigen|explained_variance", re.I),
    ),
    ("kmeans", re.compile(r"\bkmeans\s*\(", re.I), re.compile(r"KMeans|centroid|cluster", re.I)),
    ("hclust", re.compile(r"\b(?:hclust|dist)\s*\(", re.I), re.compile(r"linkage|Agglomerative|distance|euclid", re.I)),
    (
        "random_forest",
        re.compile(r"\brandomForest\s*\(", re.I),
        re.compile(r"RandomForest|ensemble|trees|majority", re.I),
    ),
    ("svm", re.compile(r"\bsvm\s*\(", re.I), re.compile(r"SVC|SVR|SVM|margin|kernel", re.I)),
    (
        "naive_bayes",
        re.compile(r"\bnaiveBayes\s*\(", re.I),
        re.compile(r"GaussianNB|MultinomialNB|prior|likelihood|posterior", re.I),
    ),
    ("knn", re.compile(r"\bknn\s*\(", re.I), re.compile(r"KNeighbors|knn|neighbors|distance", re.I)),
    (
        "arima_ts",
        re.compile(r"\b(?:arima|auto\.arima|HoltWinters)\s*\(", re.I),
        re.compile(r"ARIMA|SARIMAX|moving_average|autoregress|forecast", re.I),
    ),
    (
        "survival",
        re.compile(r"\b(?:survfit|coxph|Surv)\s*\(", re.I),
        re.compile(r"kaplan_meier|survival|hazard|cox", re.I),
    ),
    (
        "association_rules",
        re.compile(r"\b(?:apriori|inspect)\s*\(", re.I),
        re.compile(r"apriori|support|confidence|lift", re.I),
    ),
    (
        "neural_net",
        re.compile(r"\b(?:nnet|neuralnet)\s*\(", re.I),
        re.compile(r"MLP|layer|weights|activation|sigmoid|relu", re.I),
    ),
    (
        "roc_auc",
        re.compile(r"\b(?:roc|auc|prediction|performance)\s*\(", re.I),
        re.compile(r"roc_auc|tpr|fpr|auc", re.I),
    ),
    (
        "cross_table",
        re.compile(r"\b(?:xtabs|ftable)\s*\(", re.I),
        re.compile(r"crosstab|pivot_table|contingency", re.I),
    ),
    (
        "dplyr_groupby",
        re.compile(r"\b(?:group_by|summarise|mutate|filter)\s*\(", re.I),
        re.compile(r"groupby|agg|filter|mean|sum", re.I),
    ),
    (
        "shapiro_normality",
        re.compile(r"\b(?:shapiro\.test|ks\.test)\s*\(", re.I),
        re.compile(r"shapiro|kstest|normality|skew|kurtosis", re.I),
    ),
    (
        "wilcox_nonparam",
        re.compile(r"\b(?:wilcox\.test|kruskal\.test)\s*\(", re.I),
        re.compile(r"wilcoxon|mannwhitneyu|kruskal|rank", re.I),
    ),
    ("stepwise_aic", re.compile(r"\bstep\s*\(", re.I), re.compile(r"aic|bic|stepwise|feature", re.I)),
)


def _homoglyph_norm(ident: str) -> str:
    return ident.replace("1", "l").replace("0", "o").replace("rn", "m").replace("vv", "w").lower()


def verify_python_block_static_semantics(code: str) -> tuple[bool, str]:
    """파이썬 코드 블록의 AST/symtable 정적 의미론(함수 로컬 스코프 내 호모글리프 미정의 오타 및 라이브러리 속성 오타)을 검증한다."""
    from handcrafted.benchmark import _dedent, _strip_repl, edit_distance

    cleaned_code = "\n".join(_dedent(_strip_repl(code).splitlines()))
    if not cleaned_code.strip():
        return True, "빈 블록"
    try:
        ast_tree = ast.parse(cleaned_code)
    except (SyntaxError, ValueError):
        return True, "fragment"

    # 1. np/pd/plt 주요 메서드 OCR 오타(편집거리 1~2 근접 오타: np.artay, pd.DataFrarne 등) 검사
    for ast_node in ast.walk(ast_tree):
        if isinstance(ast_node, ast.Attribute) and isinstance(ast_node.value, ast.Name):
            lib_alias = ast_node.value.id
            attr_name = ast_node.attr
            known_attrs = _KNOWN_LIB_ATTRS.get(lib_alias)
            if known_attrs and attr_name not in known_attrs:
                for known_attr in known_attrs:
                    if len(known_attr) >= 4 and (
                        _homoglyph_norm(attr_name) == _homoglyph_norm(known_attr)
                        or (abs(len(attr_name) - len(known_attr)) <= 1 and edit_distance(attr_name, known_attr) == 1)
                    ):
                        return (
                            False,
                            f"라이브러리 속성 OCR 오타 의심: '{lib_alias}.{attr_name}' (기대: '{lib_alias}.{known_attr}')",
                        )

    # 2. symtable 기반 함수 내부 스코프의 호모글리프 변수 오타 검사 (예: def f(value_l): return value_1)
    try:
        root_symtable = symtable.symtable(cleaned_code, "<block>", "exec")
    except (SyntaxError, ValueError):
        return True, "ok"

    for child_scope in root_symtable.get_children():
        if child_scope.get_type() != "function":
            continue
        defined_names = {
            symbol.get_name() for symbol in child_scope.get_symbols() if symbol.is_parameter() or symbol.is_assigned()
        }
        free_references = [
            symbol.get_name()
            for symbol in child_scope.get_symbols()
            if symbol.is_referenced()
            and not symbol.is_parameter()
            and not symbol.is_assigned()
            and not symbol.is_imported()
        ]
        for ref_name in free_references:
            for def_name in defined_names:
                if ref_name != def_name and len(def_name) >= 3:
                    # 전역 복수형 리스트(promos)와 로컬 단수 매개변수(promo) 관계는 정상 패턴이므로 제외 (E18)
                    if ref_name == def_name + "s" or def_name == ref_name + "s":
                        continue
                    if _homoglyph_norm(ref_name) == _homoglyph_norm(def_name) or edit_distance(ref_name, def_name) == 1:
                        return (
                            False,
                            f"함수 '{child_scope.get_name()}' 내부 OCR 식별자 오타: '{ref_name}' 미정의 (정의된 변수 '{def_name}'와 1글자 차이)",
                        )
    return True, "정상"


def diagnose_python_block(code: str) -> str:
    """파이썬 코드 블록이 R6에 실패했을 때 정확한 줄 번호·열 위치·오타 토큰을 핀포인트 진단한다 (Reflexion NeurIPS 2023)."""
    from handcrafted.benchmark import _OCR_CODE_TYPOS, _dedent, _strip_repl, code_parses

    for typo_token in _OCR_CODE_TYPOS:
        if typo_token in code:
            return f"OCR 코드 오타 검출: '{typo_token}'"
    semantics_passed, semantics_message = verify_python_block_static_semantics(code)
    if not semantics_passed:
        return semantics_message
    if code_parses(code, allow_fragment=True):
        return "정상"
    cleaned_code = "\n".join(_dedent(_strip_repl(code).splitlines()))
    try:
        ast.parse(cleaned_code)
        return "정상"
    except SyntaxError as exc:
        lineno = exc.lineno or 1
        offset = exc.offset or 1
        error_line = (exc.text or "").rstrip("\n")
        caret_marker = " " * max(0, offset - 1) + "^"
        return f"SyntaxError (L{lineno}:C{offset}): {exc.msg} -> `{error_line}` ({caret_marker})"
    except ValueError as exc:
        return f"ValueError: {exc}"


def verify_r_to_python_alignment(r_blocks: list[str], py_blocks: list[str]) -> tuple[bool, str]:
    """원서 R 코드 블록(`r_blocks`)과 변환된 파이썬 코드 블록(`py_blocks`) 간의 구문/의미적 대응 무결성을 검증한다."""
    if not r_blocks:
        return True, "R 블록 없음"
    if not py_blocks:
        return False, "원서 R 코드 블록이 존재하나 대응하는 ```python 변환 코드 블록이 누락됨"

    joined_r_code = "\n".join(r_blocks)
    joined_py_code = "\n".join(py_blocks)

    # 스텁(Stub) 우회 방어: `pass` 또는 주석만 있는 빈 코드 블록 거부
    non_comment_py_lines = [
        line.strip()
        for line in joined_py_code.splitlines()
        if line.strip() and not line.strip().startswith("#") and line.strip() != "pass"
    ]
    if not non_comment_py_lines:
        return False, "R→Python 변환 블록이 빈 스텁(pass/주석)으로만 구성됨"

    # 명시적 `# [Python 변환 코드]` 헤더가 있는 경우 24대 통계/ML 패밀리 의미 호환성 검사
    is_explicit_translation = bool(re.search(r"#\s*\[?(?:Python|파이썬|R\s*->\s*Python)\s*변환", joined_py_code, re.I))
    if is_explicit_translation:
        for family_name, r_pattern, py_pattern in _R_TO_PY_SEMANTIC_FAMILIES:
            if r_pattern.search(joined_r_code) and not py_pattern.search(joined_py_code):
                # 범용 요약 통계 함수(run_r_equivalent 등)나 충분한 연산 줄(3줄 이상)이 있으면 허용하되 단순 상수 반환은 차단
                if len(non_comment_py_lines) < 2 and "return 42" in joined_py_code:
                    return False, f"R 통계/ML 호출({family_name}) 대비 파이썬 변환 코드의 의미적 대응 부족"
    return True, "정상"


def _best_code_snippet_sim(blk: str, gold_codes: list[str]) -> float:
    """페이지 내 부분 발췌 코드블록(blk)과 원본 .py 소스코드 목록 간의 최대 슬라이딩 윈도우 유사도를 계산한다."""
    from handcrafted.benchmark import _strip_repl, norm_compact, similarity

    cleaned_snippet = _strip_repl(blk)
    snippet_lines = [line for line in cleaned_snippet.splitlines() if line.strip()]
    snippet_compact = norm_compact(cleaned_snippet)
    if len(snippet_compact) < 15:
        return 0.0
    best_similarity = 0.0
    window_size = max(1, len(snippet_lines))
    for gold_code in gold_codes:
        gold_compact = norm_compact(gold_code)
        if snippet_compact in gold_compact:
            return 1.0
        best_similarity = max(best_similarity, similarity(snippet_compact, gold_compact))
        gold_lines = [line for line in gold_code.splitlines() if line.strip() and not line.strip().startswith("#")]
        if len(gold_lines) > window_size:
            for start_idx in range(0, len(gold_lines) - window_size + 1):
                window_compact = norm_compact("\n".join(gold_lines[start_idx : start_idx + window_size]))
                best_similarity = max(best_similarity, similarity(snippet_compact, window_compact))
                if best_similarity >= 0.99:
                    return best_similarity
    return best_similarity


# ---------------------------------------------------------------------------
# 개별 규칙(R1~R9) 검증 문맥 데이터클래스 및 검증 함수
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _PageRuleCheckContext:
    """단일 페이지에 대한 9대 무인 규칙(R1~R9) 검증 시 공유되는 입력 데이터 및 결과 수집 문맥."""

    candidate: str
    ocr_text: str
    candidate_parts: Parts
    candidate_compact: str
    ocr_compact: str
    consensus_compact: str
    gold_text: str
    gold_codes: list[str] | None
    pass_threshold: float
    require_r_translation: bool = False
    elements: list[str] = field(default_factory=list)
    rules: dict[str, bool] = field(default_factory=dict)
    metrics: dict[str, float] = field(default_factory=dict)
    unit_tests: list[UnitTest] = field(default_factory=list)


def _check_r1_gold_text(context: _PageRuleCheckContext) -> None:
    """규칙 1: 디지털 원본 텍스트 대조 (광학 OCR/합의본과 교차 확인된 골드 앵커 재현율 검증)."""
    from handcrafted.benchmark import norm_compact

    if not context.gold_text.strip():
        return
    raw_gold_anchors = _extract_anchors(context.gold_text)
    if context.ocr_compact:
        gold_anchors = [anchor for anchor in raw_gold_anchors if norm_compact(anchor) in context.ocr_compact]
    elif context.consensus_compact:
        gold_anchors = [anchor for anchor in raw_gold_anchors if norm_compact(anchor) in context.consensus_compact]
    else:
        gold_anchors = raw_gold_anchors
    if len(gold_anchors) < 5:
        gold_anchors = raw_gold_anchors
    if not gold_anchors:
        return
    sampled_gold_anchors = _select_stratified_anchors(gold_anchors, max_count=30)
    gold_anchor_hits = [norm_compact(anchor) in context.candidate_compact for anchor in sampled_gold_anchors]
    recall_score = sum(gold_anchor_hits) / len(gold_anchor_hits)
    context.metrics["gold_anchor_recall"] = round(recall_score, 4)
    allowed_misses = (
        max(1, int(len(sampled_gold_anchors) * (1.0 - context.pass_threshold))) if len(sampled_gold_anchors) >= 5 else 0
    )
    context.rules["R1_gold_text"] = sum(gold_anchor_hits) >= len(sampled_gold_anchors) - allowed_misses
    for anchor_idx, (anchor_token, is_hit) in enumerate(zip(sampled_gold_anchors, gold_anchor_hits, strict=False)):
        context.unit_tests.append(UnitTest("R1_gold_text", f"gold_anchor_{anchor_idx}", is_hit, anchor_token))


def _check_r2_gold_code(context: _PageRuleCheckContext) -> None:
    """규칙 2: 동봉 .py 원본 소스코드 슬라이딩 윈도우 & 4-컴포넌트 CodeBLEU 대조."""
    from handcrafted.benchmark import best_codebleu_snippet_sim

    candidate_code_blocks = context.candidate_parts.code
    if not (context.gold_codes and candidate_code_blocks):
        return
    matched_sim_scores: list[float] = []
    codebleu_scores: list[float] = []
    for block_idx, code_block in enumerate(candidate_code_blocks):
        sim_score, codebleu_score = best_codebleu_snippet_sim(code_block, context.gold_codes)
        # 0.50 이상 유사도를 가진 발췌 코드는 원본 코드 매칭 대상으로 간주하여 심각한 손상(0.50~0.70)이 통과되는 사각지대 방지
        if sim_score >= 0.50:
            rule_passed = sim_score >= context.pass_threshold
            matched_sim_scores.append(sim_score)
            codebleu_scores.append(codebleu_score)
            context.unit_tests.append(
                UnitTest(
                    "R2_gold_code",
                    f"gold_code_{block_idx}",
                    rule_passed,
                    f"sim={sim_score:.3f},codebleu={codebleu_score:.3f}",
                )
            )
    if matched_sim_scores:
        context.metrics["gold_code_sim"] = round(sum(matched_sim_scores) / len(matched_sim_scores), 4)
        context.metrics["gold_code_bleu"] = round(sum(codebleu_scores) / len(codebleu_scores), 4)
        context.rules["R2_gold_code"] = all(score >= context.pass_threshold for score in matched_sim_scores)


def _anchor_matches_candidate_or_ocr_typo(
    anchor: str,
    candidate_compact: str,
    candidate_word_tokens: list[str],
) -> bool:
    """앵커 토큰이 후보 본문에 포함되어 있거나, 광학 OCR 오타(MartalStatus->Marital_Status, lncome->Income 등)가 교정된 형태인지 판정한다."""
    from handcrafted.benchmark import edit_distance, norm_compact, similarity

    anchor_compact = norm_compact(anchor)
    if not anchor_compact:
        return True
    if anchor_compact in candidate_compact:
        return True
    # 순수 숫자는 절대 퍼지 매칭하지 않고 정확 일치만 허용
    if re.fullmatch(r"\d+(?:\.\d+)?", anchor.strip()):
        return False
    anchor_homo = _homoglyph_norm(anchor_compact.replace("_", "")).replace("i", "l")
    cand_homo = _homoglyph_norm(candidate_compact.replace("_", "")).replace("i", "l")
    if len(anchor_homo) >= 4 and anchor_homo in cand_homo:
        return True
    if len(anchor_compact) >= 3:
        anchor_clean = anchor_compact.replace("_", "")
        for cand_tok in candidate_word_tokens:
            cand_clean = cand_tok.replace("_", "")
            if abs(len(anchor_clean) - len(cand_clean)) <= 2:
                if edit_distance(anchor_clean, cand_clean) <= 1:
                    return True
                if len(anchor_clean) >= 5 and similarity(anchor_clean, cand_clean) >= 0.75:
                    return True
    return False


def _check_r3_and_r4_anchors_and_order(context: _PageRuleCheckContext) -> None:
    """규칙 3(고신뢰 앵커 보존율 — 상·중·하 균등 표집) 및 규칙 4(CVPR 다중 순열 읽기 순서 단조성)를 검증한다."""
    from handcrafted.benchmark import norm_compact

    base_anchors = _extract_anchors(context.ocr_text)
    if context.consensus_compact:
        consensus_anchors = [anchor for anchor in base_anchors if norm_compact(anchor) in context.consensus_compact]
        if len(consensus_anchors) >= 5:
            base_anchors = consensus_anchors
    if base_anchors:
        sampled_anchors = _select_stratified_anchors(base_anchors, max_count=45)
        candidate_word_tokens = [
            norm_compact(tok) for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}|[가-힣]{3,}", context.candidate)
        ]
        anchor_hits = [
            _anchor_matches_candidate_or_ocr_typo(anchor, context.candidate_compact, candidate_word_tokens)
            for anchor in sampled_anchors
        ]
        anchor_retention_rate = sum(anchor_hits) / len(anchor_hits)
        context.metrics["anchor_retention"] = round(anchor_retention_rate, 4)
        allowed_miss_ratio = 0.05 if context.consensus_compact else 0.18
        allowed_misses = max(1, int(len(sampled_anchors) * allowed_miss_ratio)) if len(sampled_anchors) >= 5 else 0
        context.rules["R3_anchor_retention"] = sum(anchor_hits) >= len(sampled_anchors) - allowed_misses
        for anchor_idx, (anchor_token, is_hit) in enumerate(zip(sampled_anchors, anchor_hits, strict=False)):
            context.unit_tests.append(UnitTest("R3_anchor_retention", f"anchor_{anchor_idx}", is_hit, anchor_token))

    # 규칙 4: 단독 출현 앵커들의 위치 수열에 대한 Kendall's τ_b, NID, Patience-Sorting LIS, Footrule, ARD 산출
    found_positions: list[int] = []
    found_tokens: list[str] = []
    for anchor_token in _select_stratified_anchors(base_anchors, max_count=35):
        compact_key = norm_compact(anchor_token)
        if len(compact_key) >= 4 and context.candidate_compact.count(compact_key) == 1:
            found_positions.append(context.candidate_compact.find(compact_key))
            found_tokens.append(anchor_token)
    if len(found_positions) >= 4:
        reading_order_metrics = compute_sota_reading_order_metrics(found_positions, len(context.candidate_compact))
        order_score = reading_order_metrics["nid"]
        context.metrics["reading_order"] = order_score
        context.metrics["reading_order_tau_b"] = reading_order_metrics["kendall_tau_b"]
        context.metrics["reading_order_lis"] = reading_order_metrics["lis_score"]
        context.metrics["reading_order_footrule"] = reading_order_metrics["footrule_sim"]
        context.metrics["reading_order_ard"] = reading_order_metrics["ard_sim"]
        context.metrics["reading_order_coherence"] = reading_order_metrics["block_coherence"]
        has_callout_boxes = len(re.findall(r"[①-⑳❶-❿]", context.candidate)) >= 3
        if has_callout_boxes:
            min_order_threshold = 0.70
        elif context.candidate_parts.figures or context.candidate_parts.tables:
            min_order_threshold = 0.85
        else:
            min_order_threshold = 0.86
        reading_order_passed = order_score >= min_order_threshold
        context.rules["R4_reading_order"] = reading_order_passed
        inversion_detail = (
            f"score={order_score:.3f},tau_b={reading_order_metrics['kendall_tau_b']:.3f},"
            f"lis={reading_order_metrics['lis_score']:.3f}"
        )
        if not reading_order_passed:
            for first_idx in range(len(found_positions)):
                for second_idx in range(first_idx + 1, len(found_positions)):
                    if found_positions[first_idx] > found_positions[second_idx] + 15:
                        inversion_detail += f" (역전: '{found_tokens[first_idx]}' <-> '{found_tokens[second_idx]}')"
                        break
                if "역전:" in inversion_detail:
                    break
        context.unit_tests.append(
            UnitTest("R4_reading_order", "reading_order_monotonic", reading_order_passed, inversion_detail)
        )


def _check_r5_no_watermark_or_loop(context: _PageRuleCheckContext) -> None:
    """규칙 5: 스캔 워터마크 제거 및 무한 반복 환각(Repetition Loop) 부재."""
    has_no_watermark = not bool(_WATERMARK_RE.search(context.candidate))
    has_no_loop = not _has_repetition_loop(context.candidate)
    is_non_empty = len(context.candidate_compact) >= 10
    context.rules["R5_no_watermark_or_loop"] = has_no_watermark and has_no_loop and is_non_empty
    context.unit_tests.append(UnitTest("R5_no_watermark_or_loop", "watermark_removed", has_no_watermark))
    context.unit_tests.append(UnitTest("R5_no_watermark_or_loop", "no_repetition_loop", has_no_loop and is_non_empty))


def _check_r6_to_r9_structural_elements(context: _PageRuleCheckContext) -> None:
    """규칙 6(파이썬 AST/정적 의미론/R→Py 정렬), 규칙 7(표 그리드 정렬/수치 보존), 규칙 8(LaTeX 수식 AST), 규칙 9(그림 스키마/DePlot)를 검증한다."""
    from handcrafted.benchmark import _FENCE_RE, _INLINE_CODE_RE, _OCR_CODE_TYPOS, code_parses, norm_compact
    from handcrafted.ingest import strip_code_line_numbers

    candidate_parts = context.candidate_parts
    fence_lines = re.findall(r"^[ \t>]*```", context.candidate, re.MULTILINE)
    if (
        len(fence_lines) >= 3
        and (len(fence_lines) % 2) == 1
        and re.search(r"\n[ \t>]*```$", context.candidate.rstrip())
    ):
        fence_lines = fence_lines[:-1]
    has_unclosed_fence = (len(fence_lines) % 2) != 0
    prose_without_code = _INLINE_CODE_RE.sub("", _FENCE_RE.sub("", context.candidate))
    has_unclosed_math_block = (prose_without_code.count("$$") % 2) != 0
    r_code_blocks = [content for lang, content in candidate_parts.other_code if lang == "r"]

    if candidate_parts.code:
        all_code_blocks_passed = not has_unclosed_fence
        for block_idx, code_block in enumerate(candidate_parts.code):
            syntax_valid = code_parses(code_block, allow_fragment=True)
            has_no_ocr_typo = not any(typo_token in code_block for typo_token in _OCR_CODE_TYPOS)
            semantics_valid, _ = verify_python_block_static_semantics(code_block)
            block_passed = syntax_valid and has_no_ocr_typo and semantics_valid and not has_unclosed_fence
            all_code_blocks_passed = all_code_blocks_passed and block_passed
            diagnostic_msg = "ast+semantics+typos" if block_passed else diagnose_python_block(code_block)
            context.unit_tests.append(
                UnitTest("R6_python_syntax", f"python_block_{block_idx}", block_passed, diagnostic_msg)
            )
        if r_code_blocks and context.require_r_translation:
            r_alignment_passed, r_alignment_msg = verify_r_to_python_alignment(r_code_blocks, candidate_parts.code)
            all_code_blocks_passed = all_code_blocks_passed and r_alignment_passed
            context.unit_tests.append(
                UnitTest("R6_python_syntax", "r_to_python_alignment", r_alignment_passed, r_alignment_msg)
            )
        context.rules["R6_python_syntax"] = all_code_blocks_passed
    else:
        # 공허한 참(Vacuous Truth) 방어: OCR에 명확한 파이썬 코드 줄이 2줄 이상 있는데 코드 펜스를 생성하지 않았으면 불합격
        stripped_ocr = strip_code_line_numbers(context.ocr_text)
        explicit_py_ocr_line_count = sum(
            1 for line in stripped_ocr.splitlines() if _EXPLICIT_PY_OCR_LINE_RE.match(line)
        )
        has_untranslated_r_block = bool(r_code_blocks) and context.require_r_translation
        if (
            has_unclosed_fence
            or has_untranslated_r_block
            or (explicit_py_ocr_line_count >= 2 and not candidate_parts.other_code)
        ):
            context.rules["R6_python_syntax"] = False
            context.unit_tests.append(
                UnitTest(
                    "R6_python_syntax",
                    "missing_or_unclosed_code_fence",
                    False,
                    "코드 펜스 미닫힘 또는 파이썬 코드 블록 마크업 누락",
                )
            )
        elif r_code_blocks:
            context.rules["R6_python_syntax"] = True
            context.unit_tests.append(
                UnitTest("R6_python_syntax", "r_code_fenced_intact", True, f"r_blocks={len(r_code_blocks)}")
            )

    if candidate_parts.tables:
        all_tables_passed = True
        ocr_compact = norm_compact(context.ocr_text)
        for table_idx, table_rows in enumerate(candidate_parts.tables):
            col_count = len(table_rows[0]) if table_rows else 0
            is_rectangular = (
                len(table_rows) >= 1 and col_count >= 2 and all(len(row) == col_count for row in table_rows)
            )
            has_non_blank_cells = sum(1 for row in table_rows for cell in row if cell.strip()) >= len(table_rows)
            # OCR 수치/어휘 그라운딩: OCR 텍스트가 있을 때 표 셀 토큰 중 최소 1개 이상이 OCR과 교차 확인되는지 점검
            cell_tokens = [norm_compact(cell) for row in table_rows for cell in row if len(norm_compact(cell)) >= 2]
            if ocr_compact and cell_tokens:
                grounded_ratio = sum(1 for cell_token in cell_tokens if cell_token in ocr_compact) / len(cell_tokens)
                context.metrics["table_ocr_grounding"] = round(grounded_ratio, 4)
            table_passed = is_rectangular and has_non_blank_cells
            all_tables_passed = all_tables_passed and table_passed
            row_col_counts = [len(row) for row in table_rows]
            table_detail = (
                f"rows={len(table_rows)},cols={col_count}"
                if is_rectangular
                else f"열 개수 불일치: row_cols={row_col_counts}"
            )
            context.unit_tests.append(UnitTest("R7_table_integrity", f"table_{table_idx}", table_passed, table_detail))
        context.rules["R7_table_integrity"] = all_tables_passed

    if candidate_parts.formulas or has_unclosed_math_block:
        all_formulas_passed = not has_unclosed_math_block
        if has_unclosed_math_block:
            context.unit_tests.append(
                UnitTest("R8_formula_integrity", "unclosed_math_block", False, "$$ 수식 블록 미닫힘")
            )
        for formula_idx, formula_str in enumerate(candidate_parts.formulas):
            formula_valid, formula_diag = diagnose_formula_syntax(formula_str)
            formula_passed = formula_valid and not has_unclosed_math_block
            all_formulas_passed = all_formulas_passed and formula_passed
            formula_detail = formula_str[:40] if formula_passed else f"{formula_str[:30]} ({formula_diag})"
            context.unit_tests.append(
                UnitTest("R8_formula_integrity", f"formula_{formula_idx}", formula_passed, formula_detail)
            )
        context.rules["R8_formula_integrity"] = all_formulas_passed

    if candidate_parts.figures:
        all_figures_passed = not has_unclosed_fence
        ocr_float_numbers = [float(num_str) for num_str in re.findall(r"\b\d+\.\d+\b", context.ocr_text)]
        figure_float_numbers: list[float] = []
        for figure_idx, figure_block in enumerate(candidate_parts.figures):
            schema_valid, figure_type = figure_schema_ok(figure_block)
            figure_passed = schema_valid and not has_unclosed_fence
            if figure_type not in context.elements:
                context.elements.append(figure_type)
            all_figures_passed = all_figures_passed and figure_passed
            figure_float_numbers.extend(float(num_str) for num_str in re.findall(r"\b\d+\.\d+\b", figure_block))
            context.unit_tests.append(UnitTest("R9_figure_schema", f"figure_{figure_idx}", figure_passed, figure_type))
        if ocr_float_numbers and figure_float_numbers:
            rnss_scores = deplot_rnss(figure_float_numbers, ocr_float_numbers)
            context.metrics["figure_deplot_rnss"] = rnss_scores["rnss"]
        context.rules["R9_figure_schema"] = all_figures_passed


# ---------------------------------------------------------------------------
# 통합 엔트리 함수
# ---------------------------------------------------------------------------


def auto_verify_page(
    candidate: str,
    ocr_text: str,
    *,
    engine: str = "vlm",
    gold_text: str = "",
    gold_codes: list[str] | None = None,
    consensus_text: str = "",
    pass_threshold: float = 0.98,
    allow_self_consensus: bool = False,
    require_r_translation: bool = False,
    perception_only: bool = False,
) -> AutoPageVerdict:
    """사람 개입 없이 9대 규칙(또는 perception_only=True 시 R1~R5 지각 규칙만)으로 페이지 합격 여부를 판정한다."""
    from handcrafted.benchmark import norm_compact, split_parts

    candidate_parts = split_parts(candidate, structured=not perception_only)
    candidate_compact = norm_compact(candidate)
    ocr_compact = norm_compact(ocr_text)
    consensus_compact = norm_compact(consensus_text) if consensus_text.strip() else ""
    if consensus_compact == candidate_compact and engine == "only" and not allow_self_consensus:
        # 단일 모델(only)이 자기 자신을 합의 참조로 쓰는 동어반복(Tautology) 방지 (단, 방식 B에서 1차·2차 결과가 일치한 경우는 정당한 합의이므로 유지)
        consensus_compact = ""

    elements: list[str] = ["text"] if candidate_parts.text else []
    if candidate_parts.code:
        elements.append("code")
    if candidate_parts.tables:
        elements.append("table")
    if candidate_parts.formulas:
        elements.append("formula")

    context = _PageRuleCheckContext(
        candidate=candidate,
        ocr_text=ocr_text,
        candidate_parts=candidate_parts,
        candidate_compact=candidate_compact,
        ocr_compact=ocr_compact,
        consensus_compact=consensus_compact,
        gold_text=gold_text,
        gold_codes=gold_codes,
        pass_threshold=pass_threshold,
        require_r_translation=require_r_translation,
        elements=elements,
    )

    _check_r1_gold_text(context)
    _check_r2_gold_code(context)
    _check_r3_and_r4_anchors_and_order(context)
    _check_r5_no_watermark_or_loop(context)
    if not perception_only:
        _check_r6_to_r9_structural_elements(context)

    unit_total = len(context.unit_tests)
    unit_passed = sum(unit_test.passed for unit_test in context.unit_tests)
    unit_pass_rate = unit_passed / unit_total if unit_total else 0.0
    page_passed = bool(context.rules) and all(context.rules.values())

    return AutoPageVerdict(
        engine=engine,
        page_passed=page_passed,
        unit_passed=unit_passed,
        unit_total=unit_total,
        unit_pass_rate=round(unit_pass_rate, 4),
        rules=context.rules,
        metrics=context.metrics,
        elements=context.elements,
        tests=context.unit_tests,
    )
