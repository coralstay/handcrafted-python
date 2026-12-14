# ---
# title: tests.test_curate_llm
# description: AST 구조 중복 탐지·무손실 보류 격리(dedup) 및 Stage 3 LLM 4계층 합성 게이트 단위·통합 테스트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-15'
# updated_date: '2026-12-15'
# ---
# [왜] 규칙 폴백 16,992건 무손실 격리와 Stage 3 LLM 4계층 검증 게이트가 자체 집필 트랙 보호·중복 차단·
#   실실행 stdout 캡처·1회 자가수정 재시도 계약을 깨뜨리지 않음을 자동 회귀 검증한다.
#   참고: 제라드 메자로스 『xUnit Test Patterns』, 톰 롱 『굳코드 배드코드』 §10.
# [동작] 임시 워크스페이스에서 dedup, synth_gate, llm_synthesizer, curate_cmds CLI 경로를 검증한다.
# [확인] .venv/bin/python -m pytest scripts/tests/test_curate_llm.py 전수 통과.
# [한계] 원격 Gemini API 호출은 Vlm mock으로 격리 검증하며, 실 API 소표본 검증은 별도 실행한다.

"""AST 중복 탐지·무손실 격리 및 Stage 3 LLM 4계층 게이트 테스트."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from handcrafted.cli import main as hc_main
from handcrafted.exercises.dedup import (
    ast_structural_fingerprint,
    curate_status_all,
    has_extracted_book_code,
    is_boilerplate_code,
    is_low_quality_stub,
    is_non_coding_noise,
    pending_root,
    prune_boilerplate_books,
)
from handcrafted.exercises.llm_synthesizer import (
    _build_synthesis_prompt,
    _select_pending_files,
    estimate_cost_usd,
    synthesize_pending_book,
)
from handcrafted.exercises.synth_gate import (
    SynthCandidate,
    parse_synth_candidate,
    verify_candidate_runtime,
    verify_candidate_static,
)
from handcrafted.loader import format_items_txt
from handcrafted.paths import Layout
from handcrafted.vlm import VlmResult

_REAL_CODE = """\
def build_frequency_table(tokens: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for token in tokens:
        key = token.strip().lower()
        if key:
            counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))


if __name__ == "__main__":
    print(build_frequency_table(["Py", "py", "Data"]))
"""

_REAL_TEST = """\
def test_frequency_table_normalizes_case() -> None:
    mod = load_main()
    assert mod.build_frequency_table(["Py", "py", "Data"]) == {"data": 1, "py": 2}
    assert mod.build_frequency_table([" ", ""]) == {}
"""

_BOILERPLATE_V1 = """\
class Vector2D:
    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y

    def __add__(self, other: "Vector2D") -> "Vector2D":
        return Vector2D(self.x + other.x, self.y + other.y)


if __name__ == "__main__":
    v = Vector2D(1.0, 4.0) + Vector2D(2.0, 3.0)
    print(v.x, v.y)
"""

_BOILERPLATE_V2 = """\
class Vector2D:
    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y

    def __add__(self, other: "Vector2D") -> "Vector2D":
        return Vector2D(self.x + other.x, self.y + other.y)


if __name__ == "__main__":
    v = Vector2D(9.0, 12.0) + Vector2D(8.0, 5.0)
    print(v.x, v.y)
