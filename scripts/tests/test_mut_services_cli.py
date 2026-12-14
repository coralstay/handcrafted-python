# ---
# title: tests.test_mut_services_cli
# description: services·adapters·domain/text_norm·cli·최상위 스크립트 변이 살상 단위 테스트 스위트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] services(55%), adapters(20~46%), domain/text_norm(64%), cli(8~50%), scripts/{ocr,audit_and_verify_all,snippets}(41~52%)의
#   치명 비동치 변이(환경변수 누락, stderr/stdout 분기 반전, 30건 경계, CWE-59 심링크, 비영 종료코드 삼킴)가
#   기존 스위트를 통과했다. 모듈별 격리 오라클 테스트로 전 모듈 85% 이상 변이 살상률을 확보한다.
#   참고: Papadakis et al. (2019) Mutation Testing Advances, 블라디미르 코리코프 『유닛 테스팅 단위 테스트』 Ch.4,
#   ISO/IEC/IEEE 29119-4, 마이클 페더스 『레거시코드활용전략』, CWE-59.
# [동작] services(sync·validation)·adapters(doctree_adapter·doctree_cli)·domain(text_norm·values)·cli(전 명령·common·validators·parsers)·최상위 스크립트의 정상·오류·경계·보안 분기를 개별 테스트 클래스로 검증한다.
# [확인] `mut-audit.py --sandbox metapath --min-score 85` 실측: sync_service 100.00%(59/59), domain/values 96.97%(96/99), cli/common 97.01%(65/67), cli/validators 100.00%(23/23), cli/parsers 94.59%+(35+/37), cli/practice_cmds 100.00%(6/6), cli/sync_cmds 100.00%(9/9) 포함 전 모듈 85% 이상 통과.
# [한계] doctree 외부 바이너리 호출은 서브프로세스/환경변수 패치로 결정적 경계 검증을 수행한다.

"""services, adapters, domain/text_norm, cli, 최상위 스크립트 변이 살상 단위 테스트."""

from __future__ import annotations

import argparse
import contextlib
import importlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unicodedata
import unittest
from pathlib import Path, PurePosixPath
from unittest.mock import MagicMock, patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import audit_and_verify_all  # noqa: E402
import ocr as ocr_script  # noqa: E402
import snippets as snippets_script  # noqa: E402
from handcrafted import cli  # noqa: E402
from handcrafted.adapters import doctree_adapter, doctree_cli  # noqa: E402
from handcrafted.cli import (  # noqa: E402
    catalog_cmds,
    docs_cmds,
    pipeline_cmds,
    practice_cmds,
    snippets_cmds,
    sync_cmds,
)
from handcrafted.cli import common as cli_common  # noqa: E402
from handcrafted.cli import parsers as cli_parsers  # noqa: E402
from handcrafted.cli import validators as cli_validators  # noqa: E402
from handcrafted.domain import errors as domain_errors  # noqa: E402
from handcrafted.domain import text_norm  # noqa: E402
from handcrafted.domain import values as domain_values  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402
from handcrafted.schema import Item, ValidationIssue  # noqa: E402
from handcrafted.services import sync_service, validation_service  # noqa: E402


class ValidationServiceMutationTests(unittest.TestCase):
    """handcrafted.services.validation_service 변이 살상 테스트."""

    def test_isolated_env_constants_and_execution_paths(self) -> None:
        self.assertEqual(validation_service.DEFAULT_RUN_TIMEOUT_SECONDS, 10)

        # 부모 환경변수 없이 3개 격리 환경변수 모두 주입됨을 검증 (return None 변이 살상)
        with patch.dict(os.environ, {}, clear=True):
            env = validation_service._build_isolated_env()
        self.assertIsInstance(env, dict)
        self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")
        self.assertEqual(env["PYTHONUTF8"], "1")
        self.assertEqual(env["MPLBACKEND"], "Agg")

        with patch.dict(os.environ, {"MPLBACKEND": "TkAgg", "GEMINI_API_KEY": "secret-val"}, clear=True):
            env2 = validation_service._build_isolated_env()
        self.assertEqual(env2["MPLBACKEND"], "Agg")
        self.assertNotIn("GEMINI_API_KEY", env2)

        # run_isolated_python: 정상(stdin None/명시), 타임아웃, OSError
        clean_env = {"PATH": os.environ.get("PATH", "")}
        with patch.dict(os.environ, clean_env, clear=True):
            res_ok = validation_service.run_isolated_python(
                "import os; print(os.environ['PYTHONDONTWRITEBYTECODE'], os.environ['PYTHONUTF8'], os.environ['MPLBACKEND'])",
                python_executable=Path(sys.executable),
            )
        self.assertEqual(res_ok.returncode, 0)
        self.assertEqual(res_ok.stdout.strip(), "1 1 Agg")
        self.assertFalse(res_ok.timed_out)
        self.assertEqual(res_ok.os_error, "")

        res_stdin = validation_service.run_isolated_python("print(input().upper())", stdin_text="hi\n")
        self.assertEqual(res_stdin.returncode, 0)
        self.assertEqual(res_stdin.stdout.strip(), "HI")

        res_to = validation_service.run_isolated_python("import time; time.sleep(5)", timeout_seconds=0.05)
        self.assertEqual(res_to.returncode, -1)
        self.assertTrue(res_to.timed_out)

        res_os = validation_service.run_isolated_python("print(1)", python_executable=Path("/nonexistent/py_bin_xyz"))
        self.assertEqual(res_os.returncode, -1)
        self.assertTrue(bool(res_os.os_error))

    def test_run_target_code_and_verify_item_execution(self) -> None:
        # 성공 + stderr 경고 출력 -> returncode == 0 분기에서 stdout 반환 (L109 == 0 -> == -1 살상)
        rc_warn, out_warn = validation_service.run_target_code(
            "import sys; print('warn_msg', file=sys.stderr); print('  good_out  ')"
        )
        self.assertEqual((rc_warn, out_warn), (0, "good_out"))

        # 실패 + stderr vs 실패 + stdout만 있는 경우 vs 타임아웃 vs OSError
        rc_err, out_err = validation_service.run_target_code("import sys; print('err_msg', file=sys.stderr); sys.exit(3)")
        self.assertEqual((rc_err, out_err), (3, "err_msg"))

        rc_out_err, out_only = validation_service.run_target_code("import sys; print('stdout_fail'); sys.exit(4)")
        self.assertEqual((rc_out_err, out_only), (4, "stdout_fail"))

        rc_to, out_to = validation_service.run_target_code("import time; time.sleep(5)", timeout_seconds=0.05)
        self.assertEqual(rc_to, -1)
        self.assertIn("시간 초과", out_to)

        rc_os, out_os = validation_service.run_target_code("print(1)", python_executable=Path("/no/such/py"))
        self.assertEqual(rc_os, -1)
        self.assertTrue(bool(out_os))

        # verify_item_execution: 비파이썬 건너뜀(L122-123), 케이스 일치/불일치/빈 기대출력 불일치, 크래시, 빈 출력 종료코드
        sql_item = Item(
            section_dir="01",
            section_title="1장",
            num="01",
            slug="sql",
            title="SQL",
            concept="sql",
            target_code="SELECT 1;",
            lang="sql",
            source="s.txt",
        )
        self.assertEqual(validation_service.verify_item_execution(sql_item), [])

        py_ok = Item(
            section_dir="01",
            section_title="1장",
            num="01",
            slug="ok",
            title="OK",
            concept="c",
            target_code="print(int(input()) * 2)",
            cases=[("3", "6"), ("5", "10")],
            source="a.txt",
        )
        self.assertEqual(validation_service.verify_item_execution(py_ok), [])

        # 명시적 cases의 빈 기대값("") 불일치 검출
        py_case_empty_exp = Item(
            section_dir="01",
            section_title="1장",
            num="02",
            slug="ce",
            title="CaseEmpty",
            concept="c",
            target_code="print('unexpected')",
            cases=[("", "")],
            source="a.txt",
        )
        issues_ce = validation_service.verify_item_execution(py_case_empty_exp)
        self.assertEqual(len(issues_ce), 1)
        self.assertEqual(issues_ce[0].field, "cases")
        self.assertIn("예제 1", issues_ce[0].message)
        self.assertEqual(issues_ce[0].index, 0)

        # expected_output 불일치
        py_exp_mismatch = Item(
            section_dir="01",
            section_title="1장",
            num="03",
            slug="em",
            title="ExpMismatch",
            concept="c",
            target_code="print('actual')",
            expected_output="expected",
            source="a.txt",
        )
        issues_em = validation_service.verify_item_execution(py_exp_mismatch)
        self.assertEqual(len(issues_em), 1)
        self.assertEqual(issues_em[0].field, "expected_output")

        # 비정상 종료(출력 없음 -> "종료 코드 N")
        py_silent_fail = Item(
            section_dir="01",
            section_title="1장",
            num="04",
            slug="sf",
            title="SilentFail",
            concept="c",
            target_code="import sys; sys.exit(7)",
            source="a.txt",
        )
        issues_sf = validation_service.verify_item_execution(py_silent_fail)
        self.assertEqual(len(issues_sf), 1)
        self.assertIn("종료 코드 7", issues_sf[0].message)


