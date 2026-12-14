# ---
# title: handcrafted.metrics.table
# description: 표(Markdown/HTML) 파서, Zhang-Shasha TEDS, GriTS_Top/GriTS_Con 및 셀 F1 평가 모듈(HTML rowspan/colspan OOM 차단)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 benchmark.py의 parse_table_grid는 HTML rowspan="999999" colspan="999999" 입력 시
#   10^12회 루프로 메모리 고갈(OOM DoS)을 유발했고(EC-06), 정규식 HTML 파서·<br> 중첩 수량자 이차 역추적(CWE-1333 ReDoS) 및
#   DOM/마크다운 표 MAX_TABLE_CELLS 예산 우회(CWE-400), 원시 5-튜플/4-튜플 위치 결합과
#   grits_top/con 중복·높은 순환 복잡도(CC=13~17)·Py3.10+ slots=True 호환성 위반이 남아 있었다.
#   참고: 톰 롱 『굳코드 배드코드』 §6(방어적 경계 검사), 마틴 파울러 『리팩터링 2판』(Parameterize Function · Extract Function),
#   닐 포드 『Building Evolutionary Architectures』(FF-03 CC ≤ 12 · FF-07 Py3.9),
#   MITRE CWE-1333/CWE-400, OWASP ASVS v5.0,
#   Zhang & Shasha (1989), Zhong et al. ECCV 2020 TEDS, Smock et al. CVPR 2022 GriTS.
# [동작] 선형 O(N) HTMLParser 및 단순 <br> 정규식으로 HTML/마크다운 표를 파싱하고,
#   span 상한(MAX_TABLE_SPAN=64)과 DOM·그리드 총 셀 예산(MAX_TABLE_CELLS=10000)을 강제한 뒤
#   불변 CellSpan/OccupiedCell 값 객체와 공통 _grits_score 엔진으로 TEDS, GriTS_Top, GriTS_Con, Cell F1을 계산한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(OOM 방어 · 변형 MT-01 · 피트니스)로 검증한다.
# [한계] 셀 수가 MAX_TABLE_CELLS를 초과하는 극대 HTML 표는 상한에서 절단해 OOM 없이 안전하게 반환한다.

