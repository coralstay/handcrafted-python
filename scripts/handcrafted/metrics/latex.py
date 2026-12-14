# ---
# title: handcrafted.metrics.latex
# description: LaTeX 수식 AST 정규화 및 공간 문맥 토큰 매칭(CDM F1) 모듈(재귀 깊이 상한 64 방어)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 benchmark.py의 _parse_latex_seq는 재귀 깊이 제한이 없어 "{" * 2000 입력에서
#   RecursionError로 크래시했고(EC-19), 문자열 타입 코드(kind) 분기 중복과 위치 기반 children 오버로딩으로
#   순환 복잡도(CC=14~17)와 위치 결합(Connascence of Position)이 발생했다.
#   참고: 마틴 파울러 『리팩터링 2판』(Replace Type Code with Subclasses · Extract Function),
#   조영호 『오브젝트』(다형성 · 응집도), 닐 포드 『Building Evolutionary Architectures』(FF-03 CC ≤ 12),
#   스티브 맥코넬 『Code Complete 2』 §8(방어적 경계 검사), Wang et al. CVPR 2025 Formula CDM.
# [동작] LaTeX 토큰을 깊이 상한(MAX_LATEX_DEPTH=64) 가드 하에 타입별 다형 AST 노드(_LatexTokenNode·Group·Frac·Sqrt·SubSup)로 파싱해
#   정규화 및 Hungarian 이분 매칭 기반 CDM F1·편집 유사도를 계산한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(변형 MT-01 · 재귀깊이 방어 · 피트니스)로 검증한다.
# [한계] 깊이 64를 초과하는 비정상 중첩 중괄호는 원시 토큰으로 평탄화해 안전하게 처리한다.

