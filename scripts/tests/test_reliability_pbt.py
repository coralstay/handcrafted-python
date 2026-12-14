# ---
# title: handcrafted-python 제어 CLI 회귀 · 멱등성 · 프로퍼티 기반 테스트
# description: frontmatter · schema · generator · reset · locate · extlibs · audit · docs · newbook 불변식과 회귀 경계를 Hypothesis 및 stdlib 이중 호환 구조로 검증한다.
# authors: [coralstay]
# license: AGPL-3.0-or-later
# status: draft
# created_date: '2026-12-11'
# updated_date: '2026-12-11'
# ---
# [왜] 제어 CLI(hc 및 scripts/*.py)의 중복 배너, CRLF/BOM, NUL 바이트 크래시, 빈 경로 reset, macOS NFD/NFC 불일치, 캐시 오염, hc doc 미구현 결함의 재발을 차단한다.
# [동작] 임시 격리 프로젝트와 무작위 입력(Hypothesis 활성 시 @given, 미설치 시 시드 고정 120회 생성기)으로 f(f(x))==f(x) 멱등성·결정성·무크래시 불변식과 경계 조건을 검증한다.
# [확인] unittest(.venv 및 순수 python3)와 Hypothesis 활성 pytest(-p no:cacheprovider), ruff check, source-header lint --strict 통과로 확인한다.
# [한계] 원격 Gemini/vLLM API 및 대용량 상용 PDF Apple Vision OCR 실행은 범위 밖이며, 로컬 격리 픽스처와 파일시스템 경계만 검증한다.

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path, PurePosixPath

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted import (  # noqa: E402
    audit,
    catalog,
    cli,
    docs,
    doctree_bridge,
    extlibs,
    frontmatter,
    generator,
    locate,
    newbook,
    runner,
    schema,
)
from handcrafted.atomic import (  # noqa: E402
    EXIT_OK,
    EXIT_PRECONDITION,
    atomic_write_bytes,
    atomic_write_text,
)
from handcrafted.paths import Layout  # noqa: E402

try:
    from hypothesis import HealthCheck, given, settings
    from hypothesis import configuration as _hyp_config
    from hypothesis import strategies as st

    if not os.environ.get("HYPOTHESIS_STORAGE_DIRECTORY"):
        _hyp_config.set_hypothesis_home_dir(str(Path(tempfile.gettempdir()) / "handcrafted_python_hypothesis"))
    HAS_HYPOTHESIS = True
except ImportError:  # pragma: no cover - stdlib-only fallback path
    HAS_HYPOTHESIS = False


def _tree_snapshot(root: Path) -> dict[str, tuple[int, str]]:
    """디렉터리 트리의 경로·권한·SHA-256 스냅샷을 결정적으로 계산한다."""
    snapshot: dict[str, tuple[int, str]] = {}
    for entry in sorted(root.rglob("*")):
        rel = entry.relative_to(root).as_posix()
        if entry.is_dir():
            snapshot[rel + "/"] = (0, "DIR")
        else:
            mode = entry.stat().st_mode & 0o777
            digest = hashlib.sha256(entry.read_bytes()).hexdigest()
            snapshot[rel] = (mode, digest)
    return snapshot


def _make_isolated_project() -> tuple[Path, Path, Layout]:
    """격리된 임시 handcrafted 6대 디렉터리 프로젝트를 생성한다."""
    tmp_base = Path(tempfile.mkdtemp(prefix="hc_pbt_")).resolve()
    root = tmp_base / "proj"
    for name in ("contents", "content_data", "practice", "scripts", "tips", ".opensource"):
        (root / name).mkdir(parents=True)
    return tmp_base, root, Layout(root)


def _cleanup_tree(tmp_base: Path) -> None:
    for path in tmp_base.rglob("*"):
        if path.is_file() and not path.is_symlink():
            path.chmod(0o644)
    shutil.rmtree(tmp_base, ignore_errors=True)


def _rand_text(rng: random.Random, *, max_len: int = 80, include_nul: bool = False) -> str:
    alphabet = list("abcXYZ0123 \t\n\r#!-@=<>가나다람바사_./\\") + ["\ufeff"]
    if include_nul:
        alphabet.append("\x00")
    return "".join(rng.choice(alphabet) for _ in range(rng.randint(0, max_len)))


def _assert_frontmatter_invariant(text: str, rel: PurePosixPath, citation: str) -> None:
    once = frontmatter.apply_banner(text, rel, citation)
    twice = frontmatter.apply_banner(once, rel, citation)
    if twice != once:
        raise AssertionError(f"apply_banner not idempotent:\n--- once ---\n{once!r}\n--- twice ---\n{twice!r}")
    if "\r" in once:
        raise AssertionError(f"CR leaked in apply_banner output: {once!r}")
    # 배너 내 @file/@path/@book 메타데이터가 단일 행으로 정확히 포함되어야 함
    expected_banner = frontmatter.banner(rel, citation)
    if expected_banner not in once:
        raise AssertionError(f"expected banner missing:\n{expected_banner!r}\nnot in:\n{once!r}")
    normalized_input = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if rel.suffix == ".py" and normalized_input.startswith("#!"):
        first_line = normalized_input.partition("\n")[0]
        if not once.startswith(first_line + "\n" + expected_banner):
            raise AssertionError(f"shebang not preserved above banner: {once!r}")


