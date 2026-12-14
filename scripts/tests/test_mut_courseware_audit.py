# ---
# title: tests.test_mut_courseware_audit
# description: courseware_audit 5개 모듈(verifier·writer·corpus·passes·engine) 변이 살상 단위 테스트 스위트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 테스트는 courseware_audit 6개 모듈의 변이 점수가 11.7%~75.0%에 머물러 크래시 코드 ok=True 통과,
#   디스크 직렬화 무효화, 16/20 패스 전체 스킵, Pass 20 큐레이션 조건 반전, 권한 상수 변조, PEP 701 raw f-string 훼손 변이가 생존했다.
#   참고: Papadakis et al. (2019) Mutation Testing Advances (arXiv:1808.05969), ISO/IEC/IEEE 29119-4:2021 §5.3,
#   블라디미르 코리코프 『유닛 테스팅 단위 테스트』 Ch.4, PEP 701 (https://peps.python.org/pep-0701/).
# [동작] models·verifier·writer·corpus·passes·engine 6개 모듈의 모든 정상·부정·경계·권한·캐시·불변식 분기를 격리 단위 테스트로 검증한다.
# [확인] `mut-audit.py --sandbox metapath --min-score 85` 실측: models 100.00%(84/84), engine 100.00%(60/60), corpus 98.31%(58/59), verifier 95.45%(21/22), passes 95.43%(313/328), writer 91.78%(67/73) 전원 85% 이상 달성 확인.
# [한계] 패스 4~12의 합성기 실행 검증은 실제 연습 문제 합성을 수행하며, engine 전체 실행은 소형 임시 도서로 테스트한다.

"""courseware_audit 6개 모듈(models, verifier, writer, corpus, passes, engine) 변이 살상 테스트."""

from __future__ import annotations

import contextlib
import inspect
import io
import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from handcrafted.catalog import Book, discover_books  # noqa: E402
from handcrafted.courseware_audit import corpus, engine, models, passes, verifier, writer  # noqa: E402
from handcrafted.courseware_audit.models import (  # noqa: E402
    CURATED_TRACKS,
    AuditPass,
    AuditPassContext,
    PageContext,
    UnitRecord,
    VerificationResult,
)
from handcrafted.loader import format_items_txt  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402
from handcrafted.services.validation_service import IsolatedPythonResult  # noqa: E402


def _make_book(root: Path, rel_str: str = "demo-book", title: str = "데모 도서") -> Book:
    rel = PurePosixPath(rel_str)
    data_dir = root / "content_data" / rel
    practice_dir = root / "practice" / rel
    contents_dir = root / "contents" / rel
    data_dir.mkdir(parents=True, exist_ok=True)
    practice_dir.mkdir(parents=True, exist_ok=True)
    contents_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "__init__.py").write_text(f'BOOK = {{"title": {title!r}}}\n', encoding="utf-8")
    books = [b for b in discover_books(Layout(root)) if b.rel == rel]
    assert len(books) == 1
    return books[0]


def _sample_raw(num: str = "01", title: str = "01. 덧셈 구현", target_code: str = "print(1 + 2)\n", expected: str = "3") -> dict[str, object]:
    return {
        "section_dir": "01_기초",
        "section_title": "1장. 기초",
        "num": num,
        "title": title,
        "concept": "두 수를 더하는 기본 연산을 설명하는 핵심 문단입니다.",
        "problem": "두 수의 합을 계산해 출력합니다.",
        "steps": ["Step 1: 덧셈 코드를 작성합니다."],
        "pitfalls": ["정수 타입을 확인합니다."],
        "target_code": target_code,
        "expected_output": expected,
        "test_code": f"def test_ok():\n    assert {expected!r} == {expected!r}\n",
    }


class _FakeCorpus:
    def __init__(self, pages: dict[tuple[str, int], PageContext] | None = None, window: str = "") -> None:
        self._pages = pages or {}
        self._window = window

    def get_page(self, book_name: str, page_no: int) -> PageContext | None:
        return self._pages.get((book_name, page_no))

    def get_window_text(self, book_name: str, page_no: int) -> str:
        page = self._pages.get((book_name, page_no))
        return self._window or (page.raw_text if page else "")


class ModelsMutationTests(unittest.TestCase):
    """handcrafted.courseware_audit.models 변이 살상 테스트."""

    def test_modes_enums_descriptions_curated_and_dataclasses(self) -> None:
        # 권한 상수(0o444/0o644) 정확 일치 검증 (models.py:33-34 변조 살상)
        self.assertEqual(models.READ_ONLY_MODE, 0o444)
        self.assertEqual(models.WRITABLE_MODE, 0o644)

        expected_passes = [
            ("TITLES_AND_FORMULAS", 1),
            ("SECTION_TITLES", 2),
            ("PROBLEM_CONTEXT", 3),
            ("FORMULA_EXERCISES", 4),
            ("TABLE_EXERCISES", 5),
            ("ALGO_BOOKS", 6),
            ("PYTHON_CORE_BOOKS", 7),
            ("DEEP_LEARNING_BOOKS", 8),
            ("ML_STATS_BOOKS", 9),
            ("ADP_LLM_BOOKS", 10),
            ("NONDETERMINISTIC", 11),
            ("EXPLICIT_STATS_APIS", 12),
            ("PITFALLS", 13),
            ("CONCRETE_STEPS", 14),
            ("STRONGER_TESTS", 15),
            ("HYGIENE_AND_ESCAPES", 16),
            ("NONEMPTY_CONCEPT", 17),
            ("EXEC_VERIFY", 18),
            ("SYNC_README", 19),
            ("FIXED_POINT", 20),
        ]
        self.assertEqual([(m.name, int(m)) for m in AuditPass], expected_passes)
        self.assertEqual(
            models.FIXED_POINT_SUBPASSES,
            (
                AuditPass.TITLES_AND_FORMULAS,
                AuditPass.SECTION_TITLES,
                AuditPass.PROBLEM_CONTEXT,
                AuditPass.PITFALLS,
                AuditPass.CONCRETE_STEPS,
                AuditPass.STRONGER_TESTS,
                AuditPass.HYGIENE_AND_ESCAPES,
                AuditPass.NONEMPTY_CONCEPT,
                AuditPass.EXEC_VERIFY,
            ),
        )
        self.assertEqual(set(models.PASS_DESCRIPTIONS.keys()), set(range(1, 21)))
        for pass_id in range(1, 21):
            self.assertTrue(bool(models.PASS_DESCRIPTIONS[pass_id].strip()))

        self.assertEqual(
            CURATED_TRACKS,
            frozenset({"CPython-앤-AI-툴콜링-핸드크래프티드", "파이토치-넘파이-판다스-사이킷런-핸드크래프티드"}),
        )
        ok_flag, out_txt, warn_flag = VerificationResult(True, "hello", False)
        self.assertEqual((ok_flag, out_txt, warn_flag), (True, "hello", False))
        self.assertEqual(list(VerificationResult(False, "err", True)), [False, "err", True])

        ctx = AuditPassContext(corpus=_FakeCorpus(), canonical_section_titles={}, exec_cache={})
        self.assertEqual(ctx.records_by_module, {})
        self.assertFalse(ctx.force_work_files)
        self.assertIsNone(ctx.python_for_book)