"""LaTeX 수식 AST 정규화 및 Formula CDM F1 도메인 모듈."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from handcrafted.metrics.text import hungarian_min_cost_match, similarity

MAX_LATEX_DEPTH = 64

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


_EXP_EXPAND_RE = re.compile(r"\\exp\s*\(([^()]+)\)")


class _LatexNode:
    """LaTeX 수식 AST 노드의 다형성 기반 인터페이스."""

    def to_canonical(self, *, depth: int = 0) -> str:
        raise NotImplementedError

    def collect_cdm(self, tree_path: str, out_tokens: list[tuple[str, str]], *, depth: int = 0) -> None:
        raise NotImplementedError


@dataclass
class _LatexTokenNode(_LatexNode):
    value: str

    def to_canonical(self, *, depth: int = 0) -> str:
        _ = depth
        return self.value

    def collect_cdm(self, tree_path: str, out_tokens: list[tuple[str, str]], *, depth: int = 0) -> None:
        _ = depth
        if self.value not in ("{", "}", "(", ")"):
            out_tokens.append((self.value, tree_path))


@dataclass
class _LatexGroupNode(_LatexNode):
    children: list[_LatexNode] = field(default_factory=list)

    def to_canonical(self, *, depth: int = 0) -> str:
        return _ast_to_canonical_latex(self.children, depth=depth + 1)

    def collect_cdm(self, tree_path: str, out_tokens: list[tuple[str, str]], *, depth: int = 0) -> None:
        _walk_cdm_tokens(self.children, tree_path, out_tokens, depth=depth + 1)


@dataclass
class _LatexFracNode(_LatexNode):
    numerator: _LatexNode
    denominator: _LatexNode

    def to_canonical(self, *, depth: int = 0) -> str:
        num_str = _ast_to_canonical_latex([self.numerator], depth=depth + 1)
        den_str = _ast_to_canonical_latex([self.denominator], depth=depth + 1)
        return f"({num_str})/({den_str})"

    def collect_cdm(self, tree_path: str, out_tokens: list[tuple[str, str]], *, depth: int = 0) -> None:
        _walk_cdm_tokens([self.numerator], f"{tree_path}/num", out_tokens, depth=depth + 1)
        _walk_cdm_tokens([self.denominator], f"{tree_path}/den", out_tokens, depth=depth + 1)


@dataclass
class _LatexSqrtNode(_LatexNode):
    radicand: _LatexNode
    degree: _LatexNode | None = None

    def to_canonical(self, *, depth: int = 0) -> str:
        rad_str = _ast_to_canonical_latex([self.radicand], depth=depth + 1)
        if self.degree is not None:
            deg_str = _ast_to_canonical_latex([self.degree], depth=depth + 1)
            return f"\\sqrt[{deg_str}]{{{rad_str}}}"
        return f"\\sqrt{{{rad_str}}}"

    def collect_cdm(self, tree_path: str, out_tokens: list[tuple[str, str]], *, depth: int = 0) -> None:
        if self.degree is not None:
            _walk_cdm_tokens([self.degree], f"{tree_path}/deg", out_tokens, depth=depth + 1)
        _walk_cdm_tokens([self.radicand], f"{tree_path}/rad", out_tokens, depth=depth + 1)


@dataclass
class _LatexSubSupNode(_LatexNode):
    base: _LatexNode
    sub: _LatexNode | None = None
    sup: _LatexNode | None = None

    def to_canonical(self, *, depth: int = 0) -> str:
        base_str = _ast_to_canonical_latex([self.base], depth=depth + 1)
        sub_str = f"_{{{_ast_to_canonical_latex([self.sub], depth=depth + 1)}}}" if self.sub is not None else ""
        sup_str = f"^{{{_ast_to_canonical_latex([self.sup], depth=depth + 1)}}}" if self.sup is not None else ""
        return f"{base_str}{sub_str}{sup_str}"

    def collect_cdm(self, tree_path: str, out_tokens: list[tuple[str, str]], *, depth: int = 0) -> None:
        _walk_cdm_tokens([self.base], tree_path, out_tokens, depth=depth + 1)
        if self.sub is not None:
            _walk_cdm_tokens([self.sub], f"{tree_path}/sub", out_tokens, depth=depth + 1)
        if self.sup is not None:
            _walk_cdm_tokens([self.sup], f"{tree_path}/sup", out_tokens, depth=depth + 1)


def _tokenize_latex(latex_text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", latex_text)
    normalized = (
        normalized.replace("−", "-")
        .replace("×", "\\times ")
        .replace("÷", "\\div ")
        .replace("≤", "\\leq ")
        .replace("≥", "\\geq ")
    )
    raw_tokens = _LATEX_TOKEN_RE.findall(normalized)
    return [_LATEX_CMD_ALIASES.get(token, token) for token in raw_tokens if token not in _LATEX_IGNORED_CMDS]


def _unwrap_single_group(inner_nodes: list[_LatexNode]) -> _LatexNode:
    if len(inner_nodes) == 1 and not isinstance(inner_nodes[0], _LatexSubSupNode):
        return inner_nodes[0]
    return _LatexGroupNode(inner_nodes)


def _take_latex_arg(tokens: list[str], cursor_pos: int, *, depth: int, max_depth: int) -> tuple[_LatexNode, int]:
    if cursor_pos >= len(tokens):
        return _LatexGroupNode(), cursor_pos
    token = tokens[cursor_pos]
    if token == "{" and depth < max_depth:
        inner_nodes, next_pos = _parse_latex_seq(tokens, cursor_pos + 1, stop="}", depth=depth + 1, max_depth=max_depth)
        return _unwrap_single_group(inner_nodes), next_pos
    return _LatexTokenNode(token), cursor_pos + 1


def _parse_frac_node(tokens: list[str], cursor_pos: int, *, depth: int, max_depth: int) -> tuple[_LatexNode, int]:
    if cursor_pos < len(tokens) and re.fullmatch(r"\d{2}", tokens[cursor_pos]):
        digit_pair = tokens[cursor_pos]
        return _LatexFracNode(_LatexTokenNode(digit_pair[0]), _LatexTokenNode(digit_pair[1])), cursor_pos + 1
    numerator_node, next_pos = _take_latex_arg(tokens, cursor_pos, depth=depth, max_depth=max_depth)
    denominator_node, end_pos = _take_latex_arg(tokens, next_pos, depth=depth, max_depth=max_depth)
    return _LatexFracNode(numerator_node, denominator_node), end_pos


def _parse_sqrt_node(tokens: list[str], cursor_pos: int, *, depth: int, max_depth: int) -> tuple[_LatexNode, int]:
    degree_node: _LatexNode | None = None
    next_pos = cursor_pos
    if next_pos < len(tokens) and tokens[next_pos] == "[" and depth < max_depth:
        degree_nodes, next_pos = _parse_latex_seq(tokens, next_pos + 1, stop="]", depth=depth + 1, max_depth=max_depth)
        degree_node = _LatexGroupNode(degree_nodes)
    radicand_node, end_pos = _take_latex_arg(tokens, next_pos, depth=depth, max_depth=max_depth)
    return _LatexSqrtNode(radicand=radicand_node, degree=degree_node), end_pos


def _attach_script_node(
    nodes: list[_LatexNode],
    tokens: list[str],
    cursor_pos: int,
    *,
    depth: int,
    max_depth: int,
) -> int:
    script_op = tokens[cursor_pos]
    base_node = nodes.pop()
    target = base_node if isinstance(base_node, _LatexSubSupNode) else _LatexSubSupNode(base=base_node)
    script_node, next_pos = _take_latex_arg(tokens, cursor_pos + 1, depth=depth, max_depth=max_depth)
    if script_op == "_":
        target.sub = script_node
    else:
        target.sup = script_node
    nodes.append(target)
    return next_pos


def _consume_latex_token(
    nodes: list[_LatexNode],
    tokens: list[str],
    cursor_pos: int,
    *,
    depth: int,
    max_depth: int,
) -> int:
    token = tokens[cursor_pos]
    if token == "{" and depth < max_depth:
        inner_nodes, next_pos = _parse_latex_seq(tokens, cursor_pos + 1, stop="}", depth=depth + 1, max_depth=max_depth)
        nodes.append(_unwrap_single_group(inner_nodes))
        return next_pos
    if token in _LATEX_FONT_WRAPPERS:
        arg_node, next_pos = _take_latex_arg(tokens, cursor_pos + 1, depth=depth, max_depth=max_depth)
        nodes.extend(arg_node.children if isinstance(arg_node, _LatexGroupNode) else [arg_node])
        return next_pos
    if token == "\\frac":
        frac_node, next_pos = _parse_frac_node(tokens, cursor_pos + 1, depth=depth, max_depth=max_depth)
        nodes.append(frac_node)
        return next_pos
    if token == "\\sqrt":
        sqrt_node, next_pos = _parse_sqrt_node(tokens, cursor_pos + 1, depth=depth, max_depth=max_depth)
        nodes.append(sqrt_node)
        return next_pos
    if token in ("_", "^") and nodes:
        return _attach_script_node(nodes, tokens, cursor_pos, depth=depth, max_depth=max_depth)
    nodes.append(_LatexTokenNode(token))
    return cursor_pos + 1


def _parse_latex_seq(
    tokens: list[str],
    cursor_pos: int = 0,
    stop: str | None = None,
    *,
    depth: int = 0,
    max_depth: int = MAX_LATEX_DEPTH,
) -> tuple[list[_LatexNode], int]:
    """LaTeX 토큰열을 깊이 상한(max_depth) 가드 하에 AST로 파싱한다 (EC-19)."""  # ---- 1
    nodes: list[_LatexNode] = []
    over_split_idx: int | None = None
    while cursor_pos < len(tokens):
        token = tokens[cursor_pos]
        if stop and token == stop:
            return _apply_over_split(nodes, over_split_idx), cursor_pos + 1
        if token == "\\over":
            over_split_idx = len(nodes)
            cursor_pos += 1
        else:
            cursor_pos = _consume_latex_token(nodes, tokens, cursor_pos, depth=depth, max_depth=max_depth)
    return _apply_over_split(nodes, over_split_idx), cursor_pos


def _apply_over_split(nodes: list[_LatexNode], over_split_idx: int | None) -> list[_LatexNode]:
    if over_split_idx is None:
        return nodes
    return [_LatexFracNode(_LatexGroupNode(nodes[:over_split_idx]), _LatexGroupNode(nodes[over_split_idx:]))]


def _ast_to_canonical_latex(nodes: list[_LatexNode], *, depth: int = 0) -> str:
    if depth > MAX_LATEX_DEPTH + 4:
        return ""
    return "".join(node.to_canonical(depth=depth) for node in nodes)


def _parse_expanded_latex(latex_text: str) -> list[_LatexNode]:
    expanded = _EXP_EXPAND_RE.sub(r"e^{\1}", latex_text)
    ast_nodes, _ = _parse_latex_seq(_tokenize_latex(expanded))
    return ast_nodes


def norm_latex(latex_text: str) -> str:
    """LaTeX 수식을 연산자-피연산자 AST로 파싱해 가환적 첨자·분수·폰트 래퍼를 정규화한다."""
    return re.sub(r"\s+", "", _ast_to_canonical_latex(_parse_expanded_latex(latex_text)))


def _walk_cdm_tokens(nodes: list[_LatexNode], tree_path: str, out_tokens: list[tuple[str, str]], *, depth: int = 0) -> None:
    if depth > MAX_LATEX_DEPTH + 4:
        return
    for node in nodes:
        node.collect_cdm(tree_path, out_tokens, depth=depth)


def _extract_cdm_spatial_tokens(latex_text: str) -> list[tuple[str, str]]:
    spatial_tokens: list[tuple[str, str]] = []
    _walk_cdm_tokens(_parse_expanded_latex(latex_text), "root", spatial_tokens)
    return spatial_tokens


def formula_cdm_f1(candidate_latex: str, reference_latex: str) -> float:
    """CDM (Wang et al. CVPR 2025) 기반 공간 문맥 토큰 트리 이분 매칭 F1 점수."""
    tokens_cand = _extract_cdm_spatial_tokens(candidate_latex)
    tokens_ref = _extract_cdm_spatial_tokens(reference_latex)
    if not tokens_ref:
        return 1.0 if not tokens_cand else 0.0
    if not tokens_cand:
        return 0.0
    cost_matrix = [
        [
            min(
                1.0,
                (0.0 if cand_tok == ref_tok else 1.0)
                + (0.0 if cand_path == ref_path else (0.25 if cand_path.split("/")[-1] == ref_path.split("/")[-1] else 0.5)),
            )
            for ref_tok, ref_path in tokens_ref
        ]
        for cand_tok, cand_path in tokens_cand
    ]
    matches = hungarian_min_cost_match(cost_matrix)
    true_positive_score = sum(1.0 - cost_matrix[c][r] for c, r in matches if cost_matrix[c][r] < 1.0)
    precision = true_positive_score / len(tokens_cand)
    recall = true_positive_score / len(tokens_ref)
    return round(2.0 * precision * recall / (precision + recall), 4) if (precision + recall) > 0 else 0.0


def formula_edit_sim(candidate_latex: str, reference_latex: str) -> float:
    """Im2LaTeX / Nougat AST 정규화 수식 편집 유사도."""
    return round(similarity(norm_latex(candidate_latex), norm_latex(reference_latex)), 4)


# ======== 노트 ========
# 1 LaTeX 중첩 깊이 상한 방어
#   설명: 악의적이거나 깨진 VLM 수식("{" * 2000)에서 RecursionError 크래시를 막기 위해 max_depth=64 상한을 강제한다.
#   관련: scripts/tests/test_advanced_quality.py, 『Code Complete 2』 §8.1
#   개념: 재귀 깊이 가드
