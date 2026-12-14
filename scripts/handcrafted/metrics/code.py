# ---
# title: handcrafted.metrics.code
# description: Python 코드 토크나이징·AST/DFG 추출·4-컴포넌트 CodeBLEU 및 구문 파싱 검증 모듈(RecursionError 방어)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 benchmark.py 코드 평가 구간은 극단적 중첩 구문("(" * 500)에서 RecursionError를 포착하지 못했고(EC-19),
#   handcrafted.ingest -> 외부 doctree 누수 의존으로 doctree 미설치 환경에서 metrics 패키지 전체가 임포트 실패했으며,
#   weights 무검증(NaN/길이 오류)·높은 순환 복잡도(CC>12)·비공개 _dedent 교차 의존이 남아 있었다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』(Dependency Rule), 로버트 C. 마틴 『클린 소프트웨어』(DIP · SDP),
#   마틴 파울러 『리팩터링 2판』(Extract Function · Introduce Parameter Object), 스티브 맥코넬 『Code Complete 2』 §8,
#   닐 포드 『Building Evolutionary Architectures』(FF-03 CC ≤ 12), Ren et al. (2020) CodeBLEU.
# [동작] Layer 0 domain.text_norm.strip_code_line_numbers만 의존해 REPL 정제·RecursionError 안전 AST/DFG·가중치 정규화(합=1.0) CodeBLEU·구문 검증을 제공한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(변형 MT-01 · 재귀 방어 · 피트니스)로 검증한다.
# [한계] DFG 추출은 단일 코드 블록 범위의 정적 AST 정의-사용 간선을 근사한다.

"""Python 코드 구문 검증 및 4-컴포넌트 CodeBLEU 도메인 모듈."""

from __future__ import annotations

import ast
import io
import keyword
import math
import re
import tokenize
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from handcrafted.domain.text_norm import strip_code_line_numbers
from handcrafted.metrics.text import norm_compact, similarity

_PY_KEYWORDS = set(keyword.kwlist) | {"self", "cls", "np", "pd", "plt", "range", "len", "print", "sum", "min", "max"}
_IPYTHON_IN_RE = re.compile(r"^In\s*\[\d+\]:\s?")
_IPYTHON_CONT_RE = re.compile(r"^\.\.\.+:\s?")
_INTENTIONAL_SYNTAX_ERR_RE = re.compile(
    r"SyntaxError|IndentationError|TabError|#\s*(?:SyntaxError|IndentationError|오류\s*발생|문법\s*오류|에러\s*발생)",
    re.IGNORECASE,
)


def dedent_lines(lines: list[str]) -> list[str]:
    """비공백 줄들의 최소 선행 공백을 제거해 일관되게 내어쓰기한다."""
    indent_widths = [len(line) - len(line.lstrip(" ")) for line in lines if line.strip()]
    min_indent = min(indent_widths) if indent_widths else 0
    return [line[min_indent:] for line in lines]


_dedent = dedent_lines


def _safe_ast_parse(source: str) -> ast.AST | None:
    """SyntaxError·ValueError·RecursionError를 안전하게 차단하며 AST를 파싱한다 (EC-19)."""  # ---- 1
    try:
        return ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _strip_non_repl_line(line: str, stripped: str, cleaned: list[str]) -> None:
    if not (_IPYTHON_IN_RE.match(stripped) or _IPYTHON_CONT_RE.match(stripped)):
        cleaned.append(line)
        return
    other_indents = [
        len(prev) - len(prev.lstrip(" "))
        for prev in cleaned
        if prev.strip() and not prev.lstrip().startswith("#")
    ]
    base_indent = min(other_indents) if other_indents else 0
    prompt_stripped = _IPYTHON_CONT_RE.sub("", _IPYTHON_IN_RE.sub("", stripped))
    cleaned.append((" " * base_indent) + prompt_stripped)


def _extract_repl_prompt_body(stripped: str, *, has_single_angle: bool) -> str | None:
    if stripped.startswith((">>> ", "... ")):
        return stripped[4:]
    if stripped in (">>>", "..."):
        return ""
    if has_single_angle and stripped.startswith("> "):
        return stripped[2:]
    if _IPYTHON_IN_RE.match(stripped):
        return _IPYTHON_IN_RE.sub("", stripped)
    if _IPYTHON_CONT_RE.match(stripped):
        return _IPYTHON_CONT_RE.sub("", stripped)
    return None