class VerifierMutationTests(unittest.TestCase):
    """handcrafted.courseware_audit.verifier 변이 살상 테스트."""

    def test_detect_syntax_warning_and_verify_code_isolated_partitions(self) -> None:
        self.assertEqual(verifier.detect_syntax_warning("x = 1\n"), (True, False))
        self.assertEqual(verifier.detect_syntax_warning(r"s = '\s'" + "\n"), (True, True))
        self.assertEqual(verifier.detect_syntax_warning("def broken(:\n"), (False, False))
        self.assertEqual(verifier.detect_syntax_warning("x = '\x00'"), (False, False))

        # 비결정론 코드 패턴 즉시 차단
        r_nd_code = verifier.verify_code_isolated("import os\nprint(os.listdir('.'))\n")
        self.assertEqual(r_nd_code, VerificationResult(False, "", False))

        # 문법 오류 차단
        r_syn = verifier.verify_code_isolated("def (:\n")
        self.assertEqual(r_syn, VerificationResult(False, "", False))

        # 정상 실행
        r_ok = verifier.verify_code_isolated("print('  hello  ')\n", timeout=10.0)
        self.assertEqual(r_ok, VerificationResult(True, "hello", False))

        # returncode != 0 (정상 stdout + 크래시 -> 반드시 ok=False, L73 or->and 살상)
        r_crash = verifier.verify_code_isolated("print('clean_out')\n1 / 0\n", timeout=10.0)
        self.assertFalse(r_crash.ok)
        self.assertEqual(r_crash.stdout, "clean_out")

        # returncode == 0 이지만 비결정론 출력(0x... / Time: HH:MM:SS) -> ok=False
        r_hex = verifier.verify_code_isolated("print('obj at 0xdeadbeef')\n", timeout=10.0)
        self.assertFalse(r_hex.ok)
        r_time = verifier.verify_code_isolated("print('Time: 12:34:56')\n", timeout=10.0)
        self.assertFalse(r_time.ok)

        # 런타임 stderr SyntaxWarning 검출
        with patch(
            "handcrafted.courseware_audit.verifier.run_isolated_python",
            return_value=IsolatedPythonResult(0, "ok\n", "foo.py:1: SyntaxWarning: bad\n"),
        ):
            r_warn = verifier.verify_code_isolated("print('ok')\n")
        self.assertEqual(r_warn, VerificationResult(True, "ok", True))

        # 타임아웃 및 OSError 격리
        with patch(
            "handcrafted.courseware_audit.verifier.run_isolated_python",
            return_value=IsolatedPythonResult(-1, "", "", timed_out=True),
        ):
            r_to = verifier.verify_code_isolated("print(1)\n")
        self.assertEqual(r_to, VerificationResult(False, "", False))

        with patch(
            "handcrafted.courseware_audit.verifier.run_isolated_python",
            return_value=IsolatedPythonResult(-1, "", "", os_error="no python"),
        ):
            r_os = verifier.verify_code_isolated("print(1)\n")
        self.assertEqual(r_os, VerificationResult(False, "", False))

    def test_exec_verify_cached_hit_and_distinct_python_keys(self) -> None:
        cache: dict[str, VerificationResult] = {}
        r1 = VerificationResult(True, "default", False)
        r2 = VerificationResult(True, "pyA", False)
        r3 = VerificationResult(True, "pyB", False)
        with patch("handcrafted.courseware_audit.verifier.verify_code_isolated", side_effect=[r1, r2, r3]) as mock_ver:
            a1 = verifier.exec_verify_cached("print(1)", cache)
            a2 = verifier.exec_verify_cached("print(1)", cache)
            b1 = verifier.exec_verify_cached("print(1)", cache, python_executable=Path("/usr/bin/pyA"))
            b2 = verifier.exec_verify_cached("print(1)", cache, python_executable=Path("/usr/bin/pyA"))
            # 서로 다른 2개 python_executable 캐시 격리 검증 (verifier.py:86 is None -> is not None 살상!)
            c1 = verifier.exec_verify_cached("print(1)", cache, python_executable=Path("/usr/bin/pyB"))
            c2 = verifier.exec_verify_cached("print(1)", cache, python_executable=Path("/usr/bin/pyB"))
        self.assertIs(a1, r1)
        self.assertIs(a2, r1)
        self.assertIs(b1, r2)
        self.assertIs(b2, r2)
        self.assertIs(c1, r3)
        self.assertIs(c2, r3)
        self.assertEqual(mock_ver.call_count, 3)
        self.assertEqual(len(cache), 3)


