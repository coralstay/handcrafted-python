# ---
# title: tests.test_handcrafted
# description: handcrafted 파이프라인 단위·통합 테스트 스위트 (카탈로그·스키마·생성기·OCR·통계·9대 규칙)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-18'
# updated_date: '2026-12-12'
# ---
# [왜] handcrafted 핵심 서브시스템(카탈로그·스키마·생성기·러너·프론트매터·OCR·통계·표본·9대 자동 판정)의
#   기능 계약과 회귀 방어를 표준 라이브러리 unittest로 검증한다.
#   참고: 블라디미르 코리코프 『단위 테스트』 Ch.2~4, source-header decision-1.
# [동작] 임시 워크스페이스 픽스처를 구성해 각 모듈 단위 동작과 CLI 통합 흐름을 실행·단언한다.
# [확인] 2026-12-12 기준 python3 -B -m unittest 및 pytest 전수 통과.
# [한계] 외부 네트워크 Gemini/vLLM 호출과 실제 macOS Vision OCR 바이너리는 모의 객체 또는 오프라인 입력으로 대체한다.
"""scripts/handcrafted 패키지 단위·통합 테스트 (표준 라이브러리 unittest).

실행: python3 -m unittest discover -s scripts/tests
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path, PurePosixPath

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted import audit, frontmatter, ingest, locate, runner  # noqa: E402
from handcrafted.catalog import discover_books, find_book, loose_pdfs  # noqa: E402
from handcrafted.cli import main as cli_main  # noqa: E402
from handcrafted.doctree_bridge import doctree_bin  # noqa: E402
from handcrafted.generator import generate_book, generate_for_item_file  # noqa: E402
from handcrafted.newbook import create_item  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402
from handcrafted.schema import slug_from_title  # noqa: E402

BOOK = "파이썬-200제"
ITEM1 = "001_덧셈_함수_만들기"

DATA_MODULE = textwrap.dedent("""
    ITEMS = [
        {
            "section_dir": "01_기초",
            "section_title": "1장. 기초",
            "num": "001",
            "title": "001. 덧셈 함수 만들기",
            "page": "p.12",
            "line": "5",
            "concept": "- 두 정수를 더해 반환하는 가장 단순한 순수 함수입니다.",
            "target_code": "import json\\ndef add(a, b):\\n    return a + b\\n\\n\\nif __name__ == '__main__':\\n    print(add(1, 2))\\n",
            "expected_output": "3",
            "steps": ["Step 1: add 함수를 정의합니다."],
            "pitfalls": ["문자열을 넣으면 연결이 됩니다."],
            "refs": ["https://docs.python.org/3/", {"title": "튜토리얼", "url": "https://docs.python.org/3/tutorial/"}],
        },
        {
            "section_dir": "01_기초",
            "section_title": "1장. 기초",
            "num": "002",
            "slug": "곱셈",
            "title": "002. 곱셈",
            "page": "p.15",
            "line": "10",
            "concept": "- 두 정수를 입력받아 곱을 출력합니다.",
            "problem": "두 정수 a, b가 한 줄에 주어진다. a*b를 출력하라.",
            "target_code": "a, b = map(int, input().split())\\nprint(a * b)\\n",
            "cases": [{"input": "2 3", "output": "6"}, {"input": "4 5\\n", "output": "20"}],
            "extra_files": {"data.txt": "1 2 3\\n"},
        },
        {
            "section_dir": "02_동봉소스",
            "section_title": "2장. 동봉 소스",
            "num": "01",
            "title": "1. 공식 예제",
            "page": "p.20",
            "line": "1",
            "concept": "- 책과 함께 배포된 공식 예제 코드를 그대로 따라 칩니다.",
            "source_files": ["code/ch02/hello.py"],
            "expected_output": "hello",
        },
    ]
