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
from handcrafted.vlm import ContrastiveResult, VlmResult, VlmTransientError  # noqa: E402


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
    # Track A: 실험 검증 파이프라인 (A-1 ~ A-6)
    # ------------------------------------------------------------------

    def test_scenario_a1_and_a2_and_a3_experiment_lifecycle_and_idempotency(self) -> None:
        """시나리오 A-1(원클릭 run-all 조기합격), A-2(단계별 실행), A-3(멱등성 및 설정 불일치 방어) 검증."""
        vlm_call_count = [0]

        def fake_draw(layout, n, out_root, *, label, sid_prefix, seed=None, force=False, **_kw):
            mf = out_root / "manifest.json"
            if mf.is_file() and not force:
                existing = json.loads(mf.read_text(encoding="utf-8"))
                if existing.get("n") != n or (seed is not None and existing.get("seed") != seed):
                    raise sampling.SamplingError("기존 manifest 설정 불일치")
                return existing
            _make_fake_round_dir(self.root, label, sid_prefix, n_pages=n, seed=seed or 42)
            return json.loads(mf.read_text(encoding="utf-8"))

        def fake_vision_ocr(_bin, _pdf, out_txt, mode="ocr"):
            out_txt.write_text(SAMPLE_OCR_TEXT, encoding="utf-8")
            return None

        def fake_transcribe(_self, _img, hint="", style="strict"):
            vlm_call_count[0] += 1
            # 방식 A(hint 제공)는 힌트를 그대로 따라가서 주입된 오류를 베끼고, 단독(hint="")은 이미지 원문(CLEAN_VALID_MD)을 반환
            text = hint if hint.strip() else CLEAN_VALID_MD
            return VlmResult(text=text, model="gemini-2.5-pro", provider="gemini", tokens=100, seconds=0.5)

        def fake_verify(_self, _img, draft_md, _ocr_txt, max_items=30):
            vlm_call_count[0] += 1
            return VlmResult(text=draft_md, model="gemini-2.5-pro", provider="gemini", tokens=80, seconds=0.4), [], True

        def fake_contrastive(self_vlm, img, ocr_txt, max_items=30, **_kw):
            draft = fake_transcribe(self_vlm, img, hint="")
            final, diffs, called = fake_verify(self_vlm, img, draft.text, ocr_txt, max_items=max_items)
            return ContrastiveResult(draft=draft, final=final, disagreements=diffs, second_call=called)

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            patch("handcrafted.sampling.draw_stratified_round", side_effect=fake_draw),
            patch("handcrafted.exp_round0.run_vision_ocr_single_page", side_effect=fake_vision_ocr),
            patch("handcrafted.exp_rounds.run_vision_ocr_single_page", side_effect=fake_vision_ocr),
            patch("handcrafted.exp_round0.ocr_binary", return_value=Path("/bin/echo")),
            patch("handcrafted.exp_rounds.ocr_binary", return_value=Path("/bin/echo")),
            patch("handcrafted.vlm.Vlm.transcribe", new=fake_transcribe),
            patch("handcrafted.vlm.Vlm.verify", new=fake_verify),
            patch("handcrafted.vlm.Vlm.transcribe_contrastive", new=fake_contrastive),
        ):
            # [시나리오 A-1] hc sample run-all 원클릭 실행 -> Round 0에서 B 우승 -> Round 1에서 조기 합격(PASS)
            rc, out = self.run_hc(
                "sample",
                "run-all",
                "--r0-n",
                "2",
                "--rounds",
                "2",
                "--max-rounds",
                "2",
                "--per-round",
                "2",
                "--p0",
                "0.10",
                "--p1",
                "0.99",
                "--alpha",
                "0.05",
            )
            self.assertEqual(rc, EXIT_OK, out)
            self.assertIn("우승 방식 확정: [B]", out)
            self.assertIn("[조기 합격 종료] Round 1", out)
            # Round 1에서 조기 합격했으므로 Round 2 디렉토리는 생성되지 않아야 함
            self.assertTrue((self.root / "sample" / "round1" / "manifest.json").is_file())
            self.assertFalse((self.root / "sample" / "round2" / "manifest.json").exists())

            # [시나리오 A-3] 멱등성 검증: 동일 명령 재실행 시 VLM API 호출 횟수가 0회 증가해야 함
            calls_before = vlm_call_count[0]
            rc2, out2 = self.run_hc("sample", "copyrisk", "prepare", "--per-type", "2")
            self.assertEqual(rc2, EXIT_OK)
            self.assertIn("이미 완료", out2)

            rc3, _ = self.run_hc("sample", "copyrisk", "run")
            self.assertEqual(rc3, EXIT_OK)
            self.assertEqual(vlm_call_count[0], calls_before)

            # 설정 불일치(--n 5, --force 없음) 시 EXIT_PRECONDITION(2) 반환 확인
            rc_mismatch, _ = self.run_hc("sample", "copyrisk", "draw", "--n", "5")
            self.assertEqual(rc_mismatch, EXIT_PRECONDITION)

            # [시나리오 A-2] copyrisk diff 및 round plan 개별 명령어 확인
            rc_diff, out_diff = self.run_hc("sample", "copyrisk", "diff")
            self.assertEqual(rc_diff, EXIT_OK)
            self.assertIn("R0-001", out_diff)

    def test_scenario_a4_precondition_failures(self) -> None:
        """시나리오 A-4: 사전 조건(API 키 누락, 선행 manifest 누락) 실패 시 즉시 EXIT_PRECONDITION(2) 반환."""
        # 1) manifest 없이 prepare 실행
        rc1, _ = self.run_hc("sample", "copyrisk", "prepare")
        self.assertEqual(rc1, EXIT_PRECONDITION)

        # 2) GEMINI_API_KEY 없이 run 실행
        _make_fake_round_dir(self.root, "round0", "R0-", n_pages=1)
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("handcrafted.vlm._load_dotenv", lambda: None),
        ):
            rc2, out2 = self.run_hc("sample", "copyrisk", "run", "--provider", "gemini")
            self.assertEqual(rc2, EXIT_PRECONDITION)
            self.assertIn("GEMINI_API_KEY", out2)

    def test_scenario_a5_transient_api_error_fail_fast_and_resume(self) -> None:
        """시나리오 A-5: 일시적 API 오류 시 EXIT_TRANSIENT(3) Fail-Fast 중단 + 체크포인트 보존 + 재실행 시 이어하기."""
        r1_dir = _make_fake_round_dir(self.root, "round1", "R01-", n_pages=2)
        for p in json.loads((r1_dir / "manifest.json").read_text(encoding="utf-8"))["pages"]:
            sp = sampling.SamplePage(**p)
            d = r1_dir / "pages" / sp.dirname
            (d / "ocr_vision.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")
            (d / "hint_clean.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")

        attempt = [0]

        def flaky_contrastive(_self, _img, _ocr, max_items=30, **_kw):
            attempt[0] += 1
            if attempt[0] == 2:
                raise VlmTransientError("HTTP 429 (재시도 3회 소진): Quota exceeded")
            res = VlmResult(text=CLEAN_VALID_MD, model="gemini-2.5-pro", provider="gemini", tokens=50, seconds=0.2)
            return ContrastiveResult(draft=res, final=res, disagreements=[], second_call=False)

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            patch("handcrafted.vlm.Vlm.transcribe_contrastive", new=flaky_contrastive),
        ):
            # 1차 실행: 1쪽 성공 후 2쪽에서 HTTP 429 발생 -> EXIT_TRANSIENT(3) 반환
            rc1, out1 = self.run_hc("sample", "round", "run", "--round", "1", "--workers", "1")
            self.assertEqual(rc1, EXIT_TRANSIENT, out1)
            p1_out = r1_dir / "pages" / "R01-001_테스트북_p0001" / "vlm_out.md"
            p2_out = r1_dir / "pages" / "R01-002_테스트북_p0002" / "vlm_out.md"
            self.assertTrue(p1_out.is_file())
            self.assertFalse(p2_out.exists())

            # 2차 재실행(Resume): 1쪽은 '이미 완료'로 건너뛰고 2쪽만 실행하여 EXIT_OK(0) 완료
            rc2, out2 = self.run_hc("sample", "round", "run", "--round", "1", "--workers", "1")
            self.assertEqual(rc2, EXIT_OK, out2)
            self.assertIn("R01-001 (이미 완료)", out2)
            self.assertTrue(p2_out.is_file())
            self.assertEqual(attempt[0], 3)  # 1차(2회 시도) + 2차(미완료 1쪽만 1회 시도) = 총 3회

    def test_scenario_a6_gate_failures_round0_and_futility(self) -> None:
        """시나리오 A-6: 품질 게이트 불합격 시 EXIT_GATE_FAIL(1) 반환 및 failure_diagnosis.json 생성 검증."""
        # Case 1: 본 실험 라운드에서 불량 전사본으로 인해 무익 중단(Futility) 도달
        r1_dir = _make_fake_round_dir(self.root, "round1", "R01-", n_pages=2)
        for p in json.loads((r1_dir / "manifest.json").read_text(encoding="utf-8"))["pages"]:
            sp = sampling.SamplePage(**p)
            d = r1_dir / "pages" / sp.dirname
            (d / "hint_clean.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")
            # 파이썬 구문 오류 + 워터마크 잔존으로 R6, R7 불합격 유도
            (d / "vlm_out.md").write_text("KYOBO 교보문고\n```python\ndef broken(:\n```\n", encoding="utf-8")

        rc, out = self.run_hc(
            "sample",
            "round",
            "eval",
            "--rounds",
            "1",
            "--per-round",
            "2",
            "--p0",
            "0.20",
            "--alpha",
            "0.05",
        )
        self.assertEqual(rc, EXIT_GATE_FAIL, out)
        diag_path = self.root / "sample" / "reports" / "failure_diagnosis.json"
        self.assertTrue(diag_path.is_file())
        diag = json.loads(diag_path.read_text(encoding="utf-8"))
        self.assertEqual(diag["decision"], "FAIL")
        self.assertEqual(len(diag["failed_pages"]), 2)

    # ------------------------------------------------------------------
    # Track B: 프로덕션 도서 전사 및 실습 생성 파이프라인 (B-1 ~ B-6)
    # ------------------------------------------------------------------

    def test_scenario_b1_b2_b3_b4_ocr_and_vlm_self_correction_and_quarantine(self) -> None:
        """시나리오 B-1(OCR 검색), B-2(VLM 합격), B-3(1회 자기교정 합격), B-4(불합격 격리 Quarantine) 검증."""
        ocr_dir = self.root / "contents" / "테스트북" / ".ocr" / "테스트북"
        ocr_dir.mkdir(parents=True, exist_ok=True)
        (ocr_dir / "page_0001.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")
        (ocr_dir / "page_0002.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")
        (ocr_dir / "page_0003.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")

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

        # [시나리오 B-2] p.1 정상 VLM 통과
        # [시나리오 B-3] p.2 1차 구문 오류 -> 1회 자기교정(transcribe_self_correct)으로 통과
        # [시나리오 B-4] p.3 1차 및 자기교정 모두 불합격 -> page_0003.failed.md 로 격리(Quarantine) 및 EXIT_GATE_FAIL(1)
        broken_md = CLEAN_VALID_MD.replace("x = np.array([10, 20, 30])", "def broken_syntax(:")
        call_pno = [0]

        def fake_transcribe(_self, _img, _hint="", **_kw):
            call_pno[0] += 1
            md = CLEAN_VALID_MD if call_pno[0] == 1 else broken_md
            return VlmResult(text=md, model="gemini-3.8-flash", provider="gemini", tokens=100, seconds=0.3)

        def fake_contrastive(_self, _img, _hint, max_items=30, **_kw):
            res = fake_transcribe(_self, _img, _hint, max_items=max_items, **_kw)
            return ContrastiveResult(draft=res, final=res, disagreements=[], second_call=False)

        def fake_self_correct(_self, _img, _prev_md, _failed_rules):
            # p.2(call_pno==2)는 교정 성공, p.3(call_pno==3)은 여전히 실패
            md = CLEAN_VALID_MD if call_pno[0] == 2 else broken_md
            return VlmResult(text=md, model="gemini-3.8-flash", provider="gemini", tokens=90, seconds=0.3)

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}),
            patch("handcrafted.ingest.ocr_book", side_effect=fake_ocr_book),
            patch("handcrafted.sampling.render_pages", side_effect=fake_render_pages),
            patch("handcrafted.vlm.Vlm.transcribe", new=fake_transcribe),
            patch("handcrafted.vlm.Vlm.transcribe_contrastive", new=fake_contrastive),
            patch("handcrafted.vlm.Vlm.transcribe_self_correct", new=fake_self_correct),
        ):
            # p.1 ~ p.2 실행 -> p.1 즉시 합격, p.2 1회 자기교정 합격 -> EXIT_OK(0)
            rc_12, out_12 = self.run_hc("vlm", "테스트북", "--start", "1", "--end", "2")
            self.assertEqual(rc_12, EXIT_OK, out_12)
            self.assertTrue((ocr_dir / "page_0001.md").is_file())
            self.assertTrue((ocr_dir / "page_0002.md").is_file())
            eval2 = json.loads((ocr_dir / "page_0002.eval.json").read_text(encoding="utf-8"))
            self.assertTrue(eval2["self_corrected"])
            self.assertTrue(eval2["page_passed"])

            # p.3 실행 -> 1회 자기교정 후에도 불합격 -> page_0003.failed.md 격리 & EXIT_GATE_FAIL(1)
            rc_3, out_3 = self.run_hc("vlm", "테스트북", "--start", "3", "--end", "3")
            self.assertEqual(rc_3, EXIT_GATE_FAIL, out_3)
            self.assertFalse((ocr_dir / "page_0003.md").exists())
            self.assertTrue((ocr_dir / "page_0003.failed.md").is_file())
            eval3 = json.loads((ocr_dir / "page_0003.eval.json").read_text(encoding="utf-8"))
            self.assertTrue(eval3["quarantined"])

            # p.4 실행 -> 1회 자기교정이 코드블록을 통째로 삭제(Goodhart's Law 꼼수)할 경우 교정본 채택 거부 및 격리 검증
            (ocr_dir / "page_0004.txt").write_text(SAMPLE_OCR_TEXT, encoding="utf-8")
            deleted_code_md = CLEAN_VALID_MD.replace(
                "```python\nx = np.array([10, 20, 30])\ny = pd.Series([0.25, 0.75])\n```\n\n", ""
            )
            with patch(
                "handcrafted.vlm.Vlm.transcribe_self_correct",
                new=lambda _s, _i, _p, _f: VlmResult(
                    text=deleted_code_md, model="gemini-2.5-pro", provider="gemini", tokens=80, seconds=0.2
                ),
            ):
                rc_4, out_4 = self.run_hc("vlm", "테스트북", "--start", "4", "--end", "4")
                self.assertEqual(rc_4, EXIT_GATE_FAIL, out_4)
                self.assertFalse((ocr_dir / "page_0004.md").exists())
                self.assertTrue((ocr_dir / "page_0004.failed.md").is_file())

    def test_scenario_b5_b6_and_c1_production_sync_fail_closed_and_learner_loop(self) -> None:
        """시나리오 B-5(신규 도서/항목 생성 및 hc sync), B-6(오염 데이터 차단), C-1(학습자 실습 루프 및 코드 보존) 검증."""
        ocr_dir = self.root / "contents" / "테스트북" / ".ocr" / "테스트북"
        ocr_dir.mkdir(parents=True, exist_ok=True)
        (ocr_dir / "page_0001.txt").write_text("1장 기초\ndef add(a, b):\n    return a + b\n", encoding="utf-8")

        # [시나리오 B-5] hc new 로 도서 및 항목 스캐폴딩 생성
        rc_new, out_new = self.run_hc("new", "테스트북", "1", "2", "--title", "두 수 더하기")
        self.assertEqual(rc_new, EXIT_OK, out_new)
        item_file = self.root / "content_data" / "테스트북" / "테스트북_001_02.py"
        self.assertTrue(item_file.is_file())

        # [시나리오 B-6] 잘못된 expected_output 주입 시 hc sync 가 1단계(validate --run)에서 즉시 차단(EXIT_GATE_FAIL=1)
        bad_content = item_file.read_text(encoding="utf-8").replace(
            '"expected_output": "1장 기초"', '"expected_output": "999999"'
        )
        item_file.write_text(bad_content, encoding="utf-8")
        rc_bad_sync, out_bad_sync = self.run_hc("sync", "--no-doctree")
        self.assertEqual(rc_bad_sync, EXIT_GATE_FAIL, out_bad_sync)
        # 오염된 "999999" 가 practice/ 의 README.md 로 전파되지 않았음을 검증
        for rm in (self.root / "practice" / "테스트북").rglob("README.md"):
            self.assertNotIn("999999", rm.read_text(encoding="utf-8"))

        # 정상 ITEMS 로 수정 후 hc sync 실행 -> 5단계 전 과정 통과(EXIT_OK=0)
        good_item_py = '''"""테스트북 p.1 L2 실습 데이터."""

ITEMS = [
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
        "target_code": "def add(a: int, b: int) -> int:\\n    return a + b\\n\\nprint(add(2, 3))\\n",
        "expected_output": "5",
        "test_code": "from main import add\\n\\n\\ndef test_add() -> None:\\n    assert add(2, 3) == 5\\n",
    }
]
'''
        item_file.write_text(good_item_py, encoding="utf-8")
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