def _strip_repl_line(line: str, *, is_repl: bool, has_single_angle: bool, seen_prompt: bool, cleaned: list[str]) -> bool:
    stripped = line.lstrip()
    if stripped.startswith(("!pip ", "!conda ", "!apt", "%matplotlib", "%time", "%load")):
        return seen_prompt
    if not is_repl:
        _strip_non_repl_line(line, stripped, cleaned)
        return seen_prompt
    prompt_body = _extract_repl_prompt_body(stripped, has_single_angle=has_single_angle)
    if prompt_body is not None:
        cleaned.append(prompt_body)
        return True
    if not seen_prompt and stripped.startswith("#"):
        cleaned.append(line)
    return seen_prompt


def _trim_trailing_console_output(joined_code: str) -> str:
    dedented_full = "\n".join(dedent_lines(joined_code.splitlines()))
    if _safe_ast_parse(dedented_full) is not None:
        return joined_code
    paragraphs = joined_code.split("\n\n")
    while len(paragraphs) >= 2:
        last_para = paragraphs[-1].strip()
        looks_like_output = bool(
            re.search(r"\bdtype\s*:|\bName\s*:|^Out\s*\[\d+\]:|\[\d+\s+rows\s+x\s+\d+\s+columns\]", last_para)
            or all(re.match(r"^\s*\S+\s{2,}[-+]?\d+(?:\.\d+)?\s*$", line) for line in last_para.splitlines() if line.strip())
        )
        if not looks_like_output:
            break
        candidate_head = "\n\n".join(paragraphs[:-1])
        if _safe_ast_parse("\n".join(dedent_lines(candidate_head.splitlines()))) is not None:
            return candidate_head
        paragraphs.pop()
    return joined_code


def _detect_repl_mode(lines: list[str]) -> tuple[bool, bool]:
    non_comment = [line.lstrip() for line in lines if line.strip() and not line.lstrip().startswith("#")]
    if not non_comment or non_comment[0].startswith(("def ", "class ")):
        return False, False
    has_std_repl = any(line.startswith(">>>") or _IPYTHON_IN_RE.match(line) for line in non_comment)
    angle_count = sum(1 for line in non_comment if line.startswith("> "))
    has_single_angle = angle_count >= max(1, len(non_comment) // 3)
    return (has_std_repl or has_single_angle), has_single_angle


def _strip_repl(code: str) -> str:
    lines = strip_code_line_numbers(code).splitlines()
    is_repl, has_single_angle = _detect_repl_mode(lines)
    cleaned: list[str] = []
    seen_prompt = False
    for line in lines:
        seen_prompt = _strip_repl_line(
            line, is_repl=is_repl, has_single_angle=has_single_angle, seen_prompt=seen_prompt, cleaned=cleaned
        )
    joined_code = "\n".join(cleaned)
    return _trim_trailing_console_output(joined_code) if (not is_repl and "\n\n" in joined_code) else joined_code


def _tokenize_python_code(code: str) -> list[str]:
    cleaned_code = _strip_repl(code)
    tokens: list[str] = []
    skip_types = {
        tokenize.COMMENT,
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.ENCODING,
        tokenize.ENDMARKER,
        tokenize.INDENT,
        tokenize.DEDENT,
    }
    try:
        for token_info in tokenize.generate_tokens(io.StringIO(cleaned_code).readline):
            if token_info.type not in skip_types and token_info.string.strip():
                tokens.append(token_info.string.strip())
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError, RecursionError):
        tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|[=()\[\]{}:;,.<>+\-*/%&|^~!=]+", cleaned_code)
    return tokens


def _canon_var(name: str, var_alpha_map: dict[str, str]) -> str:
    if name in _PY_KEYWORDS:
        return name
    if name not in var_alpha_map:
        var_alpha_map[name] = f"v_{len(var_alpha_map)}"
    return var_alpha_map[name]


def _load_var_names(expr: ast.AST, var_alpha_map: dict[str, str]) -> list[str]:
    return [
        _canon_var(node.id, var_alpha_map)
        for node in ast.walk(expr)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    ]


def _record_assign_dfg(
    node: ast.Assign,
    var_alpha_map: dict[str, str],
    last_def_kind: dict[str, str],
    dfg_edges: Counter[tuple[str, str]],
) -> None:
    used = _load_var_names(node.value, var_alpha_map)
    stored = [
        _canon_var(target_node.id, var_alpha_map)
        for target in node.targets
        for target_node in ast.walk(target)
        if isinstance(target_node, ast.Name) and isinstance(target_node.ctx, ast.Store)
    ]
    for target_var in stored:
        for used_var in used:
            dfg_edges[(used_var, target_var)] += 1
        last_def_kind[target_var] = "assign"