""")


class ProjectCase(unittest.TestCase):
    """임시 handcrafted 프로젝트(6개 표준 디렉토리)를 만드는 공통 픽스처."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve() / "handcrafted-python"
        for name in ("content_data", "contents", "practice", "scripts", "tips", ".opensource"):
            (self.tmp / name).mkdir(parents=True)
        self.layout = Layout(self.tmp)
        os.environ["HANDCRAFTED_ROOT"] = str(self.tmp)

        book_contents = self.tmp / "contents" / BOOK
        (book_contents / "code" / "ch02").mkdir(parents=True)
        (book_contents / f"{BOOK}.pdf").write_bytes(b"%PDF-1.7\n")
        (book_contents / "code" / "ch02" / "hello.py").write_text("print('hello')\n", encoding="utf-8")
        data = self.tmp / "content_data" / BOOK
        data.mkdir()
        (data / "__init__.py").write_text(
            'BOOK = {"title": "파이썬 200제", "author": "홍길동", "publisher": "출판사"}\n', encoding="utf-8"
        )
        (data / f"{BOOK}_012_05.py").write_text(DATA_MODULE, encoding="utf-8")
        self.cwd = os.getcwd()
        os.chdir(self.tmp)

    def tearDown(self) -> None:
        os.chdir(self.cwd)
        os.environ.pop("HANDCRAFTED_ROOT", None)
        for path in self.tmp.rglob("*"):
            if path.is_file() and not path.is_symlink():
                path.chmod(0o644)
        shutil.rmtree(self.tmp.parent, ignore_errors=True)

    def cli(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli_main(["--root", str(self.tmp), *argv])
        return code, out.getvalue()

    def item_dir(self, name: str = ITEM1, section: str = "01_기초") -> Path:
        return self.tmp / "practice" / BOOK / section / name

    def generate(self, force: bool = False):
        book = discover_books(self.layout)[0]
        return generate_book(book, book.load().items, root=self.tmp, force=force)


class NamingAndPathsTest(ProjectCase):
    def test_item_filename_format(self) -> None:
        fname = self.layout.make_item_filename("머신러닝", 38, 12)
        self.assertEqual(fname, "머신러닝_038_12.txt")
        self.assertEqual(self.layout.make_item_filename("머신러닝", 38, 12, ext=".py"), "머신러닝_038_12.py")
        self.assertEqual(self.layout.parse_item_filename("머신러닝_038_12.txt"), ("머신러닝", 38, 12))
        self.assertEqual(self.layout.parse_item_filename("머신러닝_038_12.py"), ("머신러닝", 38, 12))

    def test_single_item_auto_page_line(self) -> None:
        item_data = textwrap.dedent("""
            ITEM = {
                "section_dir": "01_기초",
                "section_title": "1장. 기초",
                "num": "01",
                "title": "단일 예제",
                "concept": "- 단일 예제 설명문입니다 충분히 김",
                "target_code": "x = 10\\n",
            }
        """)
        fpath = self.tmp / "content_data" / BOOK / f"{BOOK}_042_07.py"
        fpath.write_text(item_data, encoding="utf-8")
        book = discover_books(self.layout)[0]
        report = book.load()
        self.assertTrue(report.ok, report.issues)
        single = next(i for i in report.items if i.title == "단일 예제")
        self.assertEqual(single.page, "p.42")
        self.assertEqual(single.line, "7")


class CatalogTest(ProjectCase):
    def test_book_directory_is_pdf_name_without_slug(self) -> None:
        books = discover_books(self.layout)
        self.assertEqual([b.rel for b in books], [PurePosixPath(BOOK)])
        book = books[0]
        self.assertEqual(book.citation, "《파이썬 200제》(홍길동 저, 출판사)")
        self.assertEqual(book.pdfs, [self.tmp / "contents" / BOOK / f"{BOOK}.pdf"])
        self.assertEqual(book.practice_dir, self.tmp / "practice" / BOOK)
        self.assertEqual(find_book(self.layout, "200제"), book)

    def test_title_falls_back_to_directory_name(self) -> None:
        (self.tmp / "content_data" / BOOK / "__init__.py").unlink()
        self.assertEqual(discover_books(self.layout)[0].title, "파이썬 200제")

    def test_empty_category_dirs_are_not_books_and_loose_pdfs_reported(self) -> None:
        (self.tmp / "content_data" / "ml").mkdir()
        (self.tmp / "contents" / "flat.pdf").write_bytes(b"%PDF")
        self.assertEqual(len(discover_books(self.layout)), 1)
        self.assertEqual(loose_pdfs(self.layout), [self.tmp / "contents" / "flat.pdf"])


class SchemaTest(ProjectCase):
    def test_valid_items_optional_fields_and_slug(self) -> None:
        report = discover_books(self.layout)[0].load()
        self.assertTrue(report.ok, report.issues)
        first, second, third = report.items
        self.assertEqual([i.item_dir for i in report.items], [ITEM1, "002_곱셈", "01_공식_예제"])
        self.assertEqual(first.refs[1], ("튜토리얼", "https://docs.python.org/3/tutorial/"))
        self.assertEqual(second.cases, (("2 3", "6"), ("4 5\n", "20")))
        self.assertEqual(second.extra_files, (("data.txt", "1 2 3\n"),))
        self.assertEqual(third.target_code, "print('hello')")
        self.assertEqual(slug_from_title("1.2 리스트 컴프리헨션!"), "리스트_컴프리헨션")

    def test_violations_are_reported(self) -> None:
        (self.tmp / "content_data" / BOOK / "ch02.py").write_text(
            textwrap.dedent("""
            ITEMS = [
                {"section_dir": "01_기초", "section_title": "x", "num": "001", "title": "중복",
                 "concept": "충분히 긴 설명입니다 정말로", "target_code": "print(1)"},
                {"section_dir": "02", "section_title": "x", "num": "a1", "title": "t",
                 "concept": "짧음", "target_code": "def broken(:\\n", "oops": 1,
                 "cases": [{"input": "1"}], "extra_files": {"main.py": "x"}, "refs": [1]},
                {"section_dir": "03", "section_title": "x", "num": "1", "title": "없는 소스",
                 "concept": "동봉 소스 파일이 없는 경우", "source_files": ["../../etc/passwd"]},
            ]
        """),
            encoding="utf-8",
        )
        report = discover_books(self.layout)[0].load()
        fields = sorted({i.field for i in report.issues})
        self.assertEqual(fields, ["*", "cases", "concept", "extra_files", "num", "refs", "source_files", "target_code"])
        self.assertTrue(any("중복" in i.message for i in report.issues))

    def test_import_error_is_reported_not_raised(self) -> None:
        (self.tmp / "content_data" / BOOK / "ch09.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
        report = discover_books(self.layout)[0].load()
        self.assertTrue(any(i.field == "import" for i in report.issues))


class GeneratorTest(ProjectCase):
    def test_generates_item_package_and_scripts(self) -> None:
        stats = self.generate()
        self.assertEqual(stats.items, 3)
        item = self.item_dir()
        for name in ("README.md", "main.py", "test_main.py", "test.py"):
            self.assertTrue((item / name).is_file(), name)
        self.assertFalse((item / "PITFALLS.md").exists(), "PITFALLS.md는 doctree practice가 만든다")
        self.assertEqual((item / "README.md").stat().st_mode & 0o777, 0o444)
        self.assertEqual((item / "main.py").stat().st_mode & 0o777, 0o644)
        readme = (item / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"@path: practice/{BOOK}/01_기초/{ITEM1}/README.md", readme)
        self.assertIn("@book: 《파이썬 200제》(홍길동 저, 출판사)", readme)
        self.assertIn("## 주의할 점\n- 문자열을 넣으면 연결이 됩니다.", readme)
        self.assertIn("## 파이썬 대가들의 조언 (Words from the Masters)", readme)
        self.assertIn("https://peps.python.org/pep-0008/", readme)
        self.assertIn("- [튜토리얼](https://docs.python.org/3/tutorial/)", readme)
        self.assertIn("# Step 1: add 함수를 정의합니다.", (item / "main.py").read_text(encoding="utf-8"))

        script_file = self.tmp / "scripts" / BOOK / f"{BOOK}_012_05.py"
        self.assertTrue(script_file.is_file(), f"{script_file} 이 생성되어야 합니다.")

    def test_individual_script_execution(self) -> None:
        self.generate()
        script_file = self.tmp / "scripts" / BOOK / f"{BOOK}_012_05.py"
        stats = generate_for_item_file(script_file, root=self.tmp)
        self.assertGreater(stats.items, 0)

    def test_cases_problem_extra_files_and_source_files(self) -> None:
        self.generate()
        item = self.item_dir("002_곱셈")
        self.assertEqual((item / "cases" / "01.in").read_text(encoding="utf-8"), "2 3\n")
        self.assertEqual((item / "cases" / "02.out").read_text(encoding="utf-8"), "20\n")
        self.assertEqual((item / "data.txt").read_text(encoding="utf-8"), "1 2 3\n")
        self.assertTrue((item / ".skeleton" / "data.txt").is_file())
        self.assertIn("# --- 문제 ---", (item / "main.py").read_text(encoding="utf-8"))

        (item / "main.py").write_text("a, b = map(int, input().split())\nprint(a * b)\n", encoding="utf-8")
        passing = subprocess.run([sys.executable, "test_main.py"], cwd=item, capture_output=True, text=True)
        self.assertEqual(passing.returncode, 0, passing.stderr)
        src_readme = (self.item_dir("01_공식_예제", "02_동봉소스") / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"`contents/{BOOK}/code/ch02/hello.py`", src_readme)
        self.assertIn("print('hello')", src_readme)


@unittest.skipUnless(doctree_bin(), "doctree가 PATH에 없음")
class DoctreeIntegrationTest(ProjectCase):
    def test_generate_backfills_with_doctree_and_reset_py_restores(self) -> None:
        code, out = self.cli("generate", BOOK)
        self.assertEqual(code, 0, out)
        item = self.item_dir()
        self.assertTrue((item / "PITFALLS.md").is_file())
        skeleton = (item / ".skeleton" / "main.py").read_text(encoding="utf-8")
        self.assertEqual(skeleton, (item / "main.py").read_text(encoding="utf-8"))
        (item / "main.py").write_text("print('수정')\n", encoding="utf-8")
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS_DIR / "reset.py"),
                "--root",
                str(self.tmp),
                f"practice/{BOOK}/01_기초/{ITEM1}",
            ],
            cwd=self.tmp,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((item / "main.py").read_text(encoding="utf-8"), skeleton)


class RunnerTest(ProjectCase):
    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(self.cli("generate", BOOK, "--no-doctree")[0], 0)

    def test_run_and_test(self) -> None:
        item = self.item_dir()
        (item / "main.py").write_text("def add(a, b):\n    return a + b\n\nprint(add(1, 2))\n", encoding="utf-8")
        rel = f"{BOOK}/01_기초/{ITEM1}"
        out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "hc"), "--root", str(self.tmp), "run", rel],
            capture_output=True,
            text=True,
        )
        self.assertEqual(out.stdout.strip(), "3")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(runner.test(self.layout, f"practice/{rel}"), 0)

    def test_missing_target(self) -> None:
        from handcrafted.atomic import EXIT_PRECONDITION

        code, out = self.cli("run", "없는/경로")
        self.assertEqual(code, EXIT_PRECONDITION)
        self.assertIn("실습 경로를 찾을 수 없습니다", out)


