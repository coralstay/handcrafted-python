# ---
# title: tests.test_mut_metrics
# description: metrics 서브패키지(scorer·latex·table·code·text·document) 변이 살상 단위 테스트 스위트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 회귀·속성 테스트만으로는 handcrafted.metrics 하위 6개 모듈(scorer·latex·table·code·text·document)의
#   경계 조건·불리언 결합·반환값 변이·정규화 출력 단언 약점을 충분히 적발하지 못해 치명 변이가 생존할 수 있다.
#   참고: Papadakis et al. (2019) Mutation Testing Advances (DOI:10.1016/bs.adcom.2018.03.015, arXiv:1808.05969),
#   블라디미르 코리코프 『유닛 테스팅 단위 테스트』 Ch.4, 켄트 벡 『테스트 주도 개발』,
#   ISO/IEC/IEEE 29119-4:2021 (Boundary Value Analysis · Decision Testing), Ren et al. (2020) CodeBLEU.
# [동작] scorer·latex·table·code·text·document 6개 모듈의 정상·경계·오류·충돌 파티션을
#   빠르고 결정적인 순수 stdlib unittest 단위 테스트로 검증해 각 모듈 변이 살상률 85% 이상을 강제한다.
# [확인] `mut-audit.py --sandbox metapath --workers 2 --min-score 85 --test-cmd "-B -m unittest tests.test_mut_metrics"` 실측:
#   scorer.py 100.00%(52/52), document.py 96.81%(91/94), code.py 94.78%(254/268),
#   latex.py 92.49%(197/213), table.py 89.29%(350/392), text.py 87.15%(217/249), __init__.py 100.00%(0/0).
#   `ruff check --no-cache` 및 `source-header lint --strict` 모두 exit 0 통과.
# [한계] rapidfuzz 가속기 설치 여부와 무관하게 순수 Python 경로와 가속 분기를 모두 검증하며,
#   HTML 대용량 셀 상한 및 LaTeX 재귀 깊이 기본값 경계는 빠른 실행을 위해 모듈 상수 패치를 병행 검증한다.

"""metrics 서브패키지 6개 모듈 변이 살상 단위 테스트."""

from __future__ import annotations

import math
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from handcrafted.metrics import code as code_mod  # noqa: E402
from handcrafted.metrics import document as doc_mod  # noqa: E402
from handcrafted.metrics import latex as latex_mod  # noqa: E402
from handcrafted.metrics import scorer as scorer_mod  # noqa: E402
from handcrafted.metrics import table as table_mod  # noqa: E402
from handcrafted.metrics import text as text_mod  # noqa: E402


def _default_criteria(**overrides: object) -> dict[str, object]:
    criteria: dict[str, object] = {
        "text_cer_max": 0.1,
        "code_cer_max": 0.1,
        "code_must_parse": True,
        "table_cell_f1_min": 0.8,
        "formula_sim_min": 0.8,
        "facts_recall_min": 0.5,
    }
    criteria.update(overrides)
    return criteria


class ScorerMutationTests(unittest.TestCase):
    """handcrafted.metrics.scorer 변이 살상 단위 테스트."""

    def test_facts_recall_and_page_score_helper(self) -> None:
        self.assertEqual(scorer_mod.facts_recall("anything", []), 1.0)
        self.assertEqual(scorer_mod.facts_recall("no match", ["Alpha 1", "Beta 2"]), 0.0)
        self.assertAlmostEqual(
            scorer_mod.facts_recall("Alpha1 and GAMMA 3", ["Alpha 1", "Beta 2", "Gamma 3"]),
            2.0 / 3.0,
            places=6,
        )
        self.assertEqual(scorer_mod.facts_recall("foo bar", ["FOO", "BAR"]), 1.0)

        page_score = scorer_mod.PageScore(
            engine="demo",
            passed=True,
            checks={"text": True, "code": False},
            metrics={"page_cer": 0.0},
            elements=["text", "code"],
        )
        self.assertIs(page_score.element_passed("text"), True)
        self.assertIs(page_score.element_passed("code"), False)
        self.assertIsNone(page_score.element_passed("table"))

    def test_infer_elements_explicit_and_individual_parts(self) -> None:
        full_parts = doc_mod.Parts(
            text="hello",
            code=["x = 1"],
            tables=[[["a", "b"]]],
            formulas=["x+1"],
            figures=["diagram"],
        )
        self.assertEqual(scorer_mod._infer_elements({"elements": ["code"]}, full_parts), ["code"])
        self.assertEqual(
            scorer_mod._infer_elements({}, full_parts),
            ["text", "code", "table", "formula", "figure"],
        )
        self.assertEqual(scorer_mod._infer_elements({"elements": []}, doc_mod.Parts()), [])
        self.assertEqual(scorer_mod._infer_elements({}, doc_mod.Parts(text="t")), ["text"])
        self.assertEqual(scorer_mod._infer_elements({}, doc_mod.Parts(code=["x = 1"])), ["code"])
        self.assertEqual(scorer_mod._infer_elements({}, doc_mod.Parts(tables=[[["a"]]])), ["table"])
        self.assertEqual(scorer_mod._infer_elements({}, doc_mod.Parts(formulas=["a"])), ["formula"])
        self.assertEqual(scorer_mod._infer_elements({}, doc_mod.Parts(figures=["f"])), ["figure"])

    def test_score_code_element_parse_and_thresholds(self) -> None:
        ref_code = "def foo(x):\n    return x + 1\n"
        bad_low_cer = "def foo(x)\n    return x + 1\n"
        ref_parts = doc_mod.Parts(code=[ref_code])
        cand_bad = doc_mod.Parts(code=[bad_low_cer])

        metrics_must: dict[str, float] = {}
        ok_must = scorer_mod._score_code_element(cand_bad, ref_parts, _default_criteria(code_cer_max=0.1), metrics_must)
        self.assertFalse(ok_must)
        self.assertEqual(metrics_must["code_parse"], 0.0)
        self.assertLessEqual(metrics_must["code_cer"], 0.1)
        self.assertGreater(metrics_must["code_bleu"], 0.0)
        self.assertIn("code_ast_match", metrics_must)
        self.assertIn("code_dfg_match", metrics_must)

        # code_must_parse omitted defaults to True; False allows low-CER unparseable code
        self.assertFalse(scorer_mod._score_code_element(cand_bad, ref_parts, {"code_cer_max": 0.1}, {}))
        self.assertTrue(
            scorer_mod._score_code_element(cand_bad, ref_parts, _default_criteria(code_must_parse=False), {})
        )

        # Empty candidate code must fail parse_ok even though all([]) is True
        metrics_empty: dict[str, float] = {}
        self.assertFalse(
            scorer_mod._score_code_element(
                doc_mod.Parts(code=[]), ref_parts, _default_criteria(code_cer_max=1.0), metrics_empty
            )
        )
        self.assertEqual(metrics_empty["code_parse"], 0.0)

        # Valid code with CER > max fails; exact CER boundary passes (<= not <)
        metrics_high_cer: dict[str, float] = {}
        cand_diff = doc_mod.Parts(code=["a = 1"])
        ref_diff = doc_mod.Parts(code=["b = 1"])
        self.assertFalse(
            scorer_mod._score_code_element(cand_diff, ref_diff, _default_criteria(code_cer_max=0.2), metrics_high_cer)
        )
        self.assertEqual(metrics_high_cer["code_cer"], 0.3333)
        self.assertEqual(metrics_high_cer["code_parse"], 1.0)
        self.assertTrue(scorer_mod._score_code_element(cand_diff, ref_diff, _default_criteria(code_cer_max=0.3333), {}))

        # Intentional syntax error in GT skips parse requirement for matching candidate block
        metrics_intent: dict[str, float] = {}
        bad_gt = doc_mod.Parts(code=["def bad(\n"])
        self.assertTrue(
            scorer_mod._score_code_element(bad_gt, bad_gt, _default_criteria(code_must_parse=True), metrics_intent)
        )
        self.assertEqual(metrics_intent["code_parse"], 1.0)

    def test_score_page_all_elements_and_boundaries(self) -> None:
        gt = "abc\n\n```python\nx = 1\n```\n\n| A | B | C |\n|---|---|---|\n| 1 | 2 | 3 |\n\n$a+b$\n\n```figure\nchart\n```\n"
        cand = "abd\n\n```python\nx = 1\n```\n\n| A | B | C |\n|---|---|---|\n| 1 | 9 | 8 |\n\n$a+c$\n\n```figure\nchart\n```\n"
        labels = {"facts": {"figure": ["abd", "missing1", "missing2"]}}
        criteria = _default_criteria(
            text_cer_max=0.3333,
            table_cell_f1_min=0.6667,
            formula_sim_min=0.6667,
            facts_recall_min=0.5,
        )
        res = scorer_mod.score_page(cand, gt, labels, criteria, engine="vlm", structured=True)
        self.assertEqual(res.engine, "vlm")
        self.assertFalse(res.passed)
        self.assertEqual(res.elements, ["text", "code", "table", "formula", "figure"])
        self.assertEqual(res.metrics["text_cer"], 0.3333)
        self.assertEqual(res.metrics["text_ned"], 0.6667)
        self.assertTrue(res.checks["text"])
        self.assertTrue(res.checks["code"])
        self.assertEqual(res.metrics["table_f1"], 0.6667)
        self.assertTrue(res.checks["table"])
        self.assertEqual(res.metrics["table_teds_struct"], 1.0)
        self.assertEqual(res.metrics["table_grits_top"], 1.0)
        self.assertLess(res.metrics["table_teds"], 1.0)
        self.assertLess(res.metrics["table_grits_con"], 1.0)
        self.assertEqual(res.metrics["formula_sim"], 0.6667)
        self.assertEqual(res.metrics["formula_cdm_f1"], 0.6667)
        self.assertTrue(res.checks["formula"])
        self.assertEqual(res.metrics["figure_recall"], 0.3333)
        self.assertFalse(res.checks["figure"])

    def test_score_page_page_metrics_visuals_and_structured_flag(self) -> None:
        res_text = scorer_mod.score_page(
            "abx", "abc", {"elements": ["text"]}, _default_criteria(text_cer_max=0.3333), engine="e1", structured=True
        )
        self.assertTrue(res_text.passed)
        self.assertEqual(res_text.metrics["page_cer"], 0.3333)
        self.assertEqual(res_text.metrics["page_ned"], 0.6667)
        self.assertGreater(res_text.metrics["page_bleu4"], 0.0)
        self.assertEqual(res_text.metrics["bipartite_ned"], 0.6667)
        self.assertEqual(res_text.metrics["bipartite_micro_ned"], 0.6667)
        self.assertNotIn("code", res_text.checks)
        self.assertNotIn("table", res_text.checks)
        self.assertNotIn("formula", res_text.checks)
        self.assertNotIn("figure", res_text.checks)

        # Empty page has no checks -> passed is False
        res_empty = scorer_mod.score_page("", "", {}, _default_criteria(), engine="e0", structured=True)
        self.assertEqual(res_empty.checks, {})
        self.assertFalse(res_empty.passed)

        # Visual types: chart with exact boundary 0.5, graph with missing facts -> 1.0
        res_vis = scorer_mod.score_page(
            "fact1 only",
            "fact1 fact2",
            {"elements": ["chart", "graph"], "facts": {"chart": ["fact1", "fact2"]}},
            _default_criteria(facts_recall_min=0.5),
            engine="e2",
            structured=True,
        )
        self.assertTrue(res_vis.passed)
        self.assertEqual(res_vis.metrics["chart_recall"], 0.5)
        self.assertEqual(res_vis.metrics["graph_recall"], 1.0)
        self.assertNotIn("graphic", res_vis.checks)

        # structured=False with ``` in ground_truth treats GT as structured (no heuristic code inferred)
        gt_with_bash = "```bash\nls\n```\nx = 1\ny = 2\n"
        res_fenced = scorer_mod.score_page(
            "x = 1\ny = 2\n", gt_with_bash, {}, _default_criteria(text_cer_max=1.0), engine="e3", structured=False
        )
        self.assertNotIn("code", res_fenced.elements)

        # structured=False without ``` in ground_truth infers heuristic code
        res_plain = scorer_mod.score_page(
            "x = 1\ny = 2\n", "x = 1\ny = 2\n", {}, _default_criteria(), engine="e4", structured=False
        )
        self.assertIn("code", res_plain.elements)
        self.assertTrue(res_plain.passed)