def _record_call_dfg(
    node: ast.Call,
    var_alpha_map: dict[str, str],
    last_def_kind: dict[str, str],
    dfg_edges: Counter[tuple[str, str]],
) -> None:
    func_name = (
        node.func.id
        if isinstance(node.func, ast.Name)
        else (node.func.attr if isinstance(node.func, ast.Attribute) else "call")
    )
    for arg in node.args:
        for used_var in _load_var_names(arg, var_alpha_map):
            if used_var in last_def_kind:
                dfg_edges[(used_var, f"call:{func_name}")] += 1


def _collect_dfg_edges(parsed_ast: ast.AST) -> Counter[tuple[str, str]]:
    dfg_edges: Counter[tuple[str, str]] = Counter()
    var_alpha_map: dict[str, str] = {}
    last_def_kind: dict[str, str] = {}

    for node in ast.walk(parsed_ast):
        if isinstance(node, ast.Assign):
            _record_assign_dfg(node, var_alpha_map, last_def_kind, dfg_edges)
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            target_var = _canon_var(node.target.id, var_alpha_map)
            dfg_edges[(target_var, target_var)] += 1
            for used_var in _load_var_names(node.value, var_alpha_map):
                dfg_edges[(used_var, target_var)] += 1
        elif isinstance(node, ast.For) and isinstance(node.target, ast.Name):
            target_var = _canon_var(node.target.id, var_alpha_map)
            for used_var in _load_var_names(node.iter, var_alpha_map):
                dfg_edges[(used_var, target_var)] += 1
            last_def_kind[target_var] = "for"
        elif isinstance(node, ast.Call):
            _record_call_dfg(node, var_alpha_map, last_def_kind, dfg_edges)
    return dfg_edges


def _extract_ast_subtrees_and_dfg(code: str) -> tuple[Counter[str], Counter[tuple[str, str]]]:
    cleaned_code = "\n".join(dedent_lines(_strip_repl(code).splitlines()))
    subtrees: Counter[str] = Counter()
    wrapped_fn = "def _f():\n" + "\n".join("    " + line for line in cleaned_code.splitlines())
    parsed_ast = _safe_ast_parse(cleaned_code) or _safe_ast_parse(wrapped_fn)
    if parsed_ast is None:
        return subtrees, Counter()

    for node in ast.walk(parsed_ast):
        if isinstance(node, (ast.Load, ast.Store, ast.Del, ast.Module)):
            continue
        child_types = tuple(
            type(child).__name__
            for child in ast.iter_child_nodes(node)
            if not isinstance(child, (ast.Load, ast.Store, ast.Del))
        )
        if child_types:
            subtrees[f"{type(node).__name__}({'/'.join(child_types)})"] += 1
    return subtrees, _collect_dfg_edges(parsed_ast)


def _counter_dice_match(cand_counter: Counter, ref_counter: Counter, fallback: float) -> float:
    if not cand_counter and not ref_counter:
        return fallback
    overlap = sum((cand_counter & ref_counter).values())
    total = sum(cand_counter.values()) + sum(ref_counter.values())
    return 2.0 * overlap / total if total > 0 else 1.0


def _validate_codebleu_weights(weights: Sequence[float]) -> tuple[float, float, float, float]:
    """CodeBLEU 4-컴포넌트 가중치가 길이 4·유한·비음수·양의 합을 만족하는지 검증하고 합이 1.0이 되도록 정규화한다."""
    if not isinstance(weights, Sequence) or isinstance(weights, (str, bytes)) or len(weights) != 4:
        raise ValueError(f"CodeBLEU weights는 4개 실수 시퀀스여야 합니다: {weights!r}")
    validated: list[float] = []
    for weight in weights:
        if isinstance(weight, bool) or not isinstance(weight, (int, float)):
            raise ValueError(f"CodeBLEU 가중치는 유한한 실수여야 합니다: {weight!r}")
        numeric = float(weight)
        if not math.isfinite(numeric) or numeric < 0.0:
            raise ValueError(f"CodeBLEU 가중치는 0 이상의 유한 실수여야 합니다: {weight!r}")
        validated.append(numeric)
    total_weight = sum(validated)
    if not math.isfinite(total_weight) or total_weight <= 0.0:
        raise ValueError(f"CodeBLEU 가중치 합은 0보다 큰 유한 실수여야 합니다: {weights!r}")
    return (
        validated[0] / total_weight,
        validated[1] / total_weight,
        validated[2] / total_weight,
        validated[3] / total_weight,
    )