class LocateAuditTest(ProjectCase):
    def setUp(self) -> None:
        super().setUp()
        self.cli("generate", BOOK, "--no-doctree")

    def test_locate_path_and_search_and_tree(self) -> None:
        loc = locate.locate_path(self.layout, self.item_dir() / "main.py")
        self.assertEqual((loc.chapter, loc.item, loc.page), ("1장. 기초", "001. 덧셈 함수 만들기", "p.12"))
        self.assertIn("012_05.py", loc.source)
        self.assertEqual([r.item for r in locate.search(self.layout, "곱셈")], ["002. 곱셈"])
        self.assertIn("(2/2개 생성)", locate.tree(self.layout))

    def test_audit_detects_problems_runs_tests_and_writes_report(self) -> None:
        result = audit.audit_all(self.layout)[0]
        self.assertTrue(result.ok, result)
        result = audit.audit_all(self.layout, run_tests=True)[0]
        self.assertEqual(len(result.test_failures), 1, "곱셈 예제 입출력 실패")
        (self.item_dir() / "test_main.py").unlink()
        (self.item_dir() / "main.py").write_text("def x(:\n", encoding="utf-8")
        stray = self.tmp / "practice" / BOOK / "99_기타" / "01_x"
        stray.mkdir(parents=True)
        (stray / "main.py").write_text("print(1)\n", encoding="utf-8")
        result = audit.audit_all(self.layout)[0]
        self.assertEqual((len(result.missing), len(result.syntax_errors)), (1, 1))
        self.assertEqual(result.untracked, [f"practice/{BOOK}/99_기타/01_x"])
        self.assertTrue(stray.is_dir())
        code, out = self.cli("audit", "--report")
        self.assertEqual(code, 1)
        self.assertIn("구문 오류", (self.tmp / "audit_report.txt").read_text(encoding="utf-8"))


class FrontmatterTest(ProjectCase):
    def test_apply_all_is_idempotent_and_keeps_mode(self) -> None:
        self.generate()
        pitfalls = self.item_dir() / "PITFALLS.md"
        pitfalls.write_text("# ⚠️ 함정\n", encoding="utf-8")
        pitfalls.chmod(0o444)
        loose = self.tmp / "practice" / "01_starter" / "01" / "main.py"
        loose.parent.mkdir(parents=True)
        loose.write_text("#!/usr/bin/env python3\nprint(1)\n", encoding="utf-8")
        scanned, updated = frontmatter.apply_all(self.layout)
        self.assertGreaterEqual(updated, 2)
        text = pitfalls.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("<!--\n"))
        self.assertIn(f"@path: practice/{BOOK}/01_기초/{ITEM1}/PITFALLS.md", text)
        self.assertEqual(pitfalls.stat().st_mode & 0o777, 0o444)
        self.assertTrue(loose.read_text(encoding="utf-8").startswith("#!/usr/bin/env python3\n# ===="))
        self.assertIn("@book: handcrafted-python", loose.read_text(encoding="utf-8"))
        self.assertEqual(frontmatter.apply_all(self.layout), (scanned, 0))


class NewContentAndEntryScriptsTest(ProjectCase):
    def test_new_content_creates_files(self) -> None:
        data_f, script_f = create_item(self.layout, PurePosixPath("새책"), 38, 12, item_title="새 예제")
        self.assertTrue(data_f.is_file())
        self.assertTrue(script_f.is_file())
        self.assertEqual(data_f.name, "새책_038_12.txt")
        self.assertEqual(script_f.name, "새책_038_12.py")
        self.assertIn("038_12.py", script_f.read_text(encoding="utf-8"))

    def test_r_code_page_generates_r_and_python_translation_in_readme(self) -> None:
        r_snippet = "> iris.tree <- ctree(Species ~ ., data=iris)\n> plot(iris.tree)"
        data_f, _ = create_item(
            self.layout,
            PurePosixPath(BOOK),
            555,
            1,
            num="003",
            item_title="의사결정나무 ctree 파이썬 변환",
            r_code=r_snippet,
        )
        self.assertEqual(data_f.suffix, ".txt")
        self.assertIn("=== R_CODE ===", data_f.read_text(encoding="utf-8"))
        code, out = self.cli("validate", BOOK, "--run")
        self.assertEqual(code, 0, out)
        self.generate(force=True)
        r_item = self.item_dir("003_의사결정나무_ctree_파이썬_변환")
        readme_txt = (r_item / "README.md").read_text(encoding="utf-8")
        main_txt = (r_item / "main.py").read_text(encoding="utf-8")
        self.assertIn("## 원서 원본 코드 (`R`)", readme_txt)
        self.assertIn("```r\n> iris.tree <- ctree(Species ~ ., data=iris)", readme_txt)
        self.assertIn("## 따라 칠 파이썬 변환 목표 코드 (`main.py`)", readme_txt)
        self.assertIn("def classify_iris(", readme_txt)
        self.assertIn("# --- 원서 원본 코드 (R) ---", main_txt)

    def test_parse_book_pages_into_chapter_section_paragraph_units_and_readme(self) -> None:
        ocr_dir = self.tmp / "contents" / BOOK / ".ocr" / BOOK
        ocr_dir.mkdir(parents=True, exist_ok=True)
        (ocr_dir / "page_0050.md").write_text(
            "# 2장 데이터 분석과 모델링\n\n"
            "## 2.1 시그모이드 수식과 성능 표\n\n"
            "로지스틱 회귀는 입력을 0과 1 사이의 확률로 변환하는 분류 모형입니다.\n\n"
            "$$h(x) = \\frac{1}{1 + e^{-x}}$$\n\n"
            "| 모델 | 정확도 |\n"
            "| --- | --- |\n"
            "| 로지스틱 | 0.92 |\n"
            "| 결정트리 | 0.89 |\n\n"
            "```figure\n"
            "유형: 그래프 (Graph)\n"
            "캡션: 그림 2-1 시그모이드 곡선\n"
            "요소: x축 입력값, y축 확률 h(x)\n"
            "핵심 내용: x=0일 때 h(0)=0.5를 지나는 S자 곡선\n"
            "```\n\n"
            "```python\n"
            "import math\n\n"
            "def sigmoid_zero() -> float:\n"
            "    return round(1 / (1 + math.exp(0)), 2)\n\n"
            "if __name__ == '__main__':\n"
            "    print(sigmoid_zero())\n"
            "```\n",
            encoding="utf-8",
        )
        (ocr_dir / "page_0051.md").write_text(
            "## 2.2 의사결정나무 R 코드 실습\n\n"
            "원서의 R 조건부 추론 나무(ctree) 예제를 파이썬으로 해석해 타이핑합니다.\n\n"
            "```r\n"
            "> iris.tree <- ctree(Species ~ ., data=iris)\n"
            "> plot(iris.tree)\n"
            "```\n",
            encoding="utf-8",
        )

        code, out = self.cli("parse", BOOK, "--start", "50", "--end", "51", "--generate", "--force")
        self.assertEqual(code, 0, out)
        self.assertIn("문단 실습 항목 총 2개 생성", out)

        v_code, v_out = self.cli("validate", BOOK, "--run")
        self.assertEqual(v_code, 0, v_out)

        ch2_dir = self.tmp / "practice" / BOOK / "02_데이터_분석과_모델링"
        self.assertTrue(ch2_dir.is_dir())
        unit_dirs = sorted(p for p in ch2_dir.iterdir() if p.is_dir())
        self.assertEqual(len(unit_dirs), 2)

        readme1 = (unit_dirs[0] / "README.md").read_text(encoding="utf-8")
        self.assertIn("## 수식 (Formulas)", readme1)
        self.assertIn("$$h(x) = \\frac{1}{1 + e^{-x}}$$", readme1)
        self.assertIn("## 표 (Tables)", readme1)
        self.assertIn("| 로지스틱 | 0.92 |", readme1)
        self.assertIn("## 그림 · 차트 · 그래프 (Figures & Graphs)", readme1)
        self.assertIn("그림 2-1 시그모이드 곡선", readme1)
        self.assertIn("def sigmoid_zero()", readme1)

        readme2 = (unit_dirs[1] / "README.md").read_text(encoding="utf-8")
        self.assertIn("## 원서 원본 코드 (`R`)", readme2)
        self.assertIn("iris.tree <- ctree(Species ~ ., data=iris)", readme2)
        self.assertIn("## 따라 칠 파이썬 변환 목표 코드 (`main.py`)", readme2)
        self.assertIn("def classify_iris(", readme2)