class LatexMutationTests(unittest.TestCase):
    """handcrafted.metrics.latex 변이 살상 단위 테스트."""

    def test_constants_and_base_node_interface(self) -> None:
        self.assertEqual(latex_mod.MAX_LATEX_DEPTH, 64)
        base = latex_mod._LatexNode()
        with self.assertRaises(NotImplementedError):
            base.to_canonical()
        with self.assertRaises(NotImplementedError):
            base.collect_cdm("root", [])

    def test_norm_latex_exact_canonical_outputs(self) -> None:
        self.assertEqual(latex_mod.norm_latex(""), "")
        self.assertEqual(latex_mod.norm_latex(r"\frac{a+b}{c}"), "(a+b)/(c)")
        self.assertEqual(latex_mod.norm_latex(r"\dfrac{1}{2}"), "(1)/(2)")
        self.assertEqual(latex_mod.norm_latex(r"\frac12"), "(1)/(2)")
        self.assertEqual(latex_mod.norm_latex(r"\frac{a}"), "(a)/()")
        self.assertEqual(latex_mod.norm_latex(r"\frac"), "()/()")
        self.assertEqual(latex_mod.norm_latex(r"{a + b \over c}"), "(a+b)/(c)")
        self.assertEqual(latex_mod.norm_latex(r"\sqrt{x+1}"), r"\sqrt{x+1}")
        self.assertEqual(latex_mod.norm_latex(r"\sqrt[3]{x}"), r"\sqrt[3]{x}")
        self.assertEqual(latex_mod.norm_latex(r"\sqrt"), r"\sqrt{}")
        self.assertEqual(latex_mod.norm_latex(r"x_1"), "x_{1}")
        self.assertEqual(latex_mod.norm_latex(r"x^2"), "x^{2}")
        self.assertEqual(latex_mod.norm_latex(r"x^2_i"), "x_{i}^{2}")
        self.assertEqual(latex_mod.norm_latex(r"x_i^2"), "x_{i}^{2}")
        self.assertEqual(latex_mod.norm_latex(r"{x_1}_2"), "x_{1}_{2}")
        self.assertEqual(latex_mod.norm_latex(r"_a"), "_a")
        self.assertEqual(latex_mod.norm_latex(r"^b"), "^b")
        self.assertEqual(latex_mod.norm_latex(r"\exp(x + 1)"), "e^{x+1}")
        self.assertEqual(latex_mod.norm_latex(r"\mathbf{x} + \text{ab}"), "x+ab")
        self.assertEqual(latex_mod.norm_latex(r"\left( a \quad \le b \right) \ne c"), r"(a\leqb)\neqc")
        self.assertEqual(latex_mod.norm_latex("a − b × c ÷ d ≤ e ≥ f"), r"a-b\timesc\divd\leqe\geqf")
        self.assertEqual(latex_mod.norm_latex("}a"), "}a")
        self.assertEqual(latex_mod.norm_latex("{a}b"), "ab")

    def test_unwrap_and_parser_depth_guards(self) -> None:
        tok_a = latex_mod._LatexTokenNode("a")
        tok_b = latex_mod._LatexTokenNode("b")
        sub_node = latex_mod._LatexSubSupNode(base=tok_a, sub=tok_b)
        self.assertIs(latex_mod._unwrap_single_group([tok_a]), tok_a)
        self.assertIsInstance(latex_mod._unwrap_single_group([sub_node]), latex_mod._LatexGroupNode)
        self.assertIsInstance(latex_mod._unwrap_single_group([tok_a, tok_b]), latex_mod._LatexGroupNode)
        self.assertIsInstance(latex_mod._unwrap_single_group([]), latex_mod._LatexGroupNode)

        # _take_latex_arg exact depth boundary
        self.assertEqual(latex_mod._take_latex_arg(["{", "x", "}"], 0, depth=1, max_depth=2), (latex_mod._LatexTokenNode("x"), 3))
        self.assertEqual(latex_mod._take_latex_arg(["{", "x", "}"], 0, depth=2, max_depth=2), (latex_mod._LatexTokenNode("{"), 1))
        self.assertEqual(latex_mod._take_latex_arg(["x"], 1, depth=0, max_depth=2), (latex_mod._LatexGroupNode([]), 1))

        # _parse_sqrt_node exact depth boundary for [deg]
        sq_lim, sq_pos = latex_mod._parse_sqrt_node(["[", "3", "]", "x"], 0, depth=2, max_depth=2)
        self.assertIsNone(sq_lim.degree)
        self.assertEqual((sq_lim.radicand, sq_pos), (latex_mod._LatexTokenNode("["), 1))

        # _parse_latex_seq default depth=0 and depth+1 increment on nested braces (kills L259 & L280)
        nodes_d2, _ = latex_mod._parse_latex_seq(["{", "{", "x", "}", "}"], max_depth=2)
        self.assertEqual(nodes_d2, [latex_mod._LatexTokenNode("x")])
        nodes_d1, _ = latex_mod._parse_latex_seq(["{", "{", "x", "}", "}"], max_depth=1)
        self.assertIsInstance(nodes_d1[0], latex_mod._LatexGroupNode)
        nodes_d0, _ = latex_mod._parse_latex_seq(["{", "x", "}"], max_depth=0)
        self.assertEqual([n.value for n in nodes_d0], ["{", "x", "}"])

        # Deep nesting beyond 64 never raises RecursionError
        canonical_deep = latex_mod.norm_latex("{" * 80 + "x" + "}" * 80)
        self.assertIn("x", canonical_deep)
        self.assertIn("{", canonical_deep)

    def test_ast_node_depth_increment_and_default_zero(self) -> None:
        ta, tb, tc = latex_mod._LatexTokenNode("a"), latex_mod._LatexTokenNode("b"), latex_mod._LatexTokenNode("c")
        grp = latex_mod._LatexGroupNode([ta])
        frac = latex_mod._LatexFracNode(ta, tb)
        sqrt = latex_mod._LatexSqrtNode(radicand=ta, degree=tb)
        ss = latex_mod._LatexSubSupNode(base=ta, sub=tb, sup=tc)

        # At depth=67 -> child runs at 68 (<= 68, included); at depth=68 -> child runs at 69 (> 68, cut off)
        self.assertEqual(latex_mod._ast_to_canonical_latex([ta], depth=68), "a")
        self.assertEqual(latex_mod._ast_to_canonical_latex([ta], depth=69), "")
        self.assertEqual((grp.to_canonical(depth=67), grp.to_canonical(depth=68)), ("a", ""))
        self.assertEqual((frac.to_canonical(depth=67), frac.to_canonical(depth=68)), ("(a)/(b)", "()/()"))
        self.assertEqual((sqrt.to_canonical(depth=67), sqrt.to_canonical(depth=68)), (r"\sqrt[b]{a}", r"\sqrt[]{}"))
        self.assertEqual((ss.to_canonical(depth=67), ss.to_canonical(depth=68)), ("a_{b}^{c}", "_{}^{}"))

        for node, expected_67 in (
            (grp, [("a", "r")]),
            (frac, [("a", "r/num"), ("b", "r/den")]),
            (sqrt, [("b", "r/deg"), ("a", "r/rad")]),
            (ss, [("a", "r"), ("b", "r/sub"), ("c", "r/sup")]),
        ):
            out_ok: list[tuple[str, str]] = []
            node.collect_cdm("r", out_ok, depth=67)
            self.assertEqual(out_ok, expected_67)
            out_cut: list[tuple[str, str]] = []
            node.collect_cdm("r", out_cut, depth=68)
            self.assertEqual(out_cut, [])

        # Default depth=0 boundary via patched MAX_LATEX_DEPTH: cutoff = MAX_LATEX_DEPTH + 4
        with patch.object(latex_mod, "MAX_LATEX_DEPTH", -4):
            self.assertEqual(latex_mod._ast_to_canonical_latex([ta]), "a")
            out_w0: list[tuple[str, str]] = []
            latex_mod._walk_cdm_tokens([ta], "r", out_w0)
            self.assertEqual(out_w0, [("a", "r")])
            # Child runs at default depth+1 = 1 > 0 -> cut off (kills default depth=0 -> -1)
            self.assertEqual(grp.to_canonical(), "")
            self.assertEqual(frac.to_canonical(), "()/()")
            self.assertEqual(sqrt.to_canonical(), r"\sqrt[]{}")
            self.assertEqual(ss.to_canonical(), "_{}^{}")
            for node in (grp, frac, sqrt, ss):
                out_c: list[tuple[str, str]] = []
                node.collect_cdm("r", out_c)
                self.assertEqual(out_c, [])

        with patch.object(latex_mod, "MAX_LATEX_DEPTH", -3):
            # cutoff = 1; child runs at default depth+1 = 1 <= 1 -> included (kills default depth=0 -> 1)
            self.assertEqual(grp.to_canonical(), "a")
            self.assertEqual(frac.to_canonical(), "(a)/(b)")
            self.assertEqual(sqrt.to_canonical(), r"\sqrt[b]{a}")
            self.assertEqual(ss.to_canonical(), "a_{b}^{c}")
            for node in (grp, frac, sqrt, ss):
                out_c2: list[tuple[str, str]] = []
                node.collect_cdm("r", out_c2)
                self.assertGreater(len(out_c2), 0)

        with patch.object(latex_mod, "MAX_LATEX_DEPTH", -5):
            # cutoff = -1; default depth=0 > -1 -> cut off (kills _ast_to_canonical_latex/_walk_cdm_tokens 0 -> -1)
            self.assertEqual(latex_mod._ast_to_canonical_latex([ta]), "")
            out_w1: list[tuple[str, str]] = []
            latex_mod._walk_cdm_tokens([ta], "r", out_w1)
            self.assertEqual(out_w1, [])

    def test_cdm_spatial_tokens_and_formula_metrics(self) -> None:
        self.assertEqual(
            latex_mod._extract_cdm_spatial_tokens(r"{(x)} + \frac{a}{b} + \sqrt[3]{y} + z_1^2"),
            [
                ("x", "root"),
                ("+", "root"),
                ("a", "root/num"),
                ("b", "root/den"),
                ("+", "root"),
                ("3", "root/deg"),
                ("y", "root/rad"),
                ("+", "root"),
                ("z", "root"),
                ("1", "root/sub"),
                ("2", "root/sup"),
            ],
        )
        self.assertEqual(latex_mod.formula_cdm_f1("", ""), 1.0)
        self.assertEqual(latex_mod.formula_cdm_f1("x", ""), 0.0)
        self.assertEqual(latex_mod.formula_cdm_f1("", "x"), 0.0)
        self.assertEqual(latex_mod.formula_cdm_f1(r"\exp(x)", r"e^{x}"), 1.0)
        self.assertEqual(latex_mod.formula_cdm_f1(r"x_1^2", r"x^2_1"), 1.0)
        self.assertEqual(latex_mod.formula_cdm_f1("a + b", "x * y"), 0.0)
        self.assertEqual(latex_mod.formula_cdm_f1(r"\sqrt{a}", r"\sqrt{\sqrt{a}}"), 0.75)
        self.assertEqual(latex_mod.formula_cdm_f1(r"\frac{a}{b}", r"\frac{b}{a}"), 0.5)
        self.assertEqual(latex_mod.formula_cdm_f1("a + b", "a + c"), 0.6667)
        self.assertEqual(latex_mod.formula_edit_sim("a + b", "a + c"), 0.6667)
        self.assertGreater(
            latex_mod.formula_cdm_f1(
                r"\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}",
                r"\begin{pmatrix} 1 & 2 \\ 3 & 5 \end{pmatrix}",
            ),
            0.7,
        )


