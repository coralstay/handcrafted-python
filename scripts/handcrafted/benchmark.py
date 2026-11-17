"""페이지 단위 인식 품질 채점 (CVPR / ECCV / ICDAR / ACL SOTA 문서 파싱 벤치마크 지표 통합).

후보 출력(Vision OCR 텍스트 / VLM 마크다운)과 GT 마크다운을 요소별로 분해해 비교한다.

    글(text)        : 문자 오류율 CER, 정규화 편집 유사도 NED (1-NED), BLEU-4,
                      Kuhn-Munkres 이분 매칭 기반 블록 정렬 NED (OmniDocBench CVPR 2025)
    코드(code)      : 코드 블록 CER + ast.parse 통과 여부 + 4-컴포넌트 CodeBLEU (Ren et al. 2020)
    표(table)       : 셀 삼중항 F1 + Zhang-Shasha 순서 트리 편집 거리 TEDS / TEDS-Struct (ECCV 2020)
                      + Factored 2D-MSS 기반 GriTS_Top / GriTS_Con (CVPR 2022 / ICDAR 2023)
    수식(formula)   : LaTeX 연산자-피연산자 AST 정규화 편집 유사도 (Im2LaTeX / Nougat)
                      + 공간 문맥 토큰 트리 이분 매칭 CDM F1 (CVPR 2025)
    그림·그래픽·차트·그래프 : labels.json 의 facts 재현율 + DePlot RNSS / RMS (ACL 2023)

페이지 합격 = GT 에 존재하는 모든 요소가 사전 등록 기준(manifest.criteria)을 통과.
"""

from __future__ import annotations

import ast
import io
import keyword
import math
import re
import tokenize
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from handcrafted.ingest import strip_code_line_numbers

try:  # 있으면 C 구현으로 수십 배 빠르게
    from rapidfuzz.distance import Levenshtein as _RF  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - 선택 의존성
    _RF = None