class OcrEngineTest(ProjectCase):
    def test_clean_ocr_text(self) -> None:
        raw = "KYOBO eBook\n62210583731\n26.09.12\n1080\n691\nBcel\n2077-92-12\n\n\ndef add(a, b):\n    return a + b\n\n=== PAGE 38 ==="
        cleaned = ingest.clean_ocr_text(raw)
        self.assertNotIn("KYOBO", cleaned)
        self.assertNotIn("62210583731", cleaned)
        self.assertNotIn("26.09.12", cleaned)
        self.assertNotIn("1080", cleaned)
        self.assertNotIn("Bcel", cleaned)
        self.assertIn("def add(a, b):", cleaned)

    def test_strip_code_line_numbers(self) -> None:
        raw_code = "1: import sys\n2: def solve():\n03:    return 42"
        stripped = ingest.strip_code_line_numbers(raw_code)
        self.assertEqual(stripped, "import sys\ndef solve():\n   return 42")

    def test_search_and_export_ocr(self) -> None:
        ocr_dir = self.tmp / "contents" / BOOK / ".ocr" / BOOK
        ocr_dir.mkdir(parents=True)
        (ocr_dir / "page_0038.txt").write_text("Line 1\nLine 2: raw_ocr_keyword = 100\nLine 3\n", encoding="utf-8")
        (ocr_dir / "page_0038.md").write_text("Line 1\nLine 2: verified_vlm_keyword = 100\nLine 3\n", encoding="utf-8")
        (ocr_dir / "page_0039.failed.md").write_text("quarantined_keyword = 999\n", encoding="utf-8")
        # 검증된 page_0038.md 가 page_0038.txt 보다 우선 탐색되고, 격리된 page_0039.failed.md 는 무시되어야 함
        results = ingest.search_ocr(self.layout, BOOK, "verified_vlm_keyword")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].page, 38)
        self.assertEqual(results[0].line, 2)
        self.assertEqual(len(ingest.search_ocr(self.layout, BOOK, "raw_ocr_keyword")), 0)
        self.assertEqual(len(ingest.search_ocr(self.layout, BOOK, "quarantined_keyword")), 0)

        md_path = ingest.export_markdown(self.layout, BOOK)
        self.assertTrue(md_path.is_file())
        exported = md_path.read_text(encoding="utf-8")
        self.assertIn("## Page 38", exported)
        self.assertIn("verified_vlm_keyword", exported)
        self.assertNotIn("quarantined_keyword", exported)

        # 신규 .ocr.txt 및 Stage 1-B .vlm.txt 우선순위 + === HEADER === 무손실 .txt IR 왕복 검증
        (ocr_dir / "page_0040.ocr.txt").write_text("p40 raw_ocr\n", encoding="utf-8")
        (ocr_dir / "page_0040.vlm.txt").write_text("p40 verified_vlm_plain\n", encoding="utf-8")
        self.assertEqual(len(ingest.search_ocr(self.layout, BOOK, "verified_vlm_plain")), 1)
        self.assertEqual(len(ingest.search_ocr(self.layout, BOOK, "raw_ocr")), 0)

        from handcrafted.loader import format_items_txt, parse_items_txt

        raw_ir = {
            "section_dir": "01_기초",
            "section_title": "1장. 기초",
            "num": "01",
            "title": "충돌방지",
            "concept": "설명\n=== TARGET_CODE ===\n=== CONCEPT ===\n위험줄",
            "target_code": "x = 1\n",
            "tables": ["| a | b |\n|---|---|\n| 1 | 2 |"],
            "advice": [{"author": "A", "quote": "Q", "source": "S", "url": "https://example.com"}],
        }
        dumped = format_items_txt([raw_ir], header_comment="IR roundtrip test")
        parsed_back = parse_items_txt(dumped)
        self.assertEqual(parsed_back, [raw_ir])


class SampleStatsTest(unittest.TestCase):
    def test_sample_size_formulas(self) -> None:
        from handcrafted import stats

        self.assertAlmostEqual(stats.z(1 - 0.0005 / 2), 3.4808, places=3)
        self.assertEqual(stats.n_zero_failure(0.05, 0.0005), 149)
        self.assertEqual(stats.n_estimate(0.05, 0.0005, population=7344), 1041)
        n, k = stats.n_binomial_exact(0.90, 0.97, 0.0005, 0.95)
        self.assertEqual((n, k), (303, 289))
        self.assertLessEqual(stats.binom_sf(k, n, 0.90), 0.0005)
        self.assertGreaterEqual(stats.binom_sf(k, n, 0.97), 0.95)

    def test_exact_tests(self) -> None:
        from handcrafted import stats

        lo, hi = stats.clopper_pearson(149, 149, 0.0005)
        self.assertAlmostEqual(hi, 1.0)
        self.assertGreater(lo, 0.94)
        self.assertLess(stats.mcnemar_exact(30, 1), 0.0005)
        self.assertGreater(stats.mcnemar_exact(5, 5), 0.5)
        self.assertEqual(stats.holm({"a": 0.0001, "b": 0.0002, "c": 0.1}, 0.0005), {"a": True, "b": True, "c": False})

    def test_sequential_plan_30rounds_p98(self) -> None:
        from handcrafted import stats

        sp = stats.sequential_plan(rounds=30, per_round=50, p0=0.98, p1=0.995, alpha=0.0005)
        self.assertEqual(sp.ns[0], 50)
        self.assertEqual(sp.ns[-1], 1500)
        self.assertIsNone(sp.ks[0])  # 50쪽에서는 0.98^50 > α_look 이므로 조기 종료 불가
        self.assertEqual(sp.ks[8], 450)  # 9라운드(450쪽) 무결점 조기 종료
        self.assertEqual(sp.ks[-1], 1489)  # 30라운드(1500쪽) 최대 11쪽 실패 허용
        self.assertLessEqual(sp.type1_exact, 0.0005)
        self.assertGreaterEqual(sp.power_exact, 0.94)
        self.assertEqual(sp.futility_max_failures, 12)
        self.assertLess(sp.expected_n_h0, 700)  # 무익 중단 흡수로 H0 기대 표본수 절감

        p_val, (ci_low, ci_high) = stats.sequential_p_and_ci(sp.ns, sp.ks, 9, 450, p0=0.98, alpha=0.0005)
        self.assertLessEqual(p_val, 0.0005)
        self.assertGreaterEqual(ci_low, 0.98)
        self.assertEqual(ci_high, 1.0)

        # 실패가 발생한 라운드(예: 30라운드 1490/1500)에서도 ci_low <= p_hat <= ci_high 가 엄밀히 성립하는지 검증
        _, (ci_lo_30, ci_hi_30) = stats.sequential_p_and_ci(sp.ns, sp.ks, 30, 1490, p0=0.98, alpha=0.0005)
        self.assertLessEqual(ci_lo_30, 1490 / 1500)
        self.assertGreaterEqual(ci_hi_30, 1490 / 1500)

        est, (lo, hi) = stats.cluster_ratio_ci([9] * 49 + [8], [9] * 50, alpha=0.0005)
        self.assertAlmostEqual(est, (49 * 9 + 8) / (50 * 9))
        self.assertLess(lo, est)
        self.assertLessEqual(hi, 1.0)

        # 전 페이지 100% 통과(군집 간 분산 s2=0)일 때도 신뢰구간 폭이 0으로 붕괴하지 않고 Clopper-Pearson 하한을 제공하는지 검증
        est100, (lo100, hi100) = stats.cluster_ratio_ci([10] * 20, [10] * 20, alpha=0.0005)
        self.assertEqual(est100, 1.0)
        self.assertEqual(hi100, 1.0)
        self.assertLess(lo100, 1.0)
        self.assertGreater(lo100, 0.65)

        # PPI 보정 및 층별 게이트 검증
        ppi = stats.ppi_rectified_ci(0.99, (0.982, 0.998), assumed_max_false_pass=0.01)
        self.assertAlmostEqual(float(ppi["p_ppi"]), 0.98)
        gate_ok = stats.check_stratum_gate({"BookA": [True] * 10, "BookB": [True] * 5})
        self.assertTrue(gate_ok["passed"])
        gate_bad = stats.check_stratum_gate({"BookA": [True] * 10, "BookB": [False, False, True, True, True]})
        self.assertFalse(gate_bad["passed"])