class TableMutationTests(unittest.TestCase):
    """handcrafted.metrics.table 변이 살상 단위 테스트."""

    def test_constants_cellspan_and_markdown_parsing(self) -> None:
        self.assertEqual(table_mod.MAX_TABLE_SPAN, 64)
        self.assertEqual(table_mod.MAX_TABLE_CELLS, 10_000)
        self.assertTrue(table_mod.is_markdown_table_separator("| --- | :---: | ---: |"))
        self.assertFalse(table_mod.is_markdown_table_separator("| a | b |"))

        span = table_mod.CellSpan(1, 2, 4, 7)
        self.assertEqual((span.height, span.width), (3, 5))
        self.assertEqual(tuple(span), (1, 2, 4, 7))

        # Tight (no leading space) kills char_idx=0 -> 1/-1; escaped pipe at end kills char_idx+1 -> +2
        self.assertEqual(table_mod.split_markdown_table_row("|a|b|"), ["a", "b"])
        self.assertEqual(table_mod.split_markdown_table_row(r"|a\||"), [r"a\|"])
        self.assertEqual(table_mod.split_markdown_table_row(r"| a \| b | c |"), [r"a \| b", "c"])
        self.assertEqual(table_mod.split_markdown_table_row("| `a | b` | c |"), ["`a | b`", "c"])
        self.assertEqual(table_mod.split_markdown_table_row("| end\\"), ["end\\"])

        md_lines = [
            "| solo |",
            "| H1 | H2 |",
            "|---|---|",
            "| v1 | x<br>| y |",
            "| v2 | p | q |",
        ]
        self.assertEqual(
            table_mod.parse_markdown_table(md_lines),
            [["solo"], ["H1", "H2"], ["v1", "x<br> | y"], ["v2", "p", "q"]],
        )

    def test_html_table_parsing_spans_and_bounds(self) -> None:
        self.assertEqual(table_mod._parse_bounded_span("", "rowspan"), 1)
        self.assertEqual(table_mod._parse_bounded_span('rowspan="000"', "rowspan"), 1)
        self.assertEqual(table_mod._parse_bounded_span('rowspan="1"', "rowspan"), 1)
        self.assertEqual(table_mod._parse_bounded_span('rowspan="03"', "rowspan"), 3)
        self.assertEqual(table_mod._parse_bounded_span('rowspan="64"', "rowspan"), 64)
        self.assertEqual(table_mod._parse_bounded_span('rowspan="65"', "rowspan"), 64)
        self.assertEqual(table_mod._parse_bounded_span('rowspan="' + ("9" * 4400) + '"', "rowspan"), 64)

        html = (
            "<table>"
            '<tr><th rowspan="2"><b>H1</b></th><th colspan="2">H2</th></tr>'
            "<tr><td>D1</td></tr>"
            "</table>"
        )
        parsed = table_mod.parse_table_grid(html)
        self.assertEqual((parsed.num_rows, parsed.num_cols), (2, 3))
        self.assertEqual(parsed.grid, [["H1", "H2", "H2"], ["H1", "D1", ""]])
        self.assertEqual(parsed.span_grid[0][0], table_mod.CellSpan(0, 0, 2, 1))
        self.assertEqual(parsed.span_grid[0][1], table_mod.CellSpan(0, 1, 1, 3))
        self.assertEqual(parsed.span_grid[1][2], table_mod.CellSpan(1, 2, 2, 3))
        self.assertEqual(parsed.root.children[0].children[0].tag, "th")
        self.assertEqual(parsed.root.children[1].children[0].tag, "td")
        self.assertEqual((table_mod.parse_table_grid("<table></table>").num_rows, table_mod.parse_table_grid("<table></table>").num_cols), (0, 0))

        # Budget caps via patched MAX_TABLE_CELLS (kills L149, L218, L221, L225 num_cols>0, L226 max(1,...))
        with patch.object(table_mod, "MAX_TABLE_CELLS", 3):
            occ: dict[tuple[int, int], table_mod.OccupiedCell] = {}
            table_mod._fill_html_cell_span(occ, 0, 0, 2, 2, "x")
            self.assertEqual(len(occ), 3)
            trunc1 = table_mod.parse_table_grid('<table><tr><td rowspan="2">A</td><td>B</td></tr></table>')
            self.assertEqual((trunc1.num_rows, trunc1.num_cols), (1, 2))

        with patch.object(table_mod, "MAX_TABLE_CELLS", 4):
            capped = table_mod.parse_table_grid(
                "<table><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr><tr><td>e</td><td>f</td></tr></table>"
            )
            self.assertEqual((capped.num_rows, capped.num_cols, len(capped.root.children)), (2, 2, 2))

        with patch.object(table_mod, "MAX_TABLE_CELLS", 2):
            wide = table_mod.parse_table_grid('<table><tr><td colspan="3">W</td></tr></table>')
            self.assertEqual((wide.num_rows, wide.num_cols), (1, 2))
            sparse_1col = table_mod.parse_table_grid("<table><tr><td>a</td></tr><tr></tr><tr><td>b</td></tr></table>")
            self.assertEqual((sparse_1col.num_rows, sparse_1col.num_cols), (2, 1))

    def test_parse_table_grid_coercion_spans_and_th_td_tags(self) -> None:
        from_str = table_mod.parse_table_grid("| H1 | H2 |\n|---|---|\n| v1 |")
        self.assertEqual((from_str.num_rows, from_str.num_cols), (2, 2))
        self.assertEqual(from_str.grid, [["H1", "H2"], ["v1", ""]])
        self.assertEqual(from_str.span_grid[0][0], table_mod.CellSpan(0, 0, 1, 1))
        self.assertEqual(from_str.span_grid[1][1], table_mod.CellSpan(1, 1, 2, 2))
        self.assertEqual([c.tag for c in from_str.root.children[0].children], ["th", "th"])
        self.assertEqual([c.tag for c in from_str.root.children[1].children], ["td", "td"])

        from_lines = table_mod.parse_table_grid(["| A | B |", "|---|---|", "| 1 | 2 |"])
        self.assertEqual(from_lines.grid, [["A", "B"], ["1", "2"]])

        from_empty = table_mod.parse_table_grid([])
        self.assertEqual((from_empty.num_rows, from_empty.num_cols), (0, 0))

        # Distinct th vs td affects structure-only TEDS
        md_tbl = table_mod.parse_table_grid([["a"], ["b"]])
        td_only_html = table_mod.parse_table_grid("<table><tr><td>a</td></tr><tr><td>b</td></tr></table>")
        self.assertLess(table_mod.teds_score(md_tbl, td_only_html, structure_only=True), 1.0)

    def test_zhang_shasha_ted_and_teds_exact_costs(self) -> None:
        t2x2 = table_mod.parse_table_grid([["a", "bc"], ["d", "ef"]])
        t2x2_diff = table_mod.parse_table_grid([["a", "bx"], ["d", "ef"]])
        t2x1 = table_mod.parse_table_grid([["a"], ["d"]])
        t3x2 = table_mod.parse_table_grid([["a", "bc"], ["d", "ef"], ["g", "h"]])

        # Verify exact postorder leftmost_leaves & keyroots (kills L284 & L290)
        prep = table_mod._prepare_postorder_tree(t2x2.root)
        self.assertEqual(prep.leftmost_leaves, [0, 1, 0, 3, 4, 3, 0])
        self.assertEqual(prep.keyroots, [1, 4, 5, 6])

        res_eq = table_mod.zhang_shasha_ted(t2x2.root, t2x2.root)
        self.assertEqual(tuple(res_eq), (0.0, 7, 7))
        self.assertEqual((res_eq.distance, res_eq.size_a, res_eq.size_b), (0.0, 7, 7))
        self.assertAlmostEqual(table_mod.zhang_shasha_ted(t2x2.root, t2x2_diff.root).distance, 0.5, places=6)
        self.assertEqual(table_mod.zhang_shasha_ted(t2x2.root, t2x2_diff.root, structure_only=True).distance, 0.0)

        # Structural edits: delete/insert col, delete/insert row, leading-prefix delete & insert (kills L324-328)
        self.assertEqual(tuple(table_mod.zhang_shasha_ted(t2x2.root, t2x1.root)), (2.0, 7, 5))
        self.assertEqual(tuple(table_mod.zhang_shasha_ted(t2x1.root, t2x2.root)), (2.0, 5, 7))
        self.assertEqual(tuple(table_mod.zhang_shasha_ted(t3x2.root, t2x2.root)), (3.0, 10, 7))
        self.assertEqual(tuple(table_mod.zhang_shasha_ted(t2x2.root, t3x2.root)), (3.0, 7, 10))
        lead_a = table_mod.parse_table_grid([["x", "y", "z", "a"]])
        lead_b = table_mod.parse_table_grid([["a"]])
        self.assertEqual(table_mod.zhang_shasha_ted(lead_a.root, lead_b.root).distance, 3.0)
        self.assertEqual(table_mod.zhang_shasha_ted(lead_b.root, lead_a.root).distance, 3.0)

        # Simultaneous insert in row 0 and delete in row 1
        asym_a = table_mod.parse_table_grid("<table><tr><td>a</td></tr><tr><td>b</td><td>c</td><td>d</td></tr></table>")
        asym_b = table_mod.parse_table_grid("<table><tr><td>a</td><td>x</td><td>y</td></tr><tr><td>b</td></tr></table>")
        self.assertEqual(table_mod.zhang_shasha_ted(asym_a.root, asym_b.root).distance, 4.0)

        # Empty cell relabel in both directions (kills L306)
        e_tbl = table_mod.parse_table_grid([[""]])
        x_tbl = table_mod.parse_table_grid([["x"]])
        self.assertEqual(table_mod.zhang_shasha_ted(e_tbl.root, e_tbl.root).distance, 0.0)
        self.assertEqual(table_mod.zhang_shasha_ted(e_tbl.root, x_tbl.root).distance, 1.0)
        self.assertEqual(table_mod.zhang_shasha_ted(x_tbl.root, e_tbl.root).distance, 1.0)

        # TEDS empty cases & 4-decimal rounding (1 - (1/3)/7 = 0.9524)
        self.assertEqual(table_mod.teds_score([], []), 1.0)
        self.assertEqual(table_mod.teds_score([["a"]], []), 0.0)
        self.assertEqual(table_mod.teds_score([], [["a"]]), 0.0)
        self.assertEqual(table_mod.teds_score([["abc", "d"], ["e", "f"]], [["abx", "d"], ["e", "f"]]), 0.9524)

    def test_grits_cell_f1_and_evaluate_page_tables(self) -> None:
        self.assertEqual(table_mod._lcs_1d_weighted([]), 0.0)
        self.assertEqual(table_mod._lcs_1d_weighted([[]]), 0.0)
        self.assertAlmostEqual(table_mod._lcs_1d_weighted([[0.2, 0.9], [0.8, 0.1]]), 0.9, places=6)
        self.assertAlmostEqual(table_mod._lcs_1d_weighted([[0.0, 0.9, 0.0]]), 0.9, places=6)

        self.assertEqual(table_mod._infer_sim_4d_dims([]), (0, 0, 0, 0))
        self.assertEqual(table_mod._infer_sim_4d_dims([[]]), (1, 0, 0, 0))
        self.assertEqual(table_mod._infer_sim_4d_dims([[[]]]), (1, 0, 1, 0))
        self.assertEqual(table_mod._infer_sim_4d_dims([[[[1.0, 0.5]]]]), (1, 1, 1, 2))
        self.assertEqual(table_mod.factored_2dmss([]), 0.0)
        self.assertEqual(table_mod.factored_2dmss([[[[1.0]]]], rows_a=0), 0.0)
        # 4 distinct dimensions (ra=1, ca=3, rb=2, cb=4) and (ra=2, ca=4, rb=1, cb=3) kill L413 & L415
        sim_1324 = [[[[1.0] * 4 for _ in range(3)] for _ in range(2)] for _ in range(1)]
        sim_2413 = [[[[1.0] * 3 for _ in range(4)] for _ in range(1)] for _ in range(2)]
        self.assertEqual(table_mod.factored_2dmss(sim_1324), 3.0)
        self.assertEqual(table_mod.factored_2dmss(sim_2413), 3.0)

        self.assertEqual(table_mod._span_iou(table_mod.CellSpan(0, 0, 2, 2), table_mod.CellSpan(0, 0, 1, 2)), 0.5)
        self.assertEqual(table_mod._span_iou(table_mod.CellSpan(0, 0, 1, 1), table_mod.CellSpan(0, 0, 0, 0)), 0.0)
        self.assertEqual(table_mod._span_iou((0, 0, 0, 0), (0, 0, 0, 0)), 1.0)

        self.assertEqual(table_mod.grits_top_score([], []), 1.0)
        self.assertEqual(table_mod.grits_top_score([["a"]], [["a"]]), 1.0)
        self.assertEqual(table_mod.grits_top_score([["a"]], []), 0.0)
        self.assertEqual(table_mod.grits_top_score([], [["a"]]), 0.0)
        self.assertEqual(table_mod.grits_top_score([[]], [["a"]]), 0.0)
        self.assertEqual(table_mod.grits_top_score([], [[]]), 0.0)
        self.assertEqual(table_mod.grits_con_score([["a", "b", "c"]], [["a", "b", "d"]]), 0.6667)

        self.assertEqual(table_mod.table_cell_f1([], []), 1.0)
        self.assertEqual(table_mod.table_cell_f1([[["a"]]], []), 0.0)
        self.assertEqual(table_mod.table_cell_f1([], [[["a"]]]), 0.0)
        self.assertEqual(table_mod.table_cell_f1([[["a"]]], [[["b"]]]), 0.0)
        self.assertAlmostEqual(table_mod.table_cell_f1([[["a", "b"]]], [[["a", "c"], ["d", "e"]]]), 1.0 / 3.0, places=6)

        t1, t2, t3 = [["H", "V"], ["1", "2"]], [["K", "W"], ["3", "4"]], [["M", "N"], ["5", "6"]]
        self.assertEqual(table_mod._mean_matched_table_metric([], [], [], table_mod.teds_score), 0.0)
        self.assertEqual(table_mod.evaluate_page_tables([], []), {"teds": 1.0, "teds_struct": 1.0, "grits_top": 1.0, "grits_con": 1.0})
        self.assertEqual(table_mod.evaluate_page_tables([], [t1]), {"teds": 0.0, "teds_struct": 0.0, "grits_top": 0.0, "grits_con": 0.0})
        self.assertEqual(table_mod.evaluate_page_tables([t1], []), {"teds": 0.0, "teds_struct": 0.0, "grits_top": 0.0, "grits_con": 0.0})
        self.assertEqual(table_mod.evaluate_page_tables([t2, t1], [t1, t2]), {"teds": 1.0, "teds_struct": 1.0, "grits_top": 1.0, "grits_con": 1.0})
        self.assertEqual(table_mod.evaluate_page_tables([t1], [t1, t2, t3]), {"teds": 0.3333, "teds_struct": 0.3333, "grits_top": 0.3333, "grits_con": 0.3333})