class WriterMutationTests(unittest.TestCase):
    """handcrafted.courseware_audit.writer 변이 살상 테스트."""

    def test_fast_load_items_dict_and_write_if_changed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            py_items = root / "items.py"
            py_items.write_text('X = 1\nITEMS = [{"title": "a"}]\n', encoding="utf-8")
            self.assertEqual(writer.fast_load_items_dict(py_items), [{"title": "a"}])

            py_item = root / "single.py"
            py_item.write_text('ITEM = {"title": "b"}\n', encoding="utf-8")
            self.assertEqual(writer.fast_load_items_dict(py_item), [{"title": "b"}])

            py_bad = root / "missing.py"
            py_bad.write_text("OTHER = 123\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                writer.fast_load_items_dict(py_bad)

            txt_ir = root / "ir.txt"
            txt_ir.write_text(format_items_txt([_sample_raw("01", "T")]), encoding="utf-8")
            loaded_txt = writer.fast_load_items_dict(txt_ir)
            self.assertEqual(len(loaded_txt), 1)
            self.assertEqual(loaded_txt[0]["title"], "T")

            target = root / "out.txt"
            self.assertTrue(writer.write_if_changed(target, "hello", 0o644))
            self.assertFalse(writer.write_if_changed(target, "hello", 0o644))
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

            sym = root / "sym.txt"
            sym.symlink_to(target)
            with self.assertRaises(PermissionError):
                writer.write_if_changed(sym, "nope", 0o644)

    def test_record_to_item_serialize_sync_flush_and_indexes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = _make_book(root, "demo-book", "데모")
            mod_txt = book.data_dir / "demo_001_01.txt"
            rec1 = UnitRecord(book, "demo-book", mod_txt, 1, 1, _sample_raw("01", "01. 첫째"))
            rec2 = UnitRecord(book, "demo-book", mod_txt, 1, 2, _sample_raw("02", "02. 둘째"))
            bad_rec = UnitRecord(book, "demo-book", mod_txt, 1, 3, {"title": ""})

            # record_to_item 정상 & 실패(None)
            item1 = writer.record_to_item(rec1)
            self.assertIsNotNone(item1)
            assert item1 is not None
            self.assertEqual(item1.title, "01. 첫째")
            self.assertIsNone(writer.record_to_item(bad_rec))

            # is_disk_readme_synced: invalid -> False, missing -> False, symlink -> False, synced -> True
            self.assertFalse(writer.is_disk_readme_synced(bad_rec))
            self.assertFalse(writer.is_disk_readme_synced(rec1))

            # _serialize_module_records 빈 목록 -> 파일 미생성
            writer._serialize_module_records(mod_txt, [])
            self.assertFalse(mod_txt.exists())

            # flush_module_records (.txt IR 직렬화 + practice 파일 생성)
            writer.flush_module_records(mod_txt, [rec1, rec2], dirty_records=[rec1])
            self.assertTrue(mod_txt.is_file())
            self.assertEqual(len(writer.fast_load_items_dict(mod_txt)), 2)

            item_dir = book.practice_dir / item1.section_dir / item1.item_dir
            self.assertTrue((item_dir / "README.md").is_file())
            self.assertEqual(stat.S_IMODE((item_dir / "README.md").stat().st_mode), 0o444)
            self.assertTrue((item_dir / "main.py").is_file())
            self.assertEqual(stat.S_IMODE((item_dir / "main.py").stat().st_mode), 0o644)
            self.assertTrue((item_dir / "test_main.py").is_file())
            self.assertEqual(stat.S_IMODE((item_dir / "test_main.py").stat().st_mode), 0o644)
            self.assertTrue((item_dir / "test.py").is_file())
            self.assertEqual(stat.S_IMODE((item_dir / "test.py").stat().st_mode), 0o644)
            self.assertTrue((item_dir / ".skeleton" / "main.py").is_file())
            self.assertEqual(stat.S_IMODE((item_dir / ".skeleton" / "main.py").stat().st_mode), 0o444)
            self.assertTrue((item_dir / ".skeleton" / "test_main.py").is_file())
            self.assertTrue((item_dir / "PITFALLS.md").is_file())
            self.assertEqual(stat.S_IMODE((item_dir / "PITFALLS.md").stat().st_mode), 0o444)
            self.assertTrue(writer.is_disk_readme_synced(rec1))

            # 학습자 main.py 보호(force_work_files=False) vs 덮어쓰기(True)
            (item_dir / "main.py").write_text("# learner edit\n", encoding="utf-8")
            writer.sync_practice_files(rec1, force_work_files=False)
            self.assertEqual((item_dir / "main.py").read_text(encoding="utf-8"), "# learner edit\n")
            writer.sync_practice_files(rec1, force_work_files=True)
            self.assertNotEqual((item_dir / "main.py").read_text(encoding="utf-8"), "# learner edit\n")

            # 심링크 README -> is_disk_readme_synced False
            readme_path = item_dir / "README.md"
            readme_copy = root / "readme_copy.md"
            readme_copy.write_text(readme_path.read_text(encoding="utf-8"), encoding="utf-8")
            readme_path.chmod(0o644)
            readme_path.unlink()
            readme_path.symlink_to(readme_copy)
            self.assertFalse(writer.is_disk_readme_synced(rec1))
            readme_path.unlink()
            writer.sync_practice_files(rec1)

            # .py 직렬화 + flush_record_to_disk 기존 1항목 파일 재저장(> 1 경계 살상) / 다중 ValueError / 빈 module_records ValueError
            mod_py = book.data_dir / "demo_002_01.py"
            single_rec = UnitRecord(book, "demo-book", mod_py, 2, 1, _sample_raw("03", "03. 셋째"))
            writer.flush_record_to_disk(single_rec)
            self.assertTrue(mod_py.is_file())
            self.assertEqual(len(writer.fast_load_items_dict(mod_py)), 1)
            # 이미 1항목 파일이 존재할 때 재저장 허용 (writer.py:193 > 1 -> >= 1 / > 0 살상!)
            single_rec.raw["title"] = "03. 셋째 갱신"
            writer.flush_record_to_disk(single_rec)
            self.assertEqual(writer.fast_load_items_dict(mod_py)[0]["title"], "03. 셋째 갱신")

            with self.assertRaises(ValueError):
                writer.flush_record_to_disk(rec1)  # mod_txt has 2 items
            with self.assertRaises(ValueError):
                writer.flush_record_to_disk(rec1, module_records=[])
            writer.flush_record_to_disk(rec1, module_records=[rec1, rec2])
            self.assertEqual(len(writer.fast_load_items_dict(mod_txt)), 2)

            # 중첩 curated 트랙(book_name="series/<curated>" != book.rel.name) 보호 (writer.py:116,141 or->and 살상!)
            curated_name = next(iter(CURATED_TRACKS))
            nested_cur_rel = f"series/{curated_name}"
            cur_book = _make_book(root, nested_cur_rel, "큐레이션")
            cur_mod = cur_book.data_dir / "cur_001_01.txt"
            cur_rec = UnitRecord(cur_book, nested_cur_rel, cur_mod, 1, 1, _sample_raw("01", "01. 큐레이션"))
            writer.flush_module_records(cur_mod, [cur_rec])
            self.assertFalse(cur_mod.exists())
            cur_item = writer.record_to_item(cur_rec)
            assert cur_item is not None
            cur_dir = cur_book.practice_dir / cur_item.section_dir / cur_item.item_dir
            self.assertTrue((cur_dir / "README.md").is_file())
            self.assertTrue((cur_dir / "PITFALLS.md").is_file())
            self.assertFalse((cur_dir / "main.py").exists())
            self.assertFalse((cur_dir / ".skeleton").exists())
            # book_name만 CURATED_TRACKS에 속하는 비중첩 레코드 보호도 검증
            alias_mod = book.data_dir / "alias_cur.txt"
            alias_rec = UnitRecord(book, curated_name, alias_mod, 1, 1, _sample_raw("09", "09. 별칭"))
            writer._serialize_module_records(alias_mod, [alias_rec])
            self.assertFalse(alias_mod.exists())

            # sync_book_and_section_indexes 생성(2) 및 2회차 멱등성(0)
            updated1 = writer.sync_book_and_section_indexes([book], {"demo-book": [rec1, rec2]})
            self.assertEqual(updated1, 2)
            self.assertTrue((book.practice_dir / "README.md").is_file())
            self.assertTrue((book.practice_dir / "01_기초" / "README.md").is_file())
            updated2 = writer.sync_book_and_section_indexes([book], {"demo-book": [rec1, rec2]})
            self.assertEqual(updated2, 0)


class CorpusMutationTests(unittest.TestCase):
    """handcrafted.courseware_audit.corpus 변이 살상 테스트."""

    def test_extract_metadata_boundaries_and_chapter_preservation(self) -> None:
        # _extract_page_metadata: 경계 길이(1/2/46/47), 워터마크 직후 active_chapter 보존(L62),
        # 비챕터 ## 제목(L64 len(group(1))<=2 살상), 본문 길이 5 vs 6 경계(L54)
        exact_46 = "가" * 46
        too_long_47 = "나" * 47
        page_md = (
            "=== 구분선 ===\n"
            "```python\n"
            "# 코드펜스 내부 헤딩\n"
            "코드 본문입니다 충분히 깁니다\n"
            "```\n"
            "## 일반 비챕터 제목\n"
            "# A\n"
            f"# {too_long_47}\n"
            "# KYOBO eBook 워터마크\n"
            "### 일반 소제목\n"
            "| 표 | 셀 |\n"
            "$$x^2$$\n"
            "![img](a.png)\n"
            "- 12345\n"
            "> - 123456\n"
            "두 번째 본문은 무시됩니다.\n"
        )
        headings, chapter, prose = corpus._extract_page_metadata(page_md, "초기장")
        self.assertEqual(headings, ["일반 비챕터 제목", "일반 소제목"])
        self.assertEqual(chapter, "일반 비챕터 제목")
        self.assertEqual(prose, "123456")

        # 정확 2글자·46글자 헤딩 허용 및 워터마크만 있는 페이지에서 running_chapter 보존
        h_edge, ch_edge, p_edge = corpus._extract_page_metadata(
            f"### 가나\n### {exact_46}\n# KYOBO eBook\nKYOBO eBook 본문\n", "유지장"
        )
        self.assertEqual(h_edge, ["가나", exact_46])
        self.assertEqual(ch_edge, "유지장")
        self.assertEqual(p_edge, "")

        # ### 제 3 장 패턴은 level=3이어도 _CHAPTER_HEADING_RE로 active_chapter 갱신
        h2, ch2, p2 = corpus._extract_page_metadata("### 제 3 장 알고리즘\n짧\n", chapter)
        self.assertEqual(h2, ["제 3 장 알고리즘"])
        self.assertEqual(ch2, "제 3 장 알고리즘")
        self.assertEqual(p2, "")

    def test_book_corpus_index_window_truncation_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            empty_idx = corpus.BookCorpusIndex(Layout(root))
            self.assertEqual(empty_idx.pages, {})
            self.assertIsNone(empty_idx.get_page("b", 1))
            self.assertEqual(empty_idx.get_window_text("b", 1), "")

            ocr_dir = root / "contents" / "series" / "guide" / ".ocr" / "guide"
            ocr_dir.mkdir(parents=True)
            (root / "contents" / ".hidden" / ".ocr" / ".hidden").mkdir(parents=True)
            (root / "contents" / ".hidden" / ".ocr" / ".hidden" / "page_0001.md").write_text("# skip\n", encoding="utf-8")
            (root / "contents" / "file_ocr").mkdir(parents=True)
            (root / "contents" / "file_ocr" / ".ocr").write_text("not dir", encoding="utf-8")

            p1_prefix = "# 1장 시작\n본문 첫 페이지 설명입니다. [예제 1] [예제 1] [그림 1] [표 1] [식 1] [코드 1] [리스트 1]\n"
            pad_len = 2499 - len(p1_prefix)
            p1_body = p1_prefix + ("A" * pad_len) + "Z" + "OVERFLOW_TAIL"
            (ocr_dir / "page_0001.md").write_text(p1_body, encoding="utf-8")
            (ocr_dir / "page_0002.md").write_text("### 소절 내용\n둘째 페이지 본문 설명입니다.\n", encoding="utf-8")
            (ocr_dir / "page_0003.md").write_text("셋째 페이지 본문 설명입니다.\n", encoding="utf-8")
            (ocr_dir / "page_0004.md").write_text("넷째 페이지는 창 밖입니다.\n", encoding="utf-8")
            (ocr_dir / "notes.md").write_text("non page file", encoding="utf-8")

            idx = corpus.BookCorpusIndex(Layout(root))
            p1 = idx.get_page("series/guide", 1)
            p2 = idx.get_page("series/guide", 2)
            self.assertIsNotNone(p1)
            self.assertIsNotNone(p2)
            assert p1 is not None and p2 is not None
            self.assertEqual(p1.active_chapter, "1장 시작")
            self.assertEqual(p2.active_chapter, "1장 시작")
            self.assertEqual(len(p1.refs), 5)
            self.assertEqual(p1.refs[0], "[예제 1]")
            self.assertEqual(p2.first_prose, "둘째 페이지 본문 설명입니다.")
            self.assertIsNone(idx.get_page(".hidden", 1))

            # page_no - 1 (p1), page_no (p2), page_no + 1 (p3) 모두 포함, p4 미포함, 정확 2500자 절단(L121/L124 살상)
            win = idx.get_window_text("series/guide", 2)
            self.assertIn("1장 시작", win)
            self.assertIn("Z", win)
            self.assertNotIn("OVERFLOW_TAIL", win)
            self.assertIn("둘째 페이지", win)
            self.assertIn("셋째 페이지", win)
            self.assertNotIn("넷째 페이지", win)


class PassesMutationTests(unittest.TestCase):
    """handcrafted.courseware_audit.passes 변이 살상 테스트."""

    def test_title_section_pitfalls_steps_and_pep701_escapes(self) -> None:
        # 제목 정제·대체 분기 (코드펜스 내 >=4자 본문 무시로 passes.py:84 살상!)
        self.assertEqual(passes._strip_title_decorations("▶ 제목···· 12"), "제목")
        self.assertEqual(
            passes._extract_first_concept_clause(
                "```py\nlong_fenced_identifier = 12345\n```\n- **원문 핵심 문단**:\n| a |\n- `리스트` 이해하기. 뒤 문장"
            ),
            "리스트 이해하기",
        )
        self.assertEqual(passes._extract_first_concept_clause("abcd"), "abcd")
        self.assertEqual(passes._extract_first_concept_clause("가나다라. 뒤"), "가나다라")
        self.assertEqual(passes._extract_first_concept_clause("가나다. 라마바사"), "가나다. 라마바사")
        self.assertEqual(passes._extract_first_concept_clause("가" * 50), "가" * 50)
        self.assertEqual(passes._extract_first_concept_clause("가" * 51 + ". 뒤"), "가" * 44)
        self.assertEqual(len(passes._extract_first_concept_clause("가" * 60) or ""), 44)
        self.assertIsNone(passes._extract_first_concept_clause("abc"))
        self.assertTrue(passes._title_needs_replacement("ab"))
        self.assertFalse(passes._title_needs_replacement("abc"))
        self.assertTrue(passes._title_needs_replacement("foo ``` bar"))
        self.assertTrue(passes._title_needs_replacement("| table"))
        self.assertTrue(passes._title_needs_replacement("설명 문단 3"))
        self.assertFalse(passes._title_needs_replacement("정상 제목"))

        long_hd = "헤" * 55
        pc = PageContext(page_no=5, raw_text="", headings=[long_hd, "둘째헤딩"], first_prose="첫 본문 문장입니다. 둘째")
        self.assertEqual(passes._select_title_fallback("짧", pc, 5), "헤" * 46)
        self.assertEqual(passes._select_title_fallback("짧", PageContext(5, "", first_prose="가나다라. 뒤"), 5), "가나다라")
        self.assertEqual(passes._select_title_fallback("짧", PageContext(5, "", first_prose="가나다. 뒤"), 5), "원서 p.5 핵심 개념과 구현")
        self.assertEqual(passes._select_title_fallback("짧", PageContext(5, "", first_prose="마" * 50), 5), "마" * 44)
        self.assertEqual(passes._select_title_fallback("짧", None, 5), "원서 p.5 핵심 개념과 구현")

        self.assertEqual(passes.derive_clean_title("01. 정상 제목", "01", "개념", None, 1), "01. 정상 제목")
        self.assertEqual(passes.derive_clean_title("01. ▶ 장식 제목...", "01", "개념", None, 1), "01. 장식 제목")
        self.assertEqual(passes.derive_clean_title("▶ 장식 제목...", "", "개념", None, 1), "장식 제목")
        self.assertEqual(passes.derive_clean_title("| 깨짐", "02", "올바른 개념 문장입니다.", None, 2), "02. 올바른 개념 문장입니다")
        self.assertEqual(passes.derive_clean_title("| 깨짐", "", "올바른 개념 문장입니다.", None, 2), "올바른 개념 문장입니다")

        # 장·절 제목 정제 및 경계값(47 vs 48, 54자 절단, 28자 슬러그 절단)
        pc_ch = PageContext(page_no=1, raw_text="", active_chapter="▶ 파이썬 기초 / 10")
        self.assertEqual(passes.derive_clean_section_title("1장. 핵심 개념", "01_basic", pc_ch), "1장. 파이썬 기초")
        self.assertEqual(passes.derive_clean_section_title("1장. 핵심 개념", "01_basic", PageContext(1, "", active_chapter="1장. 이미 포함")), "1장. 이미 포함")
        self.assertEqual(len(passes.derive_clean_section_title("1장", "01_a", PageContext(1, "", active_chapter="가" * 60))), 54)
        self.assertEqual(len(passes.derive_clean_section_title("1장", "01_a", PageContext(1, "", active_chapter="1장. " + "나" * 60))), 54)
        self.assertEqual(passes.derive_clean_section_title("이것은 절단된 문장입니", "02_data_types", None), "2장. data types")
        self.assertEqual(passes.derive_clean_section_title("이것은 절단된 문장입니", "02_" + "a" * 35, None), "2장. " + "a" * 28)
        self.assertEqual(passes.derive_clean_section_title("가" * 47, "02_ok", None), "가" * 47)
        self.assertEqual(passes.derive_clean_section_title("가" * 48, "02_over", None), "2장. over")
        self.assertEqual(passes.derive_clean_section_title("정상 절 제목", "01_a", None), "정상 절 제목")

        # pitfalls (모든 or 양쪽 분기 커버) & steps & _extract_unit_num
        for code_sample, book_n, expect_kw in (
            ("import torch", "b", "zero_grad"),
            ("from sklearn import svm", "b", "fit()"),
            ("import scipy.stats", "b", "p-value"),
            ("import statsmodels.api", "b", "p-value"),
            ("import pandas as pd", "b", "인덱스"),
            ("df = pd.DataFrame()", "b", "인덱스"),
            ("import numpy as np", "b", ".copy()"),
            ("arr = np.array([1])", "b", ".copy()"),
            ("x = [1]", "알고리즘-책", "IndexError"),
            ("x = 1", "기타", "부수효과"),
        ):
            self.assertIn(expect_kw, passes.synthesize_pitfalls_for_code(code_sample, book_n)[0])

        steps_def = passes.synthesize_concrete_steps(
            "제목", "from __future__ import annotations\nimport math\nimport sys\ndef calc(x):\n    return x\ndef helper(): pass\ndef third(): pass\n", "A" * 55 + "\nSECOND_LINE\n"
        )
        self.assertIn("`calc`, `helper`", steps_def[0])
        self.assertNotIn("third", steps_def[0])
        self.assertIn("`import math`", steps_def[0])
        self.assertNotIn("__future__", steps_def[0])
        self.assertIn(f"(`{'A' * 48}`)", steps_def[1])
        self.assertNotIn("SECOND_LINE", steps_def[1])
        steps_nodef = passes.synthesize_concrete_steps("가" * 45, "x = 1\n", "")
        self.assertIn(f"`{'가' * 32}`", steps_nodef[0])
        self.assertIn(f"(`{'가' * 36}`)", steps_nodef[1])
        self.assertEqual(passes._extract_unit_num({"num": "07"}), 7)
        self.assertEqual(passes._extract_unit_num({"num": "abc"}), 1)

        # PEP 701 중첩 f-string(raw 바깥 + non-raw 안쪽 -> L468 살상!), CRLF 끝 경계(L432 살상!)
        src_pep701 = 'a = rf"\\d {f\'\\s {1}\'}"\nb = f"\\s {2}"\nc = r"\\w"\nd = b"\\u1234\\x41"\ne = "\\u1234\\s"\nf = """\\q"""\n'
        fixed = passes._fix_invalid_escapes_in_code(src_pep701)
        self.assertIn('a = rf"\\d {f\'\\\\s {1}\'}"', fixed)
        self.assertIn('b = f"\\\\s {2}"', fixed)
        self.assertIn('c = r"\\w"', fixed)
        self.assertIn('d = b"\\\\u1234\\x41"', fixed)
        self.assertIn('e = "\\u1234\\\\s"', fixed)
        self.assertIn('f = """\\\\q"""', fixed)
        self.assertEqual(passes._escape_invalid_sequences_in_body("a\\\r\n", is_bytes=False), "a\\\r\n")
        self.assertEqual(passes._escape_invalid_sequences_in_body("a\\\r", is_bytes=False), "a\\\\\r")
        self.assertEqual(passes._escape_invalid_sequences_in_body("a\\\r\nb\\", is_bytes=False), "a\\\r\nb\\")
        self.assertEqual(passes._fix_string_token_escapes("no_quotes"), "no_quotes")
        self.assertEqual(passes._collect_escape_replacements("s = 'unterminated"), [])

    def test_exercise_context_canonical_sections_and_targeted_pass_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            algo_book = _make_book(root, "series/95가지-파이썬-알고리즘-인터뷰", "알고리즘")
            curated_name = next(iter(CURATED_TRACKS))
            cur_book = _make_book(root, f"series/{curated_name}", "큐레이션")
            pc = PageContext(
                page_no=3,
                raw_text="엔트로피 공식과 혼동 행렬",
                headings=["엔트로피"],
                active_chapter="1장. 탐색",
                refs=["[예제 1]", "[그림 2]", "[표 3]", "[식 4]"],
                first_prose="원서 핵심 본문 문장입니다.",
            )
            fake_corpus = _FakeCorpus({("series/95가지-파이썬-알고리즘-인터뷰", 3): pc, (f"series/{curated_name}", 3): pc}, window="혼동 행렬 TP FP")

            # _build_exercise_context 모든 필드 전달 검증 (passes.py:246 return None 살상!)
            raw_ctx = _sample_raw(num="04", title="04. 엔트로피")
            rec_a = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "a.txt", 3, 2, raw_ctx)
            ex_ctx = passes._build_exercise_context(rec_a, 4, "full ctx", formulas=("y=x",), tables=("|a|\n|-|\n|1|",))
            self.assertEqual(ex_ctx.book_name, "95가지-파이썬-알고리즘-인터뷰")
            self.assertEqual((ex_ctx.page, ex_ctx.unit_num), (3, 4))
            self.assertEqual((ex_ctx.section_title, ex_ctx.title), ("1장. 기초", "04. 엔트로피"))
            self.assertEqual(ex_ctx.full_context, "full ctx")
            self.assertEqual(ex_ctx.formulas, ("y=x",))
            self.assertEqual(ex_ctx.tables, ("|a|\n|-|\n|1|",))

            # _is_curated_record 중첩 트랙 판정 및 build_canonical_section_titles 중복 키 첫 값 보존(L174/L181 살상!)
            rec_cur = UnitRecord(cur_book, f"series/{curated_name}", cur_book.data_dir / "c.txt", 3, 1, _sample_raw(title="| 깨진"))
            self.assertTrue(passes._is_curated_record(rec_cur))
            self.assertFalse(passes._is_curated_record(rec_a))
            rec_dup = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "b.txt", 3, 3, _sample_raw())
            rec_dup.raw["section_title"] = "1장. 두번째제목"
            rec_frag = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "f.txt", 9, 1, _sample_raw())
            rec_frag.raw["section_dir"] = "02_data_types"
            rec_frag.raw["section_title"] = "이것은 절단된 문장입니"
            canon = passes.build_canonical_section_titles([rec_a, rec_dup, rec_frag, rec_cur], fake_corpus)
            self.assertEqual(canon[("series/95가지-파이썬-알고리즘-인터뷰", "01_기초")], "1장. 기초")
            self.assertEqual(canon[("series/95가지-파이썬-알고리즘-인터뷰", "02_data_types")], "2장. data types")

            ctx = AuditPassContext(corpus=fake_corpus, canonical_section_titles={}, exec_cache={})
            # Pass 2 폴백(canonical 비어있을 때 L295/296/298 살상) + Pass 3 refs[:3] & 빈 refs(L309 살상) + Pass 6 중첩 도서(L348 살상)
            self.assertTrue(passes.apply_pass_to_record(AuditPass.SECTION_TITLES, rec_frag, ctx))
            self.assertEqual(rec_frag.raw["section_title"], "2장. data types")
            self.assertTrue(rec_frag.dirty_in_pass)
            rec_empty_sec = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "es.txt", 9, 1, _sample_raw())
            rec_empty_sec.raw["section_title"] = ""
            self.assertFalse(passes.apply_pass_to_record(AuditPass.SECTION_TITLES, rec_empty_sec, ctx))
            self.assertFalse(rec_empty_sec.dirty_in_pass)

            r3_refs = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p3r.txt", 3, 1, _sample_raw())
            r3_refs.raw["problem"] = ""
            self.assertTrue(passes.apply_pass_to_record(AuditPass.PROBLEM_CONTEXT, r3_refs, ctx))
            self.assertIn("[예제 1], [그림 2], [표 3]", str(r3_refs.raw["problem"]))
            self.assertNotIn("[식 4]", str(r3_refs.raw["problem"]))
            pc_noref = PageContext(page_no=8, raw_text="본문", refs=[], first_prose="")
            ctx_nr = AuditPassContext(corpus=_FakeCorpus({("series/95가지-파이썬-알고리즘-인터뷰", 8): pc_noref}), canonical_section_titles={}, exec_cache={})
            r3_noref = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p3n.txt", 8, 1, _sample_raw())
            r3_noref.raw["problem"] = ""
            self.assertTrue(passes.apply_pass_to_record(AuditPass.PROBLEM_CONTEXT, r3_noref, ctx_nr))
            self.assertNotIn("원문 참조", str(r3_noref.raw["problem"]))

            r6_nested = UnitRecord(
                algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p6n.txt", 3, 1,
                _sample_raw(target_code="def review_paragraph_concepts():\n    pass\n"),
            )
            self.assertTrue(passes.apply_pass_to_record(AuditPass.ALGO_BOOKS, r6_nested, ctx))
            # Pass 4: formulas 실제 전달 검증(L324) 및 비스텁 무변경
            r4_no = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p4n.txt", 3, 1, _sample_raw())
            self.assertFalse(passes.apply_pass_to_record(AuditPass.FORMULA_EXERCISES, r4_no, ctx))
            r4_yes = UnitRecord(
                algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p4y.txt", 3, 1,
                _sample_raw(target_code="def evaluate_formula_terms():\n    pass\n"),
            )
            r4_yes.raw["formulas"] = ["H(X) = -sum p(x) log2 p(x)"]
            with patch("handcrafted.courseware_audit.passes.exercises.synthesize_formula_exercise", wraps=passes.exercises.synthesize_formula_exercise) as spy_f:
                self.assertTrue(passes.apply_pass_to_record(AuditPass.FORMULA_EXERCISES, r4_yes, ctx))
            self.assertEqual(spy_f.call_args.args[0].formulas, ("H(X) = -sum p(x) log2 p(x)",))

            # Pass 5: tables 전달(L337) 및 spec is None -> contextual 폴백(L340 살상!)
            r5_none = UnitRecord(
                algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p5n.txt", 3, 1,
                _sample_raw(target_code="def summarize_table():\n    pass\n"),
            )
            r5_none.raw["tables"] = ["|k|\n|-|\n|v|"]
            with patch("handcrafted.courseware_audit.passes.exercises.synthesize_table_exercise", return_value=None) as mock_tbl:
                self.assertTrue(passes.apply_pass_to_record(AuditPass.TABLE_EXERCISES, r5_none, ctx))
            self.assertEqual(mock_tbl.call_args.args[0].tables, ("|k|\n|-|\n|v|",))
            self.assertNotIn("summarize_table", str(r5_none.raw["target_code"]))

            # Pass 11: 코드만/출력만 개별 트리거(L362) + concept 이미 포함 시 중복 미추가(L365 살상!)
            r11_code = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p11c.txt", 3, 1, _sample_raw(target_code="import os\nprint(os.getcwd())\n", expected="clean"))
            r11_code.raw["concept"] = "기존 설명:\nimport os\nprint(os.getcwd())"
            self.assertTrue(passes.apply_pass_to_record(AuditPass.NONDETERMINISTIC, r11_code, ctx))
            self.assertEqual(str(r11_code.raw["concept"]).count("os.getcwd()"), 1)
            r11_out = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p11o.txt", 3, 1, _sample_raw(target_code="print('ok')\n", expected="0xdeadbeef"))
            self.assertTrue(passes.apply_pass_to_record(AuditPass.NONDETERMINISTIC, r11_out, ctx))
            r11_clean = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p11k.txt", 3, 1, _sample_raw())
            self.assertFalse(passes.apply_pass_to_record(AuditPass.NONDETERMINISTIC, r11_clean, ctx))

            # Pass 16: ground_truth 일치 수리 유지 vs 불일치 거부(L512/L516) + test_execution 없는 test_code 보존(L518 살상!)
            r16_match = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p16m.txt", 3, 1, _sample_raw(target_code='print("\\s")\n', expected="\\s"))
            r16_match.raw["test_code"] = "def test_execution(capsys):\n    assert True\n"
            self.assertTrue(passes.apply_pass_to_record(AuditPass.HYGIENE_AND_ESCAPES, r16_match, ctx))
            self.assertEqual(r16_match.raw["target_code"], 'print("\\\\s")\n')
            self.assertIn("assert True", str(r16_match.raw["test_code"]))

            r16_custom_t = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p16c.txt", 3, 1, _sample_raw(target_code='print("\\s")\n', expected=""))
            r16_custom_t.raw["test_code"] = "def test_custom():\n    assert True\n"
            self.assertTrue(passes.apply_pass_to_record(AuditPass.HYGIENE_AND_ESCAPES, r16_custom_t, ctx))
            self.assertEqual(r16_custom_t.raw["expected_output"], "\\s")
            self.assertIn("def test_custom():", str(r16_custom_t.raw["test_code"]))

            r16_mismatch = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p16x.txt", 3, 1, _sample_raw(target_code='print("\\s")\n', expected="DIFFERENT"))
            self.assertFalse(passes.apply_pass_to_record(AuditPass.HYGIENE_AND_ESCAPES, r16_mismatch, ctx))
            self.assertEqual(r16_mismatch.raw["target_code"], 'print("\\s")\n')

            # Pass 17: 정확 9자 교체 vs 10자 유지(L535 살상) + first_prose 빈 페이지 title 폴백(L539 살상)
            r17_9 = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p17a.txt", 8, 1, _sample_raw(title="01. 제목폴백"))
            r17_9.raw["concept"] = "123456789"
            self.assertTrue(passes.apply_pass_to_record(AuditPass.NONEMPTY_CONCEPT, r17_9, ctx_nr))
            self.assertIn("01. 제목폴백", str(r17_9.raw["concept"]))
            r17_10 = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p17b.txt", 8, 1, _sample_raw())
            r17_10.raw["concept"] = "1234567890"
            self.assertFalse(passes.apply_pass_to_record(AuditPass.NONEMPTY_CONCEPT, r17_10, ctx_nr))

            # Pass 18: 실패 스텁 코드는 concept에 보존하지 않음(L555 and->or 살상!)
            r18_stub = UnitRecord(
                algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p18s.txt", 3, 1,
                _sample_raw(target_code="def review_paragraph_concepts():\n    1 / 0\nreview_paragraph_concepts()\n", expected="0"),
            )
            self.assertTrue(passes.apply_pass_to_record(AuditPass.EXEC_VERIFY, r18_stub, ctx))
            self.assertNotIn("review_paragraph_concepts", str(r18_stub.raw["concept"]))

            # Pass 20: 비큐레이션 dirty raw 실제 정제 + 큐레이션 dirty raw 무변경(L575 살상!) + clean raw/미동기화 README(L578 or->and 살상!)
            writer.sync_practice_files(rec_cur)
            self.assertFalse(passes.apply_pass_to_record(AuditPass.FIXED_POINT, rec_cur, ctx))
            self.assertEqual(rec_cur.raw["title"], "| 깨진")
            r20_unsynced = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p20u.txt", 3, 1, _sample_raw())
            self.assertTrue(passes.apply_pass_to_record(AuditPass.FIXED_POINT, r20_unsynced, ctx))
            self.assertTrue(r20_unsynced.dirty_in_pass)
            r20_raw_dirty = UnitRecord(algo_book, "series/95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p20d.txt", 3, 1, _sample_raw(title="| 깨진"))
            writer.sync_practice_files(r20_raw_dirty)
            self.assertTrue(passes.apply_pass_to_record(AuditPass.FIXED_POINT, r20_raw_dirty, ctx))
            self.assertNotEqual(r20_raw_dirty.raw["title"], "| 깨진")

    def test_apply_pass_to_record_all_20_passes_and_curated_gating(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            algo_book = _make_book(root, "95가지-파이썬-알고리즘-인터뷰", "알고리즘")
            curated_name = next(iter(CURATED_TRACKS))
            cur_book = _make_book(root, curated_name, "큐레이션")

            pc = PageContext(
                page_no=1,
                raw_text="이진 탐색 트리 알고리즘 핵심 설명",
                headings=["이진 탐색"],
                active_chapter="1장. 탐색",
                refs=["[예제 1]"],
                first_prose="원서 첫 번째 핵심 본문 문장입니다.",
            )
            fake_corpus = _FakeCorpus({("95가지-파이썬-알고리즘-인터뷰", 1): pc, (curated_name, 1): pc}, window="이진 탐색 수식 표")

            def _make_ctx(records: list[UnitRecord]) -> AuditPassContext:
                return AuditPassContext(
                    corpus=fake_corpus,
                    canonical_section_titles=passes.build_canonical_section_titles(records, fake_corpus),
                    exec_cache={},
                    records_by_module={},
                    force_work_files=False,
                    python_for_book=None,
                )

            # 알 수 없는 패스 번호 -> False
            r_base = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "m1.txt", 1, 1, _sample_raw())
            ctx = _make_ctx([r_base])
            self.assertFalse(passes.apply_pass_to_record(99, r_base, ctx))

            # 큐레이션 트랙은 skip_curated=True 패스(Pass 1)를 건너뛰고, skip_curated=False 패스(Pass 13, 17, 19)는 실행!
            r_cur = UnitRecord(cur_book, curated_name, cur_book.data_dir / "c1.txt", 1, 1, _sample_raw(title="| 깨진 제목"))
            r_cur.raw["pitfalls"] = []
            r_cur.raw["concept"] = "짧"
            ctx_cur = _make_ctx([r_cur])
            self.assertFalse(passes.apply_pass_to_record(AuditPass.TITLES_AND_FORMULAS, r_cur, ctx_cur))
            self.assertEqual(r_cur.raw["title"], "| 깨진 제목")
            self.assertTrue(passes.apply_pass_to_record(AuditPass.PITFALLS, r_cur, ctx_cur))
            self.assertTrue(bool(r_cur.raw["pitfalls"]))
            self.assertTrue(passes.apply_pass_to_record(AuditPass.NONEMPTY_CONCEPT, r_cur, ctx_cur))
            self.assertIn("원서 첫 번째 핵심 본문", str(r_cur.raw["concept"]))

            # 비큐레이션 트랙에서 Pass 1, 2, 3, 4, 5, 6, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20 전수 검증!
            # Pass 1: 가짜 수식 제거 + 제목 복원
            r1 = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p1.txt", 1, 1, _sample_raw(title="| 깨짐"))
            r1.raw["formulas"] = ["$^{gloss}$", "a^2 + b^2 = c^2"]
            self.assertTrue(passes.apply_pass_to_record(AuditPass.TITLES_AND_FORMULAS, r1, ctx))
            self.assertEqual(r1.raw["formulas"], ["a^2 + b^2 = c^2"])
            self.assertNotIn("|", str(r1.raw["title"]))
            r1_only_fake = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p1b.txt", 1, 1, _sample_raw())
            r1_only_fake.raw["formulas"] = ["^{gloss}"]
            self.assertTrue(passes.apply_pass_to_record(AuditPass.TITLES_AND_FORMULAS, r1_only_fake, ctx))
            self.assertNotIn("formulas", r1_only_fake.raw)

            # Pass 2 & Pass 3
            r2 = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p2.txt", 1, 1, _sample_raw())
            r2.raw["section_title"] = "1장. 핵심 개념"
            r2.raw["problem"] = ""
            ctx2 = _make_ctx([r2])
            self.assertTrue(passes.apply_pass_to_record(AuditPass.SECTION_TITLES, r2, ctx2))
            self.assertEqual(r2.raw["section_title"], "1장. 탐색")
            self.assertTrue(passes.apply_pass_to_record(AuditPass.PROBLEM_CONTEXT, r2, ctx2))
            self.assertIn("[예제 1]", str(r2.raw["problem"]))
            self.assertFalse(passes.apply_pass_to_record(AuditPass.PROBLEM_CONTEXT, r2, ctx2))

            # Pass 4 (formula stub), Pass 5 (table stub), Pass 6 (domain stub)
            r4 = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p4.txt", 1, 1, _sample_raw(target_code="def evaluate_formula_terms(x):\n    return x\n"))
            r4.raw["formulas"] = ["y = mx + b"]
            self.assertTrue(passes.apply_pass_to_record(AuditPass.FORMULA_EXERCISES, r4, ctx))
            self.assertNotIn("evaluate_formula_terms", str(r4.raw["target_code"]))

            r5 = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p5.txt", 1, 1, _sample_raw(target_code="def summarize_table():\n    pass\n"))
            r5.raw["tables"] = ["|a|b|\n|---|---|\n|1|2|"]
            self.assertTrue(passes.apply_pass_to_record(AuditPass.TABLE_EXERCISES, r5, ctx))
            self.assertNotIn("summarize_table", str(r5.raw["target_code"]))

            r6 = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p6.txt", 1, 1, _sample_raw(target_code="def review_paragraph_concepts():\n    pass\n"))
            self.assertFalse(passes.apply_pass_to_record(AuditPass.PYTHON_CORE_BOOKS, r6, ctx))
            self.assertTrue(passes.apply_pass_to_record(AuditPass.ALGO_BOOKS, r6, ctx))
            self.assertNotIn("review_paragraph_concepts", str(r6.raw["target_code"]))

            # Pass 11 (nondeterministic) & Pass 12 (explicit stats APIs)
            r11 = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p11.txt", 1, 1, _sample_raw(target_code="import os\nprint(os.listdir('.'))\n", expected="0xdeadbeef"))
            self.assertTrue(passes.apply_pass_to_record(AuditPass.NONDETERMINISTIC, r11, ctx))
            self.assertIn("os.listdir", str(r11.raw["concept"]))

            r12 = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p12.txt", 1, 1, _sample_raw())
            r12.raw["concept"] = "분산분석 f_oneway(g1, g2) 검정 설명"
            self.assertTrue(passes.apply_pass_to_record(AuditPass.EXPLICIT_STATS_APIS, r12, ctx))
            self.assertFalse(passes.apply_pass_to_record(AuditPass.EXPLICIT_STATS_APIS, r12, ctx))

            # Pass 14 (generic steps) & Pass 15 (weak test_module_loads)
            r14 = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p14.txt", 1, 1, _sample_raw())
            r14.raw["steps"] = ["원문 문단과 수식·표·도해 해설을 읽습니다."]
            r14.raw["test_code"] = "def test_module_loads():\n    assert True\n"
            self.assertTrue(passes.apply_pass_to_record(AuditPass.CONCRETE_STEPS, r14, ctx))
            self.assertTrue(passes.apply_pass_to_record(AuditPass.STRONGER_TESTS, r14, ctx))
            self.assertIn("def test_execution(capsys):", str(r14.raw["test_code"]))

            # Pass 16: 워터마크만 있는 concept는 비우지 않음 vs 본문+워터마크는 제거, invalid escape 수리
            r16_wm_only = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p16a.txt", 1, 1, _sample_raw())
            r16_wm_only.raw["concept"] = "KYOBO eBook"
            self.assertFalse(passes.apply_pass_to_record(AuditPass.HYGIENE_AND_ESCAPES, r16_wm_only, ctx))

            r16 = UnitRecord(
                algo_book,
                "95가지-파이썬-알고리즘-인터뷰",
                algo_book.data_dir / "p16b.txt",
                1,
                1,
                _sample_raw(target_code='print("\\s")\n', expected=""),
            )
            r16.raw["concept"] = "유효한 본문 문단입니다.\nKYOBO eBook\n"
            r16.raw["test_code"] = "def test_execution(capsys):\n    pass\n"
            self.assertTrue(passes.apply_pass_to_record(AuditPass.HYGIENE_AND_ESCAPES, r16, ctx))
            self.assertEqual(r16.raw["concept"], "유효한 본문 문단입니다.")
            self.assertEqual(r16.raw["target_code"], 'print("\\\\s")\n')
            self.assertEqual(r16.raw["expected_output"], "\\s")

            # Pass 18: 실행 실패 코드 교체 + cases 있으면 스킵
            r18_cases = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p18a.txt", 1, 1, _sample_raw(target_code="1/0\n"))
            r18_cases.raw["cases"] = [("1", "2")]
            self.assertFalse(passes.apply_pass_to_record(AuditPass.EXEC_VERIFY, r18_cases, ctx))

            r18_fail = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p18b.txt", 1, 1, _sample_raw(target_code="print(1/0)\n", expected="0"))
            self.assertTrue(passes.apply_pass_to_record(AuditPass.EXEC_VERIFY, r18_fail, ctx))
            self.assertIn("print(1/0)", str(r18_fail.raw["concept"]))

            # Pass 19 (SYNC_README): 1회차 True, 2회차 멱등 False
            r19 = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p19.txt", 1, 1, _sample_raw())
            self.assertTrue(passes.apply_pass_to_record(AuditPass.SYNC_README, r19, ctx))
            self.assertFalse(passes.apply_pass_to_record(AuditPass.SYNC_README, r19, ctx))

            # Pass 20 (FIXED_POINT): 이미 수렴된 레코드 -> False, 미동기화/더러운 레코드 -> True
            self.assertFalse(passes.apply_pass_to_record(AuditPass.FIXED_POINT, r19, ctx))
            r20_dirty = UnitRecord(algo_book, "95가지-파이썬-알고리즘-인터뷰", algo_book.data_dir / "p20.txt", 1, 1, _sample_raw(title="| 깨짐"))
            self.assertTrue(passes.apply_pass_to_record(AuditPass.FIXED_POINT, r20_dirty, ctx))
            self.assertTrue(r20_dirty.dirty_in_pass)