def _assert_schema_validation_invariant(raw_items: list[object]) -> None:
    report1 = schema.ValidationReport()
    schema.validate_items(raw_items, "pbt/sample.txt", report1)
    schema.check_duplicates(report1)

    report2 = schema.ValidationReport()
    schema.validate_items(raw_items, "pbt/sample.txt", report2)
    schema.check_duplicates(report2)

    if report1.items != report2.items or report1.issues != report2.issues:
        raise AssertionError("validate_items is non-deterministic")

    for item in report1.items:
        if not item.section_dir or not item.num or not item.slug or not item.title:
            raise AssertionError(f"accepted item has empty required field: {item}")
        for bad in ("/", "\\", "\x00", "\n", "\r"):
            if bad in item.section_dir or bad in item.slug:
                raise AssertionError(f"unsafe char {bad!r} accepted in {item.section_dir!r}/{item.slug!r}")
        if item.section_dir.startswith(".") or item.slug.startswith("."):
            raise AssertionError(f"hidden dir name accepted: {item.section_dir!r}/{item.slug!r}")
        compile(item.target_code, "target_code", "exec")
        if item.test_code:
            compile(item.test_code, "test_code", "exec")


def _assert_slug_invariant(title: str) -> None:
    s1 = schema.slug_from_title(title)
    s2 = schema.slug_from_title(title)
    if s1 != s2:
        raise AssertionError(f"slug_from_title non-deterministic for {title!r}")
    if not s1:
        raise AssertionError(f"slug_from_title returned empty for {title!r}")
    for bad in ("/", "\\", "\x00", "\n", "\r"):
        if bad in s1:
            raise AssertionError(f"unsafe char {bad!r} in slug {s1!r}")


def _assert_atomic_write_invariant(text: str) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="hc_atomic_pbt_")).resolve()
    try:
        target = tmp / "sub" / "sample.txt"
        first = atomic_write_text(target, text)
        second = atomic_write_text(target, text)
        if not first or second:
            raise AssertionError(f"atomic_write_text idempotency violated: first={first}, second={second}")
        if target.read_bytes() != text.encode("utf-8"):
            raise AssertionError("atomic_write_text byte mismatch")
        if list(tmp.rglob(".*.tmp.*")):
            raise AssertionError("stale temp file leaked")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _assert_imported_modules_invariant(code: str) -> None:
    res1 = extlibs.imported_modules(code)
    res2 = extlibs.imported_modules(code)
    if res1 != res2 or not isinstance(res1, set):
        raise AssertionError(f"imported_modules unstable for {code!r}")


def _dual_pbt(*, seed: int, count: int, hyp_strategies, fallback_gen):
    """Hypothesis 활성 시 @given을 메서드에 직접 적용하고, 미설치 시 시드 고정 무작위 생성기로 count회 검증한다."""

    def decorator(method):
        if HAS_HYPOTHESIS:
            strat_tuple = hyp_strategies()
            return settings(
                max_examples=count,
                deadline=None,
                database=None,
                suppress_health_check=[HealthCheck.too_slow],
            )(given(*strat_tuple)(method))

        def wrapped(self):
            rng = random.Random(seed)
            for _ in range(count):
                method(self, *fallback_gen(rng))

        wrapped.__name__ = method.__name__
        wrapped.__doc__ = method.__doc__
        return wrapped

    return decorator


def _hyp_frontmatter_strategies():
    suffix_st = st.sampled_from([".py", ".md"])
    path_part_st = st.text(alphabet="abc012가나다 _-", min_size=1, max_size=12).map(lambda s: s.strip() or "a")
    citation_st = st.text(alphabet="가나다abc012 ()《》\r\n", max_size=30)
    body_st = st.one_of(
        st.text(alphabet="abc123가나다 \t\r\n#!-@=<>\ufeff", max_size=120),
        st.builds(
            lambda shebang, prefix, rest: f"{shebang}{prefix}{rest}",
            st.sampled_from(["", "#!/usr/bin/env python3\n", "#!/usr/bin/env python3\r\n", "\ufeff"]),
            st.sampled_from(
                [
                    "",
                    "# ====\n# @file: old\n# ====\n\n",
                    "# ====\r\n# @file: old\r\n# ====\r\n\r\n",
                    "# ====\n# @file: a\n# ====\n\n# ====\n# @file: b\n# ====\n\n",
                    "<!--\n====\n@file: old\n====\n-->\n\n",
                    "<!--\n====\n@file: a\n====\n-->\n\n<!--\n====\n@file: b\n====\n-->\n\n",
                ]
            ),
            st.text(alphabet="print(1)가나다\r\n ", max_size=60),
        ),
    )
    return (body_st, path_part_st, path_part_st, suffix_st, citation_st)