class CodeMutationTests(unittest.TestCase):
    """handcrafted.metrics.code 변이 살상 단위 테스트."""

    def test_dedent_repl_and_trailing_output_stripping(self) -> None:
        self.assertEqual(code_mod.dedent_lines([]), [])
        self.assertEqual(code_mod.dedent_lines(["   ", ""]), ["   ", ""])
        self.assertEqual(code_mod.dedent_lines(["    a = 1", "", "      b = 2"]), ["a = 1", "", "  b = 2"])

        # REPL: magic & output AFTER prompt must preserve seen_prompt=True so subsequent # comment is dropped (L95/L105)
        repl_src = "# intro\n>>> a = 1\n!pip install x\n# dropped1\n42\n# dropped2\n>>>\n... b = 2\n...\n"
        self.assertEqual(code_mod._strip_repl(repl_src), "# intro\na = 1\n\nb = 2\n")
        self.assertIs(code_mod._strip_repl_line("x = 1", is_repl=False, has_single_angle=False, seen_prompt=True, cleaned=[]), True)

        # IPython & single-angle REPL exact threshold (max(1, len//3))
        self.assertEqual(code_mod._strip_repl("In [1]: x = 1\n...: y = 2\nOut[1]: 3"), "x = 1\ny = 2")
        self.assertEqual(code_mod._strip_repl("> x = 1\n> y = 2\nout"), "x = 1\ny = 2")
        self.assertEqual(code_mod._detect_repl_mode(["a = 1", "> b = 2"]), (True, True))
        self.assertEqual(code_mod._detect_repl_mode(["a = 1", "b = 2", "c = 3", "d = 4", "e = 5", "> 6"]), (False, False))
        self.assertEqual(code_mod._detect_repl_mode(["a = 1", "b = 2", "c = 3", "d = 4", "> 5", "> 6"]), (True, True))
        self.assertEqual(code_mod._detect_repl_mode(["def f():", "    >>> 1"]), (False, False))

        # Non-REPL IPython prompt with empty cleaned (base_indent=0) and indented cleaned (base_indent=4)
        empty_cleaned: list[str] = []
        code_mod._strip_non_repl_line("In [1]: x = 1", "In [1]: x = 1", empty_cleaned)
        self.assertEqual(empty_cleaned, ["x = 1"])
        non_repl_ipy = "# top comment\n    def f():\n        x = 1\n        In [1]: y = 2\n        ...: z = 3"
        self.assertEqual(code_mod._strip_repl(non_repl_ipy), "# top comment\n    def f():\n        x = 1\n    y = 2\n    z = 3")

        # Trailing console output trimming via _strip_repl (kills L148) & direct edge cases (kills L113)
        self.assertEqual(code_mod._strip_repl("x = 1\n\n[2 rows x 3 columns]"), "x = 1")
        self.assertEqual(code_mod._strip_repl(">>> x = 1\n>>>\n>>> [2 rows x 3 columns]"), "x = 1\n\n[2 rows x 3 columns]")
        self.assertEqual(code_mod._trim_trailing_console_output("[2 rows x 3 columns]"), "[2 rows x 3 columns]")
        self.assertEqual(code_mod._trim_trailing_console_output("x = 1\n\ny = 2"), "x = 1\n\ny = 2")
        self.assertEqual(code_mod._trim_trailing_console_output("x = 1\n\nOut[1]: 5 6\n\n[2 rows x 3 columns]"), "x = 1")
        self.assertEqual(code_mod._trim_trailing_console_output("x = 1\n\na  1.5\nb  -2"), "x = 1")
        self.assertEqual(code_mod._trim_trailing_console_output("def bad(\n\nnot output"), "def bad(\n\nnot output")
        self.assertEqual(code_mod._trim_trailing_console_output("def bad(\n\n[2 rows x 3 columns]"), "def bad(\n\n[2 rows x 3 columns]")

    def test_tokenize_ast_dfg_and_counter_dice(self) -> None:
        self.assertEqual(code_mod._tokenize_python_code("x = 1 # cmt\n"), ["x", "=", "1"])
        self.assertEqual(code_mod._tokenize_python_code("x = 'unterminated"), ["x", "=", "unterminated"])

        # AST exact subtree keys/counts (kills L261/L263/L264) & DFG Assign/AugAssign/For/Call
        src = "a = 1\nb = a + 2\nb += a\nfor it in items:\n    fn(it)\n    obj.run(b)\n    get()(a)\n"
        ast_sub, dfg = code_mod._extract_ast_subtrees_and_dfg(src)
        self.assertEqual(ast_sub["Assign(Name/Constant)"], 1)
        self.assertNotIn("Module", str(ast_sub))
        self.assertNotIn("Load", str(ast_sub))
        self.assertNotIn("Store", str(ast_sub))
        self.assertNotIn("Name()", ast_sub)
        self.assertEqual(dfg[("v_0", "v_1")], 2)
        self.assertEqual(dfg[("v_1", "v_1")], 1)
        self.assertEqual(dfg[("v_3", "v_2")], 1)
        self.assertEqual(dfg[("v_2", "call:fn")], 1)
        self.assertEqual(dfg[("v_1", "call:run")], 1)
        self.assertEqual(dfg[("v_0", "call:call")], 1)

        # Undefined variable in call must NOT produce DFG edge (kills L220 in -> not in)
        _, dfg_undef = code_mod._extract_ast_subtrees_and_dfg("fn(unknown_var)\n")
        self.assertEqual(dfg_undef, Counter())

        # Indented statement after 0-indent comment fails module parse but succeeds via wrapped_fn (kills L251 or->and)
        ast_wrap, _ = code_mod._extract_ast_subtrees_and_dfg("# cmt\n    x = 1")
        self.assertEqual(ast_wrap["Assign(Name/Constant)"], 1)
        self.assertEqual(code_mod._extract_ast_subtrees_and_dfg("def ("), (Counter(), Counter()))

        # _counter_dice_match (kills L269 and -> or)
        self.assertEqual(code_mod._counter_dice_match(Counter(), Counter(), 0.42), 0.42)
        self.assertEqual(code_mod._counter_dice_match(Counter({"a": 1}), Counter(), 0.42), 0.0)
        self.assertEqual(code_mod._counter_dice_match(Counter(), Counter({"a": 1}), 0.42), 0.0)
        self.assertAlmostEqual(
            code_mod._counter_dice_match(Counter({"a": 2, "b": 1}), Counter({"a": 1, "c": 1}), 0.0),
            0.4,
            places=6,
        )

    def test_codebleu_weights_validation_and_exact_components(self) -> None:
        self.assertEqual(code_mod._validate_codebleu_weights((1, 2, 3, 4)), (0.1, 0.2, 0.3, 0.4))
        self.assertEqual(code_mod._validate_codebleu_weights((1.0, 1.0, 1.0, 1.0)), (0.25, 0.25, 0.25, 0.25))
        for bad in (
            123,
            "1234",
            b"1234",
            (0.5, 0.5, 0.0),
            (0.2, 0.2, 0.2, 0.2, 0.2),
            (True, 0.0, 0.0, 0.0),
            (0.5, False, 0.5, 0.0),
            ("0.25", 0.25, 0.25, 0.25),
            (float("nan"), 0.25, 0.25, 0.25),
            (float("inf"), 0.25, 0.25, 0.25),
            (-0.1, 0.5, 0.3, 0.3),
            (0.0, 0.0, 0.0, 0.0),
            (1e308, 1e308, 0.0, 0.0),
        ):
            with self.assertRaises(ValueError, msg=f"should reject {bad!r}"):
                code_mod._validate_codebleu_weights(bad)  # type: ignore[arg-type]

        # Empty inputs and unnormalized weights normalizing to [0, 1]
        self.assertEqual(code_mod.compute_codebleu("", "")["codebleu"], 1.0)
        self.assertEqual(code_mod.compute_codebleu("x = 1", "")["codebleu"], 0.0)
        self.assertEqual(code_mod.compute_codebleu("", "x = 1")["codebleu"], 0.0)
        self.assertEqual(
            code_mod.compute_codebleu("x = 1\ny = x + 2\n", "x = 1\ny = x + 2\n", weights=(1.0, 1.0, 1.0, 1.0))["codebleu"],
            1.0,
        )

        # Exact numerical assertions across 1-token, 7-token, and Dice-rounded pairs (kills L301-L345)
        self.assertEqual(
            code_mod.compute_codebleu("a = b + c * d", "a = b + c * e"),
            {"codebleu": 0.918, "ngram_bleu": 0.8129, "weighted_bleu": 0.8592, "ast_match": 1.0, "dfg_match": 1.0},
        )
        self.assertEqual(
            code_mod.compute_codebleu("x", "y"),
            {"codebleu": 0.5455, "ngram_bleu": 0.0909, "weighted_bleu": 0.0909, "ast_match": 1.0, "dfg_match": 1.0},
        )
        self.assertEqual(code_mod.compute_codebleu("a = 1\n", "a = 1\nb = 2\n")["ast_match"], 0.6667)
        self.assertEqual(code_mod.compute_codebleu("a = 1\nb = a + 2\n", "a = 1\nb = a + 2\nc = b + 3\n")["dfg_match"], 0.6667)

        # 4 pairwise-distinct components isolate every weight index (kills L290/L294)
        ref = "def calc(a, b):\n    s = a + b\n    print(s)\n    return s\n"
        cand = "def calc(x, y):\n    s = x + y\n    t = x * y\n    print(t)\n    return s\n"
        base = code_mod.compute_codebleu(cand, ref)
        self.assertEqual(len({base["ngram_bleu"], base["weighted_bleu"], base["ast_match"], base["dfg_match"]}), 4)
        self.assertEqual(code_mod.compute_codebleu(cand, ref, weights=(1, 0, 0, 0))["codebleu"], base["ngram_bleu"])
        self.assertEqual(code_mod.compute_codebleu(cand, ref, weights=(0, 1, 0, 0))["codebleu"], base["weighted_bleu"])
        self.assertEqual(code_mod.compute_codebleu(cand, ref, weights=(0, 0, 1, 0))["codebleu"], base["ast_match"])
        self.assertEqual(code_mod.compute_codebleu(cand, ref, weights=(0, 0, 0, 1))["codebleu"], base["dfg_match"])
        self.assertLess(code_mod.compute_codebleu("x = 1", "x = 1\ny = 2\nz = 3\n")["ngram_bleu"], 0.5)

    def test_snippet_window_matching_boundaries(self) -> None:
        # Length boundaries: 14 (<15), 15 (==15), 3000 (==3000), 3001 (>3000)
        self.assertEqual(code_mod.best_codebleu_snippet_sim("a" * 14, ["a" * 14]), (0.0, 0.0))
        self.assertEqual(code_mod.best_codebleu_snippet_sim("a" * 15, ["a" * 15]), (1.0, 1.0))
        self.assertEqual(code_mod.best_codebleu_snippet_sim("a" * 3000, ["a" * 3000]), (1.0, 1.0))
        self.assertEqual(code_mod.best_codebleu_snippet_sim("a" * 3001, ["a" * 3001]), (0.0, 0.0))

        # Exact len_ratio == 0.45 accepted & tie-break keeps first window (kills L362 & L365)
        st = code_mod._WindowSearchState(compact_block="a" * 9, window_size=1)
        st.consider("win1", "a" * 20)
        self.assertAlmostEqual(st.best_sim, 0.45, places=6)
        st.consider("win2", "a" * 20)
        self.assertEqual(st.best_window, "win1")

        # Alpha-renamed snippet where codebleu > best_sim with 4 non-zero decimal digits (kills L385 & L386)
        self.assertEqual(
            code_mod.best_codebleu_snippet_sim(
                "alpha_var = beta_var + 10\ngamma_var = alpha_var * 20",
                ["first_num = second_num + 10\nthird_num = first_num * 20"],
            ),
            (0.2889, 0.6685),
        )

        # 1-line snippet matching LAST window after blank & comment lines (kills L377, L391, L394)
        g_multi = "\n# comment line\nother_var = 99999\n\nalpha_value = 12345\n"
        self.assertEqual(code_mod.best_codebleu_snippet_sim("alpha_value = 12346", [g_multi]), (0.9412, 0.9412))

        # Exact best_sim == 0.99 early exit both across golds (L383) and across windows (L397)
        b200 = "x_" + "a" * 195 + " = 12"
        g_d2 = "x_" + "a" * 195 + " = 34"
        g_d1 = "x_" + "a" * 195 + " = 13"
        self.assertEqual(code_mod.best_codebleu_snippet_sim(b200, [g_d2, g_d1]), (0.99, 0.7489))
        self.assertEqual(code_mod.best_codebleu_snippet_sim(b200, [g_d2 + "\n" + g_d1]), (0.99, 0.7489))

        # Too-short gold rejected by len_ratio < 0.45
        self.assertEqual(code_mod.best_codebleu_snippet_sim("x" * 50, ["y" * 5]), (0.0, 0.0))

    def test_fragment_candidates_and_code_parses(self) -> None:
        # Direct _build_fragment_candidates assertions (kills L404-L411)
        self.assertEqual(code_mod._build_fragment_candidates(""), [""])
        self.assertEqual(code_mod._build_fragment_candidates("a = 1"), ["a = 1"])
        self.assertEqual(
            code_mod._build_fragment_candidates(" a = 1\nb = 2"),
            [" a = 1\nb = 2", "if True:\n a = 1\nb = 2"],
        )
        self.assertEqual(
            code_mod._build_fragment_candidates("        a = 1\nb = 2"),
            ["        a = 1\nb = 2", "if True:\n    if True:\n        a = 1\nb = 2"],
        )
        self.assertEqual(
            code_mod._build_fragment_candidates("    a = 1\n        if y: # c"),
            [
                "    a = 1\n        if y: # c",
                "    a = 1\n        if y: # c\n            pass",
                "if True:\n    a = 1\n        if y: # c",
                "if True:\n    a = 1\n        if y: # c\n            pass",
            ],
        )

        # code_parses, RecursionError safety, and code_parses_ref
        self.assertTrue(code_mod.code_parses("   \n"))
        self.assertTrue(code_mod.code_parses("x = 1"))
        self.assertFalse(code_mod.code_parses("def bad("))
        self.assertFalse(code_mod.code_parses("def bad( # SyntaxError", allow_fragment=False))
        self.assertTrue(code_mod.code_parses("def bad( # SyntaxError", allow_fragment=True))
        self.assertTrue(code_mod.code_parses("if x > 0: # cond", allow_fragment=True))
        self.assertTrue(code_mod.code_parses("elif x:\n    pass", allow_fragment=True))
        self.assertTrue(code_mod.code_parses("except ValueError:\n    pass", allow_fragment=True))
        self.assertTrue(code_mod.code_parses("    x = 1\ny = 2", allow_fragment=True))
        self.assertTrue(code_mod.code_parses("  x = 1\ny = 2", allow_fragment=True))
        self.assertFalse(code_mod.code_parses("def (((:", allow_fragment=True))
        self.assertFalse(code_mod.code_parses("(" * 500))
        with patch("handcrafted.metrics.code.ast.parse", side_effect=RecursionError("deep")):
            self.assertIsNone(code_mod._safe_ast_parse("x = 1"))

        self.assertTrue(code_mod.code_parses_ref("x = 1", []))
        self.assertTrue(code_mod.code_parses_ref("x = 2", ["x = 1", "def bad("]))
        self.assertFalse(code_mod.code_parses_ref("def bad(", ["x = 1", "def bad("]))