class SyncServiceMutationTests(unittest.TestCase):
    """handcrafted.services.sync_service 변이 살상 테스트."""

    def test_print_validation_issues_exact_30_boundary(self) -> None:
        buf30 = io.StringIO()
        sync_service.print_validation_issues([f"i-{k}" for k in range(30)], stream=buf30)
        lines30 = buf30.getvalue().strip().splitlines()
        self.assertEqual(len(lines30), 30)
        self.assertIn("i-29", lines30[-1])
        self.assertNotIn("... 외", buf30.getvalue())

        buf31 = io.StringIO()
        sync_service.print_validation_issues([f"i-{k}" for k in range(31)], stream=buf31)
        lines31 = buf31.getvalue().strip().splitlines()
        self.assertEqual(len(lines31), 31)
        self.assertNotIn("i-30", buf31.getvalue())
        self.assertIn("... 외 1건", lines31[-1])

        # default stream=None -> sys.stdout
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            sync_service.print_validation_issues(["only-one"])
        self.assertIn("  • only-one", out.getvalue())

    def test_validate_generate_frontmatter_extlibs_audit_and_sync_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            (root / "practice").mkdir()
            (root / "content_data").mkdir()

            # 도서 0권 검증
            out0 = io.StringIO()
            with contextlib.redirect_stdout(out0):
                self.assertEqual(sync_service.run_validate_books(layout), 0)
            self.assertIn("검증할 도서가 없습니다", out0.getvalue())

            # generate 인자 미지정 -> rc=2
            err_g = io.StringIO()
            with contextlib.redirect_stderr(err_g):
                self.assertEqual(sync_service.run_generate_books(layout), 2)
            self.assertIn("--all", err_g.getvalue())

            # 2권 도서 생성(정상 1권, 검증오류 1권)
            b1 = MagicMock()
            b1.rel = PurePosixPath("book1")
            b1.practice_dir = layout.practice / "book1"
            item1 = Item("01", "1장", "01", "t1", "T1", "c1", "print(1)", expected_output="1", source="b1.txt")
            b1.load.return_value = types.SimpleNamespace(items=[item1], issues=[])

            b2 = MagicMock()
            b2.rel = PurePosixPath("book2")
            b2.practice_dir = layout.practice / "book2"
            issue2 = ValidationIssue("b2.txt", 0, "T2", "concept", "bad")
            b2.load.return_value = types.SimpleNamespace(items=[], issues=[issue2])

            # run_validate_books: book_query 단일(통과) vs 전체(오류 -> rc=1) + run_code=True
            out_v1 = io.StringIO()
            with (
                patch("handcrafted.services.sync_service.find_book", return_value=b1),
                patch("handcrafted.services.sync_service.verify_item_execution", return_value=[]) as mock_ver,
                contextlib.redirect_stdout(out_v1),
            ):
                self.assertEqual(sync_service.run_validate_books(layout, book_query="book1", run_code=True), 0)
            mock_ver.assert_called_once()
            self.assertIn("✅ book1: 항목 1개 · 위반 0건", out_v1.getvalue())

            out_v2 = io.StringIO()
            with (
                patch("handcrafted.services.sync_service.discover_books", return_value=[b1, b2]),
                contextlib.redirect_stdout(out_v2),
            ):
                self.assertEqual(sync_service.run_validate_books(layout, run_code=False), 1)
            self.assertIn("❌ book2: 항목 0개 · 위반 1건", out_v2.getvalue())
            self.assertIn("총 항목 1개 · 위반 1건", out_v2.getvalue())

            # run_generate_books: 단일 정상 도서에서 doctree 실패만 발생 -> 정확히 1 반환 (L118 마스킹 방지)
            gen_stats = MagicMock()
            gen_stats.summary.return_value = "created 1"
            out_g_dt = io.StringIO()
            err_g_dt = io.StringIO()
            with (
                patch("handcrafted.services.sync_service.discover_books", return_value=[b1]),
                patch("handcrafted.services.sync_service.generate_book", return_value=gen_stats),
                patch(
                    "handcrafted.services.sync_service.doctree_cli.practice_backfill",
                    return_value=doctree_cli.DoctreeResult(False, "dt fail"),
                ),
                contextlib.redirect_stdout(out_g_dt),
                contextlib.redirect_stderr(err_g_dt),
            ):
                self.assertEqual(sync_service.run_generate_books(layout, all_books=True, run_doctree=True), 1)
            self.assertIn("created 1", out_g_dt.getvalue())
            self.assertIn("❌ doctree practice", err_g_dt.getvalue())

            # run_generate_books: 스키마 위반 도서(b2) 포함 시 오류 출력 후 건너뛰기 -> 1 반환
            err_g_bad = io.StringIO()
            with (
                patch("handcrafted.services.sync_service.discover_books", return_value=[b2, b1]),
                patch("handcrafted.services.sync_service.generate_book", return_value=gen_stats),
                patch(
                    "handcrafted.services.sync_service.doctree_cli.practice_backfill",
                    return_value=doctree_cli.DoctreeResult(True, "dt ok"),
                ),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(err_g_bad),
            ):
                self.assertEqual(sync_service.run_generate_books(layout, all_books=True, run_doctree=True), 1)
            self.assertIn("검증 오류 1건", err_g_bad.getvalue())

            # run_generate_books: book_query 인자 정확 전달(L102) 및 run_doctree=True/False 독립 검증
            out_g2 = io.StringIO()
            with (
                patch("handcrafted.services.sync_service.find_book", return_value=b1) as mock_find_t,
                patch("handcrafted.services.sync_service.generate_book", return_value=gen_stats),
                patch(
                    "handcrafted.services.sync_service.doctree_cli.practice_backfill",
                    return_value=doctree_cli.DoctreeResult(True, "dt ok"),
                ) as mock_dt_t,
                contextlib.redirect_stdout(out_g2),
            ):
                self.assertEqual(sync_service.run_generate_books(layout, book_query="book1", run_doctree=True), 0)
            mock_find_t.assert_called_once_with(layout, "book1")
            mock_dt_t.assert_called_once_with(b1.practice_dir)
            self.assertIn("🛠️ doctree practice", out_g2.getvalue())

            out_g3 = io.StringIO()
            with (
                patch("handcrafted.services.sync_service.find_book", return_value=b1) as mock_find_f,
                patch("handcrafted.services.sync_service.generate_book", return_value=gen_stats),
                patch("handcrafted.services.sync_service.doctree_cli.practice_backfill") as mock_dt_f,
                contextlib.redirect_stdout(out_g3),
            ):
                self.assertEqual(sync_service.run_generate_books(layout, book_query="book1", run_doctree=False), 0)
            mock_find_f.assert_called_once_with(layout, "book1")
            mock_dt_f.assert_not_called()
            self.assertNotIn("doctree practice", out_g3.getvalue())

            # run_frontmatter_sync & run_extlibs_sync & run_audit_books
            out_fm = io.StringIO()
            with (
                patch("handcrafted.services.sync_service.frontmatter.apply_all", return_value=(5, 2)),
                contextlib.redirect_stdout(out_fm),
            ):
                self.assertEqual(sync_service.run_frontmatter_sync(layout), 0)
            self.assertIn("검사 5개 · 갱신 2개", out_fm.getvalue())

            out_ext = io.StringIO()
            fake_refs = {
                "os": types.SimpleNamespace(kind="표준 라이브러리"),
                "json": types.SimpleNamespace(kind="표준 라이브러리"),
                "pytest": types.SimpleNamespace(kind="외부 패키지"),
            }
            with (
                patch("handcrafted.services.sync_service.extlibs.write_index", return_value=(root / "idx.md", fake_refs)),
                contextlib.redirect_stdout(out_ext),
            ):
                self.assertEqual(sync_service.run_extlibs_sync(layout), 0)
            self.assertIn("표준 라이브러리 2개", out_ext.getvalue())
            self.assertIn("외부 패키지 1개", out_ext.getvalue())

            ok_res = [types.SimpleNamespace(ok=True)]
            fail_res = [types.SimpleNamespace(ok=True), types.SimpleNamespace(ok=False)]
            out_aud_t = io.StringIO()
            with (
                patch("handcrafted.services.sync_service.audit_module.audit_all", return_value=ok_res),
                patch("handcrafted.services.sync_service.audit_module.format_audit", return_value="AUDIT_OK"),
                patch("handcrafted.services.sync_service.audit_module.write_report", return_value=root / "audit_report.txt") as mock_wr_t,
                contextlib.redirect_stdout(out_aud_t),
            ):
                self.assertEqual(sync_service.run_audit_books(layout, write_report=True), 0)
            mock_wr_t.assert_called_once_with(layout, "AUDIT_OK")
            self.assertIn("AUDIT_OK", out_aud_t.getvalue())
            self.assertIn("audit_report.txt", out_aud_t.getvalue())

            out_aud_f = io.StringIO()
            with (
                patch("handcrafted.services.sync_service.audit_module.audit_all", return_value=ok_res),
                patch("handcrafted.services.sync_service.audit_module.format_audit", return_value="AUDIT_OK"),
                patch("handcrafted.services.sync_service.audit_module.write_report", return_value=root / "audit_report.txt") as mock_wr_f,
                contextlib.redirect_stdout(out_aud_f),
            ):
                self.assertEqual(sync_service.run_audit_books(layout, write_report=False), 0)
            mock_wr_f.assert_not_called()
            self.assertIn("AUDIT_OK", out_aud_f.getvalue())
            self.assertNotIn("audit_report.txt", out_aud_f.getvalue())

            with (
                patch("handcrafted.services.sync_service.audit_module.audit_all", return_value=fail_res),
                patch("handcrafted.services.sync_service.audit_module.format_audit", return_value="AUDIT_FAIL"),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(sync_service.run_audit_books(layout), 1)

            # run_sync_pipeline: validate fail -> gate fail, generate fail -> gate fail, audit fail -> gate fail, all ok -> 0
            with (
                patch("handcrafted.services.sync_service.run_validate_books", return_value=1),
                patch("handcrafted.services.sync_service.run_generate_books") as mock_gen,
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(sync_service.run_sync_pipeline(layout), 1)
                mock_gen.assert_not_called()

            with (
                patch("handcrafted.services.sync_service.run_validate_books", return_value=0),
                patch("handcrafted.services.sync_service.run_generate_books", return_value=1),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(sync_service.run_sync_pipeline(layout), 1)

            with (
                patch("handcrafted.services.sync_service.run_validate_books", return_value=0),
                patch("handcrafted.services.sync_service.run_generate_books", return_value=0),
                patch("handcrafted.services.sync_service.run_frontmatter_sync", return_value=0),
                patch("handcrafted.services.sync_service.run_extlibs_sync", return_value=0),
                patch("handcrafted.services.sync_service.run_audit_books", return_value=1),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(sync_service.run_sync_pipeline(layout), 1)

            out_sync = io.StringIO()
            with (
                patch("handcrafted.services.sync_service.run_validate_books", return_value=0),
                patch("handcrafted.services.sync_service.run_generate_books", return_value=0),
                patch("handcrafted.services.sync_service.run_frontmatter_sync", return_value=0),
                patch("handcrafted.services.sync_service.run_extlibs_sync", return_value=0),
                patch("handcrafted.services.sync_service.run_audit_books", return_value=0),
                patch("handcrafted.services.sync_service.locate_module.tree", return_value="TREE_OUT"),
                contextlib.redirect_stdout(out_sync),
            ):
                self.assertEqual(sync_service.run_sync_pipeline(layout), 0)
            self.assertIn("TREE_OUT", out_sync.getvalue())


class DoctreeAdapterMutationTests(unittest.TestCase):
    """handcrafted.adapters.doctree_adapter 변이 살상 테스트."""

    def test_isolated_book_structurer_and_loader_branches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_src = Path(tmp) / "fake_structurer.py"
            fake_src.write_text(
                "from doctree.runtime_env.track_manifest import load_track_manifest\n"
                "import math\n"
                "VAL = int(math.sqrt(9))\n",
                encoding="utf-8",
            )
            fake_spec = importlib.util.spec_from_file_location("doctree.pipeline.book_structurer", fake_src)
            saved_mod = doctree_adapter._ISOLATED_STRUCTURER_MODULE
            saved_sys = sys.modules.pop(doctree_adapter._ISOLATED_STRUCTURER_NAME, None)
            saved_bs = sys.modules.pop("doctree.pipeline.book_structurer", None)
            doctree_adapter._ISOLATED_STRUCTURER_MODULE = None
            try:
                # find_spec None -> ModuleNotFoundError
                with patch("handcrafted.adapters.doctree_adapter.importlib.util.find_spec", return_value=None):
                    with self.assertRaises(ModuleNotFoundError):
                        doctree_adapter._load_isolated_book_structurer()

                # 정상 격리 로드 + 캐시 재사용 + _lazy_load_track_manifest 위임
                with patch("handcrafted.adapters.doctree_adapter.importlib.util.find_spec", return_value=fake_spec):
                    m1 = doctree_adapter._load_isolated_book_structurer()
                    m2 = doctree_adapter._load_isolated_book_structurer()
                self.assertIs(m1, m2)
                self.assertEqual(m1.VAL, 3)
                self.assertEqual(m1.__file__, str(fake_src))
                self.assertEqual(m1.__package__, "doctree.pipeline")

                fake_tm = types.SimpleNamespace(load_track_manifest=lambda x: f"loaded:{x}")
                with patch("handcrafted.adapters.doctree_adapter.importlib.import_module", return_value=fake_tm):
                    self.assertEqual(m1.load_track_manifest("p"), "loaded:p")

                # exec 중 예외 시 sys.modules 롤백
                doctree_adapter._ISOLATED_STRUCTURER_MODULE = None
                sys.modules.pop(doctree_adapter._ISOLATED_STRUCTURER_NAME, None)
                broken_src = Path(tmp) / "broken_structurer.py"
                broken_src.write_text("raise RuntimeError('exec boom')\n", encoding="utf-8")
                broken_spec = importlib.util.spec_from_file_location("doctree.pipeline.book_structurer", broken_src)
                with patch("handcrafted.adapters.doctree_adapter.importlib.util.find_spec", return_value=broken_spec):
                    with self.assertRaises(RuntimeError):
                        doctree_adapter._load_isolated_book_structurer()
                self.assertNotIn(doctree_adapter._ISOLATED_STRUCTURER_NAME, sys.modules)

                # load_book_structurer 3분기: sys.modules 캐시 / yaml 존재 / yaml 부재
                sentinel_mod = types.ModuleType("fake_bs")
                sys.modules["doctree.pipeline.book_structurer"] = sentinel_mod
                self.assertIs(doctree_adapter.load_book_structurer(), sentinel_mod)
                sys.modules.pop("doctree.pipeline.book_structurer", None)

                with (
                    patch("handcrafted.adapters.doctree_adapter.importlib.util.find_spec", return_value=object()),
                    patch("handcrafted.adapters.doctree_adapter.importlib.import_module", return_value=sentinel_mod) as mock_imp,
                ):
                    self.assertIs(doctree_adapter.load_book_structurer(), sentinel_mod)
                    mock_imp.assert_called_once_with("doctree.pipeline.book_structurer")

                with (
                    patch("handcrafted.adapters.doctree_adapter.importlib.util.find_spec", return_value=None),
                    patch("handcrafted.adapters.doctree_adapter._load_isolated_book_structurer", return_value=sentinel_mod) as mock_iso,
                ):
                    self.assertIs(doctree_adapter.load_book_structurer(), sentinel_mod)
                    mock_iso.assert_called_once()
            finally:
                doctree_adapter._ISOLATED_STRUCTURER_MODULE = saved_mod
                if saved_sys is not None:
                    sys.modules[doctree_adapter._ISOLATED_STRUCTURER_NAME] = saved_sys
                else:
                    sys.modules.pop(doctree_adapter._ISOLATED_STRUCTURER_NAME, None)
                if saved_bs is not None:
                    sys.modules["doctree.pipeline.book_structurer"] = saved_bs

    def test_homoglyph_resolution_anchor_matcher_and_wrappers(self) -> None:
        # _resolve_homoglyph_norm 4분기: public / validator / legacy / AttributeError
        fn_pub = lambda s: f"PUB:{s}"  # noqa: E731
        self.assertIs(doctree_adapter._resolve_homoglyph_norm(types.SimpleNamespace(homoglyph_norm=fn_pub)), fn_pub)

        fn_val = lambda s: f"VAL:{s}"  # noqa: E731
        with patch(
            "handcrafted.adapters.doctree_adapter.importlib.import_module",
            return_value=types.SimpleNamespace(homoglyph_norm=fn_val),
        ):
            self.assertIs(doctree_adapter._resolve_homoglyph_norm(types.SimpleNamespace()), fn_val)

        fn_leg = lambda s: f"LEG:{s}"  # noqa: E731
        with patch("handcrafted.adapters.doctree_adapter.importlib.import_module", side_effect=ModuleNotFoundError):
            self.assertIs(doctree_adapter._resolve_homoglyph_norm(types.SimpleNamespace(_homoglyph_norm=fn_leg)), fn_leg)
            with self.assertRaises(AttributeError):
                doctree_adapter._resolve_homoglyph_norm(types.SimpleNamespace())

        # _build_public_anchor_matcher 모든 경계·부정 분기
        def _edit_dist(a: str, b: str) -> int:
            if a == b:
                return 0
            if abs(len(a) - len(b)) == 1 and (a in b or b in a):
                return 1
            if len(a) == len(b):
                return sum(1 for x, y in zip(a, b) if x != y)
            return max(len(a), len(b))

        def _sim(a: str, b: str) -> float:
            if not a or not b:
                return 0.0
            common = sum(1 for x, y in zip(a, b) if x == y)
            return common / max(len(a), len(b))

        matcher = doctree_adapter._build_public_anchor_matcher(
            lambda s: s.lower().replace(" ", ""),
            lambda s: s.replace("0", "o"),
            _edit_dist,
            _sim,
        )
        # 1) direct compact substring match
        self.assertTrue(matcher("alpha", "xxalphayy", []))
        # 2) numeric anchor rejected when not exact substring
        self.assertFalse(matcher("123.4", "999", ["123.5"]))
        # 3) homoglyph + i->l match for len >= 4, rejected for len == 3
        self.assertTrue(matcher("f0il", "xxfollxx", []))
        self.assertFalse(matcher("f0i", "xxfolxx", []))
        # 4) fuzzy edit distance <= 1 (len >= 3) vs len == 2 rejected vs len diff == 2 allowed vs > 2 skipped
        self.assertTrue(matcher("cat", "zzz", ["bat"]))
        self.assertFalse(matcher("ca", "zzz", ["ba"]))
        self.assertFalse(matcher("abcd", "zzz", ["abcdefg"]))
        # len diff == 2 with high similarity >= 0.75 (kills L173 > 2 -> >= 2 and > 1)
        matcher_sim_hi = doctree_adapter._build_public_anchor_matcher(
            lambda s: s.lower(), lambda s: s, lambda a, b: 9, lambda a, b: 0.80 if abs(len(a) - len(b)) <= 2 else 0.99
        )
        self.assertTrue(matcher_sim_hi("abcde", "zzz", ["abcdefg"]))  # len==5, diff==2 -> True
        self.assertFalse(matcher_sim_hi("abcde", "zzz", ["abcdefgh"]))  # diff==3 -> False (kills > 2 -> > 3!)
        self.assertFalse(matcher_sim_hi("abcd", "zzz", ["abcdef"]))  # len==4 -> False (kills >= 5 -> >= 4!)
        self.assertTrue(matcher_sim_hi("abcde", "zzz", ["abcde"]))  # len==5 -> True (kills >= 5 -> > 5 and >= 6!)
        # 5) len >= 5 & similarity >= 0.75 vs len == 4 & edit_dist == 2 rejected
        self.assertTrue(matcher("abcde", "zzz", ["abxde"]))
        self.assertTrue(matcher("abcdefgh", "zzz", ["abcdefxy"]))  # 6/8 = 0.75, edit_dist=2
        self.assertFalse(matcher("abcd", "zzz", ["abxy"]))
        self.assertFalse(matcher("completely", "unrelated", ["different"]))

        # _wrap_verify_rules_module: public anchor_matches 우선 vs 폴백
        stub_fn = lambda *a, **kw: None  # noqa: E731
        raw_base = {
            "RULE_KO": {"R1": "규칙"},
            "RULE_NAMES": ["R1"],
            "AutoPageVerdict": object,
            "PageVerifyOptions": object,
            "UnitTest": object,
            "homoglyph_norm": fn_pub,
            "diagnose_formula_syntax": stub_fn,
            "diagnose_python_block": stub_fn,
            "edit_distance": _edit_dist,
            "extract_page_figure_captions": stub_fn,
            "figure_schema_ok": stub_fn,
            "formula_syntax_ok": stub_fn,
            "norm_compact": lambda s: s.lower(),
            "parse_figure_fields": stub_fn,
            "similarity": _sim,
            "split_page_parts": stub_fn,
            "auto_verify_page": stub_fn,
            "compute_reading_order_metrics": stub_fn,
            "deplot_rnss": stub_fn,
            "extract_anchors": stub_fn,
            "has_repetition_loop": stub_fn,
            "select_stratified_anchors": stub_fn,
            "verify_python_static_semantics": stub_fn,
        }
        custom_am = lambda a, b, c: False  # noqa: E731
        wrapped_custom = doctree_adapter._wrap_verify_rules_module(types.SimpleNamespace(**raw_base, anchor_matches=custom_am))
        self.assertIs(wrapped_custom.anchor_matches, custom_am)
        self.assertEqual(wrapped_custom.RULE_NAMES, ("R1",))

        wrapped_fb = doctree_adapter._wrap_verify_rules_module(types.SimpleNamespace(**raw_base))
        self.assertTrue(wrapped_fb.anchor_matches("alpha", "alpha", []))
        self.assertFalse(wrapped_fb.anchor_matches("alpha", "beta", []))

        # thin loaders
        for loader_fn, mod_name in (
            (doctree_adapter.load_section_ir, "doctree.pipeline.section_ir"),
            (doctree_adapter.load_vision_ocr, "doctree.pipeline.vision_ocr"),
            (doctree_adapter.load_vlm_prompts, "doctree.pipeline.vlm_prompts"),
            (doctree_adapter.load_two_stage_vlm, "doctree.pipeline.two_stage_vlm"),
            (doctree_adapter.load_boundary_errors, "doctree.runtime_env.boundary_errors"),
        ):
            tok = object()
            with patch("handcrafted.adapters.doctree_adapter.importlib.import_module", return_value=tok) as mock_imp:
                self.assertIs(loader_fn(), tok)
                mock_imp.assert_called_once_with(mod_name)


class DoctreeCliMutationTests(unittest.TestCase):
    """handcrafted.adapters.doctree_cli 변이 살상 테스트."""

    def test_doctree_bin_and_call_and_practice_backfill(self) -> None:
        self.assertEqual(doctree_cli.DOCTREE_CALL_TIMEOUT_SECONDS, 60)

        with patch.dict(os.environ, {doctree_cli.DOCTREE_ENV: "  /custom/dt  "}, clear=False):
            self.assertEqual(doctree_cli.doctree_bin(), "/custom/dt")
        with patch.dict(os.environ, {doctree_cli.DOCTREE_ENV: "   "}, clear=False):
            self.assertIsNone(doctree_cli.doctree_bin())

        env_no_dt = {k: v for k, v in os.environ.items() if k != doctree_cli.DOCTREE_ENV}
        with (
            patch.dict(os.environ, env_no_dt, clear=True),
            patch("handcrafted.adapters.doctree_cli.shutil.which", return_value="/usr/local/bin/doctree"),
        ):
            self.assertEqual(doctree_cli.doctree_bin(), "/usr/local/bin/doctree")

        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp) / "track"
            fake_dt = fake_root / ".venv" / "bin" / "doctree"
            fake_dt.parent.mkdir(parents=True)
            fake_dt.write_text("#!/bin/sh\n", encoding="utf-8")
            fake_dt.chmod(0o755)
            with (
                patch.dict(os.environ, env_no_dt, clear=True),
                patch("handcrafted.adapters.doctree_cli.shutil.which", return_value=None),
                patch("handcrafted.paths.DEFAULT_ROOT", fake_root),
            ):
                self.assertEqual(doctree_cli.doctree_bin(), str(fake_dt))

            # 비실행 파일은 건너뜀 (L83 and -> or 살상)
            fake_dt.chmod(0o644)
            with (
                patch.dict(os.environ, env_no_dt, clear=True),
                patch("handcrafted.adapters.doctree_cli.shutil.which", return_value=None),
                patch("handcrafted.paths.DEFAULT_ROOT", fake_root),
            ):
                self.assertIsNone(doctree_cli.doctree_bin())

            fake_dt.unlink()
            with (
                patch.dict(os.environ, env_no_dt, clear=True),
                patch("handcrafted.adapters.doctree_cli.shutil.which", return_value=None),
                patch("handcrafted.paths.DEFAULT_ROOT", fake_root),
            ):
                self.assertIsNone(doctree_cli.doctree_bin())

        # call_doctree: missing bin, ok, fail, timeout, OSError
        with patch("handcrafted.adapters.doctree_cli.doctree_bin", return_value=None):
            res_none = doctree_cli.call_doctree("--help")
        self.assertFalse(res_none.ok)
        self.assertIn("찾을 수 없습니다", res_none.output)

        with (
            patch("handcrafted.adapters.doctree_cli.doctree_bin", return_value="/bin/dt"),
            patch("handcrafted.adapters.doctree_cli.subprocess.run", return_value=subprocess.CompletedProcess([], 0, "ok ", "err")),
        ):
            res_ok = doctree_cli.call_doctree("check")
        self.assertTrue(res_ok.ok)
        self.assertEqual(res_ok.output, "ok err")

        with (
            patch("handcrafted.adapters.doctree_cli.doctree_bin", return_value="/bin/dt"),
            patch("handcrafted.adapters.doctree_cli.subprocess.run", side_effect=subprocess.TimeoutExpired("dt", 60)),
        ):
            res_to = doctree_cli.call_doctree("check")
        self.assertFalse(res_to.ok)
        self.assertIn("시간 초과", res_to.output)

        with (
            patch("handcrafted.adapters.doctree_cli.doctree_bin", return_value="/bin/dt"),
            patch("handcrafted.adapters.doctree_cli.subprocess.run", side_effect=OSError("no exec")),
        ):
            res_os = doctree_cli.call_doctree("check")
        self.assertFalse(res_os.ok)
        self.assertIn("실행 실패", res_os.output)

        # practice_backfill: already ok vs fill+recheck
        target = Path("/tmp/p")
        with patch("handcrafted.adapters.doctree_cli.practice_check", return_value=doctree_cli.DoctreeResult(True, "ok")):
            bf_ok = doctree_cli.practice_backfill(target)
        self.assertTrue(bf_ok.ok)
        self.assertIn("이미 4대 표준", bf_ok.output)

        with (
            patch(
                "handcrafted.adapters.doctree_cli.practice_check",
                side_effect=[doctree_cli.DoctreeResult(False, "miss"), doctree_cli.DoctreeResult(True, "rechecked")],
            ),
            patch("handcrafted.adapters.doctree_cli.call_doctree", return_value=doctree_cli.DoctreeResult(True, "filled")),
        ):
            bf_run = doctree_cli.practice_backfill(target)
        self.assertTrue(bf_run.ok)
        self.assertEqual(bf_run.output, "filled\nrechecked")

    def test_local_snippet_security_guards_and_command_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prac = root / "practice" / "book"
            prac.mkdir(parents=True)
            tips = root / "tips"
            tips.mkdir()

            good_py = prac / "main.py"
            good_py.write_text("# @snippet alpha\nx = 1\n", encoding="utf-8")
            good_md = tips / "guide.md"
            good_md.write_text("tip @snippet beta\n", encoding="utf-8")

            # CWE-59 심링크, 비-.py/.md(.txt), 디렉터리, cases/, .hidden/, .skeleton/, __pycache__/ 모두 스킵
            (prac / "sym.py").symlink_to(good_py)
            (prac / "note.txt").write_text("@snippet txt_skip\n", encoding="utf-8")
            (prac / "subdir.py").mkdir()
            for skip_dir in ("cases", ".hidden", ".skeleton", "__pycache__"):
                d = prac / skip_dir
                d.mkdir()
                (d / "skip.py").write_text("@snippet skipped\n", encoding="utf-8")

            matches = list(doctree_cli.iter_local_snippet_matches(root, "@snippet"))
            rel_paths = [str(m[0]) for m in matches]
            self.assertEqual(rel_paths, ["practice/book/main.py", "tips/guide.md"])
            self.assertEqual(matches[0][1], 1)
            self.assertIn("alpha", matches[0][2])

            # invoke_doctree_snippet: None / explicit path / implicit path / OSError
            with patch("handcrafted.adapters.doctree_cli.doctree_bin", return_value=None):
                self.assertIsNone(doctree_cli.invoke_doctree_snippet(root, ["--list"], has_explicit_path=False))

            with (
                patch("handcrafted.adapters.doctree_cli.doctree_bin", return_value="/bin/dt"),
                patch("handcrafted.adapters.doctree_cli.subprocess.call", return_value=0) as mock_call,
            ):
                self.assertEqual(doctree_cli.invoke_doctree_snippet(root, ["--list"], has_explicit_path=False), 0)
                self.assertIn("--path", mock_call.call_args[0][0])
                self.assertEqual(doctree_cli.invoke_doctree_snippet(root, ["--path", "/x"], has_explicit_path=True), 0)
                self.assertEqual(mock_call.call_args[0][0], ["/bin/dt", "snippet", "--path", "/x"])

            with (
                patch("handcrafted.adapters.doctree_cli.doctree_bin", return_value="/bin/dt"),
                patch("handcrafted.adapters.doctree_cli.subprocess.call", side_effect=OSError),
            ):
                self.assertIsNone(doctree_cli.invoke_doctree_snippet(root, [], has_explicit_path=False))

            # execute_snippet_command 모든 분기 + returncode == 0 검증
            res_help = doctree_cli.execute_snippet_command(root, ["--help"])
            self.assertEqual((res_help.returncode, res_help.wants_help), (0, True))
            res_h = doctree_cli.execute_snippet_command(root, ["-h"])
            self.assertEqual((res_h.returncode, res_h.wants_help), (0, True))
            res_ver = doctree_cli.execute_snippet_command(root, ["--version"])
            self.assertEqual((res_ver.returncode, res_ver.wants_version), (0, True))
            res_unk = doctree_cli.execute_snippet_command(root, ["--list", "--unknown"])
            self.assertEqual(res_unk.returncode, 2)
            self.assertIn("--unknown", res_unk.error_message)

            # value flag 다음 토큰은 값으로 건너뛰므로 -val 허용, 그 바로 뒤 미지정 옵션은 검출 (L169 += 2 -> += 3 살상)
            self.assertIsNone(doctree_cli._find_unknown_snippet_option(["--verify", "-sym", "--list"]))
            self.assertEqual(doctree_cli._find_unknown_snippet_option(["--verify", "sym", "--bad"]), "--bad")
            self.assertEqual(doctree_cli._find_unknown_snippet_option(["--verify=ok", "--bad=1"]), "--bad=1")

            # has_explicit_path 전달 검증 (L212)
            with patch("handcrafted.adapters.doctree_cli.invoke_doctree_snippet", return_value=7) as mock_inv:
                self.assertEqual(doctree_cli.execute_snippet_command(root, ["--list"]).returncode, 7)
                self.assertFalse(mock_inv.call_args.kwargs["has_explicit_path"])
                self.assertEqual(doctree_cli.execute_snippet_command(root, ["--path", "/x"]).returncode, 7)
                self.assertTrue(mock_inv.call_args.kwargs["has_explicit_path"])
                self.assertEqual(doctree_cli.execute_snippet_command(root, ["--path=/x"]).returncode, 7)
                self.assertTrue(mock_inv.call_args.kwargs["has_explicit_path"])

            # _parse_fallback_query 반환 튜플 정확 검증 (L181, L183, L189, L192, L195 살상)
            self.assertEqual(doctree_cli._parse_fallback_query([]), ("@snippet", 0, ""))
            self.assertEqual(doctree_cli._parse_fallback_query(["--"]), ("@snippet", 0, ""))
            self.assertEqual(doctree_cli._parse_fallback_query(["--", "alpha"]), ("alpha", 0, ""))
            self.assertEqual(doctree_cli._parse_fallback_query(["alpha"]), ("alpha", 0, ""))
            self.assertEqual(doctree_cli._parse_fallback_query(["--path=/tmp"])[1], 1)
            self.assertEqual(doctree_cli._parse_fallback_query([""])[1], 2)

            with patch("handcrafted.adapters.doctree_cli.invoke_doctree_snippet", return_value=None):
                res_q = doctree_cli.execute_snippet_command(root, ["alpha"])
                self.assertEqual(res_q.returncode, 0)
                self.assertEqual(len(res_q.matches), 1)
                res_def = doctree_cli.execute_snippet_command(root, [])
                self.assertEqual(res_def.returncode, 0)
                self.assertEqual(len(res_def.matches), 2)

                res_dash_empty = doctree_cli.execute_snippet_command(root, ["--"])
                self.assertEqual(res_dash_empty.returncode, 0)
                self.assertEqual(len(res_dash_empty.matches), 2)

                res_dash_nl = doctree_cli.execute_snippet_command(root, ["--", "a\nb"])
                self.assertEqual(res_dash_nl.returncode, 2)
                self.assertIn("개행", res_dash_nl.error_message)

                res_dash_multi = doctree_cli.execute_snippet_command(root, ["--", "a", "b"])
                self.assertEqual(res_dash_multi.returncode, 2)

                res_dash_ok = doctree_cli.execute_snippet_command(root, ["--", "alpha"])
                self.assertEqual(res_dash_ok.returncode, 0)
                self.assertEqual(len(res_dash_ok.matches), 1)

                res_dt_only = doctree_cli.execute_snippet_command(root, ["--list"])
                self.assertEqual(res_dt_only.returncode, 1)
                self.assertIn("--list", res_dt_only.error_message)

                res_nl = doctree_cli.execute_snippet_command(root, ["bad\nquery"])
                self.assertEqual(res_nl.returncode, 2)

                res_two = doctree_cli.execute_snippet_command(root, ["a", "b"])
                self.assertEqual(res_two.returncode, 2)

                # _parse_fallback_query 하이픈 직접 입력 분기
                self.assertEqual(doctree_cli._parse_fallback_query(["-x"])[1], 2)


class TextNormMutationTests(unittest.TestCase):
    """handcrafted.domain.text_norm 변이 살상 테스트."""

    def test_nfc_casefold_adp_r_and_strip_code_line_numbers(self) -> None:
        decomposed = unicodedata.normalize("NFD", "파이썬")
        self.assertEqual(text_norm.normalize_nfc(decomposed), "파이썬")
        self.assertEqual(text_norm.casefold_nfc(decomposed + "ABC"), "파이썬abc")

        self.assertTrue(text_norm.is_adp_r_code_page("ADP-실기", "x <- c(1, 2, 3)"))
        self.assertFalse(text_norm.is_adp_r_code_page("Python-기초", "x <- c(1, 2, 3)"))
        self.assertFalse(text_norm.is_adp_r_code_page("ADP-실기", "   \n  "))
        self.assertFalse(text_norm.is_adp_r_code_page("ADP-실기", "print('hello')"))

        # 부정 파티션: 숫자 리터럴 보존 (_has_space_numbered_block False 경로 전수)
        self.assertFalse(text_norm._has_space_numbered_block(["1 x = 1"]))  # 1줄 < 2 -> False (L68/L71 2->1 살상)
        self.assertEqual(text_norm.strip_code_line_numbers("100 == 100"), "100 == 100")
        self.assertEqual(text_norm.strip_code_line_numbers("1 + 2"), "1 + 2")
        self.assertEqual(text_norm.strip_code_line_numbers("2 + 3\n4 + 5"), "2 + 3\n4 + 5")
        # 1행은 '1 x'로 시작하지만 전체 5줄 중 2줄(40% < 70%)만 숫자 시작 -> False
        low_ratio = "1 a = 1\nb = 2\nc = 3\nd = 4\n5 e = 5"
        self.assertEqual(text_norm.strip_code_line_numbers(low_ratio), low_ratio)

        # 정확 경계: 2줄(100% >= max(2, 1)) 및 3줄 중 2줄(int(3*0.7)==2) -> True
        two_lines = "1 x = 1\n2 y = 2"
        self.assertEqual(text_norm.strip_code_line_numbers(two_lines), "x = 1\ny = 2")
        three_two = "01 x = 1\n2 y = 2\nz = 3"
        self.assertEqual(text_norm.strip_code_line_numbers(three_two), "x = 1\ny = 2\nz = 3")
        # 10줄 중 7줄(int(10*0.7)==7) -> True, 10줄 중 6줄 -> False
        ten_seven = "\n".join([f"{i} a = {i}" for i in range(1, 8)] + ["b = 1", "c = 2", "d = 3"])
        self.assertTrue(text_norm._has_space_numbered_block(ten_seven.splitlines()))
        ten_six = "\n".join([f"{i} a = {i}" for i in range(1, 7)] + ["b = 1", "c = 2", "d = 3", "e = 4"])
        self.assertFalse(text_norm._has_space_numbered_block(ten_six.splitlines()))

        # 콜론 번호, 키워드 번호, 원문자 콜아웃 제거
        self.assertEqual(text_norm.strip_code_line_numbers("1: x = 1  ❶\n2: y = 2"), "x = 1\ny = 2")
        self.assertEqual(text_norm.strip_code_line_numbers("10 def f():\n    return 1  ❷"), "def f():\n    return 1")


class CliAndScriptsMutationTests(unittest.TestCase):
    """handcrafted.cli.* 및 scripts/{ocr,audit_and_verify_all,snippets}.py 변이 살상 테스트."""

    def test_cli_init_dispatch_and_zero_operand_delimiter(self) -> None:
        self.assertEqual(cli._normalize_zero_operand_delimiter(["books", "--"]), ["books"])
        self.assertEqual(cli._normalize_zero_operand_delimiter(["books"]), ["books"])
        self.assertEqual(cli._normalize_zero_operand_delimiter(["run", "--"]), ["run", "--"])
        self.assertEqual(cli._normalize_zero_operand_delimiter(["books", "--", "--"]), ["books", "--", "--"])
        self.assertEqual(cli._normalize_zero_operand_delimiter(["books", "--help"]), ["books", "--help"])

        self.assertTrue(callable(cli.cmd_books))
        self.assertTrue(callable(cli.handle_books))
        self.assertIn("handle_books", dir(cli))
        with self.assertRaises(AttributeError):
            _ = cli.nonexistent_attr_xyz

        # main(argv=None) sys.argv[1:] 슬라이싱 및 비영 종료코드 전파
        with (
            patch.object(sys, "argv", ["hc", "help"]),
            patch("handcrafted.cli._dispatch_cli", return_value=5) as mock_disp,
        ):
            self.assertEqual(cli.main(None), 5)
            mock_disp.assert_called_once_with(["help"])

        # _dispatch_cli 비영 종료코드 전파 및 미분류 예외 재발생
        fake_parser = MagicMock()
        fake_parser.parse_args.return_value = argparse.Namespace(root=None, func=lambda _l, _a: 4)
        with patch("handcrafted.cli.build_parser", return_value=fake_parser):
            self.assertEqual(cli._dispatch_cli(["books"]), 4)

        fake_parser.parse_args.return_value = argparse.Namespace(root=None, func=lambda _l, _a: (_ for _ in ()).throw(RuntimeError("unclassified")))
        with (
            patch("handcrafted.cli.build_parser", return_value=fake_parser),
            patch("handcrafted.cli.classify_cli_error", return_value=None),
        ):
            with self.assertRaises(RuntimeError):
                cli._dispatch_cli(["books"])

        fake_parser.parse_args.return_value = argparse.Namespace(root=None, func=lambda _l, _a: (_ for _ in ()).throw(BrokenPipeError()))
        with patch("handcrafted.cli.build_parser", return_value=fake_parser):
            with self.assertRaises(BrokenPipeError):
                cli._dispatch_cli(["books"])

        fake_parser.parse_args.return_value = argparse.Namespace(root=None, func=lambda _l, _a: (_ for _ in ()).throw(KeyboardInterrupt()))
        err = io.StringIO()
        with patch("handcrafted.cli.build_parser", return_value=fake_parser), contextlib.redirect_stderr(err):
            self.assertEqual(cli._dispatch_cli(["books"]), 130)

        fake_parser.parse_args.return_value = argparse.Namespace(root=None, func=lambda _l, _a: (_ for _ in ()).throw(ValueError("bad")))
        err2 = io.StringIO()
        with patch("handcrafted.cli.build_parser", return_value=fake_parser), contextlib.redirect_stderr(err2):
            self.assertEqual(cli._dispatch_cli(["books"]), 2)
        self.assertIn("bad", err2.getvalue())

    def test_snippets_cmds_argv_builder_and_cli_runner(self) -> None:
        ns_flags = argparse.Namespace(
            list=True,
            status=False,
            export=True,
            export_blog=False,
            include_unverified=True,
            path="/p",
            verify="sym",
            reviewer=None,
            export_path=None,
            export_blog_dir="/blog",
            snippet_args=["-v", "extra"],
        )
        built = snippets_cmds.build_snippet_argv_from_namespace(ns_flags)
        self.assertEqual(
            built,
            ["--list", "--export", "--include-unverified", "--path", "/p", "--verify", "sym", "--export-blog-dir", "/blog", "--", "-v", "extra"],
        )

        ns_pos = argparse.Namespace(list=False, snippet_args=["normal_query"])
        self.assertEqual(snippets_cmds.build_snippet_argv_from_namespace(ns_pos), ["normal_query"])

        root = Path("/tmp/demo")
        out_h = io.StringIO()
        with (
            patch("handcrafted.cli.snippets_cmds.doctree_cli.execute_snippet_command", return_value=doctree_cli.SnippetExecutionResult(0, wants_help=True)),
            contextlib.redirect_stdout(out_h),
        ):
            self.assertEqual(snippets_cmds.run_snippets_cli(root, ["--help"]), 0)
        self.assertIn("usage: hc snippets", out_h.getvalue())

        out_v = io.StringIO()
        with (
            patch("handcrafted.cli.snippets_cmds.doctree_cli.execute_snippet_command", return_value=doctree_cli.SnippetExecutionResult(0, wants_version=True)),
            contextlib.redirect_stdout(out_v),
        ):
            self.assertEqual(snippets_cmds.run_snippets_cli(root, ["--version"]), 0)
        self.assertIn("hc ", out_v.getvalue())

        err2 = io.StringIO()
        with (
            patch("handcrafted.cli.snippets_cmds.doctree_cli.execute_snippet_command", return_value=doctree_cli.SnippetExecutionResult(2, error_message="bad opt")),
            contextlib.redirect_stderr(err2),
        ):
            self.assertEqual(snippets_cmds.run_snippets_cli(root, ["--bad"]), 2)
        self.assertIn("bad opt", err2.getvalue())
        self.assertIn("usage: hc snippets", err2.getvalue())

        err1 = io.StringIO()
        with (
            patch("handcrafted.cli.snippets_cmds.doctree_cli.execute_snippet_command", return_value=doctree_cli.SnippetExecutionResult(1, error_message="no dt")),
            contextlib.redirect_stderr(err1),
        ):
            self.assertEqual(snippets_cmds.run_snippets_cli(root, ["--list"]), 1)
        self.assertIn("no dt", err1.getvalue())
        self.assertNotIn("usage: hc snippets", err1.getvalue())

        out_m = io.StringIO()
        with (
            patch(
                "handcrafted.cli.snippets_cmds.doctree_cli.execute_snippet_command",
                return_value=doctree_cli.SnippetExecutionResult(0, matches=((Path("a.py"), 3, "line3"),)),
            ),
            contextlib.redirect_stdout(out_m),
        ):
            self.assertEqual(snippets_cmds.run_snippets_cli(root, ["line3"]), 0)
        self.assertEqual(out_m.getvalue().strip(), "a.py:3:line3")

    def test_docs_cmds_all_branches(self) -> None:
        layout = Layout(Path("/tmp"))
        topics = [f"topic_{i}" for i in range(45)]
        out_list = io.StringIO()
        with patch("handcrafted.cli.docs_cmds.docs.list_topics", return_value=topics), contextlib.redirect_stdout(out_list):
            rc = docs_cmds.handle_doc(layout, argparse.Namespace(list="json", name=None))
        self.assertEqual(rc, 0)
        lines = out_list.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 41)  # header + 40 items
        self.assertIn("  • topic_0", lines[1])
        self.assertNotIn("topic_40", out_list.getvalue())

        out_empty = io.StringIO()
        with patch("handcrafted.cli.docs_cmds.docs.list_topics", return_value=[]), contextlib.redirect_stdout(out_empty):
            rc_e = docs_cmds.handle_doc(layout, argparse.Namespace(list="none", name=None))
        self.assertEqual(rc_e, 0)
        self.assertEqual(len(out_empty.getvalue().strip().splitlines()), 1)

        err_miss = io.StringIO()
        with contextlib.redirect_stderr(err_miss):
            self.assertEqual(docs_cmds.handle_doc(layout, argparse.Namespace(list=None, name=None)), 2)

        out_doc = io.StringIO()
        with patch("handcrafted.cli.docs_cmds.docs.doc_topic", return_value="DOC_BODY"), contextlib.redirect_stdout(out_doc):
            self.assertEqual(docs_cmds.handle_doc(layout, argparse.Namespace(list=None, name="json")), 0)
        self.assertIn("DOC_BODY", out_doc.getvalue())

        err_lk = io.StringIO()
        with patch("handcrafted.cli.docs_cmds.docs.doc_topic", side_effect=LookupError("missing")), contextlib.redirect_stderr(err_lk):
            self.assertEqual(docs_cmds.handle_doc(layout, argparse.Namespace(list=None, name="bad")), 1)
        self.assertIn("missing", err_lk.getvalue())

        out_h = io.StringIO()
        with contextlib.redirect_stdout(out_h):
            self.assertEqual(docs_cmds.handle_help(layout, argparse.Namespace()), 0)
        self.assertIn("handcrafted-python", out_h.getvalue())

        self.assertIs(docs_cmds.cmd_doc, docs_cmds.handle_doc)
        self.assertIn("cmd_doc", dir(docs_cmds))
        with self.assertRaises(AttributeError):
            _ = docs_cmds.no_such_attr

    def test_catalog_cmds_all_branches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            (root / "practice").mkdir()

            # handle_books: 빈 경우
            out0 = io.StringIO()
            with (
                patch("handcrafted.cli.catalog_cmds.discover_books", return_value=[]),
                patch("handcrafted.cli.catalog_cmds.contents_book_dirs", return_value=[]),
                patch("handcrafted.cli.catalog_cmds.loose_pdfs", return_value=[]),
                contextlib.redirect_stdout(out0),
            ):
                self.assertEqual(catalog_cmds.handle_books(layout, argparse.Namespace()), 0)
            self.assertIn("(도서 없음)", out0.getvalue())

            # handle_books: 도서 + pending + loose pdf + 검증 오류
            b = MagicMock()
            b.rel = PurePosixPath("b1")
            b.citation = "Cite"
            b.pdfs = [root / "a.pdf"]
            b.practice_dir = root / "practice" / "b1"
            b.practice_dir.mkdir()
            b.load.return_value = types.SimpleNamespace(items=[1], issues=["err1"])
            out1 = io.StringIO()
            with (
                patch("handcrafted.cli.catalog_cmds.discover_books", return_value=[b]),
                patch("handcrafted.cli.catalog_cmds.contents_book_dirs", return_value=[PurePosixPath("b1"), PurePosixPath("b_pending")]),
                patch("handcrafted.cli.catalog_cmds.loose_pdfs", return_value=[root / "contents" / "loose.pdf"]),
                contextlib.redirect_stdout(out1),
            ):
                self.assertEqual(catalog_cmds.handle_books(layout, argparse.Namespace()), 0)
            txt = out1.getvalue()
            self.assertIn("PDF ✓", txt)
            self.assertIn("practice ✓", txt)
            self.assertIn("검증 오류 1건", txt)
            self.assertIn("b_pending", txt)
            self.assertIn("loose.pdf", txt)
            self.assertNotIn("(도서 없음)", txt)

            # handle_new: page만 있고 line 없음 -> 2; 정상 book + item 생성 -> validate 반환
            err_n = io.StringIO()
            with contextlib.redirect_stderr(err_n):
                self.assertEqual(
                    catalog_cmds.handle_new(layout, argparse.Namespace(book="b", page=1, line=None)),
                    2,
                )

            out_n = io.StringIO()
            with (
                patch("handcrafted.cli.catalog_cmds.book_rel_from_arg", return_value=PurePosixPath("b")),
                patch("handcrafted.cli.catalog_cmds.create_book", return_value=(root / "content_data" / "b", [root / "a"])),
                patch("handcrafted.cli.catalog_cmds.create_item", return_value=(root / "d.txt", root / "s.py")) as mock_ci,
                patch("handcrafted.cli.catalog_cmds.run_validate_books", return_value=0),
                contextlib.redirect_stdout(out_n),
            ):
                ns_new = argparse.Namespace(
                    book="b", page=2, line=3, num="01", section_dir="01", section_title="1장",
                    title="T", author="A", publisher="P", track="py",
                )
                self.assertEqual(catalog_cmds.handle_new(layout, ns_new), 0)
            mock_ci.assert_called_once()
            self.assertIn("데이터:", out_n.getvalue())

            # handle_locate: --tree ALL / --tree sub / no target(2) / path match / search match / json / not found(1)
            out_t = io.StringIO()
            with patch("handcrafted.cli.catalog_cmds.locate_mod.tree", return_value="TREE") as mock_tr, contextlib.redirect_stdout(out_t):
                self.assertEqual(catalog_cmds.handle_locate(layout, argparse.Namespace(tree="ALL", target=None, json=False)), 0)
                mock_tr.assert_called_with(layout, None)
                self.assertEqual(catalog_cmds.handle_locate(layout, argparse.Namespace(tree="b1", target=None, json=False)), 0)
                mock_tr.assert_called_with(layout, "b1")

            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(catalog_cmds.handle_locate(layout, argparse.Namespace(tree=None, target=None, json=False)), 2)

            hit = MagicMock()
            hit.as_dict.return_value = {"id": 1}
            hit.card.return_value = "CARD_1"
            target_dir = (layout.practice / "b1").resolve()
            out_j = io.StringIO()
            with (
                patch.object(Layout, "practice_target", return_value=target_dir),
                patch("handcrafted.cli.catalog_cmds.locate_mod.locate_path", return_value=hit),
                contextlib.redirect_stdout(out_j),
            ):
                self.assertEqual(catalog_cmds.handle_locate(layout, argparse.Namespace(tree=None, target="b1", json=True)), 0)
            self.assertEqual(json.loads(out_j.getvalue()), [{"id": 1}])

            out_c = io.StringIO()
            with (
                patch.object(Layout, "practice_target", side_effect=FileNotFoundError),
                patch("handcrafted.cli.catalog_cmds.locate_mod.search", return_value=[hit]),
                contextlib.redirect_stdout(out_c),
            ):
                self.assertEqual(catalog_cmds.handle_locate(layout, argparse.Namespace(tree=None, target="kw", json=False)), 0)
            self.assertIn("CARD_1", out_c.getvalue())

            out_nf = io.StringIO()
            err_nf = io.StringIO()
            with (
                patch.object(Layout, "practice_target", side_effect=ValueError),
                patch("handcrafted.cli.catalog_cmds.locate_mod.search", return_value=[]),
                contextlib.redirect_stdout(out_nf),
                contextlib.redirect_stderr(err_nf),
            ):
                self.assertEqual(catalog_cmds.handle_locate(layout, argparse.Namespace(tree=None, target="miss", json=True)), 1)
            self.assertEqual(out_nf.getvalue().strip(), "[]")
            self.assertIn("일치하는", err_nf.getvalue())

            with patch("handcrafted.cli.catalog_cmds.run_extlibs_sync", return_value=0):
                self.assertEqual(catalog_cmds.handle_extlibs(layout, argparse.Namespace()), 0)

            self.assertIs(catalog_cmds.cmd_books, catalog_cmds.handle_books)
            self.assertIn("cmd_books", dir(catalog_cmds))
            with self.assertRaises(AttributeError):
                _ = catalog_cmds.no_such_attr

    def test_pipeline_cmds_all_branches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            out_dir = root / "ocr_out"
            out_dir.mkdir()

            # handle_ocr
            out = io.StringIO()
            with (
                patch("handcrafted.cli.pipeline_cmds.ingest.resolve_book_pdf", return_value=(PurePosixPath("b"), root / "b.pdf")),
                patch("handcrafted.cli.pipeline_cmds.ingest.ocr_book", return_value=out_dir),
                patch("handcrafted.cli.pipeline_cmds.ingest.list_ocr_page_files", return_value=[out_dir / "p1.ocr.txt"]),
                contextlib.redirect_stdout(out),
            ):
                rc = pipeline_cmds.handle_ocr(layout, argparse.Namespace(book="b", start=1, end=2, force=False))
            self.assertEqual(rc, 0)
            self.assertIn("1개 페이지", out.getvalue())

            # handle_ocr_extract ok & OcrError
            ns_ext = argparse.Namespace(book="b", start=1, end=2, mode="ocr", force=False, scale=2.5, workers=2)
            with (
                patch("handcrafted.cli.pipeline_cmds.ingest.ocr_book", return_value=out_dir),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(pipeline_cmds.handle_ocr_extract(layout, ns_ext), 0)
            with (
                patch("handcrafted.cli.pipeline_cmds.ingest.ocr_book", side_effect=pipeline_cmds.ingest.OcrError("fail")),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(pipeline_cmds.handle_ocr_extract(layout, ns_ext), 1)

            # handle_ocr_search empty / hits / error
            ns_srch = argparse.Namespace(book="b", keyword="def", case_sensitive=False, context=2)
            out_s0 = io.StringIO()
            with patch("handcrafted.cli.pipeline_cmds.ingest.search_ocr", return_value=[]), contextlib.redirect_stdout(out_s0):
                self.assertEqual(pipeline_cmds.handle_ocr_search(layout, ns_srch), 0)
            self.assertIn("없습니다", out_s0.getvalue())

            hit = types.SimpleNamespace(page=3, line=7, card=lambda: "HIT_CARD")
            out_s1 = io.StringIO()
            with patch("handcrafted.cli.pipeline_cmds.ingest.search_ocr", return_value=[hit]), contextlib.redirect_stdout(out_s1):
                self.assertEqual(pipeline_cmds.handle_ocr_search(layout, ns_srch), 0)
            self.assertIn("HIT_CARD", out_s1.getvalue())
            self.assertIn("3 7", out_s1.getvalue())

            with (
                patch("handcrafted.cli.pipeline_cmds.ingest.search_ocr", side_effect=ValueError("bad")),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(pipeline_cmds.handle_ocr_search(layout, ns_srch), 1)

            # handle_ocr_status error / empty / populated (has_toc True/False, pages >0 / 0)
            ns_st = argparse.Namespace(book=None)
            with (
                patch("handcrafted.cli.pipeline_cmds.ingest.ocr_status", side_effect=pipeline_cmds.ingest.OcrError("err")),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(pipeline_cmds.handle_ocr_status(layout, ns_st), 1)

            out_st0 = io.StringIO()
            with patch("handcrafted.cli.pipeline_cmds.ingest.ocr_status", return_value=[]), contextlib.redirect_stdout(out_st0):
                self.assertEqual(pipeline_cmds.handle_ocr_status(layout, ns_st), 0)
            self.assertIn("PDF가 없습니다", out_st0.getvalue())

            st_items = [
                types.SimpleNamespace(book_rel="b1", pdf_name="b1.pdf", extracted_pages=5, has_toc=True, ocr_dir=out_dir),
                types.SimpleNamespace(book_rel="b2", pdf_name="b2.pdf", extracted_pages=0, has_toc=False, ocr_dir=out_dir),
            ]
            out_st1 = io.StringIO()
            with patch("handcrafted.cli.pipeline_cmds.ingest.ocr_status", return_value=st_items), contextlib.redirect_stdout(out_st1):
                self.assertEqual(pipeline_cmds.handle_ocr_status(layout, ns_st), 0)
            self.assertIn("| 5p | ✓ |", out_st1.getvalue())
            self.assertIn("| - | - |", out_st1.getvalue())

            # handle_ocr_export ok (out set & None) & error
            out_ex = io.StringIO()
            with (
                patch("handcrafted.cli.pipeline_cmds.ingest.export_markdown", return_value=root / "exp.md") as mock_exp,
                contextlib.redirect_stdout(out_ex),
            ):
                self.assertEqual(pipeline_cmds.handle_ocr_export(layout, argparse.Namespace(book="b", out=str(root / "exp.md"))), 0)
                self.assertEqual(mock_exp.call_args[0][2], root / "exp.md")
                self.assertEqual(pipeline_cmds.handle_ocr_export(layout, argparse.Namespace(book="b", out=None)), 0)
                self.assertIsNone(mock_exp.call_args[0][2])

            with (
                patch("handcrafted.cli.pipeline_cmds.ingest.export_markdown", side_effect=OSError("disk")),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(pipeline_cmds.handle_ocr_export(layout, argparse.Namespace(book="b", out=None)), 1)

            # handle_ocr_toc missing / ok / decode error (contents/ 경계 내부)
            toc_dir = layout.contents / "b" / ".ocr" / "b"
            toc_dir.mkdir(parents=True)
            with (
                patch("handcrafted.cli.pipeline_cmds.ingest.resolve_book_pdf", return_value=(PurePosixPath("b"), layout.contents / "b" / "b.pdf")),
                patch("handcrafted.cli.pipeline_cmds.ingest.ocr_output_dir", return_value=toc_dir),
            ):
                err_toc = io.StringIO()
                with contextlib.redirect_stderr(err_toc):
                    self.assertEqual(pipeline_cmds.handle_ocr_toc(layout, argparse.Namespace(book="b")), 1)
                self.assertIn("목차(TOC)", err_toc.getvalue())

                (toc_dir / "TOC.md").write_text("# TOC\n", encoding="utf-8")
                out_toc = io.StringIO()
                with contextlib.redirect_stdout(out_toc):
                    self.assertEqual(pipeline_cmds.handle_ocr_toc(layout, argparse.Namespace(book="b")), 0)
                self.assertIn("# TOC", out_toc.getvalue())

                (toc_dir / "TOC.md").write_bytes(b"\xff\xfe")
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(pipeline_cmds.handle_ocr_toc(layout, argparse.Namespace(book="b")), 1)

            # handle_vlm & handle_parse
            ns_vlm = argparse.Namespace(book="b", start=1, end=2, method="A", provider="gemini", model="m", no_self_correct=True, force=False)
            with patch("handcrafted.vlm_pipeline.transcribe_book_pages", return_value=3) as mock_vlm:
                self.assertEqual(pipeline_cmds.handle_vlm(layout, ns_vlm), 3)
                mock_vlm.assert_called_once()

            ns_parse = argparse.Namespace(book="b", start=0, end=0, generate=True, force=False, exec_capture=True)
            out_p = io.StringIO()
            with (
                patch("handcrafted.structurer.build_content_data_from_pages", return_value=(2, 5)) as mock_parse,
                contextlib.redirect_stdout(out_p),
            ):
                self.assertEqual(pipeline_cmds.handle_parse(layout, ns_parse), 0)
                self.assertEqual(mock_parse.call_args.kwargs["start"], 1)
                self.assertEqual(mock_parse.call_args.kwargs["end"], 0)
            self.assertIn("실습 패키지", out_p.getvalue())

            self.assertIs(pipeline_cmds.cmd_vlm, pipeline_cmds.handle_vlm)
            self.assertIn("cmd_vlm", dir(pipeline_cmds))
            with self.assertRaises(AttributeError):
                _ = pipeline_cmds.no_such_attr

    def test_top_level_scripts_ocr_audit_and_snippets(self) -> None:
        # ocr.py: __getattr__, __dir__, --context default=2, 비영 종료코드 전파(L104, L168 or 0 -> and 0 살상), sys.argv[1:]
        self.assertIs(ocr_script.cmd_status, pipeline_cmds.handle_ocr_status)
        self.assertIn("cmd_status", dir(ocr_script))
        with self.assertRaises(AttributeError):
            _ = ocr_script.nonexistent_xyz

        parsed_search = ocr_script.build_parser().parse_args(["search", "mybook", "mykw"])
        self.assertEqual(parsed_search.context, 2)
        parsed_extract = ocr_script.build_parser().parse_args(["extract", "mybook"])
        self.assertEqual(parsed_extract.scale, 2.5)

        with patch("handcrafted.cli.pipeline_cmds.handle_ocr_status", return_value=0):
            self.assertEqual(ocr_script.main(["status"]), 0)
        with patch("handcrafted.cli.pipeline_cmds.handle_ocr_status", return_value=2):
            self.assertEqual(ocr_script.main(["status"]), 2)
        with patch("handcrafted.cli.pipeline_cmds.handle_ocr_status", return_value=1):
            with patch.object(sys, "argv", ["ocr.py", "status"]):
                self.assertEqual(ocr_script.main(None), 1)
        with patch("handcrafted.cli.pipeline_cmds.handle_ocr_status", side_effect=BrokenPipeError):
            with self.assertRaises(BrokenPipeError):
                ocr_script._dispatch_ocr(["status"])
        with (
            patch("handcrafted.cli.pipeline_cmds.handle_ocr_status", side_effect=RuntimeError("unclassified")),
            patch("ocr.classify_cli_error", return_value=None),
        ):
            with self.assertRaises(RuntimeError):
                ocr_script._dispatch_ocr(["status"])

        # audit_and_verify_all.py: sys.argv[1:] + --report 생략/포함 + `--` 경계 + 비영 반환
        seen_audit: list[list[str]] = []
        with patch.object(audit_and_verify_all, "hc_main", side_effect=lambda a: seen_audit.append(a) or 3):
            with patch.object(sys, "argv", ["audit_and_verify_all.py", "book1"]):
                self.assertEqual(audit_and_verify_all.main(None), 3)
            self.assertEqual(audit_and_verify_all.main(["--report", "book2"]), 3)
            self.assertEqual(audit_and_verify_all.main(["--", "--help"]), 3)
            self.assertEqual(audit_and_verify_all.main(["--help"]), 3)
        self.assertEqual(
            seen_audit,
            [
                ["audit", "--report", "book1"],
                ["audit", "--report", "book2"],
                ["audit", "--report", "--", "--help"],
                ["audit", "--help"],
            ],
        )

        # snippets.py: sys.argv[1:] + --root 선행 분리 + 비영 반환
        seen_snip: list[list[str]] = []
        with patch.object(snippets_script, "hc_main", side_effect=lambda a: seen_snip.append(a) or 4):
            with patch.object(sys, "argv", ["snippets.py", "--root", "/tmp/r", "--list"]):
                self.assertEqual(snippets_script.main(None), 4)
            self.assertEqual(snippets_script.main(["query"]), 4)
        self.assertEqual(
            seen_snip,
            [
                ["--root", "/tmp/r", "snippets", "--list"],
                ["snippets", "query"],
            ],
        )


class DomainValuesMutationTests(unittest.TestCase):
    """handcrafted.domain.values 직접 임포트 변이 살상 테스트 (CWE-22 · CWE-59 · CWE-94 · PEP 508)."""

    def test_book_rel_path_parsing_and_direct_init_guards(self) -> None:
        rel = domain_values.BookRelPath.parse("도서/하위")
        self.assertEqual(rel.path.as_posix(), "도서/하위")
        self.assertEqual(rel.name, "하위")
        self.assertEqual(rel.parts, ("도서", "하위"))
        self.assertEqual(domain_values.BookRelPath.parse(PurePosixPath("도서/하위/")).path.as_posix(), "도서/하위")
        self.assertEqual(
            domain_values.BookRelPath.parse(unicodedata.normalize("NFD", "파이썬")).name,
            unicodedata.normalize("NFC", "파이썬"),
        )
        self.assertEqual(domain_values.BookRelPath(PurePosixPath("도서", "하위")).parts, ("도서", "하위"))
        for bad in ("", "  ", "/", "/abs/path", " /etc/passwd", "a/../b", "a/./b", "a//b", "a/.hidden", "a\\b", "a\x00b", "book\n", "book\r"):
            with self.assertRaises(ValueError, msg=f"should reject {bad!r}"):
                domain_values.BookRelPath.parse(bad)
        for bad_path in (PurePosixPath(), PurePosixPath("/abs"), PurePosixPath(".."), PurePosixPath("a/.hidden"), PurePosixPath("a/b\\c")):
            with self.assertRaises(ValueError, msg=f"direct init should reject {bad_path!r}"):
                domain_values.BookRelPath(bad_path)

    def test_safe_practice_path_boundaries_symlinks_and_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            practice = proj / "practice"
            book = practice / "도서" / "01_ch"
            book.mkdir(parents=True)
            item_py = book / "main.py"
            item_py.write_text("x = 1\n", encoding="utf-8")
            outside = proj / "outside.txt"
            outside.write_text("secret\n", encoding="utf-8")

            sp = domain_values.SafePracticePath.resolve_within(proj, practice, "도서/01_ch/main.py")
            self.assertEqual(sp.resolved, item_py.resolve())
            self.assertEqual(sp.practice_root, practice.resolve())

            # 절대 경로(내부 존재 vs 내부 부재 vs 외부)
            self.assertEqual(domain_values.SafePracticePath.resolve_within(proj, practice, str(item_py)).resolved, item_py.resolve())
            with self.assertRaises(FileNotFoundError):
                domain_values.SafePracticePath.resolve_within(proj, practice, str(practice / "missing.py"))
            with self.assertRaises(ValueError):
                domain_values.SafePracticePath.resolve_within(proj, practice, str(outside))
            with self.assertRaises(ValueError):
                domain_values.SafePracticePath(resolved=outside, practice_root=practice)

            # 명시적 cwd 탐색 vs cwd=None 격리
            self.assertEqual(
                domain_values.SafePracticePath.resolve_within(proj, practice, "main.py", cwd=book).resolved,
                item_py.resolve(),
            )
            with self.assertRaises(FileNotFoundError):
                domain_values.SafePracticePath.resolve_within(proj, practice, "main.py", cwd=None)

            # NFD 입력 -> NFC 디스크 경로 해석 (macOS APFS samefile + NFC 2차 후보 경로 검증)
            nfd_rel = unicodedata.normalize("NFD", "도서/01_ch/main.py")
            nfd_resolved = domain_values.SafePracticePath.resolve_within(proj, practice, nfd_rel).resolved
            self.assertTrue(os.path.samefile(nfd_resolved, item_py))
            seen_candidates: list[str] = []
            orig_probe = domain_values._probe_practice_candidate

            def _miss_nfd(cand: Path, p_root: Path, res_p: Path, *, cwd: Path | None = None) -> tuple[Path | None, bool]:
                seen_candidates.append(str(cand))
                if str(cand) == nfd_rel:
                    return None, False
                return orig_probe(cand, p_root, res_p, cwd=cwd)

            with patch("handcrafted.domain.values._probe_practice_candidate", side_effect=_miss_nfd):
                sp_nfc = domain_values.SafePracticePath.resolve_within(proj, practice, nfd_rel)
            self.assertEqual(sp_nfc.resolved, item_py.resolve())
            self.assertEqual(len(seen_candidates), 2)

            # 심링크 탈출 · 상위 순회(..) · 무효 입력 거부
            esc_link = practice / "escape.py"
            esc_link.symlink_to(outside)
            with self.assertRaises(ValueError):
                domain_values.SafePracticePath.resolve_within(proj, practice, "escape.py")
            with self.assertRaises(ValueError):
                domain_values.SafePracticePath.resolve_within(proj, practice, "../outside.txt")
            for bad in ("", "   ", "a\x00b", "no_such_item", "outside.txt"):
                with self.assertRaises(FileNotFoundError):
                    domain_values.SafePracticePath.resolve_within(proj, practice, bad)

    def test_page_line_ref_and_package_requirement_security(self) -> None:
        ref = domain_values.PageLineRef(page=12, line=0)
        self.assertEqual(ref.filename("book"), "book_012_00.txt")
        self.assertEqual(ref.filename("book", extension="py"), "book_012_00.py")
        self.assertEqual(ref.filename("book", extension=".json"), "book_012_00.json")
        self.assertEqual(domain_values.PageLineRef.parse_filename("book_012_05.txt"), ("book", domain_values.PageLineRef(12, 5)))
        self.assertEqual(domain_values.PageLineRef.parse_filename("book_001_00.py"), ("book", domain_values.PageLineRef(1, 0)))
        self.assertIsNone(domain_values.PageLineRef.parse_filename("book_000_01.txt"))
        self.assertIsNone(domain_values.PageLineRef.parse_filename("invalid_name.md"))

        for bad_p, bad_l in ((0, 0), (-1, 0), (1, -1), (True, 0), (1, False)):
            with self.assertRaises(ValueError):
                domain_values.PageLineRef(bad_p, bad_l)  # type: ignore[arg-type]
        # CWE-22 슬래시·역슬래시·숨김·확장자 인젝션 거부 (values.py:58 or->and 살상)
        for bad_book in ("a/b", "a\\b", "a\x00b", "a\nb", ".", "..", ".hidden", "  "):
            with self.assertRaises(ValueError, msg=f"should reject book {bad_book!r}"):
                ref.filename(bad_book)
        for bad_ext in ("", "../py", ".p/y", 123):
            with self.assertRaises(ValueError):
                ref.filename("book", extension=bad_ext)  # type: ignore[arg-type]

        # PEP 508 오버라이드·하이픈·네임스페이스 점 분리(values.py:238 살상)
        self.assertEqual(domain_values.PackageRequirement.parse("scikit-learn>=1.4").import_name, "sklearn")
        self.assertEqual(domain_values.PackageRequirement.parse("Pillow==10.0").import_name, "PIL")
        self.assertEqual(domain_values.PackageRequirement.parse("my-cool-pkg[extra]>=1.0,<2.0").import_name, "my_cool_pkg")
        ns_pkg = domain_values.PackageRequirement.parse("zope.interface>=5.0")
        self.assertEqual(ns_pkg.dist_name, "zope.interface")
        self.assertEqual(ns_pkg.import_name, "zope")
        self.assertEqual(domain_values.PackageRequirement.parse("  numpy  ").raw_spec, "numpy")

        for bad_spec in ("", "   ", "pkg; import os", "bad pkg", 42):
            with self.assertRaises(ValueError):
                domain_values.PackageRequirement.parse(bad_spec)  # type: ignore[arg-type]
        for raw_s, dist_n, imp_n in (
            ("bad;spec", "ok", "ok"),
            ("ok", "bad/dist", "ok"),
            ("ok", "ok", "1bad_import"),
            (123, "ok", "ok"),
        ):
            with self.assertRaises(ValueError):
                domain_values.PackageRequirement(raw_spec=raw_s, dist_name=dist_n, import_name=imp_n)  # type: ignore[arg-type]


class CliCommonValidatorsAndParsersMutationTests(unittest.TestCase):
    """handcrafted.cli.{common,validators,parsers,practice_cmds,sync_cmds} 변이 살상 테스트."""

    def test_cli_validators_boundaries_and_error_classification(self) -> None:
        self.assertEqual(cli_validators.CLI_VERSION, "0.1.0")
        self.assertEqual(cli_validators.DEFAULT_VLM_METHOD, "A")
        self.assertEqual(cli_validators.DEFAULT_VLM_MODEL, "gemini-3.8-flash")
        self.assertEqual(cli_validators.non_empty_root_path("/tmp/proj"), Path("/tmp/proj"))
        self.assertEqual(cli_validators.positive_int("1"), 1)
        self.assertEqual(cli_validators.positive_int("42"), 42)
        self.assertEqual(cli_validators.non_negative_int("0"), 0)
        self.assertEqual(cli_validators.non_negative_int("7"), 7)
        self.assertEqual(cli_validators.positive_float("0.25"), 0.25)

        for fn, bad_vals in (
            (cli_validators.non_empty_root_path, ("", "   ", "\t\n")),
            (cli_validators.positive_int, ("0", "-1", "abc", "1.5")),
            (cli_validators.non_negative_int, ("-1", "-99", "abc")),
            (cli_validators.positive_float, ("0", "-0.1", "nan", "inf", "-inf", "abc")),
        ):
            for bad in bad_vals:
                with self.assertRaises(argparse.ArgumentTypeError):
                    fn(bad)

        t_res = cli_validators.classify_cli_error(domain_errors.TransientError("timeout"))
        self.assertEqual(t_res, (3, "❌ [일시적 API 오류] timeout"))
        for exc in (domain_errors.PreconditionError("pre"), LookupError("lk"), ValueError("val"), OSError("io")):
            self.assertEqual(cli_validators.classify_cli_error(exc), (2, f"❌ {exc}"))
        self.assertIsNone(cli_validators.classify_cli_error(RuntimeError("boom")))

        root_p = argparse.ArgumentParser()
        subs = root_p.add_subparsers(dest="cmd", required=True)
        ver_p = argparse.ArgumentParser(add_help=False)
        handler = lambda _l, _a: 0  # noqa: E731
        vlm_p = cli_validators.register_vlm_subparser(subs, ver_p, handler, help_text="custom help")
        self.assertIsInstance(vlm_p, argparse.ArgumentParser)
        parsed = root_p.parse_args(["vlm", "bookA", "--start", "2", "--end", "5", "--method", "B", "--provider", "vllm", "--no-self-correct", "--force"])
        self.assertEqual((parsed.book, parsed.start, parsed.end, parsed.method, parsed.provider), ("bookA", 2, 5, "B", "vllm"))
        self.assertTrue(parsed.no_self_correct and parsed.force)
        self.assertIs(parsed.func, handler)

    def test_cli_common_grammar_and_extract_root_args_boundaries(self) -> None:
        cli_common._cli_grammar_tables.cache_clear()
        cmds, req_opts, opt_opts = cli_common._cli_grammar_tables()
        self.assertIn("validate", cmds)
        self.assertIn("--title", req_opts)
        self.assertIn("--rounds", req_opts)
        self.assertNotIn("--run", req_opts)
        self.assertNotIn("--root", req_opts)
        self.assertIn("--tree", opt_opts)

        # 불리언 플래그(--run) 뒤 --root 추출 (common.py:59 or->and / 0->1 살상)
        self.assertEqual(
            cli_common.extract_root_args(["validate", "--run", "--root", "/p"]),
            (["--root", "/p"], ["validate", "--run"]),
        )
        # 선택값 옵션 말미 위치 IndexError 방지 (common.py:94-95 >=/> / 1->2 / False->True 살상)
        self.assertEqual(cli_common.extract_root_args(["locate", "--tree"]), ([], ["locate", "--tree"]))
        self.assertEqual(
            cli_common.extract_root_args(["locate", "--tree", "--root", "/p"]),
            (["--root", "/p"], ["locate", "--tree"]),
        )
        self.assertEqual(
            cli_common.extract_root_args(["locate", "--tree", "mybook", "--root", "/p"]),
            (["--root", "/p"], ["locate", "--tree", "mybook"]),
        )
        # 필수값 옵션이 말미 --root= 값을 소비 (common.py:94 1->2 살상) 및 선택값 옵션 값 소비 (L99 살상)
        self.assertEqual(
            cli_common.extract_root_args(["new", "b", "--title", "--root=/evil"]),
            ([], ["new", "b", "--title", "--root=/evil"]),
        )
        self.assertEqual(
            cli_common.extract_root_args(["--tree", "snippets", "--root", "/p"]),
            (["--root", "/p"], ["--tree", "snippets"]),
        )
        self.assertEqual(
            cli_common.extract_root_args(["run", "-v", "--root", "/p", "target", "--root", "/inner"]),
            (["--root", "/p"], ["run", "-v", "target", "--root", "/inner"]),
        )
        self.assertEqual(
            cli_common.extract_root_args(["ocr", "--rounds", "--root", "book"]),
            ([], ["ocr", "--rounds", "--root", "book"]),
        )
        # `--`, snippets, run/test target 경계 및 --root= 형식
        self.assertEqual(
            cli_common.extract_root_args(["books", "--", "--root", "/p"]),
            ([], ["books", "--", "--root", "/p"]),
        )
        self.assertEqual(
            cli_common.extract_root_args(["snippets", "--root", "/p"]),
            ([], ["snippets", "--root", "/p"]),
        )
        self.assertEqual(
            cli_common.extract_root_args(["run", "--root", "/p", "target", "--root", "/inner"]),
            (["--root", "/p"], ["run", "target", "--root", "/inner"]),
        )
        self.assertEqual(
            cli_common.extract_root_args(["test", "target", "--root", "/inner"]),
            ([], ["test", "target", "--root", "/inner"]),
        )
        self.assertEqual(
            cli_common.extract_root_args(["--root=/a", "books", "--root=/b"]),
            (["--root=/b"], ["books"]),
        )
        self.assertEqual(
            cli_common.extract_root_args(["books", "--root=/p"]),
            (["--root=/p"], ["books"]),
        )
        self.assertEqual(cli_common.extract_root_args(["books", "--root"]), ([], ["books", "--root"]))

    def test_practice_and_sync_cmds_adapters_and_legacy_aliases(self) -> None:
        layout = Layout(Path("/tmp/demo"))
        with patch("handcrafted.cli.practice_cmds.run_validate_books", return_value=3) as mock_val:
            rc_v = practice_cmds.handle_validate(layout, argparse.Namespace(book="b1", run=True))
        self.assertEqual(rc_v, 3)
        mock_val.assert_called_once_with(layout, book_query="b1", run_code=True)

        # --no-doctree False vs True 모두 검증 (practice_cmds.py:43 반전 살상)
        with patch("handcrafted.cli.practice_cmds.run_generate_books", return_value=0) as mock_g1:
            self.assertEqual(
                practice_cmds.handle_generate(layout, argparse.Namespace(book="b1", all=False, force=True, no_doctree=False)),
                0,
            )
        mock_g1.assert_called_once_with(layout, book_query="b1", all_books=False, force=True, run_doctree=True)

        with patch("handcrafted.cli.practice_cmds.run_generate_books", return_value=1) as mock_g2:
            self.assertEqual(
                practice_cmds.handle_generate(layout, argparse.Namespace(book=None, all=True, force=False, no_doctree=True)),
                1,
            )
        mock_g2.assert_called_once_with(layout, book_query=None, all_books=True, force=False, run_doctree=False)

        self.assertIs(practice_cmds.cmd_validate, practice_cmds.handle_validate)
        self.assertIs(practice_cmds.cmd_generate, practice_cmds.handle_generate)
        self.assertEqual(sorted(dir(practice_cmds)), ["cmd_generate", "cmd_validate", "handle_generate", "handle_validate"])
        with self.assertRaises(AttributeError):
            _ = practice_cmds.no_such_attr

        # sync_cmds: audit, frontmatter, sync 플래그 부정(sync_cmds.py:53-55 살상)
        with patch("handcrafted.cli.sync_cmds.run_audit_books", return_value=1) as mock_aud:
            self.assertEqual(
                sync_cmds.handle_audit(layout, argparse.Namespace(book="b1", run_tests=True, report=False)),
                1,
            )
        mock_aud.assert_called_once_with(layout, book_query="b1", run_tests=True, write_report=False)

        with patch("handcrafted.cli.sync_cmds.run_frontmatter_sync", return_value=0) as mock_fm:
            self.assertEqual(sync_cmds.handle_frontmatter(layout, argparse.Namespace()), 0)
        mock_fm.assert_called_once_with(layout)

        with patch("handcrafted.cli.sync_cmds.run_sync_pipeline", return_value=0) as mock_s1:
            self.assertEqual(
                sync_cmds.handle_sync(layout, argparse.Namespace(no_run=False, no_tests=True, no_doctree=False)),
                0,
            )
        opts1 = mock_s1.call_args.args[1]
        self.assertEqual((opts1.run_code, opts1.run_tests, opts1.run_doctree), (True, False, True))

        with patch("handcrafted.cli.sync_cmds.run_sync_pipeline", return_value=2) as mock_s2:
            self.assertEqual(
                sync_cmds.handle_sync(layout, argparse.Namespace(no_run=True, no_tests=False, no_doctree=True)),
                2,
            )
        opts2 = mock_s2.call_args.args[1]
        self.assertEqual((opts2.run_code, opts2.run_tests, opts2.run_doctree), (False, True, False))

        self.assertIs(sync_cmds.cmd_audit, sync_cmds.handle_audit)
        self.assertIs(sync_cmds.cmd_frontmatter, sync_cmds.handle_frontmatter)
        self.assertIs(sync_cmds.cmd_sync, sync_cmds.handle_sync)
        self.assertIn("cmd_sync", dir(sync_cmds))
        with self.assertRaises(AttributeError):
            _ = sync_cmds.no_such_attr

    def test_parsers_lazy_handler_invokers_and_subparser_defaults(self) -> None:
        layout = Layout(Path("/tmp/demo"))
        lazy_fn = cli_parsers._lazy_handler("handcrafted.cli.sync_cmds", "handle_frontmatter")
        with patch("handcrafted.cli.sync_cmds.handle_frontmatter", return_value=5):
            self.assertEqual(lazy_fn(layout, argparse.Namespace()), 5)
        with patch("handcrafted.cli.sync_cmds.handle_frontmatter", return_value=None):
            self.assertEqual(lazy_fn(layout, argparse.Namespace()), 0)

        with patch("handcrafted.runner.run", return_value=0) as mock_rr:
            self.assertEqual(cli_parsers._invoke_runner_run(layout, argparse.Namespace(target="t", args=["--", "-a"])), 0)
            mock_rr.assert_called_with(layout, "t", ["-a"])
            cli_parsers._invoke_runner_run(layout, argparse.Namespace(target="t", args=["-b"]))
            mock_rr.assert_called_with(layout, "t", ["-b"])

        with patch("handcrafted.runner.test", return_value=0) as mock_rt:
            cli_parsers._invoke_runner_test(layout, argparse.Namespace(target="t", extra_args=["--", "-k", "x"]))
            mock_rt.assert_called_with(layout, "t", extra_args=["-k", "x"])
            cli_parsers._invoke_runner_test(layout, argparse.Namespace(target="t", extra_args=["-v"]))
            mock_rt.assert_called_with(layout, "t", extra_args=["-v"])
            cli_parsers._invoke_runner_test(layout, argparse.Namespace(target="t", extra_args=["--"]))
            mock_rt.assert_called_with(layout, "t", extra_args=None)

        with patch("handcrafted.runner.reset", return_value=1) as mock_rs:
            self.assertEqual(cli_parsers._invoke_runner_reset(layout, argparse.Namespace(target="t")), 1)
            mock_rs.assert_called_once_with(layout, "t")

        with patch("handcrafted.exp_two_stage.main", return_value=3) as mock_sp:
            self.assertEqual(cli_parsers._invoke_sample(layout, argparse.Namespace(sample_args=[])), 3)
            mock_sp.assert_called_with(["--root", str(layout.root), "--help"])
            self.assertEqual(cli_parsers._invoke_sample(layout, argparse.Namespace(sample_args=["score", "--flag"])), 3)
            mock_sp.assert_called_with(["--root", str(layout.root), "score", "--flag"])
        with patch("handcrafted.exp_two_stage.main", return_value=None):
            self.assertEqual(cli_parsers._invoke_sample(layout, argparse.Namespace(sample_args=[])), 0)

        with patch("handcrafted.cli.snippets_cmds.run_snippets_cli", return_value=7) as mock_sn:
            self.assertEqual(cli_parsers._invoke_snippets(layout, argparse.Namespace(snippet_args=["q"])), 7)
            mock_sn.assert_called_once_with(layout.root, ["q"])

        parser = cli_parsers.build_parser()
        p_parse = parser.parse_args(["parse", "mybook"])
        self.assertEqual((p_parse.start, p_parse.end, p_parse.generate, p_parse.exec_capture, p_parse.force), (1, 0, False, False, False))
        p_new = parser.parse_args(["new", "mybook"])
        self.assertEqual((p_new.num, p_new.section_dir, p_new.section_title), ("01", "01_기초", "1장. 기초 실습"))
        p_loc = parser.parse_args(["locate", "--tree"])
        self.assertEqual(p_loc.tree, "ALL")


if __name__ == "__main__":
    unittest.main()