def _fb_frontmatter(rng: random.Random):
    prefixes = [
        "",
        "#!/usr/bin/env python3\n",
        "#!/usr/bin/env python3\r\n",
        "\ufeff# ====\n# @file: a\n# ====\n\n",
        "# ====\r\n# @file: old\r\n# ====\r\n\r\n",
        "<!--\n====\n@file: a\n====\n-->\n\n<!--\n====\n@file: b\n====\n-->\n\n",
    ]
    return (
        rng.choice(prefixes) + _rand_text(rng, max_len=80),
        "책 이름",
        f"file_{rng.randint(0, 9)}",
        rng.choice([".py", ".md"]),
        _rand_text(rng, max_len=25),
    )


def _hyp_schema_strategies():
    scalar_st = st.one_of(
        st.none(),
        st.booleans(),
        st.integers(-10, 100),
        st.text(alphabet="abc012가나다 _-./\\\x00\n\r:()", max_size=30),
    )
    key_st = st.one_of(
        st.sampled_from(
            [
                "section_dir",
                "section_title",
                "num",
                "slug",
                "title",
                "concept",
                "target_code",
                "test_code",
                "page",
                "line",
                "cases",
                "refs",
                "advice",
                "extra_files",
                "unknown_key",
            ]
        ),
        st.integers(0, 5),
    )
    value_st = st.one_of(
        scalar_st,
        st.lists(scalar_st, max_size=3),
        st.dictionaries(st.text(alphabet="ab ._\x00\n/", max_size=8), scalar_st, max_size=3),
    )
    raw_item_st = st.one_of(scalar_st, st.dictionaries(key_st, value_st, max_size=8))
    return (st.lists(raw_item_st, max_size=4),)


def _fb_schema(rng: random.Random):
    keys: list[object] = [
        "section_dir",
        "section_title",
        "num",
        "slug",
        "title",
        "concept",
        "target_code",
        "test_code",
        "page",
        "cases",
        "refs",
        "advice",
        "extra_files",
        "extra_unknown",
        1,
    ]
    raw_items: list[object] = []
    for _ in range(rng.randint(0, 4)):
        if rng.random() < 0.2:
            raw_items.append(rng.choice([None, 123, "bad", []]))
            continue
        item: dict[object, object] = {}
        for _ in range(rng.randint(0, 7)):
            k = rng.choice(keys)
            v_kind = rng.randint(0, 5)
            if v_kind == 0:
                item[k] = _rand_text(rng, max_len=25, include_nul=True)
            elif v_kind == 1:
                item[k] = rng.choice([None, True, False, 42])
            elif v_kind == 2:
                item[k] = [_rand_text(rng, max_len=10, include_nul=True)]
            elif v_kind == 3:
                item[k] = {_rand_text(rng, max_len=6, include_nul=True): "v"}
            elif v_kind == 4:
                item[k] = [{"input": "1", "output": "2"}]
            else:
                item[k] = "x = 1\n"
        raw_items.append(item)
    return (raw_items,)