class TextMutationTests(unittest.TestCase):
    """handcrafted.metrics.text 변이 살상 단위 테스트."""

    def test_normalization_and_edit_distance_backends(self) -> None:
        self.assertEqual(text_mod.norm_text("  # ‘Hi’ “A” *b* > `c` | ﬁ  "), "'Hi' \"A\" b c fi")
        self.assertEqual(text_mod.norm_compact(" Ａ B \t\n C "), "abc")

        self.assertEqual(text_mod._trim_common_affixes("abcXYZdef", "abcWdef"), ("XYZ", "W"))
        self.assertEqual(text_mod._trim_common_affixes("aa", "aaa"), ("", "a"))
        self.assertEqual(text_mod._trim_common_affixes("aaa", "aa"), ("a", ""))
        self.assertEqual(text_mod._trim_common_affixes("abc", "abcdef"), ("", "def"))

        # Pure-Python DP path including leading deletion & trailing insertion (kills L57, L77, L83)
        with patch.object(text_mod, "_RAPIDFUZZ_LEVENSHTEIN", None):
            self.assertEqual(text_mod.edit_distance("same", "same"), 0)
            self.assertEqual(text_mod.edit_distance("abc", "abcdef"), 3)
            self.assertEqual(text_mod.edit_distance("abcdef", "abc"), 3)
            self.assertEqual(text_mod.edit_distance("kitten", "sitting"), 3)
            self.assertEqual(text_mod.edit_distance("xabc", "abcy"), 2)
            self.assertEqual(text_mod.edit_distance("pabcd", "abcdq"), 2)
            self.assertEqual(text_mod.edit_distance("ab", "wxyz"), 4)
            self.assertEqual(text_mod.edit_distance("wxyz", "ab"), 4)

        class _FakeLev:
            @staticmethod
            def distance(a: str, b: str) -> int:
                return 7 if a != b else 0

        with patch.object(text_mod, "_RAPIDFUZZ_LEVENSHTEIN", _FakeLev()):
            self.assertEqual(text_mod.edit_distance("a", "b"), 7)

        # CER / similarity / NED
        self.assertEqual(text_mod.cer("", ""), 0.0)
        self.assertEqual(text_mod.cer("x", ""), 1.0)
        self.assertEqual(text_mod.cer("", "abc"), 1.0)
        self.assertAlmostEqual(text_mod.cer("axc", "abc"), 1.0 / 3.0, places=6)
        self.assertEqual(text_mod.similarity("", ""), 1.0)
        self.assertEqual(text_mod.similarity("x", ""), 0.0)
        self.assertEqual(text_mod.similarity("", "x"), 0.0)
        self.assertEqual(text_mod.similarity("ab", "abcd"), 0.5)
        self.assertEqual(text_mod.ned("ab", "abcd"), 0.5)

    def test_bleu4_exact_and_edge_cases(self) -> None:
        self.assertEqual(text_mod.bleu4("", ""), 1.0)
        self.assertEqual(text_mod.bleu4("hello", ""), 0.0)
        self.assertEqual(text_mod.bleu4("", "hello"), 0.0)
        self.assertEqual(text_mod.bleu4("alpha beta gamma delta 가나!", "alpha beta gamma delta 가나!"), 1.0)
        self.assertEqual(text_mod.bleu4("a b", "a b c d"), round(math.exp(-1.0), 4))

        expected_5tok = round(
            math.exp((math.log(4.1 / 5.1) + math.log(3.1 / 4.1) + math.log(2.1 / 3.1) + math.log(1.1 / 2.1)) / 4),
            4,
        )
        self.assertEqual(text_mod.bleu4("a b c d e", "a b c d f"), expected_5tok)
        self.assertEqual(text_mod.bleu4("a b c d e", "a b c d"), 0.6815)
        self.assertLess(text_mod.bleu4("a b c d", "a b c d e"), 0.8)

    def test_hungarian_validation_and_matching(self) -> None:
        self.assertEqual(text_mod.hungarian_min_cost_match([]), [])
        self.assertEqual(text_mod.hungarian_min_cost_match([[]]), [])
        self.assertEqual(text_mod.hungarian_min_cost_match([[], []]), [])

        for bad in ([[1.0, 2.0], [3.0]], [[float("nan")]], [[float("inf")]], [[float("-inf")]]):
            with self.assertRaises(ValueError):
                text_mod.hungarian_min_cost_match(bad)
        with self.assertRaises(ValueError):
            text_mod._validate_and_orient_cost_matrix([[1.0, 2.0], [3.0]])

        # Square 3x3 & last-column potential reassignment (kills L193)
        self.assertEqual(
            text_mod.hungarian_min_cost_match([[4.0, 1.0, 3.0], [2.0, 0.0, 5.0], [3.0, 2.0, 2.0]]),
            [(0, 1), (1, 0), (2, 2)],
        )
        self.assertEqual(
            text_mod.hungarian_min_cost_match([[10.0, 5.0, 1.0], [10.0, 4.0, 1.0], [10.0, 1.0, 1.0]]),
            [(0, 2), (1, 0), (2, 1)],
        )
        # Asymmetric rectangular wide (2x3) and tall (3x2) kill L236 transposed swap
        self.assertEqual(text_mod.hungarian_min_cost_match([[10.0, 10.0, 1.0], [1.0, 10.0, 10.0]]), [(0, 2), (1, 0)])
        self.assertEqual(text_mod.hungarian_min_cost_match([[10.0, 10.0], [10.0, 1.0], [1.0, 10.0]]), [(1, 1), (2, 0)])
        self.assertEqual(text_mod.hungarian_min_cost_match([[-5.0, -1.0], [-2.0, -4.0]]), [(0, 0), (1, 1)])

    def test_paragraph_segmentation_healing_and_bipartite_ned(self) -> None:
        self.assertEqual(text_mod._segment_paragraph_blocks("   "), [])
        self.assertEqual(text_mod._segment_paragraph_blocks("only one"), ["only one"])
        # Multi-line single paragraph stays 1 block (kills L243 `if not raw_blocks` -> `if raw_blocks`)
        self.assertEqual(text_mod._segment_paragraph_blocks("Line one.\nLine two."), ["Line one. Line two."])
        # Exact 89 vs 90 boundary & 3-block sequences (kills L251, L252, L255 merged_blocks[-1] -> [0])
        self.assertEqual(text_mod._segment_paragraph_blocks(("a" * 89) + "\n\nnext"), [("a" * 89) + " next"])
        self.assertEqual(text_mod._segment_paragraph_blocks(("a" * 90) + "\n\nnext"), ["a" * 90, "next"])
        self.assertEqual(
            text_mod._segment_paragraph_blocks("First done.\n\nShort head\n\nbody"),
            ["First done.", "Short head body"],
        )
        self.assertEqual(
            text_mod._segment_paragraph_blocks("Short.\n\n" + ("x" * 90) + "\n\ntail"),
            ["Short.", "x" * 90, "tail"],
        )
        self.assertEqual(text_mod._segment_paragraph_blocks("Title\n\n1. Item"), ["Title", "1. Item"])
        self.assertEqual(text_mod._segment_paragraph_blocks("Title\n\n- Item"), ["Title", "- Item"])

        # _heal_fragmented_cand_blocks: equal-len skip, tail pair merge (L267), exact +0.12 boundary (L271)
        self.assertEqual(text_mod._heal_fragmented_cand_blocks(["a", "b"], ["a b", "c"]), ["a", "b"])
        self.assertEqual(
            text_mod._heal_fragmented_cand_blocks(["head", "hello world", "from python"], ["head", "hello world from python"]),
            ["head", "hello world from python"],
        )
        self.assertEqual(
            text_mod._heal_fragmented_cand_blocks(["a" * 10, "a" * 3, "b"], ["a" * 25]),
            ["a" * 10, "a" * 3, "b"],
        )

        # bipartite_ned_score: empty, 1-char blocks (kills L308/L332/L346 max(..., 1)), unmatched cand/ref
        self.assertEqual(text_mod._score_matched_blocks([""], [""], [(0, 0)]), ([1.0], 0, 1))
        self.assertEqual(
            text_mod.bipartite_ned_score("a", "b"),
            {"macro_ned": 0.0, "micro_ned": 0.0, "matched_pairs": 1.0, "unmatched_cand": 0.0, "unmatched_ref": 0.0},
        )
        self.assertEqual(
            text_mod.bipartite_ned_score("", ""),
            {"macro_ned": 1.0, "micro_ned": 1.0, "matched_pairs": 0.0, "unmatched_cand": 0.0, "unmatched_ref": 0.0},
        )
        self.assertEqual(
            text_mod.bipartite_ned_score("", "one."),
            {"macro_ned": 0.0, "micro_ned": 0.0, "matched_pairs": 0.0, "unmatched_cand": 0.0, "unmatched_ref": 1.0},
        )
        self.assertEqual(
            text_mod.bipartite_ned_score("one.", ""),
            {"macro_ned": 0.0, "micro_ned": 0.0, "matched_pairs": 0.0, "unmatched_cand": 1.0, "unmatched_ref": 0.0},
        )
        self.assertEqual(
            text_mod.bipartite_ned_score("First block.\n\nSecond block.", "Second block.\n\nFirst block."),
            {"macro_ned": 1.0, "micro_ned": 1.0, "matched_pairs": 2.0, "unmatched_cand": 0.0, "unmatched_ref": 0.0},
        )
        self.assertEqual(
            text_mod.bipartite_ned_score("Alpha beta.\n\nExtra cand.", "Alpha beta."),
            {"macro_ned": 0.5, "micro_ned": 0.5, "matched_pairs": 1.0, "unmatched_cand": 1.0, "unmatched_ref": 0.0},
        )
        extra_ref = text_mod.bipartite_ned_score("Alpha beta.", "Alpha beta.\n\nExtra ref.")
        self.assertEqual((extra_ref["unmatched_cand"], extra_ref["unmatched_ref"], extra_ref["macro_ned"], extra_ref["micro_ned"]), (0.0, 1.0, 0.5, 0.5238))