def _compute_lexical_bleu_components(tokens_cand: list[str], tokens_ref: list[str]) -> tuple[float, float]:
    bp = 1.0 if len(tokens_cand) > len(tokens_ref) else math.exp(1.0 - len(tokens_ref) / len(tokens_cand))
    max_order = min(4, len(tokens_cand), len(tokens_ref))
    log_sum = 0.0
    for order in range(1, max_order + 1):
        c_ngrams = Counter(tuple(tokens_cand[i : i + order]) for i in range(len(tokens_cand) - order + 1))
        r_ngrams = Counter(tuple(tokens_ref[i : i + order]) for i in range(len(tokens_ref) - order + 1))
        overlap = sum((c_ngrams & r_ngrams).values())
        log_sum += math.log((overlap + 0.1) / (max(1, sum(c_ngrams.values())) + 0.1)) / max_order
    ngram_bleu = bp * math.exp(log_sum)

    cand_uni = Counter(tokens_cand)
    ref_uni = Counter(tokens_ref)
    w_overlap = sum((5.0 if tok in _PY_KEYWORDS else 1.0) * min(cnt, ref_uni.get(tok, 0)) for tok, cnt in cand_uni.items())
    w_total = sum((5.0 if tok in _PY_KEYWORDS else 1.0) * cnt for tok, cnt in cand_uni.items())
    weighted_bleu = bp * ((w_overlap + 0.1) / (w_total + 0.1))
    return ngram_bleu, weighted_bleu


def compute_codebleu(
    candidate: str,
    reference: str,
    *,
    weights: Sequence[float] = (0.25, 0.25, 0.25, 0.25),
) -> dict[str, float]:
    """Ren et al. (2020) 4-컴포넌트 CodeBLEU를 산출한다."""
    alpha, beta, gamma, delta = _validate_codebleu_weights(weights)
    tokens_cand = _tokenize_python_code(candidate)
    tokens_ref = _tokenize_python_code(reference)
    if not tokens_ref:
        empty_score = 1.0 if not tokens_cand else 0.0
        return {k: empty_score for k in ("codebleu", "ngram_bleu", "weighted_bleu", "ast_match", "dfg_match")}
    if not tokens_cand:
        return {k: 0.0 for k in ("codebleu", "ngram_bleu", "weighted_bleu", "ast_match", "dfg_match")}

    ngram_bleu, weighted_bleu = _compute_lexical_bleu_components(tokens_cand, tokens_ref)
    ast_cand, dfg_cand = _extract_ast_subtrees_and_dfg(candidate)
    ast_ref, dfg_ref = _extract_ast_subtrees_and_dfg(reference)
    ast_match = _counter_dice_match(ast_cand, ast_ref, ngram_bleu)
    dfg_match = _counter_dice_match(dfg_cand, dfg_ref, ast_match)
    total_score = alpha * ngram_bleu + beta * weighted_bleu + gamma * ast_match + delta * dfg_match
    return {
        "codebleu": round(total_score, 4),
        "ngram_bleu": round(ngram_bleu, 4),
        "weighted_bleu": round(weighted_bleu, 4),
        "ast_match": round(ast_match, 4),
        "dfg_match": round(dfg_match, 4),
    }


@dataclass
class _WindowSearchState:
    """원본 코드 슬라이딩 윈도우 매칭의 누적 최적 상태."""

    compact_block: str
    window_size: int
    best_sim: float = 0.0
    best_window: str = ""

    def consider(self, candidate_window: str, compact_candidate: str) -> None:
        len_ratio = min(len(self.compact_block), len(compact_candidate)) / max(
            len(self.compact_block), len(compact_candidate), 1
        )
        if len_ratio < 0.45:
            return
        candidate_sim = similarity(self.compact_block, compact_candidate)
        if candidate_sim > self.best_sim:
            self.best_sim = candidate_sim
            self.best_window = candidate_window