"""표 파싱 및 TEDS · GriTS · Cell F1 도메인 모듈."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import NamedTuple

from handcrafted.metrics.text import edit_distance, hungarian_min_cost_match, norm_compact, norm_text, similarity

MAX_TABLE_SPAN = 64
MAX_TABLE_CELLS = 10_000
_TABLE_SEP_RE = re.compile(r"^\s*\|?(\s*:?-{2,}:?\s*\|)+\s*:?-*:?\s*\|?\s*$")


def is_markdown_table_separator(line: str) -> bool:
    """주어진 줄이 마크다운 파이프 표의 헤더 구분선(`|---|---|`)인지 판정한다."""
    return bool(_TABLE_SEP_RE.match(line))


class CellSpan(NamedTuple):
    """2D 표 그리드 내 셀의 행·열 점유 범위(튜플 언패킹 호환 불변 값 객체)."""

    row_start: int
    col_start: int
    row_end: int
    col_end: int

    @property
    def height(self) -> int:
        return self.row_end - self.row_start

    @property
    def width(self) -> int:
        return self.col_end - self.col_start


@dataclass(frozen=True)
class OccupiedCell:
    """HTML 표 파싱 중 단일 격자 좌표를 점유한 셀 텍스트와 스팬."""

    text: str
    span: CellSpan


@dataclass
class _TreeNode:
    tag: str
    text: str = ""
    children: list[_TreeNode] = field(default_factory=list)


@dataclass
class ParsedTable:
    """마크다운 파이프 표 및 HTML <table>(rowspan/colspan 포함)을 통합 표현하는 2D 그리드 및 DOM 트리."""

    grid: list[list[str]]
    span_grid: list[list[CellSpan]]
    root: _TreeNode

    @property
    def num_rows(self) -> int:
        return len(self.grid)

    @property
    def num_cols(self) -> int:
        return len(self.grid[0]) if self.grid else 0


def split_markdown_table_row(line: str) -> list[str]:
    """마크다운 표 행에서 인라인 코드(`a | b`)나 이스케이프(\\|) 내부 파이프는 분할하지 않는다."""
    stripped_row = re.sub(r"^\||\|$", "", line.strip())
    cells: list[str] = []
    current_chars: list[str] = []
    in_inline_code = False
    char_idx = 0
    while char_idx < len(stripped_row):
        char = stripped_row[char_idx]
        if char == "\\" and char_idx + 1 < len(stripped_row):
            current_chars.append(stripped_row[char_idx : char_idx + 2])
            char_idx += 2
            continue
        if char == "`":
            in_inline_code = not in_inline_code
            current_chars.append(char)
        elif char == "|" and not in_inline_code:
            cells.append("".join(current_chars).strip())
            current_chars = []
        else:
            current_chars.append(char)
        char_idx += 1
    cells.append("".join(current_chars).strip())
    return cells


def parse_markdown_table(lines: list[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    expected_cols: int | None = None
    for line in lines:
        if _TABLE_SEP_RE.match(line):
            continue
        cells = split_markdown_table_row(line)
        if expected_cols is None and len(cells) >= 2:
            expected_cols = len(cells)
        elif (
            expected_cols is not None
            and len(cells) > expected_cols
            and re.search(r"<br\s*/?>\s*\|", line, re.IGNORECASE)
        ):
            cells = [*cells[: expected_cols - 1], " | ".join(cells[expected_cols - 1 :])]
        rows.append(cells)
    return rows


def _fill_html_cell_span(
    occupied: dict[tuple[int, int], OccupiedCell],
    row_idx: int,
    col_idx: int,
    rowspan: int,
    colspan: int,
    cell_text: str,
) -> None:
    """단일 HTML 셀의 span 영역을 총 셀 예산(MAX_TABLE_CELLS) 한도 내에서 채운다 (EC-06)."""  # ---- 1
    entry = OccupiedCell(text=cell_text, span=CellSpan(row_idx, col_idx, row_idx + rowspan, col_idx + colspan))
    for row_offset in range(rowspan):
        for col_offset in range(colspan):
            if len(occupied) >= MAX_TABLE_CELLS:
                return
            occupied[(row_idx + row_offset, col_idx + col_offset)] = entry


def _parse_bounded_span_value(raw_value: str | None) -> int:
    """HTML rowspan/colspan 속성 문자열을 4300자리 int() 한도 초과 없이 안전하게 상한 절단한다."""
    if not raw_value:
        return 1
    match = re.search(r"(\d+)", raw_value)
    if match is None:
        return 1
    digits = match.group(1).lstrip("0")
    if not digits:
        return 1
    if len(digits) > 6:
        return MAX_TABLE_SPAN
    return min(MAX_TABLE_SPAN, max(1, int(digits)))


def _parse_bounded_span(cell_attrs: str, attr_name: str) -> int:
    """레거시 속성 문자열에서 rowspan/colspan 숫자를 안전하게 상한 절단한다."""
    match = re.search(rf'{attr_name}\s*=\s*["\']?(\d+)', cell_attrs, re.IGNORECASE)
    return _parse_bounded_span_value(match.group(1)) if match is not None else 1


@dataclass(frozen=True)
class _HtmlParsedCell:
    tag: str
    rowspan: int
    colspan: int
    text: str


class _HtmlTableCollector(HTMLParser):
    """선형 O(N) stdlib HTMLParser 기반 <table> 행·셀 수집기 (CWE-1333/400 방어)."""

    def __init__(self, max_cells: int) -> None:
        super().__init__(convert_charrefs=True)
        self._max_cells = max_cells
        self.rows: list[list[_HtmlParsedCell]] = []
        self._in_row = False
        self._current_row: list[_HtmlParsedCell] = []
        self._cell_tag: str | None = None
        self._cell_rowspan = 1
        self._cell_colspan = 1
        self._cell_chunks: list[str] = []
        self._total_cells = 0

    def _flush_cell(self) -> None:
        if self._cell_tag is None:
            return
        if self._total_cells < self._max_cells:
            cell_text = norm_text("".join(self._cell_chunks))
            self._current_row.append(
                _HtmlParsedCell(self._cell_tag, self._cell_rowspan, self._cell_colspan, cell_text)
            )
            self._total_cells += 1
        self._cell_tag = None
        self._cell_chunks = []

    def _flush_row(self) -> None:
        self._flush_cell()
        if self._in_row:
            self.rows.append(self._current_row)
            self._current_row = []
            self._in_row = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._total_cells >= self._max_cells:
            return
        lowered = tag.lower()
        if lowered == "tr":
            self._flush_row()
            self._in_row = True
            return
        if lowered in ("td", "th") and self._in_row:
            self._flush_cell()
            attr_map = {key.lower(): val for key, val in attrs}
            self._cell_tag = lowered
            self._cell_rowspan = _parse_bounded_span_value(attr_map.get("rowspan"))
            self._cell_colspan = _parse_bounded_span_value(attr_map.get("colspan"))
            self._cell_chunks = []
            return
        if self._cell_tag is not None:
            self._cell_chunks.append(" ")

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered in ("td", "th") and self._cell_tag == lowered:
            self._flush_cell()
        elif lowered == "tr":
            self._flush_row()
        elif lowered == "table":
            self._flush_row()
        elif self._cell_tag is not None:
            self._cell_chunks.append(" ")

    def handle_data(self, data: str) -> None:
        if self._cell_tag is not None and self._total_cells < self._max_cells:
            self._cell_chunks.append(data)


def _place_html_row_cells(
    row_idx: int,
    parsed_cells: list[_HtmlParsedCell],
    occupied: dict[tuple[int, int], OccupiedCell],
) -> tuple[_TreeNode, int]:
    col_idx = 0
    tr_node = _TreeNode("tr")
    for cell in parsed_cells:
        if len(occupied) >= MAX_TABLE_CELLS:
            break
        while (row_idx, col_idx) in occupied:
            col_idx += 1
        tr_node.children.append(_TreeNode(cell.tag, norm_compact(cell.text)))
        _fill_html_cell_span(occupied, row_idx, col_idx, cell.rowspan, cell.colspan, cell.text)
        col_idx += cell.colspan
    return tr_node, col_idx


def _materialize_html_grids(
    occupied: dict[tuple[int, int], OccupiedCell],
    num_rows: int,
    num_cols: int,
) -> tuple[list[list[str]], list[list[CellSpan]]]:
    grid: list[list[str]] = []
    span_grid: list[list[CellSpan]] = []
    for row_idx in range(num_rows):
        row_texts: list[str] = []
        row_spans: list[CellSpan] = []
        for col_idx in range(num_cols):
            cell = occupied.get((row_idx, col_idx))
            if cell is None:
                row_texts.append("")
                row_spans.append(CellSpan(row_idx, col_idx, row_idx + 1, col_idx + 1))
            else:
                row_texts.append(cell.text)
                row_spans.append(cell.span)
        grid.append(row_texts)
        span_grid.append(row_spans)
    return grid, span_grid


def _parse_html_table(html_text: str) -> ParsedTable:
    """HTML <table>을 선형 HTMLParser와 span/셀 예산(MAX_TABLE_SPAN·MAX_TABLE_CELLS)으로 안전 파싱한다 (EC-06)."""
    collector = _HtmlTableCollector(MAX_TABLE_CELLS)
    collector.feed(html_text)
    collector.close()
    occupied: dict[tuple[int, int], OccupiedCell] = {}
    num_cols = 0
    dom_rows: list[_TreeNode] = []
    for row_idx, parsed_cells in enumerate(collector.rows):
        if len(occupied) >= MAX_TABLE_CELLS:
            break
        tr_node, row_cols = _place_html_row_cells(row_idx, parsed_cells, occupied)
        num_cols = min(MAX_TABLE_CELLS, max(num_cols, row_cols))
        dom_rows.append(tr_node)

    num_rows = (max((r for r, _ in occupied), default=-1) + 1) if occupied else 0
    if num_rows * num_cols > MAX_TABLE_CELLS and num_cols > 0:
        num_rows = max(1, MAX_TABLE_CELLS // num_cols)
    grid, span_grid = _materialize_html_grids(occupied, num_rows, num_cols)
    return ParsedTable(grid=grid, span_grid=span_grid, root=_TreeNode("table", "", dom_rows))


def _coerce_table_rows(rows_or_lines: list[list[str]] | list[str] | str) -> list[list[str]]:
    if isinstance(rows_or_lines, str):
        return parse_markdown_table([line for line in rows_or_lines.splitlines() if line.strip()])
    if rows_or_lines and isinstance(rows_or_lines[0], str):
        return parse_markdown_table(rows_or_lines)  # type: ignore[arg-type]
    return [list(row) for row in rows_or_lines]  # type: ignore[arg-type]


def parse_table_grid(rows_or_lines: list[list[str]] | list[str] | str) -> ParsedTable:
    """마크다운 행 리스트 또는 HTML <table> 문자열을 MAX_TABLE_CELLS 예산 내 2D 셀 그리드와 DOM 트리로 변환한다."""
    if isinstance(rows_or_lines, str) and "<table" in rows_or_lines.lower():
        return _parse_html_table(rows_or_lines)

    raw_rows = _coerce_table_rows(rows_or_lines)
    num_cols = min(MAX_TABLE_CELLS, max((len(row) for row in raw_rows), default=0))
    max_rows = (MAX_TABLE_CELLS // num_cols) if num_cols > 0 else MAX_TABLE_CELLS
    bounded_rows = raw_rows[:max_rows]
    grid: list[list[str]] = []
    span_grid: list[list[CellSpan]] = []
    dom_rows: list[_TreeNode] = []
    for row_idx, row in enumerate(bounded_rows):
        padded = [row[col_idx] if col_idx < len(row) else "" for col_idx in range(num_cols)]
        grid.append(padded)
        span_grid.append([CellSpan(row_idx, col_idx, row_idx + 1, col_idx + 1) for col_idx in range(num_cols)])
        cell_tag = "th" if row_idx == 0 else "td"
        dom_rows.append(_TreeNode("tr", "", [_TreeNode(cell_tag, norm_compact(cell)) for cell in padded]))
    return ParsedTable(grid=grid, span_grid=span_grid, root=_TreeNode("table", "", dom_rows))


@dataclass(frozen=True)
class TreeEditDistanceResult:
    """Zhang-Shasha 순서 트리 편집 거리(TED) 및 양측 트리 노드 수 결과 객체."""

    distance: float
    size_a: int
    size_b: int

    def __iter__(self):
        yield self.distance
        yield self.size_a
        yield self.size_b


@dataclass(frozen=True)
class _PreparedTree:
    nodes: list[_TreeNode]
    leftmost_leaves: list[int]
    keyroots: list[int]


def _prepare_postorder_tree(root: _TreeNode) -> _PreparedTree:
    postorder_nodes: list[_TreeNode] = []
    leftmost_leaves: list[int] = []

    def dfs(node: _TreeNode) -> int:
        leftmost_idx = -1
        for child_node in node.children:
            child_leftmost = dfs(child_node)
            if leftmost_idx == -1:
                leftmost_idx = child_leftmost
        postorder_idx = len(postorder_nodes)
        if leftmost_idx == -1:
            leftmost_idx = postorder_idx
        postorder_nodes.append(node)
        leftmost_leaves.append(leftmost_idx)
        return leftmost_idx

    dfs(root)
    keyroot_by_leftmost = {leftmost_idx: node_idx for node_idx, leftmost_idx in enumerate(leftmost_leaves)}
    return _PreparedTree(nodes=postorder_nodes, leftmost_leaves=leftmost_leaves, keyroots=sorted(keyroot_by_leftmost.values()))


def _node_relabel_cost(node_a: _TreeNode, node_b: _TreeNode, *, structure_only: bool) -> float:
    if node_a.tag != node_b.tag:
        return 1.0
    if structure_only or node_a.tag in ("table", "tr"):
        return 0.0
    if not node_a.text and not node_b.text:
        return 0.0
    return edit_distance(node_a.text, node_b.text) / max(len(node_a.text), len(node_b.text), 1)


def _update_keyroot_tree_dp(
    prepared_a: _PreparedTree,
    prepared_b: _PreparedTree,
    keyroot_a: int,
    keyroot_b: int,
    tree_dp: list[list[float]],
    *,
    structure_only: bool,
) -> None:
    start_a, start_b = prepared_a.leftmost_leaves[keyroot_a], prepared_b.leftmost_leaves[keyroot_b]
    num_rows = keyroot_a - start_a + 2
    num_cols = keyroot_b - start_b + 2
    forest = [[0.0] * num_cols for _ in range(num_rows)]
    for row_off in range(1, num_rows):
        forest[row_off][0] = forest[row_off - 1][0] + 1.0
    for col_off in range(1, num_cols):
        forest[0][col_off] = forest[0][col_off - 1] + 1.0
    for row_off in range(1, num_rows):
        idx_a = start_a + row_off - 1
        for col_off in range(1, num_cols):
            idx_b = start_b + col_off - 1
            delete_cost = forest[row_off - 1][col_off] + 1.0
            insert_cost = forest[row_off][col_off - 1] + 1.0
            if prepared_a.leftmost_leaves[idx_a] == start_a and prepared_b.leftmost_leaves[idx_b] == start_b:
                relabel = forest[row_off - 1][col_off - 1] + _node_relabel_cost(
                    prepared_a.nodes[idx_a], prepared_b.nodes[idx_b], structure_only=structure_only
                )
                forest[row_off][col_off] = min(delete_cost, insert_cost, relabel)
                tree_dp[idx_a][idx_b] = forest[row_off][col_off]
            else:
                prefix_a = prepared_a.leftmost_leaves[idx_a] - start_a
                prefix_b = prepared_b.leftmost_leaves[idx_b] - start_b
                forest[row_off][col_off] = min(delete_cost, insert_cost, forest[prefix_a][prefix_b] + tree_dp[idx_a][idx_b])


def zhang_shasha_ted(root1: _TreeNode, root2: _TreeNode, *, structure_only: bool = False) -> TreeEditDistanceResult:
    """Zhang & Shasha (SIAM J. Comput. 1989) 순서 트리 편집 거리 정확 동적계획법."""
    prepared_a = _prepare_postorder_tree(root1)
    prepared_b = _prepare_postorder_tree(root2)
    num_a, num_b = len(prepared_a.nodes), len(prepared_b.nodes)
    tree_dp = [[0.0] * num_b for _ in range(num_a)]
    for keyroot_a in prepared_a.keyroots:
        for keyroot_b in prepared_b.keyroots:
            _update_keyroot_tree_dp(prepared_a, prepared_b, keyroot_a, keyroot_b, tree_dp, structure_only=structure_only)
    return TreeEditDistanceResult(distance=tree_dp[num_a - 1][num_b - 1], size_a=num_a, size_b=num_b)


def teds_score(
    candidate_table: ParsedTable | list[list[str]],
    reference_table: ParsedTable | list[list[str]],
    *,
    structure_only: bool = False,
) -> float:
    """PubTabNet (Zhong et al. ECCV 2020) TEDS = 1 - EditDist(T_c, T_r) / max(|T_c|, |T_r|)."""
    parsed_cand = candidate_table if isinstance(candidate_table, ParsedTable) else parse_table_grid(candidate_table)
    parsed_ref = reference_table if isinstance(reference_table, ParsedTable) else parse_table_grid(reference_table)
    if parsed_cand.num_rows == 0 and parsed_ref.num_rows == 0:
        return 1.0
    if parsed_cand.num_rows == 0 or parsed_ref.num_rows == 0:
        return 0.0
    edit_dist, num_cand, num_ref = zhang_shasha_ted(parsed_cand.root, parsed_ref.root, structure_only=structure_only)
    return round(max(0.0, 1.0 - edit_dist / max(num_cand, num_ref, 1)), 4)


def _lcs_1d_weighted(weights: list[list[float]]) -> float:
    if not weights or not weights[0]:
        return 0.0
    num_rows, num_cols = len(weights), len(weights[0])
    lcs_dp = [0.0] * (num_cols + 1)
    for row_idx in range(num_rows):
        prev_diag = 0.0
        row_weights = weights[row_idx]
        for col_idx in range(1, num_cols + 1):
            saved_upper = lcs_dp[col_idx]
            lcs_dp[col_idx] = max(lcs_dp[col_idx], lcs_dp[col_idx - 1], prev_diag + row_weights[col_idx - 1])
            prev_diag = saved_upper
    return lcs_dp[num_cols]


def _infer_sim_4d_dims(sim_4d: list[list[list[list[float]]]]) -> tuple[int, int, int, int]:
    """4차원 셀 유사도 텐서에서 (rows_a, cols_a, rows_b, cols_b) 차원을 도출한다."""
    rows_a = len(sim_4d)
    if rows_a == 0:
        return 0, 0, 0, 0
    rows_b = len(sim_4d[0])
    if rows_b == 0:
        return rows_a, 0, 0, 0
    cols_a = len(sim_4d[0][0])
    cols_b = len(sim_4d[0][0][0]) if cols_a > 0 else 0
    return rows_a, cols_a, rows_b, cols_b


def factored_2dmss(
    sim_4d: list[list[list[list[float]]]],
    rows_a: int | None = None,
    cols_a: int | None = None,
    rows_b: int | None = None,
    cols_b: int | None = None,
) -> float:
    """GriTS (Smock et al. CVPR 2022) Factored 2D Most-Similar Substructures 동적계획법."""
    inferred = _infer_sim_4d_dims(sim_4d)
    dim_rows_a = inferred[0] if rows_a is None else rows_a
    dim_cols_a = inferred[1] if cols_a is None else cols_a
    dim_rows_b = inferred[2] if rows_b is None else rows_b
    dim_cols_b = inferred[3] if cols_b is None else cols_b
    if min(dim_rows_a, dim_cols_a, dim_rows_b, dim_cols_b) <= 0:
        return 0.0
    row_pair_scores = [[_lcs_1d_weighted(sim_4d[ra][rb]) for rb in range(dim_rows_b)] for ra in range(dim_rows_a)]
    col_pair_scores = [
        [
            _lcs_1d_weighted([[sim_4d[ra][rb][ca][cb] for rb in range(dim_rows_b)] for ra in range(dim_rows_a)])
            for cb in range(dim_cols_b)
        ]
        for ca in range(dim_cols_a)
    ]
    return max(_lcs_1d_weighted(row_pair_scores), _lcs_1d_weighted(col_pair_scores))


def _span_iou(span_a: CellSpan | tuple[int, int, int, int], span_b: CellSpan | tuple[int, int, int, int]) -> float:
    height_a, width_a = span_a[2] - span_a[0], span_a[3] - span_a[1]
    height_b, width_b = span_b[2] - span_b[0], span_b[3] - span_b[1]
    intersection = min(height_a, height_b) * min(width_a, width_b)
    union = height_a * width_a + height_b * width_b - intersection
    return intersection / union if union > 0 else 1.0


def _build_4d_sim_matrix(
    rows_a: int,
    cols_a: int,
    rows_b: int,
    cols_b: int,
    pair_sim_fn: Callable[[int, int, int, int], float],
) -> list[list[list[list[float]]]]:
    return [
        [[[pair_sim_fn(ra, ca, rb, cb) for cb in range(cols_b)] for ca in range(cols_a)] for rb in range(rows_b)]
        for ra in range(rows_a)
    ]


def _grits_score(
    candidate_table: ParsedTable | list[list[str]],
    reference_table: ParsedTable | list[list[str]],
    make_pair_sim: Callable[[ParsedTable, ParsedTable], Callable[[int, int, int, int], float]],
) -> float:
    parsed_cand = candidate_table if isinstance(candidate_table, ParsedTable) else parse_table_grid(candidate_table)
    parsed_ref = reference_table if isinstance(reference_table, ParsedTable) else parse_table_grid(reference_table)
    rows_a, cols_a = parsed_cand.num_rows, parsed_cand.num_cols
    rows_b, cols_b = parsed_ref.num_rows, parsed_ref.num_cols
    if rows_a == 0 and rows_b == 0:
        return 1.0
    if rows_a == 0 or cols_a == 0 or rows_b == 0 or cols_b == 0:
        return 0.0
    pair_sim_fn = make_pair_sim(parsed_cand, parsed_ref)
    sim_4d = _build_4d_sim_matrix(rows_a, cols_a, rows_b, cols_b, pair_sim_fn)
    mss_score = factored_2dmss(sim_4d)
    return round(2.0 * mss_score / (rows_a * cols_a + rows_b * cols_b), 4)


def _make_topology_sim(parsed_cand: ParsedTable, parsed_ref: ParsedTable) -> Callable[[int, int, int, int], float]:
    return lambda ra, ca, rb, cb: _span_iou(parsed_cand.span_grid[ra][ca], parsed_ref.span_grid[rb][cb])


def _make_content_sim(parsed_cand: ParsedTable, parsed_ref: ParsedTable) -> Callable[[int, int, int, int], float]:
    compact_a = [[norm_compact(cell) for cell in row] for row in parsed_cand.grid]
    compact_b = [[norm_compact(cell) for cell in row] for row in parsed_ref.grid]
    return lambda ra, ca, rb, cb: similarity(compact_a[ra][ca], compact_b[rb][cb])


def grits_top_score(candidate_table: ParsedTable | list[list[str]], reference_table: ParsedTable | list[list[str]]) -> float:
    """GriTS_Top: 셀 상대 스팬 박스 IoU 기반 위상(Topology) F1 점수."""
    return _grits_score(candidate_table, reference_table, _make_topology_sim)


def grits_con_score(candidate_table: ParsedTable | list[list[str]], reference_table: ParsedTable | list[list[str]]) -> float:
    """GriTS_Con: 2D 부분행렬 정렬 상의 정규화 셀 텍스트 유사도 F1 점수."""
    return _grits_score(candidate_table, reference_table, _make_content_sim)


def table_cell_f1(cand: list[list[list[str]]], ref: list[list[list[str]]]) -> float:
    """표 집합 간 (행, 열, 정규화 셀 텍스트) 삼중항 F1 점수."""
    counts_cand: Counter[tuple[int, int, str]] = Counter()
    counts_ref: Counter[tuple[int, int, str]] = Counter()
    for table in cand:
        for row_idx, row in enumerate(table):
            for col_idx, cell in enumerate(row):
                counts_cand[(row_idx, col_idx, norm_compact(cell))] += 1
    for table in ref:
        for row_idx, row in enumerate(table):
            for col_idx, cell in enumerate(row):
                counts_ref[(row_idx, col_idx, norm_compact(cell))] += 1
    if not counts_ref:
        return 1.0 if not counts_cand else 0.0
    true_positives = sum((counts_cand & counts_ref).values())
    if true_positives == 0:
        return 0.0
    precision = true_positives / sum(counts_cand.values())
    recall = true_positives / sum(counts_ref.values())
    return 2 * precision * recall / (precision + recall)


def _mean_matched_table_metric(
    parsed_cand: list[ParsedTable],
    parsed_ref: list[ParsedTable],
    matches: list[tuple[int, int]],
    metric_fn: Callable[[ParsedTable, ParsedTable], float],
) -> float:
    denom = max(len(parsed_cand), len(parsed_ref), 1)
    return round(sum(metric_fn(parsed_cand[c], parsed_ref[r]) for c, r in matches) / denom, 4)


def evaluate_page_tables(cand_tables: list[list[list[str]]], ref_tables: list[list[list[str]]]) -> dict[str, float]:
    """페이지 내 복수 표를 Hungarian 이분 매칭으로 정렬해 TEDS/GriTS 평균을 산출한다."""
    if not ref_tables and not cand_tables:
        return {"teds": 1.0, "teds_struct": 1.0, "grits_top": 1.0, "grits_con": 1.0}
    if not ref_tables or not cand_tables:
        return {"teds": 0.0, "teds_struct": 0.0, "grits_top": 0.0, "grits_con": 0.0}
    parsed_cand = [parse_table_grid(table) for table in cand_tables]
    parsed_ref = [parse_table_grid(table) for table in ref_tables]
    cost_matrix = [[1.0 - grits_con_score(c_tbl, r_tbl) for r_tbl in parsed_ref] for c_tbl in parsed_cand]
    matches = hungarian_min_cost_match(cost_matrix)
    return {
        "teds": _mean_matched_table_metric(parsed_cand, parsed_ref, matches, teds_score),
        "teds_struct": _mean_matched_table_metric(
            parsed_cand, parsed_ref, matches, lambda c_tbl, r_tbl: teds_score(c_tbl, r_tbl, structure_only=True)
        ),
        "grits_top": _mean_matched_table_metric(parsed_cand, parsed_ref, matches, grits_top_score),
        "grits_con": _mean_matched_table_metric(parsed_cand, parsed_ref, matches, grits_con_score),
    }


# ======== 노트 ========
# 1 HTML rowspan/colspan 메모리 고갈(OOM) 방어
#   설명: 악의적/환각 HTML 표(<td rowspan="999999" colspan="999999">)에 대해 span 상한(64)과 총 셀 예산(10,000)을 강제한다.
#   관련: https://cwe.mitre.org/data/definitions/400.html, 『굳 코드 배드 코드』 §6
#   개념: 리소스 예산 상한 (Bounded Parsing)
