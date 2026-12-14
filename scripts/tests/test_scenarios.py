# ---
# title: tests.test_scenarios
# description: 13대 전체 실행 시나리오(정상·멱등·사전조건·일시장애·격리·자기교정·학습자루프) E2E 검증 스위트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-11'
# updated_date: '2026-12-12'
# ---
# [왜] 2단 VLM 실험기·프로덕션 OCR/VLM 파이프라인·hc sync Fail-Closed 게이트·학습자 실습 루프가
#   실제 CLI 경계에서 종단간(E2E)으로 기대 종료코드와 아티팩트를 생성하는지 검증한다.
#   참고: 스티브 맥코넬 『Code Complete 2』 §22 (통합·시스템 테스트), source-header decision-1.
# [동작] 임시 루트에 표본 매니페스트·OCR 파일·content_data IR을 구성하고 hc/ocr CLI를 호출해 결과를 단언한다.
# [확인] 2026-12-12 기준 pytest scripts/tests/test_scenarios.py 8/8 전수 통과.
# [한계] 원격 VLM 응답은 unittest.mock.patch로 주입하며 실제 외부 API 호출은 수행하지 않는다.
"""13대 전체 실행 시나리오(정상·멱등성·사전조건·일시적오류·게이트격리·자기교정·학습자루프) E2E 검증 테스트."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ocr as ocr_cli  # noqa: E402
from handcrafted import cli, sampling  # noqa: E402
from handcrafted.atomic import (  # noqa: E402
    EXIT_GATE_FAIL,
    EXIT_OK,
    EXIT_PRECONDITION,
    EXIT_TRANSIENT,
)
from handcrafted.vlm import VlmResult, VlmTransientError  # noqa: E402


def _make_fake_round_dir(
    root: Path,
    round_label: str,
    sid_prefix: str,
    n_pages: int = 2,
    seed: int = 42,
) -> Path:
    """테스트용 경량 PDF/PNG 표본 디렉토리(manifest.json + pages/*)를 생성한다."""
    out_root = root / "sample" / round_label
    pages = []
    for idx in range(1, n_pages + 1):
        sp = sampling.SamplePage(
            sid=f"{sid_prefix}{idx:03d}",
            book="테스트북",
            page=idx,
            rank=idx - 1,
            ink=0.12,
            width=800,
            height=1000,
        )
        d = out_root / "pages" / sp.dirname
        d.mkdir(parents=True, exist_ok=True)
        (d / "page.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 256)
        (d / "page.pdf").write_bytes(b"%PDF-1.4\n" + b"0" * 256)
        pages.append(sp.__dict__)

    manifest = {
        "schema": 2,
        "label": round_label,
        "seed": seed,
        "population": 10,
        "remaining_population": 10,
        "excluded": 0,
        "n": n_pages,
        "books": [{"name": "테스트북", "pdf": "contents/테스트북/테스트북.pdf", "pages": 10, "sha256": "abc"}],
        "replaced": [],
        "pages": pages,
    }
    out_root.mkdir(parents=True, exist_ok=True)
    (out_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out_root


SAMPLE_OCR_TEXT = (
    "1장 파이썬 기초 실습\n"
    "첫 번째 예제에서는 두 수를 더하는 add 함수와 학습률 0.05 를 설정합니다.\n"
    "x = np.array([10, 20, 30])\n"
    "y = pd.Series([0.25, 0.75])\n"
    "데이터프레임의 행과 열을 변환하고 평균을 계산하는 절차를 자세히 설명합니다.\n"
    "모델의 하이퍼파라미터 튜닝과 교차 검증 절차를 단계별로 수행합니다.\n"
)

CLEAN_VALID_MD = (
    "## 1장 파이썬 기초 실습\n\n"
    "첫 번째 예제에서는 두 수를 더하는 `add` 함수와 학습률 `0.05` 를 설정합니다.\n\n"
    "```python\n"
    "x = np.array([10, 20, 30])\n"
    "y = pd.Series([0.25, 0.75])\n"
    "```\n\n"
    "데이터프레임의 행과 열을 변환하고 평균을 계산하는 절차를 자세히 설명합니다.\n"
    "모델의 하이퍼파라미터 튜닝과 교차 검증 절차를 단계별로 수행합니다.\n"
)


class ScenarioSuiteTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "contents" / "테스트북").mkdir(parents=True)
        (self.root / "contents" / "테스트북" / "테스트북.pdf").write_bytes(b"%PDF-1.4\n" + b"0" * 256)
        (self.root / "content_data").mkdir()
        (self.root / "practice").mkdir()
        (self.root / "scripts").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_hc(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = cli.main(["--root", str(self.root), *args])
        return rc, buf.getvalue()

    # ------------------------------------------------------------------
    # Track A: 2단 분리 대응표본 실험 파이프라인 (A-1 ~ A-7)
    #   구형 단일패스 실험(run-all / copyrisk / round)은 *.py.legacy 로 비활성화되었으며,
    #   `hc sample run|score` 는 handcrafted.exp_two_stage 만 호출한다.
    # ------------------------------------------------------------------

    def _prepare_two_stage_round(self, round_label: str = "flash_round1", n_pages: int = 2) -> Path:
        round_dir = _make_fake_round_dir(self.root, round_label, "F01-", n_pages=n_pages)
        for entry in json.loads((round_dir / "manifest.json").read_text(encoding="utf-8"))["pages"]:
            sp = sampling.SamplePage(**entry)
            (round_dir / "pages" / sp.dirname / "hint_clean.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")
        return round_dir

    @staticmethod
    def _fake_two_stage_call(log: list[dict], *, stage2_md: str = CLEAN_VALID_MD, fail_on_call: int = 0):
        """Stage 1-B 프롬프트에는 순수 평문(.vlm.txt)을, Stage 2 프롬프트에는 마크다운(.md)을 돌려주는 가짜 VLM."""

        def _fake(_self, prompt, *, image=None, json_mode=False, thinking_budget=None):
            log.append({"stage2": "2단계" in prompt[:200], "image": image})
            if fail_on_call and len(log) == fail_on_call:
                raise VlmTransientError("HTTP 429 (재시도 3회 소진): Quota exceeded")
            text = stage2_md if "2단계" in prompt[:200] else SAMPLE_OCR_TEXT
            return VlmResult(text=text, model="gemini-3.8-flash", provider="gemini", tokens=100, seconds=0.1)

        return _fake

    def test_scenario_a1_a2_a3_two_stage_lifecycle_report_and_idempotency(self) -> None:
        """A-1(run: .vlm.txt + .md + eval.json 생성), A-2(score --write-report), A-3(멱등성: 재실행 시 API 0회)."""
        round_dir = self._prepare_two_stage_round()
        calls: list[dict] = []
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            patch("handcrafted.vlm.Vlm.call_prompt", new=self._fake_two_stage_call(calls)),
        ):
            rc, out = self.run_hc("sample", "run", "--rounds", "flash_round1", "--workers", "1", "--no-copyrisk")
            self.assertEqual(rc, EXIT_OK, out)
            for page_dir in sorted((round_dir / "pages").iterdir()):
                self.assertTrue((page_dir / "stage1b_clean.vlm.txt").is_file())
                self.assertTrue((page_dir / "stage2_clean.md").is_file())
                ev = json.loads((page_dir / "two_stage_eval.json").read_text(encoding="utf-8"))
                self.assertTrue(ev["page_passed"], ev)
                self.assertIsInstance(ev["visual_consult_log"], list)
                self.assertIsInstance(ev["escalation_log"], list)
                vlm_txt = (page_dir / "stage1b_clean.vlm.txt").read_text(encoding="utf-8")
                self.assertNotIn("```", vlm_txt)  # Stage 1-B 정본은 마크다운 서식이 없는 평문
            # Stage 1-B 는 이미지 호출, 모호성 없는 Stage 2 는 이미지 없이(Zero-Vision) 텍스트만으로 호출
            self.assertTrue(all(c["image"] is not None for c in calls if not c["stage2"]))
            self.assertTrue(all(c["image"] is None for c in calls if c["stage2"]))

            # [A-3] 멱등성: 동일 명령 재실행 시 추가 API 호출 0회
            calls_before = len(calls)
            rc2, out2 = self.run_hc("sample", "run", "--rounds", "flash_round1", "--workers", "1", "--no-copyrisk")
            self.assertEqual(rc2, EXIT_OK, out2)
            self.assertIn("이미 완료", out2)
            self.assertEqual(len(calls), calls_before)

        # [A-2] 채점 및 신규 실험 리포트 생성
        rc3, out3 = self.run_hc("sample", "score", "--rounds", "flash_round1", "--write-report")
        self.assertEqual(rc3, EXIT_OK, out3)
        report = (self.root / "sample" / "FINAL_EXPERIMENT_REPORT.md").read_text(encoding="utf-8")
        self.assertIn("기존 단일패스 실험 파이프라인", report)
        self.assertIn("visual_consult_log", report)
        self.assertIn("판정 기준 · 검증 범위 및 잔존 한계", report)
        eval_json = self.root / "sample" / "reports" / "two_stage_eval_2p.json"
        self.assertTrue(eval_json.is_file())
        eval_summary = json.loads(eval_json.read_text(encoding="utf-8"))
        self.assertIn("unit_failed", eval_summary["gate1_stage1b"])
        self.assertIn("pages_with_unit_failures", eval_summary["gate1_stage1b"])
        self.assertIn("unit_failed", eval_summary["gate2_stage2"])

        # [A-2b] 구 캐시(two_stage_eval.json page_passed=True)가 남아 있어도 산출물을 현행 검증기로 공정 재채점
        first_page_dir = sorted((round_dir / "pages").iterdir())[0]
        (first_page_dir / "stage2_clean.md").write_text("```python\ndef broken(:\n```\n", encoding="utf-8")
        rc4, _ = self.run_hc("sample", "score", "--rounds", "flash_round1")
        self.assertEqual(rc4, EXIT_GATE_FAIL)

    def test_scenario_a4_precondition_failures(self) -> None:
        """A-4: 매니페스트 누락 · API 키 누락 · 402 크레딧 소진은 재시도 없이 EXIT_PRECONDITION(2)."""
        rc1, out1 = self.run_hc("sample", "run", "--rounds", "flash_round1")
        self.assertEqual(rc1, EXIT_PRECONDITION, out1)

        self._prepare_two_stage_round(n_pages=1)
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("handcrafted.vlm._load_dotenv", lambda: None),
        ):
            rc2, out2 = self.run_hc("sample", "run", "--rounds", "flash_round1", "--provider", "gemini")
            self.assertEqual(rc2, EXIT_PRECONDITION)
            self.assertIn("GEMINI_API_KEY", out2)

        from handcrafted.vlm import VlmPreconditionError

        def _credit_depleted(_self, prompt, **_kw):
            raise VlmPreconditionError("HTTP 402: Your prepayment credits are depleted.")

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            patch("handcrafted.vlm.Vlm.call_prompt", new=_credit_depleted),
        ):
            rc3, out3 = self.run_hc("sample", "run", "--rounds", "flash_round1", "--workers", "1", "--no-copyrisk")
            self.assertEqual(rc3, EXIT_PRECONDITION, out3)
            self.assertIn("402", out3)

    def test_scenario_a5_transient_api_error_fail_fast_and_resume(self) -> None:
        """A-5: 일시적 API 오류 시 EXIT_TRANSIENT(3) 중단 + 완료 페이지 체크포인트 보존 + 재실행 시 이어하기."""
        round_dir = self._prepare_two_stage_round()
        calls: list[dict] = []
        p1 = round_dir / "pages" / "F01-001_테스트북_p0001" / "stage2_clean.md"
        p2 = round_dir / "pages" / "F01-002_테스트북_p0002" / "stage2_clean.md"
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            patch("handcrafted.vlm.Vlm.call_prompt", new=self._fake_two_stage_call(calls, fail_on_call=3)),
        ):
            rc1, out1 = self.run_hc("sample", "run", "--rounds", "flash_round1", "--workers", "1", "--no-copyrisk")
            self.assertEqual(rc1, EXIT_TRANSIENT, out1)
            self.assertTrue(p1.is_file())
            self.assertFalse(p2.exists())

            rc2, out2 = self.run_hc("sample", "run", "--rounds", "flash_round1", "--workers", "1", "--no-copyrisk")
            self.assertEqual(rc2, EXIT_OK, out2)
            self.assertIn("F01-001 (이미 완료)", out2)
            self.assertTrue(p2.is_file())
            self.assertEqual(len(calls), 5)  # 1차: p1(S1+S2) + p2(S1 실패) / 2차: p2(S1+S2)

    def test_scenario_a6_gate2_failure_is_reported(self) -> None:
        """A-6: Stage 2 구조 불합격(구문 오류·워터마크) 페이지는 score 에서 EXIT_GATE_FAIL(1) + failed_pages 로 보고."""
        self._prepare_two_stage_round()
        broken_md = "KYOBO 교보문고\n```python\ndef broken(:\n```\n"
        calls: list[dict] = []
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            patch("handcrafted.vlm.Vlm.call_prompt", new=self._fake_two_stage_call(calls, stage2_md=broken_md)),
        ):
            rc, out = self.run_hc("sample", "run", "--rounds", "flash_round1", "--workers", "1", "--no-copyrisk")
            self.assertEqual(rc, EXIT_OK, out)
        rc2, out2 = self.run_hc("sample", "score", "--rounds", "flash_round1")
        self.assertEqual(rc2, EXIT_GATE_FAIL, out2)
        summary = json.loads((self.root / "sample" / "reports" / "two_stage_eval_2p.json").read_text(encoding="utf-8"))
        self.assertEqual(len(summary["failed_pages"]), 2)
        self.assertEqual(summary["gate2_stage2"]["page_passed"], 0)

    def test_scenario_a7_legacy_experiment_code_is_disabled(self) -> None:
        """A-7: 구형 단일패스 실험 모듈은 import 불가, 구형 하위명령(run-all 등)은 인자 오류로 거부된다."""
        import importlib.machinery
        import importlib.util

        for mod in ("handcrafted.exp_round0", "handcrafted.exp_rounds", "handcrafted.sample_cli", "sample"):
            spec = importlib.util.find_spec(mod)
            self.assertTrue(spec is None or spec.loader is None, f"{mod}: {spec!r}")
            self.assertIsNone(importlib.machinery.PathFinder.find_spec(mod, [str(SCRIPTS_DIR)]), mod)
        legacy_files = [
            SCRIPTS_DIR / "handcrafted" / "exp_round0.py.legacy",
            SCRIPTS_DIR / "handcrafted" / "exp_rounds.py.legacy",
            SCRIPTS_DIR / "handcrafted" / "sample_cli.py.legacy",
            SCRIPTS_DIR / "sample.py.legacy",
        ]
        for legacy in legacy_files:
            self.assertTrue(legacy.is_file(), legacy)
            self.assertFalse(os.access(legacy, os.X_OK), legacy)
        with self.assertRaises(SystemExit):
            self.run_hc("sample", "run-all")

    def test_scenario_a8_lexical_diff_latex_and_hangul_line_wrap_regression(self) -> None:
        """A-8: LaTeX 스타일(\\mathbf{X}, \\text{...}) 알맹이 보존 및 한글 줄바꿈 병합 Lexical Diff 회귀 검증."""
        from handcrafted.two_stage_vlm import verify_lexical_preservation

        vlm_txt = (
            "파이썬 리스트의 경우 파라미터\n를 지정하지 않으면 스택\n의 끝에서 pop() 한다.\n"
            "\\frac{\\partial L}{\\partial X} = (x_0)\t[식 5.15]"
        )
        candidate_md = (
            "파이썬 리스트의 경우 파라미터를 지정하지 않으면 스택의 끝에서 `pop()` 한다.\n\n"
            "$$\\frac{\\partial L}{\\partial \\mathbf{X}} = (x_0) \\qquad \\text{[식 5.15]}$$"
        )
        diff = verify_lexical_preservation(vlm_txt, candidate_md)
        self.assertTrue(diff.passed, diff)
        self.assertEqual(diff.token_recall, 1.0)
        self.assertEqual(diff.numeric_recall, 1.0)
        self.assertEqual(diff.non_figure_precision, 1.0)

    # ------------------------------------------------------------------
    # Track B: 프로덕션 도서 전사 및 실습 생성 파이프라인 (B-1 ~ B-6)
    # ------------------------------------------------------------------

    def test_scenario_b1_b2_b3_b4_ocr_and_vlm_self_correction_and_quarantine(self) -> None:
        """B-1(OCR 검색), B-2(2단 VLM .vlm.txt->.md 합격), B-3(자기교정 합격), B-4(불합격·삭제꼼수 격리) 검증."""
        ocr_dir = self.root / "contents" / "테스트북" / ".ocr" / "테스트북"
        ocr_dir.mkdir(parents=True, exist_ok=True)
        (ocr_dir / "page_0001.ocr.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")
        (ocr_dir / "page_0002.ocr.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")
        (ocr_dir / "page_0003.ocr.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")

        # [시나리오 B-1] OCR 검색 및 상태 확인
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_s = ocr_cli.main(["--root", str(self.root), "search", "테스트북", "학습률"])
            rc_st = ocr_cli.main(["--root", str(self.root), "status", "테스트북"])
        self.assertEqual(rc_s, EXIT_OK)
        self.assertEqual(rc_st, EXIT_OK)
        self.assertIn("[p.1 L2]", buf.getvalue())

        def fake_ocr_book(_layout, _book, **_kw):
            return ocr_dir

        def fake_render_pages(_layout, jobs, scale=2.5):
            for _pdf, _pno, tmp_dir in jobs:
                (tmp_dir / "page.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 256)
                yield {"ok": True, "ink": 0.1, "width": 800, "height": 1000}

        broken_md = CLEAN_VALID_MD.replace("x = np.array([10, 20, 30])", "def broken_syntax(:")
        deleted_code_md = CLEAN_VALID_MD.replace(
            "```python\nx = np.array([10, 20, 30])\ny = pd.Series([0.25, 0.75])\n```\n\n", ""
        )
        mode = ["normal"]  # normal | retry_fix | always_broken | delete_cheat

        def fake_call_prompt(_self, prompt, *, image=None, json_mode=False, thinking_budget=None):
            head = prompt[:200]
            if "1단계" in head:
                return VlmResult(
                    text=SAMPLE_OCR_TEXT, model="gemini-3.8-flash", provider="gemini", tokens=100, seconds=0.2
                )
            # Stage 2 initial 또는 self_correct
            is_retry = "교정 전문가" in head or "불합격했습니다" in head
            cur = mode[0]
            if cur == "normal":
                out = CLEAN_VALID_MD
            elif cur == "retry_fix":
                out = CLEAN_VALID_MD if is_retry else broken_md
            elif cur == "always_broken":
                out = broken_md
            else:  # delete_cheat
                out = deleted_code_md if is_retry else broken_md
            return VlmResult(text=out, model="gemini-3.8-flash", provider="gemini", tokens=90, seconds=0.2)

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            patch("handcrafted.ingest.ocr_book", side_effect=fake_ocr_book),
            patch("handcrafted.sampling.render_pages", side_effect=fake_render_pages),
            patch("handcrafted.vlm.Vlm.call_prompt", new=fake_call_prompt),
        ):
            # [B-2] p.1 정상 통과 -> .vlm.txt, .md, eval, 감사 매니페스트 생성
            rc_1, out_1 = self.run_hc("vlm", "테스트북", "--start", "1", "--end", "1")
            self.assertEqual(rc_1, EXIT_OK, out_1)
            self.assertTrue((ocr_dir / "page_0001.vlm.txt").is_file())
            self.assertTrue((ocr_dir / "page_0001.md").is_file())
            self.assertTrue((ocr_dir / "_visual_consult_manifest.json").is_file())

            # [B-3] p.2 Stage 2 1차 불합격 -> 자기교정 합격
            mode[0] = "retry_fix"
            rc_2, out_2 = self.run_hc("vlm", "테스트북", "--start", "2", "--end", "2")
            self.assertEqual(rc_2, EXIT_OK, out_2)
            self.assertTrue((ocr_dir / "page_0002.vlm.txt").is_file())
            self.assertTrue((ocr_dir / "page_0002.md").is_file())
            eval2 = json.loads((ocr_dir / "page_0002.md.eval.json").read_text(encoding="utf-8"))
            self.assertTrue(eval2["self_corrected"])
            self.assertTrue(eval2["page_passed"])

            # [B-4a] p.3 1차 및 자기교정 모두 불합격 -> page_0003.failed.md 격리 & EXIT_GATE_FAIL(1)
            mode[0] = "always_broken"
            rc_3, out_3 = self.run_hc("vlm", "테스트북", "--start", "3", "--end", "3")
            self.assertEqual(rc_3, EXIT_GATE_FAIL, out_3)
            self.assertFalse((ocr_dir / "page_0003.md").exists())
            self.assertTrue((ocr_dir / "page_0003.failed.md").is_file())
            eval3 = json.loads((ocr_dir / "page_0003.md.eval.json").read_text(encoding="utf-8"))
            self.assertTrue(eval3["quarantined"])

            # [B-4b] p.4(레거시 .txt 폴백 입력) 자기교정 시 코드 삭제 꼼수(Goodhart's Law) -> LexicalDiff 차단 & 격리
            (ocr_dir / "page_0004.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")
            mode[0] = "delete_cheat"
            rc_4, out_4 = self.run_hc("vlm", "테스트북", "--start", "4", "--end", "4")
            self.assertEqual(rc_4, EXIT_GATE_FAIL, out_4)
            self.assertFalse((ocr_dir / "page_0004.md").exists())
            self.assertTrue((ocr_dir / "page_0004.failed.md").is_file())

    def test_scenario_b5_b6_and_c1_production_sync_fail_closed_and_learner_loop(self) -> None:
        """시나리오 B-5(신규 도서 .txt IR 생성 및 hc sync), B-6(오염 데이터 차단), C-1(학습자 실습 루프 및 코드 보존) 검증."""
        from handcrafted.loader import format_items_txt

        ocr_dir = self.root / "contents" / "테스트북" / ".ocr" / "테스트북"
        ocr_dir.mkdir(parents=True, exist_ok=True)
        (ocr_dir / "page_0001.ocr.txt").write_text("1장 기초\ndef add(a, b):\n    return a + b\n", encoding="utf-8")

        # [시나리오 B-5] hc new 로 도서 및 항목 IR(.txt) 스캐폴딩 생성
        rc_new, out_new = self.run_hc("new", "테스트북", "1", "2", "--title", "두 수 더하기")
        self.assertEqual(rc_new, EXIT_OK, out_new)
        item_file = self.root / "content_data" / "테스트북" / "테스트북_001_02.txt"
        self.assertTrue(item_file.is_file())

        # [시나리오 B-6] 잘못된 expected_output 주입 시 hc sync 가 1단계(validate --run)에서 즉시 차단(EXIT_GATE_FAIL=1)
        bad_content = item_file.read_text(encoding="utf-8").replace(
            "=== EXPECTED_OUTPUT ===\n42", "=== EXPECTED_OUTPUT ===\n999999"
        )
        item_file.write_text(bad_content, encoding="utf-8")
        rc_bad_sync, out_bad_sync = self.run_hc("sync", "--no-doctree")
        self.assertEqual(rc_bad_sync, EXIT_GATE_FAIL, out_bad_sync)
        for rm in (self.root / "practice" / "테스트북").rglob("README.md"):
            self.assertNotIn("999999", rm.read_text(encoding="utf-8"))

        # 정상 .txt IR 로 수정 후 hc sync 실행 -> 전 과정 통과(EXIT_OK=0)
        good_ir = format_items_txt(
            [
                {
                    "section_dir": "01_기초",
                    "section_title": "1장. 기초",
                    "num": "01",
                    "slug": "두_수_더하기",
                    "title": "두 수 더하기",
                    "page": "p.1",
                    "line": "2",
                    "concept": "두 정수를 인자로 받아 합을 출력하는 함수를 작성합니다.",
                    "steps": ["add 함수를 정의하고 add(2, 3)의 결과를 출력하세요."],
                    "target_code": "def add(a: int, b: int) -> int:\n    return a + b\n\nprint(add(2, 3))\n",
                    "expected_output": "5",
                    "test_code": "from main import add\n\n\ndef test_add() -> None:\n    assert add(2, 3) == 5\n",
                }
            ],
            header_comment="테스트북 p.1 L2 실습 IR (.txt)",
        )
        item_file.write_text(good_ir, encoding="utf-8")
        rc_sync1, out_sync1 = self.run_hc("sync", "--no-doctree", "--no-tests")
        self.assertEqual(rc_sync1, EXIT_OK, out_sync1)

        prac_dir = self.root / "practice" / "테스트북" / "01_기초" / "01_두_수_더하기"
        readme_text = (prac_dir / "README.md").read_text(encoding="utf-8")
        self.assertIn("## 파이썬 대가들의 조언 (Words from the Masters)", readme_text)
        self.assertIn("https://", readme_text)

        # [시나리오 C-1] 학습자 실습 루프: 코드 작성 -> hc run / hc test 통과 -> hc sync 재실행 시 학습자 코드 보존 확인
        learner_code = (
            "def add(a: int, b: int) -> int:\n    return a + b\n\nif __name__ == '__main__':\n    print(add(2, 3))\n"
        )
        (prac_dir / "main.py").write_text(learner_code, encoding="utf-8")
        (prac_dir / "test_main.py").write_text(
            "from main import add\n\n\ndef test_add() -> None:\n    assert add(2, 3) == 5\n", encoding="utf-8"
        )

        rc_run, _ = self.run_hc("run", "테스트북/01_기초/01_두_수_더하기")
        self.assertEqual(rc_run, EXIT_OK)

        rc_test, _ = self.run_hc("test", "테스트북/01_기초/01_두_수_더하기")
        self.assertEqual(rc_test, EXIT_OK)

        # hc sync(전체 테스트 포함) 1차 실행으로 학습자 파일에 frontmatter 동기화 및 전체 테스트 통과 확인
        rc_sync2, out_sync2 = self.run_hc("sync", "--no-doctree")
        self.assertEqual(rc_sync2, EXIT_OK, out_sync2)
        self.assertIn("return a + b", (prac_dir / "main.py").read_text(encoding="utf-8"))

        # hc sync 연속 재실행 시 단 1바이트도 수정되지 않는 완전 멱등성(갱신 파일 0개, 갱신 0개) 확인
        rc_sync3, out_sync3 = self.run_hc("sync", "--no-doctree")
        self.assertEqual(rc_sync3, EXIT_OK, out_sync3)
        self.assertIn("갱신 파일 0개", out_sync3)
        self.assertIn("갱신 0개", out_sync3)
        self.assertIn("return a + b", (prac_dir / "main.py").read_text(encoding="utf-8"))

        # hc generate --force 실행 시 백지 스켈레톤으로 초기화 확인
        rc_reset, _ = self.run_hc("generate", "테스트북", "--force", "--no-doctree")
        self.assertEqual(rc_reset, EXIT_OK)
        self.assertNotIn("return a + b", (prac_dir / "main.py").read_text(encoding="utf-8"))
        self.assertIn("pass", (prac_dir / "main.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