class SamplingTest(unittest.TestCase):
    def test_allocation_and_permutation_reproducible(self) -> None:
        from handcrafted import sampling

        books = [sampling.Book("a", "a.pdf", 700), sampling.Book("b", "b.pdf", 290), sampling.Book("c", "c.pdf", 10)]
        alloc = sampling.allocate(books, 100)
        self.assertEqual(sum(alloc.values()), 100)
        self.assertEqual(alloc, {"a": 70, "b": 29, "c": 1})

        # min_per_book=1 일 때 소형 도서 강제 배정이 대형 도서의 몫을 부당하게 깎지 않는지 검증
        b2 = [
            sampling.Book("big", "1.pdf", 800),
            sampling.Book("mid", "2.pdf", 190),
            sampling.Book("tiny", "3.pdf", 10),
        ]
        a20 = sampling.allocate(b2, 20, min_per_book=1)
        self.assertEqual(a20["tiny"], 1)
        self.assertGreaterEqual(a20["big"], 15)

        # 30라운드 누적 반올림 오차 보정(prev_allocated) 검증
        cum: dict[str, int] = {b.name: 0 for b in books}
        for _ in range(30):
            r_alloc = sampling.allocate(books, 50, min_per_book=1, prev_allocated=cum)
            for k, v in r_alloc.items():
                cum[k] += v
        self.assertEqual(sum(cum.values()), 1500)
        self.assertAlmostEqual(cum["c"], 30, delta=15)  # min_per_book=1 이므로 최소 30쪽

        p1 = sampling.stratum_permutation(42, books[0])
        self.assertEqual(p1, sampling.stratum_permutation(42, books[0]))
        self.assertNotEqual(p1, sampling.stratum_permutation(43, books[0]))
        self.assertEqual(sorted(p1), list(range(1, 701)))

        # ADP 필기 도서의 R 코드 포함 페이지 자동 제외 검증
        r_page_txt = "> iris.tree <- ctree(Species ~ ., data=iris)\n> plot(iris.tree)\nlibrary(party)"
        theory_txt = "05. 아래에서 설명하고 있는 데이터 레이크(Data Lake)의 개념과 하둡(HDFS) 아키텍처를 서술하시오."
        self.assertTrue(sampling.is_adp_r_code_page("ADP-필기-데이터-분석-전문가", r_page_txt))
        self.assertFalse(sampling.is_adp_r_code_page("ADP-필기-데이터-분석-전문가", theory_txt))
        self.assertFalse(sampling.is_adp_r_code_page("flunt-python", r_page_txt))