class DocumentMutationTests(unittest.TestCase):
    """handcrafted.metrics.document 변이 살상 단위 테스트."""

    def test_heuristic_code_detection_and_flush_threshold(self) -> None:
        self.assertFalse(doc_mod._is_heuristic_code_line("", "", in_code_block=True))
        self.assertTrue(doc_mod._is_heuristic_code_line("def f():", "def f():", in_code_block=False))
        self.assertTrue(doc_mod._is_heuristic_code_line("    x", "x", in_code_block=True))
        self.assertFalse(doc_mod._is_heuristic_code_line("    prose", "prose", in_code_block=False))
        self.assertTrue(doc_mod._is_heuristic_code_line("else:", "else:", in_code_block=True))
        self.assertFalse(doc_mod._is_heuristic_code_line("else:", "else:", in_code_block=False))
        self.assertTrue(doc_mod._is_heuristic_code_line("elif a:", "elif a:", in_code_block=True))
        self.assertTrue(doc_mod._is_heuristic_code_line("x = 1", "x = 1", in_code_block=False))
        self.assertTrue(doc_mod._is_heuristic_code_line("x = 한글", "x = 한글", in_code_block=False))
        self.assertFalse(doc_mod._is_heuristic_code_line("x = 한국어문장", "x = 한국어문장", in_code_block=False))

        # Single code-like line stays prose (>= 2 required, kills L99 >= 2 -> >= 1)
        one_line = doc_mod.split_parts("Intro\nx = 1\nOutro", structured=False)
        self.assertEqual(one_line.code, [])
        self.assertEqual(one_line.text, "Intro x = 1 Outro")

        # 2-line code extracted & dedented, trailing EOF block also flushed
        two_lines = doc_mod.split_parts("Intro\n    x = 1\n    y = 2", structured=False)
        self.assertEqual(two_lines.code, ["x = 1\ny = 2"])
        self.assertEqual(two_lines.text, "Intro")

    def test_looks_like_python_and_non_python_markers(self) -> None:
        self.assertFalse(doc_mod._looks_like_python("   \n\t "))
        self.assertFalse(doc_mod._looks_like_python("$ pip install numpy\nx = 1"))
        self.assertFalse(doc_mod._looks_like_python("pip install requests"))
        self.assertFalse(doc_mod._looks_like_python("x <- 1\ny = 2"))
        self.assertFalse(doc_mod._looks_like_python("for i from 1 to 5\n    x = i"))
        self.assertFalse(doc_mod._looks_like_python("just plain prose"))
        self.assertTrue(doc_mod._looks_like_python("def add(a, b):\n    return a + b"))
        self.assertTrue(doc_mod._looks_like_python("In [1]: 42"))
        self.assertTrue(doc_mod._looks_like_python("value = 10"))

    def test_sentinel_collision_and_formula_and_table_extraction(self) -> None:
        # Literal "\x00HC_IC_" collision forces dynamic suffix expansion (kills L166 return None)
        self.assertEqual(doc_mod._unique_sentinel_prefix("plain"), "\x00HC_IC_")
        self.assertEqual(doc_mod._unique_sentinel_prefix("has \x00HC_IC_ here"), "\x00HC_IC_X")
        self.assertEqual(doc_mod._unique_sentinel_prefix("\x00HC_IC_ and \x00HC_IC_X"), "\x00HC_IC_XX")

        collision_doc = "Keep \x00HC_IC_0\x00 and `code $skip$` and $x+1$ and $가격은 원$ and $\\text{합계}=1$ and $$a + `b`$$"
        raw_parts = doc_mod.Parts()
        extracted_body = doc_mod._extract_formulas_safely(collision_doc, raw_parts)
        self.assertIn("\x00HC_IC_0\x00", extracted_body)
        self.assertIn("`code $skip$`", extracted_body)
        self.assertEqual(extracted_body.count("`code $skip$`"), 1)
        self.assertEqual(raw_parts.formulas, ["a + `b`", "x+1", r"\text{합계}=1"])

        # Tight math/fence delimiters verify replacement strings ' ' and '\n' (kills L181/L188/L216 return None)
        self.assertEqual(doc_mod.split_parts("foo$$x$$bar", structured=True).text, "foo bar")
        self.assertEqual(doc_mod.split_parts("foo,$x$,bar", structured=True).text, "foo, ,bar")
        self.assertEqual(doc_mod.split_parts("before```python\nx=1\n```after", structured=True).text, "before after")

        # Table extraction boundaries: 2-line header-only at EOF (L148), 2-body-row at EOF (L151/L153)
        self.assertEqual(doc_mod.split_parts("| A | B |\n|---|---|", structured=True).tables, [[["A", "B"]]])
        self.assertEqual(
            doc_mod.split_parts("| A | B |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |", structured=True).tables,
            [[["A", "B"], ["1", "2"], ["3", "4"]]],
        )
        table_doc = "Header\n| A | B |\n|---|---|\n| 1 | 2 |\n\nnottable\n|---|---|\na | b\nc | d\ntrailing | pipe"
        t_parts = doc_mod.split_parts(table_doc, structured=True)
        self.assertEqual(t_parts.tables, [[["A", "B"], ["1", "2"]]])
        self.assertIn("trailing pipe", t_parts.text)
        self.assertIn("nottable", t_parts.text)

    def test_split_parts_fences_and_structured_heuristic_gate(self) -> None:
        md = (
            "```figure\ndiag\n```\n"
            "```r\nx <- 1\n```\n"
            "```python\nplain_non_py_text\n```\n"
            "```\nx = 1\ny = 2\n```\n"
            "```\nx <- 1\n```\n"
            "```kotlin\nval k = 1\n```\n"
        )
        parts = doc_mod.split_parts(md, structured=True)
        self.assertEqual(parts.figures, ["diag"])
        self.assertEqual(parts.code, ["plain_non_py_text", "x = 1\ny = 2"])
        self.assertEqual(parts.other_code, [("r", "x <- 1"), ("text", "x <- 1"), ("kotlin", "val k = 1")])

        # L221: `if not parts.code and not structured:`
        p_struct = doc_mod.split_parts("x = 1\ny = 2", structured=True)
        self.assertEqual((p_struct.code, p_struct.text), ([], "x = 1 y = 2"))
        p_mixed = doc_mod.split_parts("```python\na = 1\n```\nx = 1\ny = 2", structured=False)
        self.assertEqual((p_mixed.code, p_mixed.text), (["a = 1"], "x = 1 y = 2"))
        p_unstruct = doc_mod.split_parts("x = 1\ny = 2", structured=False)
        self.assertEqual((p_unstruct.code, p_unstruct.text), (["x = 1\ny = 2"], ""))


if __name__ == "__main__":
    unittest.main()