class PropertyBasedInvariantsTest(unittest.TestCase):
    """Hypothesis 활성 시 @given, 미설치 시 시드 고정 100~120회 생성기로 핵심 불변식을 검증한다."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._loc_tmp_base, cls._loc_root, cls._loc_layout = _make_isolated_project()
        book_dir = cls._loc_root / "content_data" / "파이썬-샘플"
        book_dir.mkdir(parents=True)
        (book_dir / "__init__.py").write_text('BOOK = {"title": "파이썬 샘플"}\n', encoding="utf-8")
        (book_dir / "파이썬-샘플_001_01.py").write_text(
            'ITEMS = [\n'
            '  {"section_dir": "01_기초", "section_title": "1장. 기초", "num": "01", "title": "가나다 예제",\n'
            '   "concept": "파이썬 기본 문법과 덧셈 함수를 설명합니다.", "target_code": "print(1)\\n"},\n'
            '  {"section_dir": "01_기초", "section_title": "1장. 기초", "num": "02", "title": "리스트 탐색",\n'
            '   "concept": "리스트에서 원소를 찾는 방법을 설명합니다.", "target_code": "print(2)\\n"},\n'
            ']\n',
            encoding="utf-8",
        )

        cls._rst_tmp_base, cls._rst_root, cls._rst_layout = _make_isolated_project()
        cls._rst_item_dir = cls._rst_root / "practice" / "책 공백" / "01_기초" / "01_실습"
        skel = cls._rst_item_dir / ".skeleton"
        (skel / "nested").mkdir(parents=True)
        cls._rst_orig_main = b"def main() -> None:\n    pass\n"
        cls._rst_orig_nested = b"alpha=1\nbeta=2\n"
        (skel / "main.py").write_bytes(cls._rst_orig_main)
        (skel / "nested" / "cfg.txt").write_bytes(cls._rst_orig_nested)

    @classmethod
    def tearDownClass(cls) -> None:
        _cleanup_tree(cls._loc_tmp_base)
        _cleanup_tree(cls._rst_tmp_base)

    @_dual_pbt(seed=20261211, count=120, hyp_strategies=_hyp_frontmatter_strategies, fallback_gen=_fb_frontmatter)
    def test_frontmatter_apply_banner_idempotency_pbt(
        self, text: str, book: str, name: str, suffix: str, citation: str
    ) -> None:
        rel = PurePosixPath(book, "01_기초", f"{name}{suffix}")
        _assert_frontmatter_invariant(text, rel, citation)

    @_dual_pbt(seed=20261212, count=120, hyp_strategies=_hyp_schema_strategies, fallback_gen=_fb_schema)
    def test_schema_validate_items_crash_free_and_deterministic_pbt(self, raw_items: list[object]) -> None:
        _assert_schema_validation_invariant(raw_items)

    @_dual_pbt(
        seed=20261213,
        count=120,
        hyp_strategies=lambda: (st.text(max_size=80),),
        fallback_gen=lambda rng: (_rand_text(rng, max_len=50, include_nul=True),),
    )
    def test_slug_from_title_pbt(self, title: str) -> None:
        _assert_slug_invariant(title)

    @_dual_pbt(
        seed=20261214,
        count=100,
        hyp_strategies=lambda: (st.text(alphabet="abc123가나다 \t\r\n", max_size=120),),
        fallback_gen=lambda rng: (_rand_text(rng, max_len=100),),
    )
    def test_atomic_write_text_idempotency_pbt(self, text: str) -> None:
        _assert_atomic_write_invariant(text)

    @_dual_pbt(
        seed=20261215,
        count=120,
        hyp_strategies=lambda: (st.text(max_size=120),),
        fallback_gen=lambda rng: (_rand_text(rng, max_len=80, include_nul=True),),
    )
    def test_imported_modules_crash_free_pbt(self, code: str) -> None:
        _assert_imported_modules_invariant(code)

    @_dual_pbt(
        seed=20261216,
        count=100,
        hyp_strategies=lambda: (
            st.sampled_from(["가나다", "리스트", "파이썬", "print", "", "없는키워드", "샘플"]),
            st.integers(-2, 10),
        ),
        fallback_gen=lambda rng: (
            rng.choice(["가나다", "리스트", "파이썬", "print", "", "없는키워드", "샘플"]),
            rng.randint(-2, 10),
        ),
    )
    def test_locate_search_bounds_and_determinism_pbt(self, keyword: str, limit: int) -> None:
        r1 = locate.search(self._loc_layout, keyword, limit=limit)
        r2 = locate.search(self._loc_layout, keyword, limit=limit)
        self.assertEqual(r1, r2)
        self.assertLessEqual(len(r1), max(0, limit))
        r_nfd = locate.search(self._loc_layout, unicodedata.normalize("NFD", keyword), limit=limit)
        self.assertEqual(r1, r_nfd)

    @_dual_pbt(
        seed=20261217,
        count=100,
        hyp_strategies=lambda: (st.binary(max_size=64), st.booleans(), st.booleans()),
        fallback_gen=lambda rng: (
            rng.randbytes(rng.randint(0, 48)),
            rng.choice([True, False]),
            rng.choice([True, False]),
        ),
    )
    def test_reset_idempotency_over_arbitrary_mutations_pbt(
        self, payload: bytes, delete_nested: bool, make_readonly: bool
    ) -> None:
        item_dir = self._rst_item_dir
        if (item_dir / "main.py").exists():
            (item_dir / "main.py").chmod(0o644)
        (item_dir / "main.py").write_bytes(payload)
        if make_readonly:
            (item_dir / "main.py").chmod(0o444)
        nested_dst = item_dir / "nested" / "cfg.txt"
        if delete_nested and nested_dst.exists():
            nested_dst.unlink()
        else:
            nested_dst.parent.mkdir(parents=True, exist_ok=True)
            nested_dst.write_bytes(b"dirty")

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc1 = runner.reset(self._rst_layout, "책 공백/01_기초/01_실습")
        snap1 = _tree_snapshot(item_dir)
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc2 = runner.reset(self._rst_layout, "책 공백/01_기초/01_실습")
        snap2 = _tree_snapshot(item_dir)

        self.assertEqual((rc1, rc2), (0, 0))
        self.assertEqual(snap1, snap2)
        self.assertEqual((item_dir / "main.py").read_bytes(), self._rst_orig_main)
        self.assertEqual(nested_dst.read_bytes(), self._rst_orig_nested)
        self.assertEqual((item_dir / "main.py").stat().st_mode & 0o777, 0o644)
        self.assertEqual(list(item_dir.rglob(".*.tmp.*")), [])


class RegressionReliabilityTest(unittest.TestCase):
    """발견·수정한 실행 버그, 멱등성 결함, 경계 조건 회귀 테스트."""

    def setUp(self) -> None:
        self.tmp_base, self.root, self.layout = _make_isolated_project()

    def tearDown(self) -> None:
        _cleanup_tree(self.tmp_base)

    def _cli(self, *argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = cli.main(["--root", str(self.root), *argv])
        return code, buf.getvalue()

    def test_hc_doc_and_list_topics_work_and_handle_missing(self) -> None:
        code_ok, out_ok = self._cli("doc", "json.dumps")
        self.assertEqual(code_ok, EXIT_OK, out_ok)
        self.assertIn("dumps", out_ok)

        code_list, out_list = self._cli("doc", "--list", "json")
        self.assertEqual(code_list, EXIT_OK, out_list)
        self.assertIn("json", out_list)
        self.assertIn("  • ", out_list)
        self.assertGreaterEqual(len(out_list.strip().splitlines()), 2)

        code_missing_arg, out_missing_arg = self._cli("doc")
        self.assertEqual(code_missing_arg, 2)
        self.assertIn("입력", out_missing_arg)

        code_miss, out_miss = self._cli("doc", "nonexistent_symbol_xyz_9999")
        self.assertEqual(code_miss, 1)
        self.assertIn("문서를 찾을 수 없습니다", out_miss)

        # 결정성 검증
        self.assertEqual(docs.list_topics("path"), docs.list_topics("path"))
        self.assertEqual(docs.doc_topic("json.dumps"), docs.doc_topic("json.dumps"))

    def test_frontmatter_self_heals_duplicates_crlf_bom_and_newline_citation(self) -> None:
        book_dir = self.root / "practice" / "공백 도서" / "01_장" / "01_항목"
        book_dir.mkdir(parents=True)
        py_file = book_dir / "main.py"
        md_file = book_dir / "README.md"
        py_file.write_bytes(
            b"\xef\xbb\xbf#!/usr/bin/env python3\r\n"
            b"# ====\r\n# @file: dup1\r\n# ====\r\n\r\n"
            b"# ====\r\n# @file: dup2\r\n# ====\r\n\r\n"
            b"print(1)\r\n"
        )
        md_file.write_bytes(
            b"\xef\xbb\xbf<!--\r\n====\r\n@file: m1\r\n====\r\n-->\r\n\r\n"
            b"<!--\r\n====\r\n@file: m2\r\n====\r\n-->\r\n\r\n"
            b"# Title\r\n"
        )
        md_file.chmod(0o444)

        scanned1, updated1 = frontmatter.apply_all(self.layout)
        self.assertEqual((scanned1, updated1), (2, 2))
        self.assertEqual(md_file.stat().st_mode & 0o777, 0o444)
        self.assertEqual(py_file.read_text(encoding="utf-8").count("@file:"), 1)
        self.assertEqual(md_file.read_text(encoding="utf-8").count("@file:"), 1)

        snap1 = _tree_snapshot(self.root / "practice")
        scanned2, updated2 = frontmatter.apply_all(self.layout)
        self.assertEqual((scanned2, updated2), (2, 0))
        self.assertEqual(_tree_snapshot(self.root / "practice"), snap1)

        # 줄바꿈이 포함된 citation도 단일 행 정규화로 멱등성 유지
        rel = PurePosixPath("책", "01", "main.py")
        once = frontmatter.apply_banner("x = 1\n", rel, "제목\n부제")
        self.assertEqual(frontmatter.apply_banner(once, rel, "제목\n부제"), once)

    def test_empty_practice_target_rejected_and_root_precedes_cwd(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self.layout.practice_target("")
        with self.assertRaises(FileNotFoundError):
            self.layout.practice_target("   ")

        code_empty, _ = self._cli("reset", "")
        self.assertEqual(code_empty, EXIT_PRECONDITION)

        # --root 프로젝트와 CWD에 같은 상대경로가 있어도 --root가 우선해야 한다
        other_base, other_root, _ = _make_isolated_project()
        try:
            (self.root / "practice" / "shared" / "01").mkdir(parents=True)
            (other_root / "practice" / "shared" / "01").mkdir(parents=True)
            old_cwd = os.getcwd()
            try:
                os.chdir(other_root)
                resolved = self.layout.practice_target("practice/shared/01")
                self.assertEqual(resolved, (self.root / "practice" / "shared" / "01").resolve())
            finally:
                os.chdir(old_cwd)
        finally:
            _cleanup_tree(other_base)

    def test_reset_without_skeleton_returns_nonzero(self) -> None:
        item_dir = self.root / "practice" / "책" / "01" / "01_항목"
        item_dir.mkdir(parents=True)
        (item_dir / "main.py").write_text("print(1)\n", encoding="utf-8")
        code, out = self._cli("reset", "책/01/01_항목")
        self.assertEqual(code, 1)
        self.assertIn(".skeleton/", out)

    def test_schema_and_catalog_boundary_edge_cases(self) -> None:
        report = schema.ValidationReport()
        schema.validate_items(
            [
                {
                    "section_dir": ".skeleton",
                    "section_title": "1장",
                    "num": "01",
                    "slug": "bad\nname",
                    "title": "경계",
                    "page": True,
                    "concept": "충분히 긴 설명 텍스트입니다.",
                    "target_code": "print(1)\x00",
                    "extra_files": {"   ": "x"},
                    1: "int-key",
                    "extra_unknown": "str-key",
                }
            ],
            "edge/case.txt",
            report,
        )
        self.assertFalse(report.ok)
        fields = {i.field for i in report.issues}
        self.assertTrue({"section_dir", "slug", "page", "target_code", "extra_files", "*"} <= fields, fields)

        # NUL 바이트가 포함된 source_files도 예외 없이 ValidationIssue로 보고
        book_dir = self.root / "content_data" / "가나다-책"
        book_dir.mkdir(parents=True)
        (book_dir / "__init__.py").write_text('BOOK = {"title": "가나다 책"}\n', encoding="utf-8")
        (book_dir / "가나다-책_001_01.py").write_text(
            'ITEMS = [{"section_dir": "01", "section_title": "1장", "num": "01", "title": "소스",\n'
            '          "concept": "동봉 소스 NUL 경로 테스트입니다.", "source_files": ["bad\\x00.py"]}]\n',
            encoding="utf-8",
        )
        book = catalog.find_book(self.layout, unicodedata.normalize("NFD", "가나다-책"))
        loaded = book.load()
        self.assertFalse(loaded.ok)
        self.assertTrue(any(i.field == "source_files" for i in loaded.issues))

        # macOS NFD 경로도 NFC book.rel과 정상 매칭
        nfd_practice = self.root / "practice" / unicodedata.normalize("NFD", "가나다-책") / "01" / "01_소스"
        nfd_practice.mkdir(parents=True)
        found = catalog.book_for_practice_path(self.layout, nfd_practice)
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(found[0].rel, PurePosixPath("가나다-책"))

    def test_atomic_and_generator_recover_corrupted_utf8_and_clean_stale_cases(self) -> None:
        corrupt = self.root / "corrupt.txt"
        corrupt.write_bytes(b"\xff\xfe\x00invalid")
        self.assertTrue(atomic_write_text(corrupt, "clean\n"))
        self.assertFalse(atomic_write_text(corrupt, "clean\n"))
        self.assertEqual(corrupt.read_text(encoding="utf-8"), "clean\n")

        self.assertTrue(atomic_write_bytes(corrupt, b"\x00\x01\x02"))
        self.assertFalse(atomic_write_bytes(corrupt, b"\x00\x01\x02"))

        book_dir = self.root / "content_data" / "테스트"
        book_dir.mkdir(parents=True)
        (book_dir / "__init__.py").write_text('BOOK = {"title": "테스트"}\n', encoding="utf-8")
        data_py = book_dir / "테스트_001_01.py"
        data_py.write_text(
            'ITEMS = [{"section_dir": "01", "section_title": "1장", "num": "01", "title": "케이스",\n'
            '          "concept": "입출력 케이스 축소 시 잔여 파일 정리 검증.",\n'
            '          "target_code": "print(input())\\n",\n'
            '          "cases": [{"input": "1", "output": "1"}, {"input": "2", "output": "2"}]}]\n',
            encoding="utf-8",
        )
        book = catalog.discover_books(self.layout)[0]
        stats1 = generator.generate_book(book, book.load().items, root=self.root)
        self.assertGreater(len(stats1.written), 0)
        case_dir = self.root / "practice" / "테스트" / "01" / "01_케이스" / "cases"
        self.assertTrue((case_dir / "02.in").is_file())

        # 2회차 생성은 완전 멱등 (갱신 0개)
        snap1 = _tree_snapshot(self.root / "practice")
        stats2 = generator.generate_book(book, book.load().items, root=self.root)
        self.assertEqual(stats2.written, [])
        self.assertEqual(_tree_snapshot(self.root / "practice"), snap1)

        # README가 깨진 UTF-8 바이트여도 복구 + cases 축소 시 02.in/02.out 제거
        readme = self.root / "practice" / "테스트" / "01" / "01_케이스" / "README.md"
        readme.chmod(0o644)
        readme.write_bytes(b"\xff\xfe\xfd")
        data_py.write_text(
            'ITEMS = [{"section_dir": "01", "section_title": "1장", "num": "01", "title": "케이스",\n'
            '          "concept": "입출력 케이스 축소 시 잔여 파일 정리 검증.",\n'
            '          "target_code": "print(input())\\n",\n'
            '          "cases": [{"input": "1", "output": "1"}]}]\n',
            encoding="utf-8",
        )
        generator.generate_book(book, book.load().items, root=self.root)
        self.assertIn("# 케이스", readme.read_text(encoding="utf-8"))
        self.assertFalse((case_dir / "02.in").exists())
        self.assertFalse((case_dir / "02.out").exists())

    def test_extlibs_preserves_readme_handles_reversed_markers_and_is_idempotent(self) -> None:
        readme = self.root / "README.md"
        readme.write_text("# My Track\n\nExisting user docs.\n", encoding="utf-8")

        extlibs.write_index(self.layout)
        text1 = readme.read_text(encoding="utf-8")
        self.assertIn("# My Track", text1)
        self.assertIn("Existing user docs.", text1)
        self.assertIn(extlibs.BEGIN_MARKER, text1)
        self.assertIn(extlibs.END_MARKER, text1)

        extlibs.write_index(self.layout)
        self.assertEqual(readme.read_text(encoding="utf-8"), text1)

        # 역전된 마커(END가 BEGIN 앞)에서도 본문이 삭제되지 않고 안전하게 추가됨
        readme.write_text(f"Intro\n{extlibs.END_MARKER}\nMiddle\n{extlibs.BEGIN_MARKER}\nTail\n", encoding="utf-8")
        extlibs.write_index(self.layout)
        text_rev = readme.read_text(encoding="utf-8")
        self.assertIn("Intro", text_rev)
        self.assertIn("Tail", text_rev)

    def test_newbook_hc_new_multi_item_and_validation_cases_and_timeout(self) -> None:
        # hc new로 같은 도서에 --num 01, --num 02 생성 및 2회 실행 멱등성
        rc1, out1 = self._cli("new", "신규-도서", "10", "1", "--num", "01", "--title", "첫째")
        self.assertEqual(rc1, EXIT_OK, out1)
        rc2, out2 = self._cli("new", "신규-도서", "12", "3", "--num", "02", "--title", "둘째")
        self.assertEqual(rc2, EXIT_OK, out2)
        snap = _tree_snapshot(self.root)
        rc3, out3 = self._cli("new", "신규-도서", "12", "3", "--num", "02", "--title", "둘째")
        self.assertEqual(rc3, EXIT_OK, out3)
        self.assertEqual(_tree_snapshot(self.root), snap)

        # 잘못된 페이지/줄 번호 및 contents 밖 PDF 경로 거부
        with self.assertRaises(ValueError):
            newbook.create_item(self.layout, PurePosixPath("신규-도서"), 0, 1)
        with self.assertRaises(ValueError):
            newbook.book_rel_from_arg(self.layout, "/tmp/outside/book.pdf")

        # validate_content_data.py --run 이 item.cases 실패를 잡아내는지 확인
        book_dir = self.root / "content_data" / "케이스-도서"
        book_dir.mkdir(parents=True)
        (book_dir / "__init__.py").write_text('BOOK = {"title": "케이스 도서"}\n', encoding="utf-8")
        (book_dir / "케이스-도서_001_01.py").write_text(
            'ITEMS = [{"section_dir": "01", "section_title": "1장", "num": "01", "title": "불일치",\n'
            '          "concept": "예제 입출력 불일치를 검출해야 합니다.",\n'
            '          "target_code": "print(int(input()) * 2)\\n",\n'
            '          "cases": [{"input": "3", "output": "999"}]}]\n',
            encoding="utf-8",
        )
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "validate_content_data.py"), "--root", str(self.root), "케이스-도서", "--run"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("출력 불일치", proc.stdout)

        # hc locate가 최상위 디렉터리명("tips")을 경로 오인하지 않고 키워드 검색으로 폴백
        rc_loc, out_loc = self._cli("locate", "tips")
        self.assertEqual(rc_loc, 1)
        self.assertIn("일치하는 실습 항목이 없습니다", out_loc)

        # validation_service 실제 서브프로세스 타임아웃 검증
        from handcrafted.services import validation_service

        rc_timeout, msg_timeout = validation_service.run_target_code("import time; time.sleep(5)", timeout_seconds=0.1)
        self.assertEqual(rc_timeout, -1)
        self.assertIn("시간 초과", msg_timeout)

    def test_audit_and_runner_no_cache_leak_and_corrupt_file_safe(self) -> None:
        rc_new, _ = self._cli("new", "감사-도서", "1", "1", "--num", "01", "--title", "항목1")
        self.assertEqual(rc_new, EXIT_OK)
        rc_new2, _ = self._cli("new", "감사-도서", "2", "1", "--num", "02", "--title", "항목2")
        self.assertEqual(rc_new2, EXIT_OK)
        rc_gen, out_gen = self._cli("generate", "감사-도서", "--no-doctree")
        self.assertEqual(rc_gen, EXIT_OK, out_gen)

        # 항목 1에 깨진 UTF-8 주입 -> audit가 크래시 없이 syntax_errors로 보고
        item1 = self.root / "practice" / "감사-도서" / "01_기초" / "01_항목1"
        item2 = self.root / "practice" / "감사-도서" / "01_기초" / "02_항목2"
        (item1 / "main.py").write_bytes(b"\xff\xfe\x00broken")
        res = audit.audit_all(self.layout, "감사-도서")[0]
        self.assertEqual(len(res.syntax_errors), 1)
        self.assertFalse((self.root / ".ruff_cache").exists())

        # 정상 코드로 복원 후 multi-item test에서 테스트 파일 누락 시 실패로 집계 + 캐시 무누수 확인
        (item1 / "main.py").write_text("def solve() -> int:\n    return 42\n", encoding="utf-8")
        (item2 / "main.py").write_text("def solve() -> int:\n    return 42\n", encoding="utf-8")
        (item2 / "test_main.py").unlink()
        (item2 / "test.py").unlink()
        rc_multi, out_multi = self._cli("test", "감사-도서/01_기초")
        self.assertEqual(rc_multi, 1, out_multi)
        self.assertIn("실패 1개", out_multi)
        self.assertEqual(list(self.root.rglob(".pytest_cache")), [])

    def test_snippets_fallback_skips_skeleton_and_enforces_cli_contract(self) -> None:
        item = self.root / "practice" / "스니펫책" / "01" / "01_예제"
        (item / ".skeleton").mkdir(parents=True)
        (item / ".skeleton" / "main.py").write_text("# @snippet hidden_skeleton\n", encoding="utf-8")
        (item / "main.py").write_text("# @snippet visible_fn\n# -foo literal_dash\ndef f():\n    return 1\n", encoding="utf-8")

        old_env = os.environ.get(doctree_bridge.DOCTREE_ENV)
        os.environ[doctree_bridge.DOCTREE_ENV] = ""
        try:
            buf1 = io.StringIO()
            with contextlib.redirect_stdout(buf1):
                rc1 = doctree_bridge.run_snippets(self.root, [])
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = doctree_bridge.run_snippets(self.root, [])
            self.assertEqual((rc1, rc2), (0, 0))
            self.assertEqual(buf1.getvalue(), buf2.getvalue())
            self.assertIn("visible_fn", buf1.getvalue())
            self.assertNotIn("hidden_skeleton", buf1.getvalue())

            # 오프라인 폴백에서 doctree 전용 옵션(--list)은 stderr 안내 후 rc=1
            err_list = io.StringIO()
            with contextlib.redirect_stderr(err_list):
                rc_list = doctree_bridge.run_snippets(self.root, ["--list"])
            self.assertEqual(rc_list, 1)
            self.assertIn("doctree", err_list.getvalue())

            # 미지 옵션은 exit 2, `-- -foo`는 리터럴 `-foo` 검색
            err_unk = io.StringIO()
            with contextlib.redirect_stderr(err_unk):
                rc_unk = doctree_bridge.run_snippets(self.root, ["--unknown-flag-xyz"])
            self.assertEqual(rc_unk, 2)
            self.assertIn("--unknown-flag-xyz", err_unk.getvalue())

            out_dash = io.StringIO()
            with contextlib.redirect_stdout(out_dash):
                rc_dash = doctree_bridge.run_snippets(self.root, ["--", "-foo"])
            self.assertEqual(rc_dash, 0)
            self.assertIn("literal_dash", out_dash.getvalue())
            self.assertNotIn("visible_fn", out_dash.getvalue())
        finally:
            if old_env is None:
                os.environ.pop(doctree_bridge.DOCTREE_ENV, None)
            else:
                os.environ[doctree_bridge.DOCTREE_ENV] = old_env

    def test_repo_gitignore_and_opensource_manifests_consistent(self) -> None:
        import json

        repo_root = SCRIPTS_DIR.parent
        chk = subprocess.run(
            ["git", "check-ignore", "-v", ".book-sources/"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(chk.returncode, 0, chk.stderr)
        self.assertTrue(chk.stdout.startswith(".gitignore:"), f"unexpected ignore rule: {chk.stdout!r}")

        oss_dir = repo_root / ".opensource"
        if not (oss_dir / "MANIFEST.json").is_file():
            return
        migrated = {
            "deep-learning-from-scratch",
            "deep-learning-from-scratch-3",
            "fluentpython-example-code-2e",
            "LLMs-from-scratch",
        }
        actual_symlinks = sorted(
            p.name
            for p in oss_dir.iterdir()
            if p.is_symlink() and str(p.readlink()).startswith("../../.opensource/")
        )
        self.assertEqual(
            (oss_dir / "MANIFEST.json").read_bytes(),
            (oss_dir / "BOOK_OSS_MAP.json").read_bytes(),
        )
        for fname in ("MANIFEST.json", "BOOK_OSS_MAP.json"):
            data = json.loads((oss_dir / fname).read_text(encoding="utf-8"))
            slugs = sorted(pkg["slug"] for pkg in data["linked_packages"])
            self.assertEqual(data["linked_packages_count"], len(data["linked_packages"]))
            self.assertEqual(data["total_books"], len(data["book_oss_bindings"]))
            self.assertTrue(migrated.isdisjoint(slugs), f"migrated slug left in {fname}: {slugs}")
            self.assertEqual(slugs, actual_symlinks)
            for pkg in data["linked_packages"]:
                self.assertTrue((repo_root / pkg["symlink"]).exists(), pkg["symlink"])
                self.assertTrue((oss_dir / pkg["target"]).exists(), pkg["target"])
                for dp in pkg.get("doc_paths", []):
                    self.assertTrue((repo_root / dp).exists(), dp)
            for book, binfo in data["book_oss_bindings"].items():
                self.assertTrue((repo_root / binfo["content_path"]).exists(), f"{book}: {binfo['content_path']}")
                for pkg in binfo.get("oss_packages", []):
                    self.assertNotIn(pkg["slug"], migrated, f"{book} still references {pkg['slug']}")
                    self.assertTrue((repo_root / pkg["local_path"]).exists(), pkg["local_path"])
                    self.assertTrue((oss_dir / pkg["central_path"]).exists(), pkg["central_path"])
                    for dp in pkg.get("doc_paths", []):
                        self.assertTrue((repo_root / dp).exists(), dp)


if __name__ == "__main__":
    unittest.main()