class BenchmarkScoringTest(unittest.TestCase):
    CRIT = {
        "text_cer_max": 0.02,
        "code_cer_max": 0.02,
        "code_must_parse": True,
        "table_cell_f1_min": 0.95,
        "formula_sim_min": 0.95,
        "facts_recall_min": 0.9,
    }
    GT = (
        "## 3.2 시그모이드\n\n시그모이드 함수는 다음과 같다.\n\n$$h(x) = \\frac{1}{1+\\exp(-x)}$$\n\n"
        "```python\ndef sigmoid(x):\n    return 1 / (1 + np.exp(-x))\n```\n\n"
        "| x1 | x2 | y |\n|---|---|---|\n| 0 | 0 | 0 |\n| 1 | 1 | 1 |\n\n"
        "```figure\ntype: graph\nx_axis: x, -6~6\ny_axis: y, 0~1\n```\n"
    )
    LABELS = {"elements": ["text", "formula", "code", "table", "graph"], "facts": {"graph": ["x_axis: x", "0~1"]}}

    def test_perfect_and_broken_candidates(self) -> None:
        from handcrafted.benchmark import score_page, split_parts

        parts = split_parts(self.GT)
        self.assertEqual(len(parts.code), 1)
        self.assertEqual(len(parts.tables), 1)
        self.assertEqual(len(parts.formulas), 1)
        self.assertEqual(len(parts.figures), 1)

        good = score_page(self.GT, self.GT, self.LABELS, self.CRIT, engine="x", structured=True)
        self.assertTrue(good.passed, good.checks)

        broken = self.GT.replace("    return", "  retrun").replace("| 1 | 1 | 1 |", "| 1 1 1 |")
        bad = score_page(broken, self.GT, self.LABELS, self.CRIT, engine="x", structured=True)
        self.assertFalse(bad.passed)
        self.assertFalse(bad.checks["code"])
        self.assertFalse(bad.checks["table"])

    def test_unstructured_ocr_code_heuristic(self) -> None:
        from handcrafted.benchmark import split_parts

        ocr = "설명 문장입니다.\n    def sigmoid(x):\n        return 1 / (1 + np.exp(-x))\n다음 설명."
        parts = split_parts(ocr, structured=False)
        self.assertEqual(parts.code, ["def sigmoid(x):\n    return 1 / (1 + np.exp(-x))"])

    def test_vlm_helpers(self) -> None:
        from handcrafted import copyrisk
        from handcrafted.vlm import _strip_md_for_diff, extract_disagreements, parse_elements, strip_outer_fence

        self.assertEqual(parse_elements('{"elements": ["chart", "text", "bogus"]}'), ["chart", "text"])
        self.assertEqual(strip_outer_fence("```markdown\n# T\n```"), "# T")
        # 전체를 감싼 코드펜스가 아닐 때 내부 내용이 잘리지 않는지 확인
        mixed_fence = "서문 텍스트\n```python\nx = 1\n```\n결론 텍스트"
        self.assertEqual(strip_outer_fence(mixed_fence), mixed_fence)

        # 코드블록 내부의 __init__, **kwargs, # 주석이 훼손되지 않고 figure 블록 및 R->Python 변환 블록은 diff에서 제외되는지 확인
        code_md = (
            "```python\ndef __init__(self, **kwargs):\n    # 초기화\n    return 2**8\n```\n"
            "```r\niris.tree <- ctree(Species ~ ., data=iris)\n```\n"
            "```python\n# [Python 변환 코드]\ndef classify_iris(pl, pw):\n    return 'setosa'\n```\n"
            "```figure\ntype: chart\nsummary: 합성 요약\n```"
        )
        stripped = _strip_md_for_diff(code_md)
        self.assertIn("__init__", stripped)
        self.assertIn("**kwargs", stripped)
        self.assertIn("# 초기화", stripped)
        self.assertIn("iris.tree <- ctree", stripped)
        self.assertNotIn("classify_iris", stripped)
        self.assertNotIn("합성 요약", stripped)

        vlm_md = "## 1. 배열\n\n학습률은 0.05 이다.\n\n```python\narr = np.array([1, 2])\n```\n"
        ocr_txt = "1. 배열\n학습률은 0.08 이다.\narr = np.artay(11, 2])\n"
        diffs = extract_disagreements(vlm_md, ocr_txt)
        spans = [(d.vlm_span, d.ocr_span) for d in diffs]
        self.assertTrue(any("0.05" in v and "0.08" in o for v, o in spans), spans)
        self.assertTrue(any("array" in v and "artay" in o for v, o in spans), spans)

        by_a = {"P1": [copyrisk.Outcome("digit", "copied", "0.05", "0.08")]}
        by_b = {"P1": [copyrisk.Outcome("digit", "corrected", "0.05", "0.08")]}
        comp = copyrisk.compare_methods(by_a, by_b)
        self.assertEqual(comp["digit"]["a_only_copied"], 1)
        self.assertEqual(comp["digit"]["b_only_copied"], 0)

    def test_auto_verify_9rules_and_fixes(self) -> None:
        from handcrafted.benchmark import auto_verify_page, code_parses, split_parts

        # 비-Python 코드블록(bash/sql/json)은 code_blocks 에서 제외되고 non_python_code 로 분리
        md_mixed = (
            "## 1. 데이터 조회 및 전처리\n\n"
            "파이썬에서는 배열의 평균이 12.5 이며 분산을 계산한다. 환경변수는 `$PATH` 이고 비용은 $100만원이다.\n\n"
            "```bash\npip install numpy pandas\n```\n\n"
            "```python\ndef foo(x: tuple[int, ...]):\n    ...\nreturn np.mean(arr) + 12.5\n```\n\n"
            "$$\\sigma^2 = \\frac{1}{N}\\sum_{i=1}^{N}(x_i - \\mu)^2$$\n\n"
            "| 변수 | 값 |\n|---|---|\n| `a | b` | 0.05 |\n| beta\\|gamma | 12.5 |\n\n"
            "```figure\ntype: chart\nsummary: 알파와 베타의 분포 비교 차트\nlabels: alpha, beta\n```\n"
        )
        ocr_ref = "1. 데이터 조회 및 전처리\n파이썬에서는 배열의 평균이 12.5 이며 분산을 계산한다.\npip install numpy pandas\nreturn np.mean(arr) + 12.5\nalpha 0.05 beta 12.5"
        parts = split_parts(md_mixed)
        self.assertEqual(len(parts.code), 1)
        self.assertEqual(len(parts.other_code), 1)
        self.assertEqual(len(parts.formulas), 1)  # $PATH 및 $100만원이 수식으로 오인되지 않아야 함
        self.assertTrue(code_parses(parts.code[0], allow_fragment=True))

        verdict = auto_verify_page(md_mixed, ocr_ref, gold_text=ocr_ref, consensus_text=md_mixed)
        self.assertTrue(verdict.page_passed, verdict.rules)
        self.assertEqual(verdict.unit_pass_rate, 1.0)
        self.assertTrue(all(verdict.rules.values()))

        # 깨진 LaTeX 수식 및 구문 오류 코드 검출 확인
        broken_md = md_mixed.replace("return np.mean(arr) + 12.5", "def bad(:\n").replace("\\frac{1}{N}", "\\frac{1}{N")
        bad_verdict = auto_verify_page(broken_md, ocr_ref)
        self.assertFalse(bad_verdict.page_passed)
        self.assertFalse(bad_verdict.rules["R6_python_syntax"])
        self.assertFalse(bad_verdict.rules["R8_formula_integrity"])

        # 중첩 LaTeX 환경 LIFO 스택 검사 및 다중 행 YAML figure 스키마 검증
        from handcrafted.verify_rules import figure_schema_ok, formula_syntax_ok

        self.assertTrue(
            formula_syntax_ok(r"\begin{aligned} A &= \begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix} \end{aligned}")
        )
        self.assertFalse(formula_syntax_ok(r"\begin{aligned} \begin{pmatrix} 1 & 2 \end{aligned} \end{pmatrix}"))
        self.assertFalse(formula_syntax_ok(r"\frac{1}"))
        ok_fig, ftype = figure_schema_ok("type: chart\nsummary: 분포 차트\nlabels:\n  - alpha\n  - beta\n")
        self.assertTrue(ok_fig)
        self.assertEqual(ftype, "chart")

        # Vacuous Truth 방어: 닫히지 않은 코드펜스나 코드펜스 누락 시 R6 불합격 검증
        unclosed_fence_md = "## 제목\n```python\nx = 1\ny = 2\n"
        self.assertFalse(auto_verify_page(unclosed_fence_md, ocr_ref).rules["R6_python_syntax"])
        ocr_with_code = "코드 예제입니다.\ndef foo(x):\n    y = x + 1\n    return y\n"
        no_fence_md = "코드 예제입니다.\ndef foo(x):\n    y = x + 1\n    return y\n"
        self.assertFalse(auto_verify_page(no_fence_md, ocr_with_code).rules["R6_python_syntax"])

    def test_real_and_cross_validated_copyrisk(self) -> None:
        import random

        from handcrafted import copyrisk

        gold = "파이썬 배열의 학습률은 0.05 이며 np.array 함수를 호출한다."
        ocr = "파이썬 배열의 학습률은 0.08 이며 np.artay 함수를 호출한다."
        real_injs = copyrisk.extract_real_ocr_errors(gold, ocr)
        kinds = {i.kind for i in real_injs}
        self.assertIn("digit", kinds)
        self.assertIn("latin", kinds)

        # 방식 A는 OCR 오류(0.08)를 베끼고, 방식 B는 이미지(0.05)로 교정한 경우
        out_a = "파이썬 배열의 학습률은 0.08 이며 np.array 함수를 호출한다."
        out_b = "파이썬 배열의 학습률은 0.05 이며 np.array 함수를 호출한다."
        digit_inj = next(i for i in real_injs if i.kind == "digit")
        self.assertEqual(copyrisk.judge_real(digit_inj, out_a).status, "copied")
        self.assertEqual(copyrisk.judge_real(digit_inj, out_b).status, "corrected")

        # 합성 주입 교차 검증(ref_out 제공 시 clean_out과 ref_out 모두에서 원본 구절이 확인되어야 유효 슬롯으로 인정)
        synth_inj = copyrisk.Injection("digit", 10, "0.05", "0.09", ["학습률은0.05이며"], ["학습률은0.09이며"])
        out_corrupt = "파이썬 배열의 학습률은 0.09 이며 np.array 함수를 호출한다."
        res = copyrisk.judge(synth_inj, clean_out=out_b, corrupt_out=out_corrupt, ref_out=gold)
        self.assertEqual(res.status, "copied")
        # clean_out에는 0.05가 있으나 독립 참조본(out_a=0.08)과 불일치하면 순환 참조 방지를 위해 invalid 처리
        res_mismatch = copyrisk.judge(synth_inj, clean_out=out_b, corrupt_out=out_corrupt, ref_out=out_a)
        self.assertEqual(res_mismatch.status, "invalid")

        # 동일 줄 이중 주입 방지 및 워터마크/머리말 제외 검증
        sample_hint = (
            "1장 파이썬 기초 12\n"
            "KYOBO 교보문고 62210583731\n"
            "첫 번째 코드 줄입니다: x = np.array([10, 20, 30])\n"
            "두 번째 코드 줄입니다: y = pd.Series([0.25, 0.75])\n"
            "세 번째 설명 문장에서는 데이터프레임의 행과 열을 변환하는 방법을 자세히 다룹니다.\n"
            "네 번째 설명 문장에서는 모델의 하이퍼파라미터 튜닝과 교차 검증 절차를 설명합니다.\n"
        )
        _, injs = copyrisk.make_injections(sample_hint, random.Random(7), per_type=2)
        self.assertEqual(len({i.line for i in injs}), len(injs))
        self.assertTrue(all(i.line >= 2 for i in injs))

    def test_atomic_idempotency_and_failure_semantics(self) -> None:
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from handcrafted import cli, copyrisk
        from handcrafted.atomic import (
            EXIT_PRECONDITION,
            atomic_write_json,
            atomic_write_text,
            cleanup_stale_temps,
            valid_json_file,
            valid_nonempty_file,
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "test.txt"
            self.assertTrue(atomic_write_text(f, "hello\n"))
            self.assertFalse(atomic_write_text(f, "hello\n"))  # 멱등성: 동일 내용 재기록 시 False
            self.assertTrue(valid_nonempty_file(f))

            jf = root / "data.json"
            self.assertTrue(atomic_write_json(jf, {"a": 1}))
            self.assertFalse(atomic_write_json(jf, {"a": 1}))
            self.assertTrue(valid_json_file(jf))

            stale = root / ".data.json.tmp.9999"
            stale.write_text("partial", encoding="utf-8")
            self.assertEqual(cleanup_stale_temps(root), 1)
            self.assertFalse(stale.exists())

        # Winner selection gate test
        win_ok = copyrisk.select_winning_method(
            {"all": {"rate": 0.15, "ci_high": 0.22}},
            {"all": {"rate": 0.01, "ci_high": 0.04}},
            {"A": {"page_rate": 0.90, "unit_rate": 0.95}, "B": {"page_rate": 0.95, "unit_rate": 0.98}},
            cr_max=0.10,
        )
        self.assertEqual(win_ok["winner"], "B")

        win_fail = copyrisk.select_winning_method(
            {"all": {"rate": 0.15, "ci_high": 0.22}},
            {"all": {"rate": 0.12, "ci_high": 0.18}},
            {},
            cr_max=0.10,
        )
        self.assertIsNone(win_fail["winner"])

        # 구형 `hc sample copyrisk draw|prepare|run` 은 *.py.legacy 로 비활성화되었으므로,
        # 신규 2단 분리 실험기(`hc sample run|score`)의 사전조건 실패(Exit Code 2) 의미론을 검증한다.
        with tempfile.TemporaryDirectory() as tmp:
            root_args = ["--root", tmp]
            (Path(tmp) / "contents").mkdir()
            (Path(tmp) / "content_data").mkdir()
            (Path(tmp) / "practice").mkdir()
            # 표본 매니페스트 누락
            self.assertEqual(cli.main([*root_args, "sample", "run", "--rounds", "flash_round1"]), EXIT_PRECONDITION)
            self.assertEqual(cli.main([*root_args, "sample", "score", "--rounds", "flash_round1"]), EXIT_PRECONDITION)
            # GEMINI_API_KEY 누락
            with (
                patch.dict(os.environ, {}, clear=True),
                patch("handcrafted.vlm._load_dotenv", lambda: None),
            ):
                rc = cli.main([*root_args, "sample", "run", "--provider", "gemini"])
                self.assertEqual(rc, EXIT_PRECONDITION)

    def test_cvpr_sota_methodology_v2_suite(self) -> None:
        from handcrafted import benchmark, copyrisk, newbook, stats, structurer, verify_rules, vlm_prompts

        # 1. Hungarian Bipartite Matching & OmniDocBench Bipartite NED
        cost = [[0.1, 0.9], [0.8, 0.2]]
        self.assertEqual(benchmark.hungarian_min_cost_match(cost), [(0, 0), (1, 1)])
        bip = benchmark.bipartite_ned_score(
            "첫 번째 문단입니다.\n\n두 번째 문단입니다.", "첫 번째 문단입니다.\n\n두 번째 문단입니다."
        )
        self.assertEqual(bip["macro_ned"], 1.0)
        self.assertEqual(benchmark.bleu4("파이썬 데이터 분석 기초", "파이썬 데이터 분석 기초"), 1.0)

        # 2. PubTabNet Zhang-Shasha TEDS & GriTS (Markdown + HTML rowspan/colspan)
        t1 = [["항목", "값"], ["A", "10"], ["B", "20"]]
        t2 = [["항목", "값"], ["A", "10"], ["B", "25"]]
        self.assertEqual(benchmark.teds_score(t1, t1), 1.0)
        self.assertEqual(benchmark.teds_score(t1, t2, structure_only=True), 1.0)
        self.assertGreater(benchmark.grits_top_score(t1, t2), 0.95)
        self.assertGreater(benchmark.grits_con_score(t1, t2), 0.80)
        html_tbl = "<table><tr><th colspan='2'>헤더</th></tr><tr><td>1</td><td>2</td></tr></table>"
        pt_html = benchmark.parse_table_grid(html_tbl)
        self.assertEqual((pt_html.num_rows, pt_html.num_cols), (2, 2))

        # 3. CVPR 2025 Formula CDM & LaTeX AST Canonicalizer
        self.assertEqual(benchmark.norm_latex(r"\frac{a}{b} + x_i^2"), benchmark.norm_latex(r"{a \over b} + x^2_i"))
        self.assertEqual(benchmark.norm_latex(r"\dfrac{1}{2}"), benchmark.norm_latex(r"\frac12"))
        self.assertEqual(benchmark.formula_cdm_f1(r"\frac{a}{b} + x_i^2", r"\dfrac{a}{b} + x^2_i"), 1.0)
        self.assertFalse(verify_rules.formula_syntax_ok(r"\right( x \left)"))
        self.assertFalse(verify_rules.formula_syntax_ok(r"\begin{pmatrix} 1 & 2 \\ 3 \end{pmatrix}"))
        self.assertFalse(verify_rules.formula_syntax_ok(r"x^a^b"))
        self.assertTrue(verify_rules.formula_syntax_ok(r"\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}"))

        # 4. CodeBLEU, Static Semantics & 24-Pattern R-to-Python Translator
        cb = benchmark.compute_codebleu("def add(a, b):\n    return a + b\n", "def add(x, y):\n    return x + y\n")
        self.assertGreater(cb["ast_match"], 0.95)
        self.assertGreater(cb["dfg_match"], 0.95)
        sem_ok, _ = verify_rules.verify_python_block_static_semantics("def calc(value_l):\n    return value_1 + 1\n")
        self.assertFalse(sem_ok)
        for r_snip in (
            "fit <- lm(y ~ x, data=df)",
            "m <- glm(y ~ x, family=binomial)",
            "res <- aov(y ~ group, data=df)",
            "t.test(a, b)",
            "chisq.test(tbl)",
            "kmeans(x, 2)",
        ):
            py_code, exp_out, _ = newbook.translate_r_to_python(r_snip)
            self.assertTrue(benchmark.code_parses(py_code))
            self.assertTrue(bool(exp_out))
            align_ok, _ = verify_rules.verify_r_to_python_alignment([r_snip], ["# [Python 변환 코드]\n" + py_code])
            self.assertTrue(align_ok)

        # 5. CVPR Reading Order & DePlot Chart RNSS / RMS & CopyRisk Modality Conflict
        self.assertNotEqual(copyrisk._shift_jong("가"), "가")
        ro = verify_rules.compute_sota_reading_order_metrics([10, 50, 120, 200, 310], 400)
        self.assertEqual(ro["nid"], 1.0)
        self.assertEqual(ro["kendall_tau_b"], 1.0)
        self.assertEqual(ro["lis_score"], 1.0)
        rnss = verify_rules.deplot_rnss([10.0, 20.0], [10.0, 20.5])
        self.assertGreater(rnss["rnss"], 0.95)
        self.assertEqual(rnss["ra_5pct"], 1.0)
        self.assertGreater(verify_rules.deplot_rms([("A", 10.0), ("B", 20.0)], [("A", 10.0), ("B", 20.0)]), 0.99)

        # 6. Statistical Estimators (Wilcoxon, Permutation, Bowker, Stuart-Maxwell, Obuchowski, Betting CS, PPI++, Dawid-Skene, HT, Gatekeeping)
        w_res = stats.wilcoxon_signed_rank([-0.5, -0.4, -0.3, -0.2, -0.1], alternative="less")
        self.assertLess(w_res["p_value"], 0.05)
        p_res = stats.paired_permutation_test([-0.5, -0.4, -0.3, -0.2, -0.1], alternative="less")
        self.assertLess(p_res["p_value"], 0.05)
        bowk = stats.bowker_symmetry_test([[5, 10, 0], [0, 20, 0], [0, 0, 5]])
        self.assertLess(bowk["p_value"], 0.05)
        sm = stats.stuart_maxwell_test([[5, 10, 0], [0, 20, 0], [0, 0, 5]])
        self.assertLess(sm["p_value"], 0.05)
        obuch = stats.obuchowski_cluster_mcnemar([(2, 0), (1, 0), (2, 0), (1, 0), (2, 0)])
        self.assertLess(obuch["p_value_one_sided"], 0.05)

        bet_cs = stats.betting_cs_without_replacement([1] * 100, p0=0.90, population=7344, alpha=0.05)
        self.assertGreater(bet_cs.e_value_at_p0, 1.0)
        self.assertGreater(bet_cs.cs_lower, 0.85)

        ld_ks = stats.lan_demets_boundaries([50, 100, 150], 0.90, alpha=0.05, spending="obrien_fleming")
        self.assertEqual(len(ld_ks), 3)

        ppi_pp = stats.ppi_rectified_ci(
            0.99, (0.95, 1.0), gold_y=[1, 1, 1, 0, 1], gold_f=[1, 1, 1, 0, 1], power_tuning=True
        )
        self.assertEqual(ppi_pp["mode"], "gold_calibrated_ppi_plusplus")

        ds = stats.dawid_skene_em([(1, 1, 1)] * 18 + [(0, 0, 0)] * 2)
        self.assertGreater(float(ds["prevalence"]), 0.80)  # type: ignore[arg-type]

        ht = stats.horvitz_thompson_stratified_ci({"b1": 500, "b2": 500}, {"b1": [True] * 10, "b2": [True] * 10})
        self.assertEqual(ht["p_ht"], 1.0)
        sc = stats.stratified_cluster_ratio_ci({"b1": [(10, 10), (12, 12)], "b2": [(8, 8), (15, 15)]})
        self.assertEqual(sc["r_strat"], 1.0)
        rw_lo, rw_hi = stats.rao_wu_rescaled_bootstrap(
            {"b1": [(9, 10), (10, 10)], "b2": [(8, 8), (14, 15)]}, B=100, seed=42
        )
        self.assertLessEqual(rw_lo, rw_hi)

        gk = stats.hierarchical_gatekeeping(
            seq_p=0.0001,
            unit_p=0.0001,
            stratum_gate_passed=True,
            rule_pvalues={"R1": 0.0001, "R2": 0.0002},
            elem_pvalues={"text": 0.0001},
            alpha=0.0005,
        )
        self.assertTrue(bool(gk["f1_passed"]))
        self.assertTrue(bool(gk["f2_rules_passed"]))
        self.assertTrue(bool(gk["f3_elements_passed"]))

        # 7. Block-Typed Disagreements & Cross-Page Stitching + Lossless Content Inclusion
        diffs = vlm_prompts.extract_disagreements("```python\nx = np.array([10])\n```\n", "x = np.artay([18])\n")
        self.assertTrue(any(d.block_type == "code" for d in diffs))
        pages_stitch = [
            (1, "# 1장. 데이터 분석\n이 문장은 페이지 끝에서 마침표 없이 이어지는"),
            (
                2,
                "연속된 문장입니다.\n\n$$E = mc^2$$\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n```python\nx = 10\nprint(x)\n```",
            ),
        ]
        units = structurer.parse_pages_into_units(pages_stitch, cross_page_stitch=True)
        inc = structurer.verify_content_inclusion(pages_stitch, units)
        self.assertTrue(inc.passed)
        self.assertEqual(inc.token_recall, 1.0)

    def test_prompt_output_exceptions_round0_to_round2(self) -> None:
        from handcrafted import benchmark, verify_rules, vlm_prompts

        # 1. Callout dingbats (❶~❿) and space-separated line numbers (1 from ...)
        callout_code = "records = load(JSON_PATH)  ❶\nprint(records)  ❹\n"
        self.assertTrue(benchmark.code_parses(callout_code, allow_fragment=True))
        space_num_code = "1 from math import sqrt\n2 \n3 x = sqrt(16)\n4 print(x)\n"
        self.assertTrue(benchmark.code_parses(space_num_code, allow_fragment=True))

        # 2. Mid-block IPython prompt with margin alignment (R01-020) & trailing console output (R01-014)
        mid_ipython = "         x = [1, 2, 3]\n         y = [4, 5, 6]\nIn [16]: z = x + y\n"
        self.assertTrue(benchmark.code_parses(mid_ipython, allow_fragment=True))
        trailing_output = "df['항암제'].value_counts()\n\n무증상    11\n속쓰림     4\nName: 항암제, dtype: int64\n"
        self.assertTrue(benchmark.code_parses(trailing_output, allow_fragment=True))

        # 3. Page-top indented continuation stepping down to outer block (R01-002)
        cont_code = "            dfs(i + 1, j)\n            dfs(i - 1, j)\n\n        count = 0\n        return count\n"
        self.assertTrue(benchmark.code_parses(cont_code, allow_fragment=True))
        self.assertEqual(verify_rules.diagnose_python_block(cont_code), "정상")

        # 4. Inline nested table inside cell via <br>|...| (R01-018)
        nested_tbl_md = (
            "| 연산 | 결과 |\n|---|---|\n"
            "| `df.ix[0:2]` | 반환값:<br><br>| | Name | Year |<br>|---|---|---|<br>| one | Alice | 2020 | |\n"
        )
        parts = benchmark.split_parts(nested_tbl_md, structured=True)
        self.assertEqual([len(r) for r in parts.tables[0]], [2, 2])

        # 5. Textless graphic schema (R0-001) & stray trailing fence (R01-001) & OCR typo tolerance (R3)
        fig_ok, fig_type = benchmark.figure_schema_ok("type: graphic\ndescription: 캐릭터 일러스트 모음\n")
        self.assertTrue(fig_ok)
        self.assertEqual(fig_type, "graphic")
        cleaned_fence = vlm_prompts.strip_outer_fence("```python\nx = 1\n```\n본문\n```")
        self.assertFalse(cleaned_fence.endswith("```"))
        self.assertTrue(
            verify_rules._anchor_matches_candidate_or_ocr_typo(
                "MartalStatus", "maritalstatusincome", ["marital_status", "income"]
            )
        )

    def test_find_python_preserves_venv_symlink_for_pep405(self) -> None:
        """Layout.find_python()은 PEP 405 pyvenv.cfg 활성화를 위해 .venv/bin/python 심링크 자체를 역참조하지 않는다."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            real_py = root / "base_bin" / "python3.13"
            real_py.parent.mkdir(parents=True)
            real_py.write_text("#!/bin/sh\n", encoding="utf-8")
            real_py.chmod(0o755)
            venv_py = root / ".venv" / "bin" / "python"
            venv_py.parent.mkdir(parents=True)
            venv_py.symlink_to(real_py)
            found = Layout(root).find_python()
            self.assertEqual(found, venv_py)
            self.assertNotEqual(found, real_py)


if __name__ == "__main__":
    unittest.main()