def best_codebleu_snippet_sim(code_block: str, gold_codes: list[str]) -> tuple[float, float]:
    """페이지 발췌 코드와 원본 .py 소스코드 목록 간의 (최대 문자열 유사도, 최대 CodeBLEU)를 반환한다."""
    cleaned_block = _strip_repl(code_block)
    block_lines = [line for line in cleaned_block.splitlines() if line.strip()]
    compact_block = norm_compact(cleaned_block)
    if len(compact_block) < 15 or len(compact_block) > 3000:
        return 0.0, 0.0
    search_state = _WindowSearchState(compact_block=compact_block, window_size=max(1, len(block_lines)))
    for gold_code in gold_codes:
        compact_gold = norm_compact(gold_code)
        if compact_block in compact_gold:
            return 1.0, 1.0
        _scan_gold_windows(search_state, gold_code=gold_code, compact_gold=compact_gold)
        if search_state.best_sim >= 0.99:
            return search_state.best_sim, compute_codebleu(cleaned_block, search_state.best_window)["codebleu"]
    codebleu_val = compute_codebleu(cleaned_block, search_state.best_window)["codebleu"] if search_state.best_window else 0.0
    return round(search_state.best_sim, 4), round(max(search_state.best_sim, codebleu_val), 4)


def _scan_gold_windows(search_state: _WindowSearchState, *, gold_code: str, compact_gold: str) -> None:
    search_state.consider(gold_code, compact_gold)
    gold_lines = [line for line in gold_code.splitlines() if line.strip() and not line.strip().startswith("#")]
    if len(gold_lines) <= search_state.window_size:
        return
    for start_idx in range(len(gold_lines) - search_state.window_size + 1):
        window_str = "\n".join(gold_lines[start_idx : start_idx + search_state.window_size])
        search_state.consider(window_str, norm_compact(window_str))
        if search_state.best_sim >= 0.99:
            return


def _build_fragment_candidates(cleaned_code: str) -> list[str]:
    non_empty = [line for line in cleaned_code.splitlines() if line.strip()]
    candidates = [cleaned_code]
    if non_empty and re.sub(r"#.*$", "", non_empty[-1]).rstrip().endswith(":"):
        last_indent = len(non_empty[-1]) - len(non_empty[-1].lstrip(" "))
        candidates.append(cleaned_code + "\n" + (" " * (last_indent + 4)) + "pass")
    if non_empty:
        first_indent = len(non_empty[0]) - len(non_empty[0].lstrip(" "))
        if first_indent > 0:
            step = 4 if first_indent % 4 == 0 else first_indent
            prefix_headers = "".join((" " * indent_level) + "if True:\n" for indent_level in range(0, first_indent, step))
            candidates.extend(prefix_headers + base for base in list(candidates))
    return candidates


def code_parses(code: str, *, allow_fragment: bool = False) -> bool:
    """Python 코드(또는 단편)의 구문 유효성을 RecursionError 안전하게 검사한다 (EC-19)."""
    cleaned_code = "\n".join(dedent_lines(_strip_repl(code).splitlines()))
    if not cleaned_code.strip():
        return True
    if allow_fragment and _INTENTIONAL_SYNTAX_ERR_RE.search(code):
        return True
    if _safe_ast_parse(cleaned_code) is not None:
        return True
    if not allow_fragment:
        return False
    for candidate_src in _build_fragment_candidates(cleaned_code):
        indented = "\n".join("        " + line for line in candidate_src.splitlines())
        wrappers = (
            candidate_src,
            f"def _f():\n    for _ in (1,):\n{indented}\n",
            f"async def _f():\n    for _ in (1,):\n{indented}\n",
            f"class _C:\n{indented}\n",
            f"if True:\n    pass\n{candidate_src}\n",
            f"try:\n    pass\n{candidate_src}\n",
        )
        if any(_safe_ast_parse(wrapped) is not None for wrapped in wrappers):
            return True
    return False


def code_parses_ref(block: str, ref_blocks: list[str]) -> bool:
    """GT 코드 블록 중 원래 의도적 문법 오류 예제인 것은 파싱 의무에서 제외한다."""
    if not ref_blocks:
        return True
    best_ref = max(ref_blocks, key=lambda ref_block: similarity(norm_compact(block), norm_compact(ref_block)))
    return code_parses(best_ref)


# ======== 노트 ========
# 1 AST 파서 RecursionError/MemoryError 방어
#   설명: 극단적 괄호 중첩 입력에서 CPython 파서가 RecursionError를 발생시키지 않도록 단일 헬퍼에서 격리한다.
#   관련: scripts/tests/test_advanced_quality.py, 『Code Complete 2』 §8.1
#   개념: 경계 예외 격리