_FENCE_RE = re.compile(r"```([\w+-]*)[^\n]*\n(.*?)```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_MATH_BLOCK_RE = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
_MATH_INLINE_RE = re.compile(r"(?<![\\$\w])\$(?!\$|\s)([^$\n]+?)(?<!\\|\s)\$(?!\$|\d)")
_TABLE_SEP_RE = re.compile(r"^\s*\|?(\s*:?-{2,}:?\s*\|)+\s*:?-*:?\s*\|?\s*$")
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
_OCR_CODE_TYPOS = (
    "np.artay",
    "np.arroy",
    "pd.DataFrarne",
    "plt.pl0t",
    "imporf ",
    "defaul1",
    "returm ",
    "retrun ",
    "prinf(",
)


# ---------------------------------------------------------------------------
# 기본 거리 · NED · BLEU-4 · Kuhn-Munkres Hungarian 이분 매칭 (OmniDocBench CVPR 2025)
# ---------------------------------------------------------------------------


def edit_distance(a: str, b: str) -> int:
    if _RF is not None:
        return int(_RF.distance(a, b))
    if len(a) < len(b):
        a, b = b, a
    prev_row = list(range(len(b) + 1))
    for row_idx, char_a in enumerate(a, 1):
        curr_row = [row_idx]
        for col_idx, char_b in enumerate(b, 1):
            deletion_cost = prev_row[col_idx] + 1
            insertion_cost = curr_row[col_idx - 1] + 1
            substitution_cost = prev_row[col_idx - 1] + (char_a != char_b)
            curr_row.append(min(deletion_cost, insertion_cost, substitution_cost))
        prev_row = curr_row
    return prev_row[-1]


def cer(candidate: str, reference: str) -> float:
    """문자 오류율 = 편집거리 / 참조 길이 (참조가 비면 후보도 비어야 0)."""
    if not reference:
        return 0.0 if not candidate else 1.0
    return edit_distance(candidate, reference) / len(reference)


def similarity(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    max_len = max(len(a), len(b))
    min_len = min(len(a), len(b))
    # 길이 차이가 극단적이거나 무한 반복 루프(>4000자)인 경우 O(N*M) 순수 파이썬 DP 병목 방지
    if _RF is None and max_len > 4000:
        if min_len / max_len < 0.25:
            return 0.0
        a = a[:4000]
        b = b[:4000]
        max_len = max(len(a), len(b))
    return 1.0 - edit_distance(a, b) / max_len


def ned(candidate: str, reference: str) -> float:
    """OmniDocBench (CVPR 2025) 표준 정규화 편집 유사도 S_NED = 1 - d_L(c, r) / max(|c|, |r|)."""
    return similarity(candidate, reference)


def bleu4(candidate: str, reference: str) -> float:
    """문서 전사 평가용 문자/토큰 하이브리드 BLEU-4 (Papineni et al. ACL 2002; Chen & Cherry 2014 method-1 평활화)."""
    tokens_cand = re.findall(r"[A-Za-z0-9_]+|[가-힣]|[^\sA-Za-z0-9_가-힣]", norm_text(candidate))
    tokens_ref = re.findall(r"[A-Za-z0-9_]+|[가-힣]|[^\sA-Za-z0-9_가-힣]", norm_text(reference))
    if not tokens_ref:
        return 1.0 if not tokens_cand else 0.0
    if not tokens_cand:
        return 0.0
    brevity_penalty = 1.0 if len(tokens_cand) > len(tokens_ref) else math.exp(1.0 - len(tokens_ref) / len(tokens_cand))
    log_precision_sum = 0.0
    max_ngram_order = min(4, len(tokens_cand), len(tokens_ref))
    for ngram_order in range(1, max_ngram_order + 1):
        counts_cand = Counter(
            tuple(tokens_cand[idx : idx + ngram_order]) for idx in range(len(tokens_cand) - ngram_order + 1)
        )
        counts_ref = Counter(
            tuple(tokens_ref[idx : idx + ngram_order]) for idx in range(len(tokens_ref) - ngram_order + 1)
        )
        overlap_count = sum((counts_cand & counts_ref).values())
        total_cand_ngrams = max(1, sum(counts_cand.values()))
        # Chen & Cherry (2014) method-1 smoothing (+0.1)
        smoothed_precision = (overlap_count + 0.1) / (total_cand_ngrams + 0.1)
        log_precision_sum += math.log(smoothed_precision) / max_ngram_order
    return round(brevity_penalty * math.exp(log_precision_sum), 4)


def hungarian_min_cost_match(cost_matrix: list[list[float]]) -> list[tuple[int, int]]:
    """Kuhn (1955) / Munkres (1957) O(n^3) 최소 비용 이분 매칭 알고리즘 (순수 표준 라이브러리 구현)."""
    if not cost_matrix or not cost_matrix[0]:
        return []
    orig_num_rows = len(cost_matrix)
    orig_num_cols = len(cost_matrix[0])
    transposed = orig_num_rows > orig_num_cols
    if transposed:
        working_matrix = [
            [float(cost_matrix[row_idx][col_idx]) for row_idx in range(orig_num_rows)]
            for col_idx in range(orig_num_cols)
        ]
        num_rows, num_cols = orig_num_cols, orig_num_rows
    else:
        working_matrix = [
            [float(cost_matrix[row_idx][col_idx]) for col_idx in range(orig_num_cols)]
            for row_idx in range(orig_num_rows)
        ]
        num_rows, num_cols = orig_num_rows, orig_num_cols

    row_potentials = [0.0] * (num_rows + 1)
    col_potentials = [0.0] * (num_cols + 1)
    col_to_row_match = [0] * (num_cols + 1)
    augmenting_prev_col = [0] * (num_cols + 1)

    for row_idx in range(1, num_rows + 1):
        col_to_row_match[0] = row_idx
        current_col = 0
        min_slack_by_col = [math.inf] * (num_cols + 1)
        visited_cols = [False] * (num_cols + 1)
        while True:
            visited_cols[current_col] = True
            matched_row = col_to_row_match[current_col]
            min_delta = math.inf
            next_col = 0
            matched_row_costs = working_matrix[matched_row - 1]
            for col_idx in range(1, num_cols + 1):
                if not visited_cols[col_idx]:
                    reduced_cost = (
                        matched_row_costs[col_idx - 1] - row_potentials[matched_row] - col_potentials[col_idx]
                    )
                    if reduced_cost < min_slack_by_col[col_idx]:
                        min_slack_by_col[col_idx] = reduced_cost
                        augmenting_prev_col[col_idx] = current_col
                    if min_slack_by_col[col_idx] < min_delta:
                        min_delta = min_slack_by_col[col_idx]
                        next_col = col_idx
            for col_idx in range(num_cols + 1):
                if visited_cols[col_idx]:
                    row_potentials[col_to_row_match[col_idx]] += min_delta
                    col_potentials[col_idx] -= min_delta
                else:
                    min_slack_by_col[col_idx] -= min_delta
            current_col = next_col
            if col_to_row_match[current_col] == 0:
                break
        while True:
            prev_col = augmenting_prev_col[current_col]
            col_to_row_match[current_col] = col_to_row_match[prev_col]
            current_col = prev_col
            if current_col == 0:
                break

    matches: list[tuple[int, int]] = []
    for col_idx in range(1, num_cols + 1):
        if col_to_row_match[col_idx] > 0:
            row_idx_0 = col_to_row_match[col_idx] - 1
            col_idx_0 = col_idx - 1
            matches.append((col_idx_0, row_idx_0) if transposed else (row_idx_0, col_idx_0))
    matches.sort()
    return matches


def _segment_paragraph_blocks(text: str) -> list[str]:
    """문서를 문단/블록 단위로 분할하되, OCR 줄바꿈 파편화로 쪼개진 인접 문장 조각을 사전 병합(Adjacency Pre-Merge)한다."""
    raw_blocks = [norm_text(chunk) for chunk in re.split(r"\n\s*\n+", text.strip()) if norm_text(chunk)]
    if not raw_blocks:
        raw_blocks = [norm_text(line) for line in text.splitlines() if norm_text(line)]
    if len(raw_blocks) <= 1:
        return raw_blocks
    merged_blocks: list[str] = []
    for block in raw_blocks:
        if (
            merged_blocks
            and len(merged_blocks[-1]) < 90
            and not re.search(r"[.?!。:]$", merged_blocks[-1])
            and not re.match(r"^(?:\d+[.)]|[-*•])", block)
        ):
            merged_blocks[-1] = f"{merged_blocks[-1]} {block}"
        else:
            merged_blocks.append(block)
    return merged_blocks


def bipartite_ned_score(candidate: str, reference: str) -> dict[str, float]:
    """OmniDocBench (CVPR 2025) 방식 블록 이분 매칭 Macro/Micro NED 점수를 산출한다."""
    cand_blocks = _segment_paragraph_blocks(candidate)
    ref_blocks = _segment_paragraph_blocks(reference)
    if not ref_blocks and not cand_blocks:
        return {"macro_ned": 1.0, "micro_ned": 1.0, "matched_pairs": 0.0, "unmatched_cand": 0.0, "unmatched_ref": 0.0}
    if not ref_blocks or not cand_blocks:
        return {
            "macro_ned": 0.0,
            "micro_ned": 0.0,
            "matched_pairs": 0.0,
            "unmatched_cand": float(len(cand_blocks)),
            "unmatched_ref": float(len(ref_blocks)),
        }

    # 인접 블록이 1개 블록으로 병합/분할된 경우(Adjacency Span Pre-Merge) 보정
    if len(cand_blocks) > len(ref_blocks):
        block_idx = 0
        healed_cand_blocks: list[str] = []
        while block_idx < len(cand_blocks):
            if block_idx + 1 < len(cand_blocks):
                merged_pair = f"{cand_blocks[block_idx]} {cand_blocks[block_idx + 1]}"
                best_single_sim = max(similarity(cand_blocks[block_idx], ref_block) for ref_block in ref_blocks)
                best_merged_sim = max(similarity(merged_pair, ref_block) for ref_block in ref_blocks)
                if best_merged_sim > best_single_sim + 0.12:
                    healed_cand_blocks.append(merged_pair)
                    block_idx += 2
                    continue
            healed_cand_blocks.append(cand_blocks[block_idx])
            block_idx += 1
        cand_blocks = healed_cand_blocks

    cost_matrix = [
        [edit_distance(cand_block, ref_block) / max(len(cand_block), len(ref_block), 1) for ref_block in ref_blocks]
        for cand_block in cand_blocks
    ]
    matches = hungarian_min_cost_match(cost_matrix)
    matched_cand_indices = {cand_idx for cand_idx, _ in matches}
    matched_ref_indices = {ref_idx for _, ref_idx in matches}

    block_similarities: list[float] = []
    total_edit_dist = 0
    total_max_len = 0
    for cand_idx, ref_idx in matches:
        block_edit_dist = edit_distance(cand_blocks[cand_idx], ref_blocks[ref_idx])
        max_block_len = max(len(cand_blocks[cand_idx]), len(ref_blocks[ref_idx]), 1)
        block_similarities.append(1.0 - block_edit_dist / max_block_len)
        total_edit_dist += block_edit_dist
        total_max_len += max_block_len
    for cand_idx in range(len(cand_blocks)):
        if cand_idx not in matched_cand_indices:
            block_similarities.append(0.0)
            total_edit_dist += len(cand_blocks[cand_idx])
            total_max_len += len(cand_blocks[cand_idx])
    for ref_idx in range(len(ref_blocks)):
        if ref_idx not in matched_ref_indices:
            block_similarities.append(0.0)
            total_edit_dist += len(ref_blocks[ref_idx])
            total_max_len += len(ref_blocks[ref_idx])

    macro_ned = sum(block_similarities) / len(block_similarities) if block_similarities else 1.0
    micro_ned = max(0.0, 1.0 - total_edit_dist / max(total_max_len, 1))
    return {
        "macro_ned": round(macro_ned, 4),
        "micro_ned": round(micro_ned, 4),
        "matched_pairs": float(len(matches)),
        "unmatched_cand": float(len(cand_blocks) - len(matched_cand_indices)),
        "unmatched_ref": float(len(ref_blocks) - len(matched_ref_indices)),
    }


def norm_text(s: str) -> str:
    normalized = unicodedata.normalize("NFKC", s)
    normalized = normalized.replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"')
    normalized = re.sub(r"[#*_>`|]", " ", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def norm_compact(s: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).lower()


# ---------------------------------------------------------------------------
# CVPR 2025 Formula CDM & LaTeX 연산자-피연산자 AST 정규화 (Wang et al. CVPR 2025)
# ---------------------------------------------------------------------------

_LATEX_IGNORED_CMDS = {
    "\\left",
    "\\right",
    "\\bigl",
    "\\bigr",
    "\\Bigl",
    "\\Bigr",
    "\\biggl",
    "\\biggr",
    "\\Biggl",
    "\\Biggr",
    "\\displaystyle",
    "\\textstyle",
    "\\scriptstyle",
    "\\scriptscriptstyle",
    "\\,",
    "\\;",
    "\\:",
    "\\!",
    "\\quad",
    "\\qquad",
    "\\limits",
    "\\nolimits",
}
_LATEX_FONT_WRAPPERS = {
    "\\text",
    "\\mathrm",
    "\\mathbf",
    "\\mathit",
    "\\mathsf",
    "\\mathtt",
    "\\bm",
    "\\boldsymbol",
    "\\operatorname",
    "\\mbox",
    "\\hbox",
}
_LATEX_CMD_ALIASES = {
    "\\dfrac": "\\frac",
    "\\tfrac": "\\frac",
    "\\cfrac": "\\frac",
    "\\ge": "\\geq",
    "\\le": "\\leq",
    "\\ne": "\\neq",
    "\\to": "\\rightarrow",
    "\\gets": "\\leftarrow",
    "\\iff": "\\Leftrightarrow",
    "\\implies": "\\Rightarrow",
    "\\land": "\\wedge",
    "\\lor": "\\vee",
    "\\lnot": "\\neg",
    "\\varepsilon": "\\epsilon",
    "\\varphi": "\\phi",
}
_LATEX_TOKEN_RE = re.compile(r"\\[A-Za-z]+|\\.|[0-9]+(?:\.[0-9]+)?|[A-Za-z]|[가-힣]+|[^\s]")


@dataclass
class _LatexNode:
    kind: str  # tok | group | frac | sqrt | subsup
    val: str = ""
    children: list[_LatexNode] = field(default_factory=list)
    sub: _LatexNode | None = None
    sup: _LatexNode | None = None


def _tokenize_latex(s: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", s)
    normalized = (
        normalized.replace("−", "-")
        .replace("×", "\\times ")
        .replace("÷", "\\div ")
        .replace("≤", "\\leq ")
        .replace("≥", "\\geq ")
    )
    raw_tokens = _LATEX_TOKEN_RE.findall(normalized)
    filtered_tokens: list[str] = []
    for token in raw_tokens:
        if token in _LATEX_IGNORED_CMDS:
            continue
        filtered_tokens.append(_LATEX_CMD_ALIASES.get(token, token))
    return filtered_tokens


def _parse_latex_seq(tokens: list[str], pos: int = 0, stop: str | None = None) -> tuple[list[_LatexNode], int]:
    nodes: list[_LatexNode] = []
    over_split_idx: int | None = None

    def take_arg(cursor_pos: int) -> tuple[_LatexNode, int]:
        if cursor_pos >= len(tokens):
            return _LatexNode("group", ""), cursor_pos
        token = tokens[cursor_pos]
        if token == "{":
            inner_nodes, next_pos = _parse_latex_seq(tokens, cursor_pos + 1, stop="}")
            if len(inner_nodes) == 1 and inner_nodes[0].kind != "subsup":
                return inner_nodes[0], next_pos
            return _LatexNode("group", "", inner_nodes), next_pos
        return _LatexNode("tok", token), cursor_pos + 1

    while pos < len(tokens):
        token = tokens[pos]
        if stop and token == stop:
            pos += 1
            break
        if token == "{":
            inner_nodes, pos = _parse_latex_seq(tokens, pos + 1, stop="}")
            if len(inner_nodes) == 1 and inner_nodes[0].kind != "subsup":
                nodes.append(inner_nodes[0])
            else:
                nodes.append(_LatexNode("group", "", inner_nodes))
        elif token == "\\over":
            over_split_idx = len(nodes)
            pos += 1
        elif token in _LATEX_FONT_WRAPPERS:
            arg_node, pos = take_arg(pos + 1)
            if arg_node.kind == "group":
                nodes.extend(arg_node.children)
            else:
                nodes.append(arg_node)
        elif token == "\\frac":
            pos += 1
            # \frac12 같은 비괄호 단축 표기 처리
            if pos < len(tokens) and re.fullmatch(r"\d{2}", tokens[pos]):
                digit_pair = tokens[pos]
                pos += 1
                nodes.append(
                    _LatexNode("frac", "\\frac", [_LatexNode("tok", digit_pair[0]), _LatexNode("tok", digit_pair[1])])
                )
            else:
                numerator_node, pos = take_arg(pos)
                denominator_node, pos = take_arg(pos)
                nodes.append(_LatexNode("frac", "\\frac", [numerator_node, denominator_node]))
        elif token == "\\sqrt":
            pos += 1
            degree_node: _LatexNode | None = None
            if pos < len(tokens) and tokens[pos] == "[":
                degree_nodes, pos = _parse_latex_seq(tokens, pos + 1, stop="]")
                degree_node = _LatexNode("group", "", degree_nodes)
            radicand_node, pos = take_arg(pos)
            sqrt_children = [degree_node, radicand_node] if degree_node is not None else [radicand_node]
            nodes.append(_LatexNode("sqrt", "\\sqrt", sqrt_children))
        elif token in ("_", "^") and nodes:
            base_node = nodes.pop()
            if base_node.kind != "subsup":
                base_node = _LatexNode("subsup", "", [base_node])
            script_node, pos = take_arg(pos + 1)
            if token == "_":
                base_node.sub = script_node
            else:
                base_node.sup = script_node
            nodes.append(base_node)
        else:
            nodes.append(_LatexNode("tok", token))
            pos += 1

    if over_split_idx is not None:
        numerator_group = _LatexNode("group", "", nodes[:over_split_idx])
        denominator_group = _LatexNode("group", "", nodes[over_split_idx:])
        nodes = [_LatexNode("frac", "\\frac", [numerator_group, denominator_group])]
    return nodes, pos


def _ast_to_canonical_latex(nodes: list[_LatexNode]) -> str:
    canonical_parts: list[str] = []
    for node in nodes:
        if node.kind == "tok":
            canonical_parts.append(node.val)
        elif node.kind == "group":
            canonical_parts.append(_ast_to_canonical_latex(node.children))
        elif node.kind == "frac":
            numerator_str = _ast_to_canonical_latex([node.children[0]]) if node.children else ""
            denominator_str = _ast_to_canonical_latex([node.children[1]]) if len(node.children) > 1 else ""
            canonical_parts.append(f"({numerator_str})/({denominator_str})")
        elif node.kind == "sqrt":
            if len(node.children) == 2:
                degree_str = _ast_to_canonical_latex([node.children[0]])
                radicand_str = _ast_to_canonical_latex([node.children[1]])
                canonical_parts.append(f"\\sqrt[{degree_str}]{{{radicand_str}}}")
            else:
                radicand_str = _ast_to_canonical_latex([node.children[0]]) if node.children else ""
                canonical_parts.append(f"\\sqrt{{{radicand_str}}}")
        elif node.kind == "subsup":
            base_str = _ast_to_canonical_latex(node.children)
            # 가환적 첨자 순서 정규화: 항상 _{sub}^{sup} 순서로 통일 (x^2_i == x_i^2)
            subscript_str = f"_{{{_ast_to_canonical_latex([node.sub])}}}" if node.sub is not None else ""
            superscript_str = f"^{{{_ast_to_canonical_latex([node.sup])}}}" if node.sup is not None else ""
            canonical_parts.append(f"{base_str}{subscript_str}{superscript_str}")
    return "".join(canonical_parts)


def norm_latex(s: str) -> str:
    """LaTeX 수식을 연산자-피연산자 AST로 파싱하여 가환적 첨자(x_i^2 == x^2_i), 분수(\\frac/\\dfrac/\\over), 폰트 래퍼를 정규화한다."""
    expanded = re.sub(r"\\exp\s*\(([^()]+)\)", r"e^{\1}", s)
    tokens = _tokenize_latex(expanded)
    ast_nodes, _ = _parse_latex_seq(tokens)
    canonical_latex = _ast_to_canonical_latex(ast_nodes)
    return re.sub(r"\s+", "", canonical_latex)


def _extract_cdm_spatial_tokens(s: str) -> list[tuple[str, str]]:
    """CDM (Wang et al. CVPR 2025, arXiv:2409.03643) 모사: AST 경로 문맥(num/den/sub/sup/rad)이 부여된 토큰 목록을 추출한다."""
    expanded = re.sub(r"\\exp\s*\(([^()]+)\)", r"e^{\1}", s)
    tokens = _tokenize_latex(expanded)
    ast_nodes, _ = _parse_latex_seq(tokens)
    spatial_tokens: list[tuple[str, str]] = []

    def walk(nodes: list[_LatexNode], tree_path: str) -> None:
        for node in nodes:
            if node.kind == "tok":
                if node.val not in ("{", "}", "(", ")"):
                    spatial_tokens.append((node.val, tree_path))
            elif node.kind == "group":
                walk(node.children, tree_path)
            elif node.kind == "frac":
                if node.children:
                    walk([node.children[0]], f"{tree_path}/num")
                if len(node.children) > 1:
                    walk([node.children[1]], f"{tree_path}/den")
            elif node.kind == "sqrt":
                if len(node.children) == 2:
                    walk([node.children[0]], f"{tree_path}/deg")
                    walk([node.children[1]], f"{tree_path}/rad")
                elif node.children:
                    walk([node.children[0]], f"{tree_path}/rad")
            elif node.kind == "subsup":
                walk(node.children, tree_path)
                if node.sub is not None:
                    walk([node.sub], f"{tree_path}/sub")
                if node.sup is not None:
                    walk([node.sup], f"{tree_path}/sup")

    walk(ast_nodes, "root")
    return spatial_tokens


def formula_cdm_f1(cand: str, ref: str) -> float:
    """CDM (Character Detection Matching, Wang et al. CVPR 2025) 기반 공간 문맥 토큰 트리 이분 매칭 F1 점수."""
    tokens_cand = _extract_cdm_spatial_tokens(cand)
    tokens_ref = _extract_cdm_spatial_tokens(ref)
    if not tokens_ref:
        return 1.0 if not tokens_cand else 0.0
    if not tokens_cand:
        return 0.0
    cost_matrix: list[list[float]] = []
    for cand_token, cand_path in tokens_cand:
        cost_row: list[float] = []
        for ref_token, ref_path in tokens_ref:
            token_mismatch_cost = 0.0 if cand_token == ref_token else 1.0
            path_mismatch_cost = (
                0.0 if cand_path == ref_path else (0.25 if cand_path.split("/")[-1] == ref_path.split("/")[-1] else 0.5)
            )
            cost_row.append(min(1.0, token_mismatch_cost + path_mismatch_cost))
        cost_matrix.append(cost_row)
    matches = hungarian_min_cost_match(cost_matrix)
    true_positive_score = sum(
        1.0 - cost_matrix[cand_idx][ref_idx] for cand_idx, ref_idx in matches if cost_matrix[cand_idx][ref_idx] < 1.0
    )
    precision = true_positive_score / len(tokens_cand)
    recall = true_positive_score / len(tokens_ref)
    return round(2.0 * precision * recall / (precision + recall), 4) if (precision + recall) > 0 else 0.0


def formula_edit_sim(cand: str, ref: str) -> float:
    """Im2LaTeX (Deng et al. ICML 2017) / Nougat (Blecher et al. 2023) AST 정규화 수식 편집 유사도."""
    return round(similarity(norm_latex(cand), norm_latex(ref)), 4)


# ---------------------------------------------------------------------------
# CVPR / ECCV / ICDAR 표(Table) TEDS & GriTS (Zhong et al. 2020; Smock et al. 2022/2023)
# ---------------------------------------------------------------------------


@dataclass
class _TreeNode:
    tag: str
    text: str = ""
    children: list[_TreeNode] = field(default_factory=list)


@dataclass
class ParsedTable:
    """마크다운 파이프 표 및 HTML <table>(rowspan/colspan 포함)을 통합 표현하는 2D 그리드 및 DOM 트리."""

    grid: list[list[str]]
    span_grid: list[list[tuple[int, int, int, int]]]
    root: _TreeNode

    @property
    def num_rows(self) -> int:
        return len(self.grid)

    @property
    def num_cols(self) -> int:
        return len(self.grid[0]) if self.grid else 0


def parse_table_grid(rows_or_lines: list[list[str]] | list[str] | str) -> ParsedTable:
    """마크다운 행 리스트 또는 HTML <table> 문자열을 2D 셀 그리드와 DOM 트리(table -> tr -> td/th)로 변환한다."""
    if isinstance(rows_or_lines, str) and "<table" in rows_or_lines.lower():
        tr_html_blocks = re.findall(r"<tr[^>]*>(.*?)</tr>", rows_or_lines, re.DOTALL | re.IGNORECASE)
        occupied_cells: dict[tuple[int, int], tuple[str, int, int, int, int]] = {}
        num_cols = 0
        dom_row_nodes: list[_TreeNode] = []
        for row_idx, tr_html in enumerate(tr_html_blocks):
            col_idx = 0
            tr_node = _TreeNode("tr")
            for cell_match in re.finditer(r"<(td|th)([^>]*)>(.*?)</\1>", tr_html, re.DOTALL | re.IGNORECASE):
                while (row_idx, col_idx) in occupied_cells:
                    col_idx += 1
                cell_tag = cell_match.group(1).lower()
                cell_attrs = cell_match.group(2)
                cell_text = norm_text(re.sub(r"<[^>]+>", " ", cell_match.group(3)))
                rowspan_match = re.search(r'rowspan\s*=\s*["\']?(\d+)', cell_attrs, re.IGNORECASE)
                colspan_match = re.search(r'colspan\s*=\s*["\']?(\d+)', cell_attrs, re.IGNORECASE)
                rowspan = max(1, int(rowspan_match.group(1))) if rowspan_match else 1
                colspan = max(1, int(colspan_match.group(1))) if colspan_match else 1
                tr_node.children.append(_TreeNode(cell_tag, norm_compact(cell_text)))
                for row_offset in range(rowspan):
                    for col_offset in range(colspan):
                        occupied_cells[(row_idx + row_offset, col_idx + col_offset)] = (
                            cell_text,
                            row_idx,
                            col_idx,
                            row_idx + rowspan,
                            col_idx + colspan,
                        )
                col_idx += colspan
                num_cols = max(num_cols, col_idx)
            dom_row_nodes.append(tr_node)
        num_rows = (max((row_idx for row_idx, _ in occupied_cells), default=-1) + 1) if occupied_cells else 0
        grid = [
            [
                occupied_cells.get((row_idx, col_idx), ("", row_idx, col_idx, row_idx + 1, col_idx + 1))[0]
                for col_idx in range(num_cols)
            ]
            for row_idx in range(num_rows)
        ]
        span_grid = [
            [
                occupied_cells.get((row_idx, col_idx), ("", row_idx, col_idx, row_idx + 1, col_idx + 1))[1:]
                for col_idx in range(num_cols)
            ]
            for row_idx in range(num_rows)
        ]
        return ParsedTable(grid=grid, span_grid=span_grid, root=_TreeNode("table", "", dom_row_nodes))

    if isinstance(rows_or_lines, str):
        raw_rows = _parse_table([line for line in rows_or_lines.splitlines() if line.strip()])
    elif rows_or_lines and isinstance(rows_or_lines[0], str):
        raw_rows = _parse_table(rows_or_lines)  # type: ignore[arg-type]
    else:
        raw_rows = [list(row) for row in rows_or_lines]  # type: ignore[arg-type]

    num_cols = max((len(row) for row in raw_rows), default=0)
    grid = []
    span_grid = []
    dom_row_nodes = []
    for row_idx, row in enumerate(raw_rows):
        padded_row = [row[col_idx] if col_idx < len(row) else "" for col_idx in range(num_cols)]
        grid.append(padded_row)
        span_grid.append([(row_idx, col_idx, row_idx + 1, col_idx + 1) for col_idx in range(num_cols)])
        cell_tag = "th" if row_idx == 0 else "td"
        dom_row_nodes.append(_TreeNode("tr", "", [_TreeNode(cell_tag, norm_compact(cell)) for cell in padded_row]))
    return ParsedTable(grid=grid, span_grid=span_grid, root=_TreeNode("table", "", dom_row_nodes))


@dataclass(frozen=True, slots=True)
class TreeEditDistanceResult:
    """Zhang-Shasha 순서 트리 편집 거리(TED) 및 양측 트리 노드 수 결과 객체."""

    distance: float
    size_a: int
    size_b: int

    def __iter__(self):
        yield self.distance
        yield self.size_a
        yield self.size_b


@dataclass(frozen=True, slots=True)
class _PreparedTree:
    """Zhang-Shasha DP를 위해 후위 순회(postorder)로 전처리된 트리 정보."""

    nodes: list[_TreeNode]
    leftmost_leaves: list[int]
    keyroots: list[int]


def zhang_shasha_ted(
    root1: _TreeNode,
    root2: _TreeNode,
    *,
    structure_only: bool = False,
) -> TreeEditDistanceResult:
    """Zhang & Shasha (SIAM J. Comput. 1989) 순서 트리 편집 거리(Ordered Tree Edit Distance) 정확 동적계획법 알고리즘."""

    def prepare(root: _TreeNode) -> _PreparedTree:
        postorder_nodes: list[_TreeNode] = []
        leftmost_leaf_descendants: list[int] = []

        def dfs(node: _TreeNode) -> int:
            leftmost_idx = -1
            for child_node in node.children:
                child_leftmost_idx = dfs(child_node)
                if leftmost_idx == -1:
                    leftmost_idx = child_leftmost_idx
            postorder_idx = len(postorder_nodes)
            if leftmost_idx == -1:
                leftmost_idx = postorder_idx
            postorder_nodes.append(node)
            leftmost_leaf_descendants.append(leftmost_idx)
            return leftmost_idx

        dfs(root)
        keyroot_by_leftmost: dict[int, int] = {}
        for node_idx, leftmost_idx in enumerate(leftmost_leaf_descendants):
            keyroot_by_leftmost[leftmost_idx] = node_idx
        keyroots = sorted(keyroot_by_leftmost.values())
        return _PreparedTree(
            nodes=postorder_nodes,
            leftmost_leaves=leftmost_leaf_descendants,
            keyroots=keyroots,
        )

    prepared_a = prepare(root1)
    prepared_b = prepare(root2)
    nodes_a, leftmost_leaf_a, keyroots_a = prepared_a.nodes, prepared_a.leftmost_leaves, prepared_a.keyroots
    nodes_b, leftmost_leaf_b, keyroots_b = prepared_b.nodes, prepared_b.leftmost_leaves, prepared_b.keyroots
    num_nodes_a, num_nodes_b = len(nodes_a), len(nodes_b)
    tree_dp = [[0.0] * num_nodes_b for _ in range(num_nodes_a)]

    def node_relabel_cost(node_a: _TreeNode, node_b: _TreeNode) -> float:
        if node_a.tag != node_b.tag:
            return 1.0
        if structure_only or node_a.tag in ("table", "tr"):
            return 0.0
        if not node_a.text and not node_b.text:
            return 0.0
        return edit_distance(node_a.text, node_b.text) / max(len(node_a.text), len(node_b.text), 1)

    for keyroot_a in keyroots_a:
        for keyroot_b in keyroots_b:
            start_a, start_b = leftmost_leaf_a[keyroot_a], leftmost_leaf_b[keyroot_b]
            num_rows = keyroot_a - start_a + 2
            num_cols = keyroot_b - start_b + 2
            forest_dist = [[0.0] * num_cols for _ in range(num_rows)]
            for row_offset in range(1, num_rows):
                forest_dist[row_offset][0] = forest_dist[row_offset - 1][0] + 1.0
            for col_offset in range(1, num_cols):
                forest_dist[0][col_offset] = forest_dist[0][col_offset - 1] + 1.0
            for row_offset in range(1, num_rows):
                node_idx_a = start_a + row_offset - 1
                for col_offset in range(1, num_cols):
                    node_idx_b = start_b + col_offset - 1
                    delete_cost = forest_dist[row_offset - 1][col_offset] + 1.0
                    insert_cost = forest_dist[row_offset][col_offset - 1] + 1.0
                    if leftmost_leaf_a[node_idx_a] == start_a and leftmost_leaf_b[node_idx_b] == start_b:
                        relabel_cost = forest_dist[row_offset - 1][col_offset - 1] + node_relabel_cost(
                            nodes_a[node_idx_a], nodes_b[node_idx_b]
                        )
                        forest_dist[row_offset][col_offset] = min(delete_cost, insert_cost, relabel_cost)
                        tree_dp[node_idx_a][node_idx_b] = forest_dist[row_offset][col_offset]
                    else:
                        prefix_end_a = leftmost_leaf_a[node_idx_a] - start_a
                        prefix_end_b = leftmost_leaf_b[node_idx_b] - start_b
                        forest_dist[row_offset][col_offset] = min(
                            delete_cost,
                            insert_cost,
                            forest_dist[prefix_end_a][prefix_end_b] + tree_dp[node_idx_a][node_idx_b],
                        )
    return TreeEditDistanceResult(
        distance=tree_dp[num_nodes_a - 1][num_nodes_b - 1],
        size_a=num_nodes_a,
        size_b=num_nodes_b,
    )


def teds_score(
    cand_tbl: ParsedTable | list[list[str]],
    ref_tbl: ParsedTable | list[list[str]],
    *,
    structure_only: bool = False,
) -> float:
    """PubTabNet (Zhong et al. ECCV 2020, arXiv:1911.10683) TEDS = 1 - EditDist(T_c, T_r) / max(|T_c|, |T_r|)."""
    parsed_cand = cand_tbl if isinstance(cand_tbl, ParsedTable) else parse_table_grid(cand_tbl)
    parsed_ref = ref_tbl if isinstance(ref_tbl, ParsedTable) else parse_table_grid(ref_tbl)
    if parsed_cand.num_rows == 0 and parsed_ref.num_rows == 0:
        return 1.0
    if parsed_cand.num_rows == 0 or parsed_ref.num_rows == 0:
        return 0.0
    edit_dist, num_nodes_cand, num_nodes_ref = zhang_shasha_ted(
        parsed_cand.root, parsed_ref.root, structure_only=structure_only
    )
    return round(max(0.0, 1.0 - edit_dist / max(num_nodes_cand, num_nodes_ref, 1)), 4)


def _lcs_1d_weighted(weights: list[list[float]]) -> float:
    if not weights or not weights[0]:
        return 0.0
    num_rows, num_cols = len(weights), len(weights[0])
    lcs_dp = [0.0] * (num_cols + 1)
    for row_idx in range(num_rows):
        prev_diag_score = 0.0
        row_weights = weights[row_idx]
        for col_idx in range(1, num_cols + 1):
            saved_upper_score = lcs_dp[col_idx]
            lcs_dp[col_idx] = max(lcs_dp[col_idx], lcs_dp[col_idx - 1], prev_diag_score + row_weights[col_idx - 1])
            prev_diag_score = saved_upper_score
    return lcs_dp[num_cols]


def factored_2dmss(sim_4d: list[list[list[list[float]]]], r1: int, c1: int, r2: int, c2: int) -> float:
    """GriTS (Smock et al. CVPR 2022 / ICDAR 2023, arXiv:2203.12555) Factored 2D Most-Similar Substructures 동적계획법."""
    rows_a, cols_a, rows_b, cols_b = r1, c1, r2, c2
    if rows_a == 0 or cols_a == 0 or rows_b == 0 or cols_b == 0:
        return 0.0
    row_pair_scores = [[_lcs_1d_weighted(sim_4d[row_a][row_b]) for row_b in range(rows_b)] for row_a in range(rows_a)]
    col_pair_scores = [
        [
            _lcs_1d_weighted(
                [[sim_4d[row_a][row_b][col_a][col_b] for row_b in range(rows_b)] for row_a in range(rows_a)]
            )
            for col_b in range(cols_b)
        ]
        for col_a in range(cols_a)
    ]
    best_row_first = _lcs_1d_weighted(row_pair_scores)
    best_col_first = _lcs_1d_weighted(col_pair_scores)
    return max(best_row_first, best_col_first)


def grits_top_score(cand_tbl: ParsedTable | list[list[str]], ref_tbl: ParsedTable | list[list[str]]) -> float:
    """GriTS_Top (Smock et al. CVPR 2022): 셀 상대 스팬 박스 IoU 기반 위상(Topology) F1 점수."""
    parsed_cand = cand_tbl if isinstance(cand_tbl, ParsedTable) else parse_table_grid(cand_tbl)
    parsed_ref = ref_tbl if isinstance(ref_tbl, ParsedTable) else parse_table_grid(ref_tbl)
    rows_a, cols_a = parsed_cand.num_rows, parsed_cand.num_cols
    rows_b, cols_b = parsed_ref.num_rows, parsed_ref.num_cols
    if rows_a == 0 and rows_b == 0:
        return 1.0
    if rows_a == 0 or cols_a == 0 or rows_b == 0 or cols_b == 0:
        return 0.0

    def span_iou(span_a: tuple[int, int, int, int], span_b: tuple[int, int, int, int]) -> float:
        height_a, width_a = span_a[2] - span_a[0], span_a[3] - span_a[1]
        height_b, width_b = span_b[2] - span_b[0], span_b[3] - span_b[1]
        intersection_area = min(height_a, height_b) * min(width_a, width_b)
        union_area = height_a * width_a + height_b * width_b - intersection_area
        return intersection_area / union_area if union_area > 0 else 1.0

    sim_4d = [
        [
            [
                [
                    span_iou(parsed_cand.span_grid[row_a][col_a], parsed_ref.span_grid[row_b][col_b])
                    for col_b in range(cols_b)
                ]
                for col_a in range(cols_a)
            ]
            for row_b in range(rows_b)
        ]
        for row_a in range(rows_a)
    ]
    mss_score = factored_2dmss(sim_4d, rows_a, cols_a, rows_b, cols_b)
    return round(2.0 * mss_score / (rows_a * cols_a + rows_b * cols_b), 4)


def grits_con_score(cand_tbl: ParsedTable | list[list[str]], ref_tbl: ParsedTable | list[list[str]]) -> float:
    """GriTS_Con (Smock et al. CVPR 2022 / ICDAR 2023): 2D 부분행렬 정렬 상의 정규화 셀 텍스트 유사도 F1 점수."""
    parsed_cand = cand_tbl if isinstance(cand_tbl, ParsedTable) else parse_table_grid(cand_tbl)
    parsed_ref = ref_tbl if isinstance(ref_tbl, ParsedTable) else parse_table_grid(ref_tbl)
    rows_a, cols_a = parsed_cand.num_rows, parsed_cand.num_cols
    rows_b, cols_b = parsed_ref.num_rows, parsed_ref.num_cols
    if rows_a == 0 and rows_b == 0:
        return 1.0
    if rows_a == 0 or cols_a == 0 or rows_b == 0 or cols_b == 0:
        return 0.0
    compact_grid_a = [[norm_compact(cell) for cell in row] for row in parsed_cand.grid]
    compact_grid_b = [[norm_compact(cell) for cell in row] for row in parsed_ref.grid]
    sim_4d = [
        [
            [
                [similarity(compact_grid_a[row_a][col_a], compact_grid_b[row_b][col_b]) for col_b in range(cols_b)]
                for col_a in range(cols_a)
            ]
            for row_b in range(rows_b)
        ]
        for row_a in range(rows_a)
    ]
    mss_score = factored_2dmss(sim_4d, rows_a, cols_a, rows_b, cols_b)
    return round(2.0 * mss_score / (rows_a * cols_a + rows_b * cols_b), 4)


def evaluate_page_tables(cand_tables: list[list[list[str]]], ref_tables: list[list[list[str]]]) -> dict[str, float]:
    """페이지 내 복수 표를 Hungarian 이분 매칭으로 정렬하여 TEDS, TEDS-Struct, GriTS_Top, GriTS_Con 평균을 산출한다."""
    if not ref_tables and not cand_tables:
        return {"teds": 1.0, "teds_struct": 1.0, "grits_top": 1.0, "grits_con": 1.0}
    if not ref_tables or not cand_tables:
        return {"teds": 0.0, "teds_struct": 0.0, "grits_top": 0.0, "grits_con": 0.0}
    parsed_cand_tables = [parse_table_grid(table) for table in cand_tables]
    parsed_ref_tables = [parse_table_grid(table) for table in ref_tables]
    cost_matrix = [
        [1.0 - grits_con_score(parsed_cand, parsed_ref) for parsed_ref in parsed_ref_tables]
        for parsed_cand in parsed_cand_tables
    ]
    matches = hungarian_min_cost_match(cost_matrix)
    max_table_count = max(len(parsed_cand_tables), len(parsed_ref_tables), 1)
    teds_sum = sum(
        teds_score(parsed_cand_tables[cand_idx], parsed_ref_tables[ref_idx]) for cand_idx, ref_idx in matches
    )
    teds_struct_sum = sum(
        teds_score(parsed_cand_tables[cand_idx], parsed_ref_tables[ref_idx], structure_only=True)
        for cand_idx, ref_idx in matches
    )
    grits_top_sum = sum(
        grits_top_score(parsed_cand_tables[cand_idx], parsed_ref_tables[ref_idx]) for cand_idx, ref_idx in matches
    )
    grits_con_sum = sum(
        grits_con_score(parsed_cand_tables[cand_idx], parsed_ref_tables[ref_idx]) for cand_idx, ref_idx in matches
    )
    return {
        "teds": round(teds_sum / max_table_count, 4),
        "teds_struct": round(teds_struct_sum / max_table_count, 4),
        "grits_top": round(grits_top_sum / max_table_count, 4),
        "grits_con": round(grits_con_sum / max_table_count, 4),
    }


# ---------------------------------------------------------------------------
# SOTA CodeBLEU: 토큰 + 키워드 가중치 + AST 부분트리 + DFG 데이터흐름 (Ren et al. 2020)
# ---------------------------------------------------------------------------

_PY_KEYWORDS = set(keyword.kwlist) | {"self", "cls", "np", "pd", "plt", "range", "len", "print", "sum", "min", "max"}


def _tokenize_python_code(code: str) -> list[str]:
    cleaned_code = _strip_repl(code)
    tokens: list[str] = []
    try:
        for token_info in tokenize.generate_tokens(io.StringIO(cleaned_code).readline):
            if token_info.type in (
                tokenize.COMMENT,
                tokenize.NL,
                tokenize.NEWLINE,
                tokenize.ENCODING,
                tokenize.ENDMARKER,
            ):
                continue
            if token_info.type in (tokenize.INDENT, tokenize.DEDENT):
                continue
            token_str = token_info.string.strip()
            if token_str:
                tokens.append(token_str)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|[=()\[\]{}:;,.<>+\-*/%&|^~!=]+", cleaned_code)
    return tokens


def _extract_ast_subtrees_and_dfg(code: str) -> tuple[Counter[str], Counter[tuple[str, str]]]:
    cleaned_code = "\n".join(_dedent(_strip_repl(code).splitlines()))
    subtrees: Counter[str] = Counter()
    dfg_edges: Counter[tuple[str, str]] = Counter()
    parsed_ast: ast.AST | None = None
    for wrapped_source in (
        cleaned_code,
        "def _f():\n" + "\n".join("    " + line for line in cleaned_code.splitlines()),
    ):
        try:
            parsed_ast = ast.parse(wrapped_source)
            break
        except (SyntaxError, ValueError):
            continue
    if parsed_ast is None:
        return subtrees, dfg_edges

    # 1. AST 부분트리 시그니처 (부모 노드 타입 -> 자식 노드 타입 시퀀스)
    for node in ast.walk(parsed_ast):
        if isinstance(node, (ast.Load, ast.Store, ast.Del, ast.Module)):
            continue
        child_types = tuple(
            type(child_node).__name__
            for child_node in ast.iter_child_nodes(node)
            if not isinstance(child_node, (ast.Load, ast.Store, ast.Del))
        )
        if child_types:
            subtrees[f"{type(node).__name__}({'/'.join(child_types)})"] += 1

    # 2. 데이터흐름 그래프(DFG) 정의-사용(Def-Use) 간선 추출 (변수명 알파-변환 정규화 v_0, v_1, ...)
    var_alpha_map: dict[str, str] = {}
    last_definition_kind: dict[str, str] = {}

    def canon_var(name: str) -> str:
        if name in _PY_KEYWORDS:
            return name
        if name not in var_alpha_map:
            var_alpha_map[name] = f"v_{len(var_alpha_map)}"
        return var_alpha_map[name]

    for node in ast.walk(parsed_ast):
        if isinstance(node, ast.Assign):
            used_vars_in_value = [
                canon_var(name_node.id)
                for name_node in ast.walk(node.value)
                if isinstance(name_node, ast.Name) and isinstance(name_node.ctx, ast.Load)
            ]
            for target_expr in node.targets:
                for target_node in ast.walk(target_expr):
                    if isinstance(target_node, ast.Name) and isinstance(target_node.ctx, ast.Store):
                        canonical_target_var = canon_var(target_node.id)
                        for canonical_used_var in used_vars_in_value:
                            dfg_edges[(canonical_used_var, canonical_target_var)] += 1
                        last_definition_kind[canonical_target_var] = "assign"
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            canonical_target_var = canon_var(node.target.id)
            dfg_edges[(canonical_target_var, canonical_target_var)] += 1
            for name_node in ast.walk(node.value):
                if isinstance(name_node, ast.Name) and isinstance(name_node.ctx, ast.Load):
                    dfg_edges[(canon_var(name_node.id), canonical_target_var)] += 1
        elif isinstance(node, ast.For) and isinstance(node.target, ast.Name):
            canonical_target_var = canon_var(node.target.id)
            for name_node in ast.walk(node.iter):
                if isinstance(name_node, ast.Name) and isinstance(name_node.ctx, ast.Load):
                    dfg_edges[(canon_var(name_node.id), canonical_target_var)] += 1
            last_definition_kind[canonical_target_var] = "for"
        elif isinstance(node, ast.Call):
            func_name = (
                node.func.id
                if isinstance(node.func, ast.Name)
                else (node.func.attr if isinstance(node.func, ast.Attribute) else "call")
            )
            for arg_node in node.args:
                for name_node in ast.walk(arg_node):
                    if isinstance(name_node, ast.Name) and isinstance(name_node.ctx, ast.Load):
                        canonical_used_var = canon_var(name_node.id)
                        if canonical_used_var in last_definition_kind:
                            dfg_edges[(canonical_used_var, f"call:{func_name}")] += 1
    return subtrees, dfg_edges


def compute_codebleu(
    candidate: str,
    reference: str,
    *,
    weights: tuple[float, float, float, float] = (0.25, 0.25, 0.25, 0.25),
) -> dict[str, float]:
    """Ren et al. (2020, arXiv:2009.10297) 4-컴포넌트 CodeBLEU를 산출한다.

    CodeBLEU = α·BLEU_ngram + β·BLEU_weighted_kw + γ·Match_ast + δ·Match_dfg
    """
    tokens_cand = _tokenize_python_code(candidate)
    tokens_ref = _tokenize_python_code(reference)
    if not tokens_ref:
        empty_score = 1.0 if not tokens_cand else 0.0
        return {
            "codebleu": empty_score,
            "ngram_bleu": empty_score,
            "weighted_bleu": empty_score,
            "ast_match": empty_score,
            "dfg_match": empty_score,
        }
    if not tokens_cand:
        return {"codebleu": 0.0, "ngram_bleu": 0.0, "weighted_bleu": 0.0, "ast_match": 0.0, "dfg_match": 0.0}

    brevity_penalty = 1.0 if len(tokens_cand) > len(tokens_ref) else math.exp(1.0 - len(tokens_ref) / len(tokens_cand))
    max_ngram_order = min(4, len(tokens_cand), len(tokens_ref))
    log_ngram_sum = 0.0
    for ngram_order in range(1, max_ngram_order + 1):
        counts_cand = Counter(
            tuple(tokens_cand[idx : idx + ngram_order]) for idx in range(len(tokens_cand) - ngram_order + 1)
        )
        counts_ref = Counter(
            tuple(tokens_ref[idx : idx + ngram_order]) for idx in range(len(tokens_ref) - ngram_order + 1)
        )
        overlap_count = sum((counts_cand & counts_ref).values())
        total_cand_ngrams = max(1, sum(counts_cand.values()))
        log_ngram_sum += math.log((overlap_count + 0.1) / (total_cand_ngrams + 0.1)) / max_ngram_order
    ngram_bleu = brevity_penalty * math.exp(log_ngram_sum)

    # 키워드 5배 가중치 1-gram precision
    weighted_overlap = 0.0
    weighted_total = 0.0
    counts_ref_unigram = Counter(tokens_ref)
    counts_cand_unigram = Counter(tokens_cand)
    for token, cand_count in counts_cand_unigram.items():
        token_weight = 5.0 if token in _PY_KEYWORDS else 1.0
        weighted_overlap += token_weight * min(cand_count, counts_ref_unigram.get(token, 0))
        weighted_total += token_weight * cand_count
    weighted_bleu = brevity_penalty * ((weighted_overlap + 0.1) / (weighted_total + 0.1))

    ast_cand, dfg_cand = _extract_ast_subtrees_and_dfg(candidate)
    ast_ref, dfg_ref = _extract_ast_subtrees_and_dfg(reference)

    if ast_ref or ast_cand:
        ast_overlap = sum((ast_cand & ast_ref).values())
        ast_total = sum(ast_cand.values()) + sum(ast_ref.values())
        ast_match = 2.0 * ast_overlap / ast_total if ast_total > 0 else 1.0
    else:
        ast_match = ngram_bleu

    if dfg_ref or dfg_cand:
        dfg_overlap = sum((dfg_cand & dfg_ref).values())
        dfg_total = sum(dfg_cand.values()) + sum(dfg_ref.values())
        dfg_match = 2.0 * dfg_overlap / dfg_total if dfg_total > 0 else 1.0
    else:
        dfg_match = ast_match

    alpha, beta, gamma, delta = weights
    total_score = alpha * ngram_bleu + beta * weighted_bleu + gamma * ast_match + delta * dfg_match
    return {
        "codebleu": round(total_score, 4),
        "ngram_bleu": round(ngram_bleu, 4),
        "weighted_bleu": round(weighted_bleu, 4),
        "ast_match": round(ast_match, 4),
        "dfg_match": round(dfg_match, 4),
    }


def best_codebleu_snippet_sim(blk: str, gold_codes: list[str]) -> tuple[float, float]:
    """페이지 발췌 코드(blk)와 원본 .py 소스코드 목록 간의 (최대 문자열 유사도, 최대 CodeBLEU 점수)를 반환한다."""
    cleaned_block = _strip_repl(blk)
    block_lines = [line for line in cleaned_block.splitlines() if line.strip()]
    compact_block = norm_compact(cleaned_block)
    if len(compact_block) < 15 or len(compact_block) > 3000:
        return 0.0, 0.0
    best_sim = 0.0
    best_window_code = ""
    window_line_count = max(1, len(block_lines))
    for gold_code in gold_codes:
        compact_gold = norm_compact(gold_code)
        if compact_block in compact_gold:
            return 1.0, 1.0
        if min(len(compact_block), len(compact_gold)) / max(len(compact_block), len(compact_gold), 1) >= 0.45:
            full_sim = similarity(compact_block, compact_gold)
            if full_sim > best_sim:
                best_sim = full_sim
                best_window_code = gold_code
        gold_lines = [line for line in gold_code.splitlines() if line.strip() and not line.strip().startswith("#")]
        if len(gold_lines) > window_line_count:
            for start_idx in range(0, len(gold_lines) - window_line_count + 1):
                window_str = "\n".join(gold_lines[start_idx : start_idx + window_line_count])
                compact_window = norm_compact(window_str)
                if min(len(compact_block), len(compact_window)) / max(len(compact_block), len(compact_window), 1) < 0.45:
                    continue
                window_sim = similarity(compact_block, compact_window)
                if window_sim > best_sim:
                    best_sim = window_sim
                    best_window_code = window_str
                if best_sim >= 0.99:
                    return best_sim, compute_codebleu(cleaned_block, best_window_code)["codebleu"]
    codebleu_score = compute_codebleu(cleaned_block, best_window_code)["codebleu"] if best_window_code else 0.0
    return round(best_sim, 4), round(max(best_sim, codebleu_score), 4)


# ---------------------------------------------------------------------------
# 분해
# ---------------------------------------------------------------------------


@dataclass
class Parts:
    text: str = ""
    code: list[str] = field(default_factory=list)
    other_code: list[tuple[str, str]] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    formulas: list[str] = field(default_factory=list)
    figures: list[str] = field(default_factory=list)
    raw: str = ""


def _split_table_row(line: str) -> list[str]:
    """마크다운 표 행에서 인라인 코드(`a | b`)나 이스케이프(\\|) 내부 파이프는 분할하지 않는다."""
    stripped_row = re.sub(r"^\||\|$", "", line.strip())
    cells: list[str] = []
    current_cell_chars: list[str] = []
    in_inline_code = False
    char_idx = 0
    while char_idx < len(stripped_row):
        char = stripped_row[char_idx]
        if char == "\\" and char_idx + 1 < len(stripped_row):
            current_cell_chars.append(stripped_row[char_idx : char_idx + 2])
            char_idx += 2
            continue
        if char == "`":
            in_inline_code = not in_inline_code
            current_cell_chars.append(char)
        elif char == "|" and not in_inline_code:
            cells.append("".join(current_cell_chars).strip())
            current_cell_chars = []
        else:
            current_cell_chars.append(char)
        char_idx += 1
    cells.append("".join(current_cell_chars).strip())
    return cells


def _parse_table(lines: list[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    expected_cols: int | None = None
    for line in lines:
        if _TABLE_SEP_RE.match(line):
            continue
        cells = _split_table_row(line)
        if expected_cols is None and len(cells) >= 2:
            expected_cols = len(cells)
        elif (
            expected_cols is not None
            and len(cells) > expected_cols
            and re.search(r"<br\s*/?>\s*(?:<br\s*/?>\s*)*\|", line, re.IGNORECASE)
        ):
            # 셀 내부에 <br>| col1 | col2 | 형태의 중첩 마크다운 서브테이블이 포함된 경우(R01-018 등) 외곽 열 개수에 맞춰 병합
            merged_tail = " | ".join(cells[expected_cols - 1 :])
            cells = [*cells[: expected_cols - 1], merged_tail]
        rows.append(cells)
    return rows


def _heuristic_code(text: str) -> tuple[list[str], str]:
    """펜스가 없는 OCR 텍스트에서 들여쓰기/키워드 기반으로 코드 줄 묶음을 찾는다."""
    code_blocks: list[list[str]] = []
    remaining_lines: list[str] = []
    current_code_lines: list[str] = []
    for line in text.splitlines():
        stripped_line = line.strip()
        is_code_line = bool(stripped_line) and (
            stripped_line.startswith(_CODE_START)
            or (
                current_code_lines
                and (
                    line.startswith(("    ", "\t"))
                    or stripped_line in ("else:", "try:", "finally:")
                    or stripped_line.startswith(("elif ", "except"))
                )
            )
            or re.match(r"^[A-Za-z_][\w.\[\]]*\s*=\s*\S", stripped_line) is not None
            and not re.search(r"[가-힣]{3,}", stripped_line)
        )
        if is_code_line:
            current_code_lines.append(line)
        else:
            if len(current_code_lines) >= 2:
                code_blocks.append(current_code_lines)
            elif current_code_lines:
                remaining_lines.extend(current_code_lines)
            current_code_lines = []
            remaining_lines.append(line)
    if len(current_code_lines) >= 2:
        code_blocks.append(current_code_lines)
    elif current_code_lines:
        remaining_lines.extend(current_code_lines)
    return ["\n".join(_dedent(block)) for block in code_blocks], "\n".join(remaining_lines)


def _dedent(lines: list[str]) -> list[str]:
    indent_widths = [len(line) - len(line.lstrip(" ")) for line in lines if line.strip()]
    min_indent = min(indent_widths) if indent_widths else 0
    return [line[min_indent:] for line in lines]


def _looks_like_python(content: str) -> bool:
    """언어 태그가 없는 코드 펜스가 파이썬 코드인지(셸/R/수도코드/일반 출력이 아닌지) 판별."""
    non_empty_lines = [line.strip() for line in content.splitlines() if line.strip()]
    if not non_empty_lines:
        return False
    if any(
        line.startswith(("$ ", "#! /bin/sh", "#!/bin/bash", "pip install", "conda install", "apt-get"))
        for line in non_empty_lines
    ):
        return False
    # R 대입 연산자(<-)나 수도코드(for i from 0 to N) 제외
    if any(" <- " in line or re.match(r"^for\s+\w+\s+from\b", line, re.IGNORECASE) for line in non_empty_lines):
        return False
    if any(line.startswith(_CODE_START) or re.match(r"^In\s*\[\d+\]:", line) for line in non_empty_lines):
        return True
    return any(re.match(r"^[A-Za-z_][\w.\[\]]*\s*=\s*\S", line) for line in non_empty_lines)


def split_parts(md: str, *, structured: bool = True) -> Parts:
    """마크다운(또는 펜스 없는 OCR 텍스트)을 요소별로 분해한다."""
    parts = Parts(raw=md)
    body = md

    def take_fence(fence_match: re.Match) -> str:
        lang = fence_match.group(1).lower().strip()
        content = fence_match.group(2).rstrip("\n")
        if lang in ("figure", "mermaid", "chart", "graph", "graphic"):
            parts.figures.append(content)
        elif lang in _NON_PYTHON_LANGS:
            parts.other_code.append((lang, content))
        elif lang in _PYTHON_LANGS and (lang != "" or _looks_like_python(content)):
            parts.code.append(content)
        else:
            parts.other_code.append((lang or "text", content))
        return "\n"

    body = _FENCE_RE.sub(take_fence, body)

    # 표 (인라인 수식 $...$ 가 표 셀 내부에 있을 때 지워지지 않도록 표를 먼저 추출)
    non_table_lines: list[str] = []
    lines = body.splitlines()
    line_idx = 0
    while line_idx < len(lines):
        if line_idx + 1 < len(lines) and "|" in lines[line_idx] and _TABLE_SEP_RE.match(lines[line_idx + 1]):
            table_lines = [lines[line_idx], lines[line_idx + 1]]
            line_idx += 2
            while line_idx < len(lines) and "|" in lines[line_idx] and lines[line_idx].strip():
                table_lines.append(lines[line_idx])
                line_idx += 1
            parts.tables.append(_parse_table(table_lines))
            continue
        non_table_lines.append(lines[line_idx])
        line_idx += 1
    body = "\n".join(non_table_lines)

    # 인라인 코드(`...`) 내부의 $ 기호가 수식으로 오탐되지 않도록 마스킹 후 복원
    inline_codes: list[str] = []

    def mask_inline(inline_match: re.Match) -> str:
        inline_codes.append(inline_match.group(0))
        return f"@@INLINECODE{len(inline_codes) - 1}@@"

    body = _INLINE_CODE_RE.sub(mask_inline, body)

    def take_math_block(math_match: re.Match) -> str:
        parts.formulas.append(math_match.group(1).strip())
        return " "

    def take_math_inline(math_match: re.Match) -> str:
        formula_body = math_match.group(1).strip()
        # 통화 기호 오탐($10에서 $20) 방지: 백슬래시 없는 한글 서술문이 섞인 경우 일반 본문으로 유지
        if re.search(r"[가-힣]{2,}", formula_body) and "\\" not in formula_body:
            return math_match.group(0)
        parts.formulas.append(formula_body)
        return " "

    body = _MATH_BLOCK_RE.sub(take_math_block, body)
    body = _MATH_INLINE_RE.sub(take_math_inline, body)

    for code_idx, code_span in enumerate(inline_codes):
        body = body.replace(f"@@INLINECODE{code_idx}@@", code_span)

    if not parts.code and not structured:
        parts.code, body = _heuristic_code(body)

    parts.text = norm_text(body)
    return parts


# ---------------------------------------------------------------------------
# 요소별 지표
# ---------------------------------------------------------------------------

_IPYTHON_IN_RE = re.compile(r"^In\s*\[\d+\]:\s?")
_IPYTHON_CONT_RE = re.compile(r"^\.\.\.+:\s?")
_INTENTIONAL_SYNTAX_ERR_RE = re.compile(
    r"SyntaxError|IndentationError|TabError|#\s*(?:SyntaxError|IndentationError|오류\s*발생|문법\s*오류|에러\s*발생)",
    re.IGNORECASE,
)


def _strip_repl(code: str) -> str:
    lines = strip_code_line_numbers(code).splitlines()
    non_comment_lines = [line.lstrip() for line in lines if line.strip() and not line.lstrip().startswith("#")]
    starts_with_def_or_class = bool(non_comment_lines and non_comment_lines[0].startswith(("def ", "class ")))
    has_std_repl = any(line.startswith(">>>") or _IPYTHON_IN_RE.match(line) for line in non_comment_lines)
    has_single_angle_repl = bool(non_comment_lines) and (
        sum(1 for line in non_comment_lines if line.startswith("> ")) >= max(1, len(non_comment_lines) // 3)
    )
    is_repl = (has_std_repl or has_single_angle_repl) and not starts_with_def_or_class
    cleaned_lines = []
    seen_prompt = False
    for line in lines:
        stripped_leading = line.lstrip()
        if stripped_leading.startswith(("!pip ", "!conda ", "!apt", "%matplotlib", "%time", "%load")):
            continue
        if is_repl:
            if stripped_leading.startswith((">>> ", "... ")):
                seen_prompt = True
                cleaned_lines.append(stripped_leading[4:])
            elif stripped_leading in (">>>", "..."):
                seen_prompt = True
                cleaned_lines.append("")
            elif has_single_angle_repl and stripped_leading.startswith("> "):
                seen_prompt = True
                cleaned_lines.append(stripped_leading[2:])
            elif _IPYTHON_IN_RE.match(stripped_leading):
                seen_prompt = True
                cleaned_lines.append(_IPYTHON_IN_RE.sub("", stripped_leading))
            elif _IPYTHON_CONT_RE.match(stripped_leading):
                seen_prompt = True
                cleaned_lines.append(_IPYTHON_CONT_RE.sub("", stripped_leading))
            elif not seen_prompt and stripped_leading.startswith("#"):
                cleaned_lines.append(line)
            else:
                # REPL 프롬프트 전후 등장하는 출력 줄(앞 페이지 반환값 1, Traceback, DataFrame 출력 등)은 모두 건너뜀
                continue
        else:
            if _IPYTHON_IN_RE.match(stripped_leading) or _IPYTHON_CONT_RE.match(stripped_leading):
                other_indents = [
                    len(prev_line) - len(prev_line.lstrip(" "))
                    for prev_line in cleaned_lines
                    if prev_line.strip() and not prev_line.lstrip().startswith("#")
                ]
                base_indent = min(other_indents) if other_indents else 0
                stripped_prompt = _IPYTHON_CONT_RE.sub("", _IPYTHON_IN_RE.sub("", stripped_leading))
                cleaned_lines.append((" " * base_indent) + stripped_prompt)
            else:
                cleaned_lines.append(line)
    joined_code = "\n".join(cleaned_lines)
    if not is_repl and "\n\n" in joined_code:
        dedented_full = "\n".join(_dedent(joined_code.splitlines()))
        try:
            ast.parse(dedented_full)
        except (SyntaxError, ValueError):
            paragraphs = joined_code.split("\n\n")
            while len(paragraphs) >= 2:
                last_para = paragraphs[-1].strip()
                looks_like_console_output = bool(
                    re.search(r"\bdtype\s*:|\bName\s*:|^Out\s*\[\d+\]:|\[\d+\s+rows\s+x\s+\d+\s+columns\]", last_para)
                    or all(
                        re.match(r"^\s*\S+\s{2,}[-+]?\d+(?:\.\d+)?\s*$", p_line)
                        for p_line in last_para.splitlines()
                        if p_line.strip()
                    )
                )
                if not looks_like_console_output:
                    break
                candidate_head = "\n\n".join(paragraphs[:-1])
                try:
                    ast.parse("\n".join(_dedent(candidate_head.splitlines())))
                    return candidate_head
                except (SyntaxError, ValueError):
                    paragraphs.pop()
    return joined_code


def code_parses(code: str, *, allow_fragment: bool = False) -> bool:
    cleaned_code = "\n".join(_dedent(_strip_repl(code).splitlines()))
    if not cleaned_code.strip():
        return True
    if allow_fragment and _INTENTIONAL_SYNTAX_ERR_RE.search(code):
        return True
    try:
        ast.parse(cleaned_code)
        return True
    except (SyntaxError, ValueError):
        if not allow_fragment:
            return False
    # 페이지 하단 절단으로 마지막 유효 줄이 ':' 로 끝나는 경우(class Record:, def f(): # 주석 등) 하위 pass 보충
    non_empty_lines = [line for line in cleaned_code.splitlines() if line.strip()]
    candidate_sources = [cleaned_code]
    if non_empty_lines and re.sub(r"#.*$", "", non_empty_lines[-1]).rstrip().endswith(":"):
        last_indent = len(non_empty_lines[-1]) - len(non_empty_lines[-1].lstrip(" "))
        candidate_sources.append(cleaned_code + "\n" + (" " * (last_indent + 4)) + "pass")
    # 페이지 상단 절단으로 첫 줄이 하위 블록 들여쓰기 상태에서 시작해 바깥 블록으로 복귀하는 경우(R01-002 등) 상위 더미 블록 보충
    if non_empty_lines:
        first_indent = len(non_empty_lines[0]) - len(non_empty_lines[0].lstrip(" "))
        if first_indent > 0:
            step = 4 if first_indent % 4 == 0 else first_indent
            prefix_headers = "".join((" " * lvl) + "if True:\n" for lvl in range(0, first_indent, step))
            for base_src in list(candidate_sources):
                candidate_sources.append(prefix_headers + base_src)
    for cand_source in candidate_sources:
        indented_source = "\n".join("        " + line for line in cand_source.splitlines())
        for wrapped_source in (
            cand_source,
            f"def _f():\n    for _ in (1,):\n{indented_source}\n",
            f"async def _f():\n    for _ in (1,):\n{indented_source}\n",
            f"class _C:\n{indented_source}\n",
            f"if True:\n    pass\n{cand_source}\n",
            f"try:\n    pass\n{cand_source}\n",
        ):
            try:
                ast.parse(wrapped_source)
                return True
            except (SyntaxError, ValueError):
                continue
    return False


def table_cell_f1(cand: list[list[list[str]]], ref: list[list[list[str]]]) -> float:
    def extract_cell_triples(tables: list[list[list[str]]]) -> Counter:
        cell_counts: Counter = Counter()
        for table in tables:
            for row_idx, row in enumerate(table):
                for col_idx, cell in enumerate(row):
                    cell_counts[(row_idx, col_idx, norm_compact(cell))] += 1
        return cell_counts

    counts_cand, counts_ref = extract_cell_triples(cand), extract_cell_triples(ref)
    if not counts_ref:
        return 1.0 if not counts_cand else 0.0
    true_positives = sum((counts_cand & counts_ref).values())
    if true_positives == 0:
        return 0.0
    precision = true_positives / sum(counts_cand.values())
    recall = true_positives / sum(counts_ref.values())
    return 2 * precision * recall / (precision + recall)


def facts_recall(candidate_raw: str, facts: list[str]) -> float:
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


def score_page(
    candidate: str,
    ground_truth: str,
    labels: dict,
    criteria: dict,
    *,
    engine: str,
    structured: bool,
) -> PageScore:
    cand_parts = split_parts(candidate, structured=structured)
    # GT 에 코드 펜스가 하나도 없으면 후보와 같은 휴리스틱으로 분해해 비교 조건을 대칭으로 맞춘다
    ref_parts = split_parts(ground_truth, structured=structured or "```" in ground_truth)
    elements = list(labels.get("elements") or [])
    if not elements:  # 라벨이 비면 GT 구조에서 추론
        elements = ["text"] if ref_parts.text else []
        elements += ["code"] if ref_parts.code else []
        elements += ["table"] if ref_parts.tables else []
        elements += ["formula"] if ref_parts.formulas else []
        elements += ["figure"] if ref_parts.figures else []

    metrics: dict[str, float] = {}
    checks: dict[str, bool] = {}

    metrics["page_cer"] = round(cer(norm_text(cand_parts.raw), norm_text(ref_parts.raw)), 4)
    metrics["page_ned"] = round(ned(norm_text(cand_parts.raw), norm_text(ref_parts.raw)), 4)
    metrics["page_bleu4"] = bleu4(cand_parts.raw, ref_parts.raw)
    bipartite_scores = bipartite_ned_score(cand_parts.raw, ref_parts.raw)
    metrics["bipartite_ned"] = bipartite_scores["macro_ned"]
    metrics["bipartite_micro_ned"] = bipartite_scores["micro_ned"]

    if "text" in elements:
        metrics["text_cer"] = round(cer(cand_parts.text, ref_parts.text), 4)
        metrics["text_ned"] = round(ned(cand_parts.text, ref_parts.text), 4)
        checks["text"] = metrics["text_cer"] <= criteria["text_cer_max"]

    if "code" in elements:
        cand_code_joined = "\n".join(cand_parts.code)
        ref_code_joined = "\n".join(ref_parts.code)
        metrics["code_cer"] = round(cer(norm_compact(cand_code_joined), norm_compact(ref_code_joined)), 4)
        codebleu_scores = compute_codebleu(cand_code_joined, ref_code_joined)
        metrics["code_bleu"] = codebleu_scores["codebleu"]
        metrics["code_ast_match"] = codebleu_scores["ast_match"]
        metrics["code_dfg_match"] = codebleu_scores["dfg_match"]
        parse_ok = bool(cand_parts.code) and all(
            code_parses(code_block) for code_block in cand_parts.code if code_parses_ref(code_block, ref_parts.code)
        )
        metrics["code_parse"] = float(parse_ok)
        code_passed = metrics["code_cer"] <= criteria["code_cer_max"]
        if criteria.get("code_must_parse", True):
            code_passed = code_passed and parse_ok
        checks["code"] = code_passed

    if "table" in elements:
        metrics["table_f1"] = round(table_cell_f1(cand_parts.tables, ref_parts.tables), 4)
        table_sota_scores = evaluate_page_tables(cand_parts.tables, ref_parts.tables)
        metrics["table_teds"] = table_sota_scores["teds"]
        metrics["table_teds_struct"] = table_sota_scores["teds_struct"]
        metrics["table_grits_top"] = table_sota_scores["grits_top"]
        metrics["table_grits_con"] = table_sota_scores["grits_con"]
        checks["table"] = metrics["table_f1"] >= criteria["table_cell_f1_min"]

    if "formula" in elements:
        cand_formulas_joined = " ".join(cand_parts.formulas)
        ref_formulas_joined = " ".join(ref_parts.formulas)
        metrics["formula_sim"] = round(similarity(norm_latex(cand_formulas_joined), norm_latex(ref_formulas_joined)), 4)
        metrics["formula_cdm_f1"] = formula_cdm_f1(cand_formulas_joined, ref_formulas_joined)
        checks["formula"] = metrics["formula_sim"] >= criteria["formula_sim_min"]

    facts = labels.get("facts") or {}
    for visual in ("figure", "graphic", "chart", "graph"):
        if visual in elements:
            recall = facts_recall(candidate, facts.get(visual) or [])
            metrics[f"{visual}_recall"] = round(recall, 4)
            checks[visual] = recall >= criteria["facts_recall_min"]

    return PageScore(
        engine=engine,
        passed=all(checks.values()) if checks else False,
        checks=checks,
        metrics=metrics,
        elements=elements,
    )


def code_parses_ref(block: str, ref_blocks: list[str]) -> bool:
    """GT 코드 블록 중 원래 문법 오류(의도적 오류 예제 등)인 것은 파싱 의무에서 제외한다."""
    if not ref_blocks:
        return True
    best_matching_ref = max(ref_blocks, key=lambda ref_block: similarity(norm_compact(block), norm_compact(ref_block)))
    return code_parses(best_matching_ref)


# ---------------------------------------------------------------------------
# 9대 무인 자동 판정 체계 (verify_rules.py 모듈로 분리 및 하위 호환 re-export)
# ---------------------------------------------------------------------------

from handcrafted.verify_rules import (  # noqa: E402, F401
    RULE_KO,
    RULE_NAMES,
    AutoPageVerdict,
    UnitTest,
    _best_code_snippet_sim,
    _extract_anchors,
    _has_repetition_loop,
    auto_verify_page,
    figure_schema_ok,
    formula_syntax_ok,
)