"""


def _write_item_txt(book_dir: Path, filename: str, *, num: str, title: str, concept: str, code: str) -> Path:
    book_dir.mkdir(parents=True, exist_ok=True)
    item = {
        "section_dir": "01_ch1",
        "section_title": "1장 핵심",
        "num": num,
        "slug": f"slug_{num}",
        "title": title,
        "page": "p.10",
        "concept": concept,
        "problem": "핵심 동작을 구현하세요.",
        "target_code": code,
        "expected_output": "ok",
        "test_code": _REAL_TEST,
        "steps": ["Step 1: 함수 작성"],
        "pitfalls": ["경계 입력 주의"],
    }
    path = book_dir / filename
    path.write_text(format_items_txt([item], header_comment="test"), encoding="utf-8")
    return path


class DedupAndPruneTests(unittest.TestCase):
    def test_structural_fingerprint_collapses_numeric_variants(self) -> None:
        self.assertEqual(ast_structural_fingerprint(_BOILERPLATE_V1), ast_structural_fingerprint(_BOILERPLATE_V2))
        self.assertNotEqual(ast_structural_fingerprint(_BOILERPLATE_V1), ast_structural_fingerprint(_REAL_CODE))
        self.assertEqual(ast_structural_fingerprint("   "), "")
        self.assertEqual(len(ast_structural_fingerprint("def broken(:")), 16)

    def test_boilerplate_and_noise_detection(self) -> None:
        self.assertTrue(is_boilerplate_code(_BOILERPLATE_V1))
        self.assertFalse(is_boilerplate_code(_REAL_CODE))
        custom_ll = "class ListNode:\n    pass\n\ndef swap_adjacent_pairs(head):\n    return head\n"
        fallback_ll = "class ListNode:\n    pass\n\ndef reverse_linked_list(head):\n    return head\n"
        self.assertFalse(is_boilerplate_code(custom_ll))
        self.assertTrue(is_boilerplate_code(fallback_ll))
        self.assertTrue(is_non_coding_noise("표지 설명", "표지 동물은 나마쿠아사막도마뱀이다."))
        self.assertTrue(is_non_coding_noise("짧음", "짧은 설명", has_media=False))
        self.assertFalse(is_non_coding_noise("수식", "짧음", has_media=True))

    def test_low_quality_stub_and_extracted_book_code_detection(self) -> None:
        good_item = {"title": "001. 빈도표", "target_code": _REAL_CODE, "expected_output": "{'data': 1}", "test_code": _REAL_TEST}
        self.assertFalse(is_low_quality_stub(good_item))
        self.assertTrue(has_extracted_book_code(good_item))

        echo_item = {"title": "001. 매개변수 x는 int", "target_code": _REAL_CODE, "expected_output": "매개변수 x는 int", "test_code": _REAL_TEST}
        self.assertTrue(is_low_quality_stub(echo_item))

        capsys_item = {"title": "001. 빈도표", "target_code": _REAL_CODE, "expected_output": "42", "test_code": "def test_execution(capsys):\n    pass\n"}
        self.assertTrue(is_low_quality_stub(capsys_item))
        self.assertTrue(has_extracted_book_code(capsys_item))

        tiny_item = {"title": "001. R 코드", "target_code": "import math\n# comment\nprint('R 코드')", "expected_output": "1", "test_code": _REAL_TEST}
        self.assertTrue(is_low_quality_stub(tiny_item))
        self.assertFalse(has_extracted_book_code(tiny_item))
        self.assertFalse(has_extracted_book_code({"target_code": _BOILERPLATE_V1}))

    def test_book_code_priority_and_cost_estimation(self) -> None:
        self.assertAlmostEqual(estimate_cost_usd("gemini-3.1-flash-lite", 1_000_000, 1_000_000), 1.75)
        self.assertAlmostEqual(estimate_cost_usd("gemini-3.8-flash", 1_000_000, 1_000_000), 4.50)
        with tempfile.TemporaryDirectory() as tmp:
            pend = Path(tmp)
            _write_item_txt(pend, "001_concept.txt", num="001", title="001. 개념", concept="충분한 개념 설명 " * 15, code=_BOILERPLATE_V1)
            _write_item_txt(pend, "002_bookcode.txt", num="002", title="002. 원서코드", concept="원서 코드 개념 " * 15, code=_REAL_CODE)
            selected, _ = _select_pending_files(pend, limit=1)
            self.assertEqual(len(selected), 1)
            self.assertEqual(selected[0][0].name, "002_bookcode.txt")
            prompt = _build_synthesis_prompt("demo", selected[0][1])
            self.assertIn("[원서 발췌 파이썬 코드]", prompt)

    def test_prune_protects_original_tracks_and_moves_boilerplate_losslessly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout.resolve(root)
            orig_dir = layout.content_data / "CPython-앤-AI-툴콜링-핸드크래프티드"
            _write_item_txt(orig_dir, "01.txt", num="001", title="001. 오리지널", concept="오리지널 개념 " * 15, code=_BOILERPLATE_V1)

            book_dir = layout.content_data / "sample-book"
            _write_item_txt(book_dir, "001_real.txt", num="001", title="001. 고유 빈도표", concept="충분한 길이의 개념 설명입니다. " * 8, code=_REAL_CODE)
            _write_item_txt(book_dir, "002_bp.txt", num="002", title="002. 중복 벡터", concept="충분한 길이의 개념 설명입니다. " * 8, code=_BOILERPLATE_V1)
            _write_item_txt(book_dir, "003_noise.txt", num="003", title="003. 표지 설명", concept="표지 동물은 도마뱀입니다.", code=_BOILERPLATE_V2)

            (layout.practice / "sample-book" / "stale").mkdir(parents=True)
            (layout.scripts / "sample-book").mkdir(parents=True)
            (layout.scripts / "sample-book" / "old.py").write_text("pass\n", encoding="utf-8")

            before = {row.book_name: row for row in curate_status_all(layout)}
            self.assertTrue(before["CPython-앤-AI-툴콜링-핸드크래프티드"].protected)
            self.assertEqual(before["CPython-앤-AI-툴콜링-핸드크래프티드"].boilerplate_count, 0)
            self.assertEqual(before["sample-book"].unique_real, 1)
            self.assertEqual(before["sample-book"].boilerplate_count, 2)

            summaries = {entry.book_name: entry for entry in prune_boilerplate_books(layout, all_books=True)}
            self.assertTrue(summaries["CPython-앤-AI-툴콜링-핸드크래프티드"].skipped_protected)
            self.assertEqual(summaries["sample-book"].kept_real, 1)
            self.assertEqual(summaries["sample-book"].moved_boilerplate, 1)
            self.assertEqual(summaries["sample-book"].moved_noise, 1)

            self.assertTrue((book_dir / "001_real.txt").is_file())
            self.assertFalse((book_dir / "002_bp.txt").exists())
            self.assertTrue((pending_root(layout) / "sample-book" / "002_bp.txt").is_file())
            self.assertTrue((pending_root(layout) / "sample-book" / "003_noise.txt").is_file())
            self.assertFalse((layout.practice / "sample-book").exists())
            self.assertFalse((layout.scripts / "sample-book").exists())


class SynthGateAndOrchestratorTests(unittest.TestCase):
    def test_parse_and_static_gates(self) -> None:
        raw = f"```json\n{json.dumps({'skip': False, 'title': '빈도표', 'problem': '빈도 계산', 'target_code': _REAL_CODE, 'test_code': _REAL_TEST, 'steps': ['Step 1'], 'pitfalls': ['주의']})}\n```"
        candidate = parse_synth_candidate(raw)
        self.assertIsNotNone(candidate)
        assert candidate is not None
        self.assertIsNone(verify_candidate_static(candidate, set()))

        existing_fp = {ast_structural_fingerprint(_REAL_CODE)}
        self.assertIn("중복", verify_candidate_static(candidate, existing_fp) or "")

        bp_candidate = SynthCandidate(False, "", "t", "p", _BOILERPLATE_V1, _REAL_TEST, (), ())
        self.assertIn("보일러플레이트", verify_candidate_static(bp_candidate, set()) or "")

        io_code = (
            "def read_x(path: str) -> str:\n"
            "    handle = open(path)\n"
            "    data = handle.read()\n"
            "    handle.close()\n"
            "    return data\n\n\n"
            "if __name__ == '__main__':\n"
            "    print(read_x('a'))\n"
        )
        io_candidate = SynthCandidate(False, "", "t", "p", io_code, _REAL_TEST, (), ())
        self.assertIn("비결정적", verify_candidate_static(io_candidate, set()) or "")
        redef_test = "def load_main():\n    pass\n\ndef test_x():\n    assert load_main()\n"
        redef_candidate = SynthCandidate(False, "", "t", "p", _REAL_CODE, redef_test, (), ())
        self.assertIn("재정의", verify_candidate_static(redef_candidate, set()) or "")
        self.assertIsNone(parse_synth_candidate("not json at all"))

    def test_runtime_gate_captures_stdout_and_rejects_failures(self) -> None:
        layout = Layout.resolve(Path(__file__).resolve().parents[2])
        python_exe = layout.find_python()
        pytest_exe = layout.find_pytest()
        assert pytest_exe is not None

        ok, out, err = verify_candidate_runtime(_REAL_CODE, _REAL_TEST, python_exe, pytest_exe)
        self.assertTrue(ok, err)
        self.assertEqual(out, "{'data': 1, 'py': 2}")

        silent_code = "def f(x: int) -> int:\n    return x + 1\n\n\nif __name__ == '__main__':\n    _ = f(1)\n"
        ok_silent, _, err_silent = verify_candidate_runtime(silent_code, "def test_x():\n    assert load_main().f(1) == 2\n", python_exe, pytest_exe)
        self.assertFalse(ok_silent)
        self.assertIn("stdout", err_silent)

        bad_test = "def test_fail():\n    assert load_main().build_frequency_table(['a']) == {'b': 9}\n"
        ok_fail, _, err_fail = verify_candidate_runtime(_REAL_CODE, bad_test, python_exe, pytest_exe)
        self.assertFalse(ok_fail)
        self.assertIn("pytest", err_fail)

    def test_synthesize_pending_book_retry_skip_and_promotion(self) -> None:
        repo_layout = Layout.resolve(Path(__file__).resolve().parents[2])
        pytest_exe = repo_layout.find_pytest()
        assert pytest_exe is not None

        with tempfile.TemporaryDirectory() as tmp:
            layout = Layout.resolve(Path(tmp))
            pend_dir = pending_root(layout) / "demo-book"
            _write_item_txt(pend_dir, "001_retry.txt", num="001", title="001. 빈도 집계", concept="단어 정규화 및 빈도 집계 알고리즘 설명. " * 6, code=_BOILERPLATE_V1)
            _write_item_txt(pend_dir, "002_skip.txt", num="002", title="002. 서론 개념", concept="이 장에서는 책의 전체 학습 방향과 배경을 소개합니다. " * 5, code=_BOILERPLATE_V2)
            _write_item_txt(pend_dir, "003_noise.txt", num="003", title="003. 판권 정보", concept="초판 1쇄 발행일 ISBN 안내", code=_BOILERPLATE_V2)

            bad_json = json.dumps({"skip": False, "title": "벡터", "problem": "p", "target_code": _BOILERPLATE_V1, "test_code": _REAL_TEST})
            good_json = json.dumps({
                "skip": False,
                "title": "정규화 단어 빈도표 구축",
                "problem": "대소문자·공백을 정규화해 정렬된 빈도 사전을 만드세요.",
                "target_code": _REAL_CODE,
                "test_code": _REAL_TEST,
                "steps": ["Step 1: strip/lower 정규화", "Step 2: 정렬 반환"],
                "pitfalls": ["빈 문자열 토큰 필터링 누락 주의"],
            })
            skip_json = json.dumps({"skip": True, "skip_reason": "순수 서론 문단"})

            mock_vlm = MagicMock()
            mock_vlm.call_prompt.side_effect = [
                VlmResult(text=bad_json, model="gemini-2.5-flash", provider="gemini", tokens=110),
                VlmResult(text=good_json, model="gemini-2.5-flash", provider="gemini", tokens=190),
                VlmResult(text=skip_json, model="gemini-2.5-flash", provider="gemini", tokens=45),
            ]
            with (
                patch.object(Layout, "find_python", return_value=Path(sys.executable)),
                patch.object(Layout, "find_pytest", return_value=pytest_exe),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                summary = synthesize_pending_book(layout, "demo-book", limit=10, workers=1, vlm_client=mock_vlm)

            self.assertEqual(summary.attempted, 2)
            self.assertEqual(summary.promoted, 1)
            self.assertEqual(summary.skipped_by_model, 1)
            self.assertEqual(summary.rejected_by_gate, 0)
            self.assertEqual(summary.skipped_noise, 1)
            self.assertEqual(summary.total_tokens, 345)

            promoted_file = layout.content_data / "demo-book" / "001_retry.txt"
            self.assertTrue(promoted_file.is_file())
            self.assertFalse((pend_dir / "001_retry.txt").exists())
            self.assertIn("{'data': 1, 'py': 2}", promoted_file.read_text(encoding="utf-8"))
            self.assertTrue((pend_dir / "002_skip.txt").is_file())

    def test_cli_curate_status_and_prune_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout.resolve(root)
            book_dir = layout.content_data / "cli-book"
            _write_item_txt(book_dir, "001.txt", num="001", title="001. 고유", concept="고유 설명 " * 20, code=_REAL_CODE)
            _write_item_txt(book_dir, "002.txt", num="002", title="002. 폴백", concept="폴백 설명 " * 20, code=_BOILERPLATE_V1)

            status_out = io.StringIO()
            with contextlib.redirect_stdout(status_out):
                rc_status = hc_main(["--root", str(root), "curate", "status"])
            self.assertEqual(rc_status, 0)
            self.assertIn("cli-book", status_out.getvalue())

            prune_out = io.StringIO()
            with contextlib.redirect_stdout(prune_out):
                rc_prune = hc_main(["--root", str(root), "curate", "prune", "cli-book"])
            self.assertEqual(rc_prune, 0)
            self.assertIn("보류 이동 1개", prune_out.getvalue())


if __name__ == "__main__":
    unittest.main()