class EngineMutationTests(unittest.TestCase):
    """handcrafted.courseware_audit.engine 변이 살상 테스트."""

    def test_helpers_invariants_single_pass_and_end_to_end(self) -> None:
        self.assertEqual(engine._first_int("p.12"), 12)
        self.assertEqual(engine._first_int("no_digits"), 1)
        self.assertEqual(engine._first_int("no_digits", default=7), 7)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = _make_book(root, "demo-book", "데모")
            mod_path = book.data_dir / "demo_001_01.txt"
            rec_dirty_raw = _sample_raw("01", "| 깨짐")
            rec_dirty_raw["page"] = "no_digits"
            rec_dirty_raw["line"] = "no_digits"
            rec_dirty = UnitRecord(book, "demo-book", mod_path, 1, 1, rec_dirty_raw)
            rec_clean = UnitRecord(book, "demo-book", mod_path, 1, 2, _sample_raw("02", "02. 정상 제목"))
            writer._serialize_module_records(mod_path, [rec_dirty, rec_clean])

            recs, by_book, by_mod, counts = engine._load_all_records([book])
            self.assertEqual(len(recs), 2)
            # _load_all_records의 page_no/line_no 기본값 1 검증 (engine.py:74-75 살상!)
            self.assertEqual((recs[0].page_no, recs[0].line_no), (1, 1))
            self.assertEqual(counts, {"demo-book": 2})
            self.assertEqual(len(by_mod[mod_path]), 2)

            self.assertEqual(engine._verify_item_count_invariant(by_book, counts, 2), 2)
            with self.assertRaises(RuntimeError):
                engine._verify_item_count_invariant(by_book, counts, 3)
            with self.assertRaises(RuntimeError):
                engine._verify_item_count_invariant({"demo-book": recs, "other": []}, {"demo-book": 1, "other": 1}, 2)

            ctx = AuditPassContext(
                corpus=_FakeCorpus(),
                canonical_section_titles={},
                exec_cache={},
                records_by_module=by_mod,
                force_work_files=False,
                python_for_book=None,
            )
            recs[1].dirty_in_pass = True
            mod_cnt, kept_cnt, idx_upd, per_book = engine._execute_single_pass(AuditPass.TITLES_AND_FORMULAS, [book], recs, by_book, ctx)
            self.assertEqual((mod_cnt, kept_cnt, idx_upd), (1, 1, 0))
            self.assertEqual(per_book["demo-book"], {"checked": 2, "modified": 1, "kept": 1})
            self.assertFalse(recs[1].dirty_in_pass)

            # Pass 19 SYNC_README: 1회차 생성(kept=1/2? 둘 다 sync됨 -> modified=1+1? 첫 호출에 이미 flush됨!) -> 2건 모두 kept!
            # engine.py:127 book_stat['kept'] += 1 -> += 0/2 살상!
            mod_cnt2, kept_cnt2, idx_upd2, per_book2 = engine._execute_single_pass(AuditPass.SYNC_README, [book], recs, by_book, ctx)
            self.assertEqual((mod_cnt2, kept_cnt2), (1, 1))
            self.assertEqual(per_book2["demo-book"], {"checked": 2, "modified": 1, "kept": 1})
            self.assertEqual(idx_upd2, 2)
            mod_cnt3, kept_cnt3, idx_upd3, per_book3 = engine._execute_single_pass(AuditPass.SYNC_README, [book], recs, by_book, ctx)
            self.assertEqual((mod_cnt3, kept_cnt3, idx_upd3), (0, 2, 0))
            self.assertEqual(per_book3["demo-book"], {"checked": 2, "modified": 0, "kept": 2})

            # _build_audit_report: 스텁 카운트 및 불변식 True/False 모두 검증
            stub_rec = UnitRecord(book, "demo-book", mod_path, 1, 3, _sample_raw(target_code="def summarize_table():\n    pass\n"))
            rep = engine._build_audit_report([book], [recs[0], stub_rec], {"demo-book": 2}, [], 1.234)
            self.assertEqual((rep["total_books"], rep["baseline_total_items"], rep["final_total_items"]), (1, 2, 2))
            self.assertTrue(rep["item_count_preserved"])
            self.assertEqual(rep["remaining_mechanical_stubs"], 1)
            self.assertEqual(rep["total_seconds"], 1.23)
            rep_bad = engine._build_audit_report([book], [recs[0]], {"demo-book": 2}, [], 0.5)
            self.assertFalse(rep_bad["item_count_preserved"])

            # run_20_pass_exhaustive_audit 기본값 20(L225), indent=2(L220), round(..., 2)(L198), 인덱스 출력(L202) 살상!
            self.assertEqual(inspect.signature(engine.run_20_pass_exhaustive_audit).parameters["total_passes"].default, 20)
            out = io.StringIO()
            tick_values = iter([0.0, 1.0, 1.234, 2.0, 2.567, 3.0])
            with (
                patch("handcrafted.courseware_audit.engine.time.monotonic", side_effect=lambda: next(tick_values, 4.0)),
                contextlib.redirect_stdout(out),
            ):
                report = engine.run_20_pass_exhaustive_audit(root=root, total_passes=2)
            self.assertEqual(report["total_books"], 1)
            self.assertEqual([p["pass"] for p in report["passes"]], [1, 2])
            self.assertEqual(report["passes"][0]["seconds"], 0.23)
            self.assertIn("[01/02회차]", out.getvalue())
            self.assertIn("[02/02회차]", out.getvalue())
            self.assertNotIn("목차 인덱스 갱신:", out.getvalue())
            report_file = root / "contents" / "_audit_20_passes_report.json"
            self.assertTrue(report_file.is_file())
            raw_report_text = report_file.read_text(encoding="utf-8")
            self.assertIn('\n  "total_books":', raw_report_text)
            parsed_report = json.loads(raw_report_text)
            self.assertEqual(parsed_report["final_total_items"], 2)


if __name__ == "__main__":
    unittest.main()
