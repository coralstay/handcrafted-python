# ---
# title: scripts.tests.test_advanced_quality
# description: 고급 테스트 7종(AST 변이·Stateful·Metamorphic·Differential·Pairwise·Fault/Chaos·Concurrency) 및 아키텍처 피트니스 테스트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 단위·회귀 테스트만으로는 놓치기 쉬운 변이 생존(테스트 맹점), 상태 전이 불변식,
#   수학적·유니코드 변성 관계, 중복 진입점 드리프트, 조합 결함, I/O·네트워크·시그널 장애,
#   다중 프로세스 경합(TOCTOU)과 아키텍처 부식(함수 비대화·순환 import)을 자동 검증한다.
#   참고: 닐 포드 외 『소프트웨어 아키텍처 The Hard Parts』 Ch.7 (Automated Fitness Functions),
#   스티브 맥코넬 『Code Complete 2』 §7·§11 (루틴 길이 ≤65줄·파라미터 ≤7개·중첩 ≤3단),
#   마이클 뉘가드 『Release It!』 Ch.5 (장애 주입·격벽), source-header decision-1.
# [동작] stdlib unittest와 pytest+Hypothesis 양쪽 환경에서 모두 실행되는 9개 테스트 스위트를
#   제공하며, 핵심 도메인 모듈의 AST 변이 살상률(≥85%)과 아키텍처 피트니스 한도를 강제한다.
# [확인] 2026-12-12 기준 `python3 -B -m unittest` 및 `pytest -p no:cacheprovider` 양쪽 100% 통과.
# [한계] 실제 원격 Gemini/vLLM API 및 macOS PDFKit 바이너리는 로컬 루프백/스텁으로 대체 검증한다.

"""고급 소프트웨어 품질 검증 7종 + 아키텍처 피트니스 테스트 스위트."""

from __future__ import annotations

import ast
import contextlib
import copy
import datetime as _dt
import errno
import hashlib
import http.server
import io
import itertools
import json
import math
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
import unicodedata
import unittest
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

os.environ.setdefault("HYPOTHESIS_STORAGE_DIRECTORY", "/tmp/hc_hypothesis_db")

try:
    from hypothesis import HealthCheck, settings
    from hypothesis.stateful import RuleBasedStateMachine, invariant, rule
    from hypothesis.strategies import booleans

    HAS_HYPOTHESIS = True
except ImportError:
    HAS_HYPOTHESIS = False

from handcrafted import (  # noqa: E402
    atomic,
    audit,
    catalog,
    cli,
    courseware_audit,
    exp_two_stage,
    extlibs,
    frontmatter,
    generator,
    locate,
    newbook,
    runner,
    sampling,
    schema,
    stats,
    structurer,
    vlm,
    vlm_pipeline,
)
from handcrafted.metrics import code as metrics_code  # noqa: E402
from handcrafted.metrics import document as metrics_document  # noqa: E402
from handcrafted.metrics import latex as metrics_latex  # noqa: E402
from handcrafted.metrics import table as metrics_table  # noqa: E402
from handcrafted.metrics import text as metrics_text  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402
from handcrafted.two_stage_vlm import LexicalDiffReport, TwoStagePageResult  # noqa: E402
from handcrafted.verify_rules import AutoPageVerdict  # noqa: E402

# =============================================================================
# 공통 픽스처 및 다중 프로세스 워커 (macOS spawn 피클링 호환 최상위 함수)
# =============================================================================


def _write_sample_book(
    root: Path,
    book_name: str = "테스트-도서",
    items: list[dict] | None = None,
    *,
    as_py: bool = False,
) -> Path:
    data_dir = root / "content_data" / book_name
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "__init__.py").write_text(
        f'BOOK = {{"title": {book_name!r}, "author": "저자", "publisher": "출판사"}}\n',
        encoding="utf-8",
    )
    entries = items or [
        {
            "section_dir": "01_기초",
            "section_title": "1장. 기초",
            "num": "01",
            "title": "덧셈 함수",
            "page": "p.10",
            "line": "1",
            "concept": "두 수를 더하는 기본 함수를 작성합니다.",
            "target_code": 'def add(a: int, b: int) -> int:\n    return a + b\n\nif __name__ == "__main__":\n    print(add(2, 3))\n',
            "expected_output": "5",
            "test_code": "def test_add():\n    mod = load_main()\n    assert mod.add(2, 3) == 5\n",
        }
    ]
    if as_py:
        data_file = data_dir / f"{book_name}_010_01.py"
        data_file.write_text(f"ITEMS = {entries!r}\n", encoding="utf-8")
        return data_file
    from handcrafted.loader import format_items_txt

    data_file = data_dir / f"{book_name}_010_01.txt"
    data_file.write_text(format_items_txt(entries, header_comment="테스트 IR"), encoding="utf-8")
    return data_file


def _seed_skeleton(item_dir: Path) -> None:
    skel = item_dir / ".skeleton"
    skel.mkdir(parents=True, exist_ok=True)
    for name in ("main.py", "test_main.py"):
        src = item_dir / name
        if src.is_file():
            (skel / name).write_bytes(src.read_bytes())


def _snapshot_tree_hashes(root: Path) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    if not root.is_dir():
        return snapshot
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.name.startswith(".hc_"):
            rel = path.relative_to(root).as_posix()
            snapshot[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return snapshot


def _run_synchronized_subprocesses(worker_scripts: list[str], *, timeout: float = 20.0) -> list[tuple[int, str, str]]:
    """`--import-mode=importlib`에서도 안전하게 동작하는 파일 배리어 기반 동시 서브프로세스 실행기."""
    with tempfile.TemporaryDirectory(prefix="hc_mp_barrier_") as barrier_dir_str:
        barrier_dir = Path(barrier_dir_str)
        go_file = barrier_dir / "go"
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONPATH"] = str(SCRIPTS_DIR) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        procs: list[subprocess.Popen[str]] = []
        ready_files: list[Path] = []
        for idx, body_code in enumerate(worker_scripts):
            ready_file = barrier_dir / f"ready.{idx}"
            ready_files.append(ready_file)
            prelude = (
                "import pathlib, time\n"
                f"pathlib.Path({str(ready_file)!r}).write_text('1', encoding='utf-8')\n"
                f"go_path = pathlib.Path({str(go_file)!r})\n"
                "while not go_path.exists():\n"
                "    time.sleep(0.005)\n"
            )
            procs.append(
                subprocess.Popen(
                    [sys.executable, "-B", "-c", prelude + body_code],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    env=env,
                )
            )
        deadline = time.monotonic() + timeout
        while not all(rf.exists() for rf in ready_files) and time.monotonic() < deadline:
            time.sleep(0.005)
        go_file.write_text("go", encoding="utf-8")
        results: list[tuple[int, str, str]] = []
        for proc in procs:
            out, err = proc.communicate(timeout=timeout)
            results.append((proc.returncode, out, err))
        return results


# =============================================================================
# 1. AST Mutation Testing (Kill Rate >= 85.0%)
# =============================================================================

_CMP_SWAP: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
}


def _collect_mutation_sites(tree: ast.Module) -> list[tuple[int, str, int]]:
    """함수 본문 내부(독스트링·타입 어노테이션 제외) 변이 후보 (노드 인덱스, 종류, 줄번호)를 수집한다."""
    sites: list[tuple[int, str, int]] = []
    indexed_nodes = list(ast.walk(tree))
    func_body_nodes: set[int] = set()
    for node in indexed_nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            start_idx = 1 if (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)) else 0
            for stmt in body[start_idx:]:
                for sub in ast.walk(stmt):
                    func_body_nodes.add(id(sub))

    for idx, node in enumerate(indexed_nodes):
        if id(node) not in func_body_nodes:
            continue
        lineno = getattr(node, "lineno", 0)
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _CMP_SWAP:
            sites.append((idx, "cmp", lineno))
        elif isinstance(node, ast.BoolOp):
            sites.append((idx, "boolop", lineno))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            sites.append((idx, "not", lineno))
        elif isinstance(node, ast.Return) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, bool):
            sites.append((idx, "retbool", lineno))
    return sites


def _apply_ast_mutation(tree: ast.Module, node_index: int, kind: str) -> ast.Module:
    mutated = copy.deepcopy(tree)
    target = list(ast.walk(mutated))[node_index]
    if kind == "cmp" and isinstance(target, ast.Compare):
        target.ops[0] = _CMP_SWAP[type(target.ops[0])]()
    elif kind == "boolop" and isinstance(target, ast.BoolOp):
        target.op = ast.Or() if isinstance(target.op, ast.And) else ast.And()
    elif kind == "not" and isinstance(target, ast.UnaryOp):
        target.op = ast.UAdd()  # replaces unary `not x` with `+x` (or invert via Compare)
        # Better: wrap truthiness flip cleanly by negating via `bool(x)` equivalence in parent
        parent_map = {id(child): parent for parent in ast.walk(mutated) for child in ast.iter_child_nodes(parent)}
        parent = parent_map.get(id(target))
        if parent is not None:
            for field_name, field_val in ast.iter_fields(parent):
                if field_val is target:
                    setattr(parent, field_name, target.operand)
                elif isinstance(field_val, list):
                    for pos, elem in enumerate(field_val):
                        if elem is target:
                            field_val[pos] = target.operand
    elif kind == "retbool" and isinstance(target, ast.Return) and isinstance(target.value, ast.Constant):
        target.value = ast.Constant(value=not target.value.value)
    ast.fix_missing_locations(mutated)
    return mutated


@contextlib.contextmanager
def _exec_mutated_module(source_path: Path, mutated_tree: ast.Module, mod_name: str) -> Iterator[types.ModuleType]:
    full_name = f"_mut_{mod_name}"
    module = types.ModuleType(full_name)
    module.__file__ = str(source_path)
    sys.modules[full_name] = module
    try:
        code_obj = compile(mutated_tree, str(source_path), "exec")
        exec(code_obj, module.__dict__)  # noqa: S102
        yield module
    finally:
        sys.modules.pop(full_name, None)


def _code_fingerprint(code_obj: types.CodeType) -> tuple[bytes, tuple[object, ...]]:
    nested = tuple(
        _code_fingerprint(const) if isinstance(const, types.CodeType) else (type(const).__name__, repr(const))
        for const in code_obj.co_consts
    )
    return code_obj.co_code, nested


def _run_mutation_campaign(
    module_path: Path,
    mod_name: str,
    oracle_fn: object,
) -> tuple[int, int, list[str]]:
    source = module_path.read_text(encoding="utf-8")
    original_tree = ast.parse(source, filename=str(module_path))

    # 변이 전 무결성 검증: 원본(무변이) 모듈에서 오라클이 반드시 100% 통과해야 한다.
    with _exec_mutated_module(module_path, original_tree, f"{mod_name}_baseline") as baseline_mod:
        oracle_fn(baseline_mod)  # type: ignore[operator]

    orig_fp = _code_fingerprint(compile(original_tree, str(module_path), "exec", optimize=0))
    sites = _collect_mutation_sites(original_tree)

    killed = 0
    total = 0
    survivors: list[str] = []
    for node_idx, kind, lineno in sites:
        mutated_tree = _apply_ast_mutation(original_tree, node_idx, kind)
        mut_fp = _code_fingerprint(compile(mutated_tree, str(module_path), "exec", optimize=0))
        if mut_fp == orig_fp:
            continue  # TCE equivalent mutant
        total += 1
        try:
            with _exec_mutated_module(module_path, mutated_tree, f"{mod_name}_{node_idx}") as mut_mod:
                oracle_fn(mut_mod)  # type: ignore[operator]
            survivors.append(f"{mod_name}:{lineno}({kind})")
        except Exception:
            killed += 1
    return killed, total, survivors


def _oracle_domain_values(mod: types.ModuleType) -> None:
    rel = mod.BookRelPath.parse("도서/하위")
    assert rel.path.as_posix() == "도서/하위"
    assert rel.name == "하위"
    assert rel.parts == ("도서", "하위")
    assert mod.BookRelPath.parse(PurePosixPath("도서/하위/")).path.as_posix() == "도서/하위"
    assert mod.BookRelPath.parse(unicodedata.normalize("NFD", "파이썬")).name == unicodedata.normalize("NFC", "파이썬")
    for bad in (
        "",
        "  ",
        "/",
        "/abs/path",
        " /etc/passwd",
        "a/../b",
        "a/./b",
        "a//b",
        "a/.hidden",
        "a\\b",
        "a\x00b",
        "book\n",
        "book\r",
        'evil"quote',
        "evil'quote",
        "bad\x1fctrl",
        "bad\x7fdel",
        "bad\u2028sep",
        "-leading-dash",
        "quarantined.bak",
    ):
        try:
            mod.BookRelPath.parse(bad)
            raise AssertionError(f"should reject {bad!r}")
        except ValueError:
            pass
    for bad_path in (
        PurePosixPath(),
        PurePosixPath("/abs/path"),
        PurePosixPath("a/.."),
        PurePosixPath(".hidden"),
        PurePosixPath("-dash"),
        PurePosixPath("file.BAK"),
    ):
        try:
            mod.BookRelPath(bad_path)
            raise AssertionError(f"should reject direct BookRelPath({bad_path!r})")
        except ValueError:
            pass

    page_ref = mod.PageLineRef(1, 0)
    assert page_ref.page == 1 and page_ref.line == 0
    assert mod.PageLineRef(38, 12).filename("책", extension=".txt") == "책_038_12.txt"
    assert mod.PageLineRef(38, 12).filename("책", extension="py") == "책_038_12.py"
    parsed = mod.PageLineRef.parse_filename("책_038_12.txt")
    assert parsed == ("책", mod.PageLineRef(38, 12))
    assert mod.PageLineRef.parse_filename("책_001_00.txt") == ("책", mod.PageLineRef(1, 0))
    assert mod.PageLineRef.parse_filename("책_000_00.txt") is None
    assert mod.PageLineRef.parse_filename("bad.txt") is None
    assert mod.PageLineRef.parse_filename("../../etc/passwd_001_00.py") is None
    assert mod.PageLineRef.parse_filename("book_001_00.py\n") is None
    assert mod.PageLineRef.parse_filename("-book_001_00.py") is None
    for bad_p, bad_l in ((0, 0), (-1, 1), (1, -1), (True, 1), (1, False)):
        try:
            mod.PageLineRef(bad_p, bad_l)
            raise AssertionError("should reject invalid page/line")
        except ValueError:
            pass
    for bad_book in ("a/b", "a\\b", ".", "..", ".hidden"):
        try:
            page_ref.filename(bad_book)
            raise AssertionError(f"should reject bad book name {bad_book!r}")
        except ValueError:
            pass
    for bad_ext in ("/../evil", "", ".", ".py\n", "txt/a", 123):
        try:
            page_ref.filename("book", extension=bad_ext)
            raise AssertionError(f"should reject bad extension {bad_ext!r}")
        except ValueError:
            pass

    pkg = mod.PackageRequirement.parse("scikit-learn>=1.3")
    assert pkg.dist_name == "scikit-learn"
    assert pkg.import_name == "sklearn"
    assert pkg.raw_spec == "scikit-learn>=1.3"
    pkg_plain = mod.PackageRequirement.parse("numpy")
    assert pkg_plain.import_name == "numpy"
    pkg_extra = mod.PackageRequirement.parse("PyYAML[extra]>=6.0")
    assert pkg_extra.import_name == "yaml"
    pkg_ns = mod.PackageRequirement.parse("zope.interface>=5.0")
    assert pkg_ns.import_name == "zope"
    for bad_spec in ("", "   ", 123, "os; import sys", "bad pkg", "pkg==1.0; exec(1)"):
        try:
            mod.PackageRequirement.parse(bad_spec)
            raise AssertionError(f"should reject {bad_spec!r}")
        except ValueError:
            pass

    for bad_raw, bad_dist, bad_imp in (
        ("os; import sys", "numpy", "numpy"),
        (123, "numpy", "numpy"),
        ("numpy", "", "numpy"),
        ("numpy", 123, "numpy"),
        ("numpy", "bad pkg", "numpy"),
        ("numpy", "numpy", "os; __import__('os').system('id')"),
        ("numpy", "numpy", 123),
        ("numpy", "numpy", "1bad"),
    ):
        try:
            mod.PackageRequirement(raw_spec=bad_raw, dist_name=bad_dist, import_name=bad_imp)
            raise AssertionError(f"direct PackageRequirement should reject {(bad_raw, bad_dist, bad_imp)!r}")
        except ValueError:
            pass
    direct_ok = mod.PackageRequirement(raw_spec=" numpy>=1.0 ", dist_name="numpy", import_name="numpy")
    assert direct_ok.raw_spec == "numpy>=1.0"

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        base = root / "practice"
        base.mkdir()
        good_dir = base / "파이썬" / "ch1"
        good_dir.mkdir(parents=True)
        resolved = mod.SafePracticePath.resolve_within(root, base, "파이썬/ch1")
        assert resolved.resolved == good_dir.resolve()
        resolved_prefixed = mod.SafePracticePath.resolve_within(root, base, "practice/파이썬/ch1")
        assert resolved_prefixed.resolved == good_dir.resolve()
        resolved_nfd = mod.SafePracticePath.resolve_within(root, base, unicodedata.normalize("NFD", "파이썬/ch1"))
        assert os.path.samefile(resolved_nfd.resolved, good_dir)
        resolved_abs = mod.SafePracticePath.resolve_within(root, base, str(good_dir))
        assert resolved_abs.resolved == good_dir.resolve()

        outside = root / "outside.txt"
        outside.write_text("secret", encoding="utf-8")
        try:
            mod.SafePracticePath(resolved=outside, practice_root=base)
            raise AssertionError("direct SafePracticePath outside should fail")
        except ValueError:
            pass
        for bad_target in ("", "   ", "book/\x00x", "nonexistent_dir", "outside.txt", str(base / "does_not_exist")):
            try:
                mod.SafePracticePath.resolve_within(root, base, bad_target)
                raise AssertionError(f"should raise FileNotFoundError for {bad_target!r}")
            except FileNotFoundError:
                pass
        sym = base / "escape"
        sym.symlink_to(outside)
        bak_file = good_dir / "secret.py.bak"
        bak_file.write_text("print(1)\n", encoding="utf-8")
        intra_link = good_dir / "intra_link"
        intra_link.symlink_to(good_dir)
        dangling_link = base / "dangling"
        dangling_link.symlink_to(base / "missing_target.py")
        for esc_target in (
            "escape",
            "../outside.txt",
            str(outside),
            "/etc/passwd",
            "파이썬/ch1/secret.py.bak",
            str(bak_file),
            "파이썬/ch1/intra_link",
            str(intra_link),
            "dangling",
        ):
            try:
                mod.SafePracticePath.resolve_within(root, base, esc_target)
                raise AssertionError(f"should reject escaped target {esc_target!r}")
            except ValueError:
                pass
        for bad_direct in (sym, bak_file, base / "missing_direct"):
            try:
                mod.SafePracticePath(resolved=bad_direct, practice_root=base)
                raise AssertionError(f"direct SafePracticePath should reject {bad_direct!r}")
            except ValueError:
                pass


def _oracle_stats_guards(mod: types.ModuleType) -> None:
    assert mod.validate_closed_probability(0.0) == 0.0
    assert mod.validate_closed_probability(1.0) == 1.0
    assert mod.validate_closed_probability(0.5) == 0.5
    for bad_p in (-0.1, 1.1, float("nan"), float("inf"), True, "0.5"):
        try:
            mod.validate_closed_probability(bad_p)
            raise AssertionError(f"should reject closed p={bad_p!r}")
        except ValueError:
            pass

    assert mod.validate_open_probability(0.5) == 0.5
    assert mod.validate_alpha(0.05) == 0.05
    for bad_a in (0.0, 1.0, -0.05, 1.5, float("nan"), float("inf"), True, "0.05"):
        try:
            mod.validate_alpha(bad_a)
            raise AssertionError(f"should reject alpha={bad_a!r}")
        except ValueError:
            pass

    assert mod.validate_positive(0.1, name="m") == 0.1
    for bad_pos in (0.0, -1.0, float("nan"), float("inf"), True, "1"):
        try:
            mod.validate_positive(bad_pos, name="m")
            raise AssertionError(f"should reject positive={bad_pos!r}")
        except ValueError:
            pass

    assert mod.validate_finite_float(0.0, name="x") == 0.0
    assert mod.validate_finite_float(-2.5, name="x") == -2.5
    for bad_fin in (float("nan"), float("inf"), float("-inf"), True, "1.0"):
        try:
            mod.validate_finite_float(bad_fin, name="x")
            raise AssertionError(f"should reject finite={bad_fin!r}")
        except ValueError:
            pass

    assert mod.validate_non_negative_float(0.0, name="w") == 0.0
    assert mod.validate_non_negative_float(2.0, name="w") == 2.0
    for bad_nn in (-0.01, float("nan"), float("inf"), False):
        try:
            mod.validate_non_negative_float(bad_nn, name="w")
            raise AssertionError(f"should reject non_negative={bad_nn!r}")
        except ValueError:
            pass

    assert mod.validate_non_negative_int(0, name="cnt") == 0
    assert mod.validate_non_negative_int(5, name="cnt") == 5
    for bad_nni in (-1, -100, True, False, 1.5, "0"):
        try:
            mod.validate_non_negative_int(bad_nni, name="cnt")
            raise AssertionError(f"should reject non_negative_int={bad_nni!r}")
        except ValueError:
            pass

    assert mod.validate_unit_interval_open_left(0.25, name="beta") == 0.25
    assert mod.validate_unit_interval_open_left(1.0, name="beta") == 1.0
    for bad_u in (0.0, -0.1, 1.01, float("nan"), float("inf")):
        try:
            mod.validate_unit_interval_open_left(bad_u, name="beta")
            raise AssertionError(f"should reject unit_open_left={bad_u!r}")
        except ValueError:
            pass

    assert mod.validate_finite_sequence([1.0, -2, 0.0], name="s") == [1.0, -2.0, 0.0]
    try:
        mod.validate_finite_sequence([1.0, float("nan")], name="s")
        raise AssertionError("should reject NaN in sequence")
    except ValueError:
        pass

    assert mod.validate_binomial_counts(0, 0) == (0, 0)
    assert mod.validate_binomial_counts(0, 5) == (0, 5)
    assert mod.validate_binomial_counts(5, 5) == (5, 5)
    for bad_k, bad_n in ((-1, 5), (6, 5), (0, -1), (True, 5), (1, False), (1.5, 5), (1, 5.5), (float("nan"), 5)):
        try:
            mod.validate_binomial_counts(bad_k, bad_n)
            raise AssertionError(f"should reject k={bad_k}, n={bad_n}")
        except ValueError:
            pass

    assert mod.validate_cluster_counts([0, 2], [0, 2]) == ([0, 2], [0, 2])
    for bad_p_list, bad_t_list in (
        ([1], [1, 2]),
        ([-1], [2]),
        ([3], [2]),
        ([0], [-1]),
        ([True], [1]),
        ([1], [False]),
        ([1.0], [2]),
        ([1], [2.0]),
    ):
        try:
            mod.validate_cluster_counts(bad_p_list, bad_t_list)
            raise AssertionError(f"should reject cluster counts {(bad_p_list, bad_t_list)!r}")
        except ValueError:
            pass

    assert mod.validate_population(None, min_required=5) is None
    assert mod.validate_population(5, min_required=5) == 5
    for bad_pop in (0, -1, 4, True, 10.5):
        try:
            mod.validate_population(bad_pop, min_required=5)
            raise AssertionError(f"should reject population={bad_pop!r}")
        except ValueError:
            pass

    assert mod.validate_square_matrix([[0, 2], [3, 4]]) == 2
    assert mod.validate_square_matrix([[1]], min_dim=1) == 1
    for bad_mat in ([], [[1]], [[1, 2]], [[1, 2], [3]], [[0, -1], [1, 0]], [[True, 0], [0, 1]], [[1.5, 0], [0, 1]]):
        try:
            mod.validate_square_matrix(bad_mat)
            raise AssertionError(f"should reject matrix={bad_mat!r}")
        except ValueError:
            pass

    assert mod.validate_increasing_sample_sizes([10]) == [10]
    assert mod.validate_increasing_sample_sizes([10, 20, 30]) == [10, 20, 30]
    for bad_ns in ([], [0, 10], [-1, 10], [10, 10], [20, 10]):
        try:
            mod.validate_increasing_sample_sizes(bad_ns)
            raise AssertionError(f"should reject ns={bad_ns!r}")
        except ValueError:
            pass


def _oracle_cli_common(mod: types.ModuleType) -> None:
    import argparse

    assert mod.non_empty_root_path("/tmp/proj") == Path("/tmp/proj")
    for bad_root in ("", "   "):
        try:
            mod.non_empty_root_path(bad_root)
            raise AssertionError(f"non_empty_root_path should reject {bad_root!r}")
        except argparse.ArgumentTypeError:
            pass

    assert mod.positive_int("1") == 1
    assert mod.non_negative_int("0") == 0
    assert mod.positive_float("0.5") == 0.5
    assert mod.valid_model_name("gemini-3.8-flash") == "gemini-3.8-flash"
    assert mod.valid_model_name("Qwen/Qwen2.5-VL-7B-Instruct") == "Qwen/Qwen2.5-VL-7B-Instruct"
    for fn, bad in (
        (mod.positive_int, "0"),
        (mod.positive_int, "-2"),
        (mod.positive_int, "abc"),
        (mod.non_negative_int, "-1"),
        (mod.non_negative_int, "xyz"),
        (mod.positive_float, "0"),
        (mod.positive_float, "-1.5"),
        (mod.positive_float, "nan"),
        (mod.positive_float, "inf"),
        (mod.positive_float, "abc"),
        (mod.valid_model_name, "../../v1beta/files?alt=media#"),
        (mod.valid_model_name, "/leading/slash"),
        (mod.valid_model_name, "bad model"),
        (mod.valid_model_name, "a..b"),
        (mod.valid_model_name, "model?key=1"),
        (mod.valid_model_name, 123),
    ):
        try:
            fn(bad)
            raise AssertionError(f"{fn.__name__} should reject {bad!r}")
        except argparse.ArgumentTypeError:
            pass

    r1, rem1 = mod.extract_root_args(["--root", "/p", "run", "tgt", "--", "--root", "/user"])
    assert r1 == ["--root", "/p"] and rem1 == ["run", "tgt", "--", "--root", "/user"]
    r2, rem2 = mod.extract_root_args(["run", "--root", "/p", "tgt", "--root", "/user"])
    assert r2 == ["--root", "/p"] and rem2 == ["run", "tgt", "--root", "/user"]
    r3, rem3 = mod.extract_root_args(["validate", "--root=/p", "--run"])
    assert r3 == ["--root=/p"] and rem3 == ["validate", "--run"]
    r4, rem4 = mod.extract_root_args(["snippets", "--root", "/sn"])
    assert r4 == [] and rem4 == ["snippets", "--root", "/sn"]
    r5, rem5 = mod.extract_root_args(["--", "--root", "/after"])
    assert r5 == [] and rem5 == ["--", "--root", "/after"]
    r6, rem6 = mod.extract_root_args(["validate", "--root"])
    assert r6 == [] and rem6 == ["validate", "--root"]
    r7, rem7 = mod.extract_root_args(["run", "-v", "--root", "/p", "tgt", "--root", "/u"])
    assert r7 == ["--root", "/p"] and rem7 == ["run", "-v", "tgt", "--root", "/u"]
    r8, rem8 = mod.extract_root_args(["new", "b", "--title", "--root", "--author", "a"])
    assert r8 == [] and rem8 == ["new", "b", "--title", "--root", "--author", "a"]
    r9, rem9 = mod.extract_root_args(["--root", "/ok", "doc", "--list", "--root", "/evil"])
    assert r9 == ["--root", "/ok"] and rem9 == ["doc", "--list", "--root", "/evil"]
    r10, rem10 = mod.extract_root_args(["new", "b", "--title"])
    assert r10 == [] and rem10 == ["new", "b", "--title"]
    r11, rem11 = mod.extract_root_args(["locate", "--tree", "mybook", "--root", "/p"])
    assert r11 == ["--root", "/p"] and rem11 == ["locate", "--tree", "mybook"]
    r12, rem12 = mod.extract_root_args(["locate", "--tree", "--root", "/p"])
    assert r12 == ["--root", "/p"] and rem12 == ["locate", "--tree"]
    r13, rem13 = mod.extract_root_args(["sample", "run", "--rounds", "--root", "/p"])
    assert r13 == [] and rem13 == ["sample", "run", "--rounds", "--root", "/p"]
    r14, rem14 = mod.extract_root_args(["test", "tgt", "--root", "/u"])
    assert r14 == [] and rem14 == ["test", "tgt", "--root", "/u"]
    r15, rem15 = mod.extract_root_args(["validate", "--run", "--root", "/p"])
    assert r15 == ["--root", "/p"] and rem15 == ["validate", "--run"]
    r16, rem16 = mod.extract_root_args(["locate", "--tree"])
    assert r16 == [] and rem16 == ["locate", "--tree"]
    r17, rem17 = mod.extract_root_args(["books", "--root=/p"])
    assert r17 == ["--root=/p"] and rem17 == ["books"]


def _oracle_cli_validators(mod: types.ModuleType) -> None:
    import argparse

    from handcrafted.domain.errors import PreconditionError, TransientError

    assert mod.non_empty_root_path("/tmp/proj") == Path("/tmp/proj")
    for bad_root in ("", "   "):
        try:
            mod.non_empty_root_path(bad_root)
            raise AssertionError(f"non_empty_root_path should reject {bad_root!r}")
        except argparse.ArgumentTypeError:
            pass
    assert mod.positive_int("1") == 1
    assert mod.non_negative_int("0") == 0
    assert mod.positive_float("0.5") == 0.5
    assert mod.valid_model_name("gemini-3.8-flash") == "gemini-3.8-flash"
    assert mod.valid_model_name("Qwen/Qwen2.5-VL-7B-Instruct") == "Qwen/Qwen2.5-VL-7B-Instruct"
    for fn, bad in (
        (mod.positive_int, "0"),
        (mod.positive_int, "-2"),
        (mod.positive_int, "abc"),
        (mod.non_negative_int, "-1"),
        (mod.non_negative_int, "xyz"),
        (mod.positive_float, "0"),
        (mod.positive_float, "-1.5"),
        (mod.positive_float, "nan"),
        (mod.positive_float, "inf"),
        (mod.positive_float, "abc"),
        (mod.valid_model_name, "../../v1beta/files?alt=media#"),
        (mod.valid_model_name, "/leading/slash"),
        (mod.valid_model_name, "bad model"),
        (mod.valid_model_name, "a..b"),
        (mod.valid_model_name, "model?key=1"),
        (mod.valid_model_name, 123),
    ):
        try:
            fn(bad)
            raise AssertionError(f"{fn.__name__} should reject {bad!r}")
        except argparse.ArgumentTypeError:
            pass
    t_res = mod.classify_cli_error(TransientError("net"))
    assert t_res is not None and t_res[0] == 3
    p_res = mod.classify_cli_error(PreconditionError("pre"))
    assert p_res is not None and p_res[0] == 2
    assert mod.classify_cli_error(RuntimeError("unexpected")) is None


class MutationTestingSuite(unittest.TestCase):
    """[고급 1] 순수 stdlib AST 변이 테스트 — 핵심 도메인 모듈 살상률 ≥ 85% 강제."""

    def test_ast_mutation_kill_rate_above_threshold(self) -> None:
        hc_dir = SCRIPTS_DIR / "handcrafted"
        campaigns = [
            (hc_dir / "domain" / "values.py", "domain_values", _oracle_domain_values),
            (hc_dir / "statistics" / "guards.py", "statistics_guards", _oracle_stats_guards),
            (hc_dir / "cli" / "validators.py", "cli_validators", _oracle_cli_validators),
            (hc_dir / "cli" / "common.py", "cli_common", _oracle_cli_common),
        ]
        total_killed = 0
        total_mutants = 0
        all_survivors: list[str] = []
        for mod_path, name, oracle in campaigns:
            killed, total, survivors = _run_mutation_campaign(mod_path, name, oracle)
            self.assertGreater(total, 0, f"{name}: no mutants collected")
            mod_rate = (killed / total) * 100.0
            self.assertGreaterEqual(
                mod_rate,
                85.0,
                f"{name} Mutation Kill Rate {mod_rate:.1f}% ({killed}/{total}) < 85.0%; survivors={survivors[:10]}",
            )
            total_killed += killed
            total_mutants += total
            all_survivors.extend(survivors)

        self.assertGreater(total_mutants, 40)
        kill_rate = (total_killed / total_mutants) * 100.0
        print(
            f"\n[Mutation] Killed {total_killed}/{total_mutants} ({kill_rate:.1f}%)"
            + (f" | Survivors({len(all_survivors)}): {all_survivors}" if all_survivors else " | Survivors: 0"),
            flush=True,
        )
        self.assertGreaterEqual(
            kill_rate,
            85.0,
            f"Mutation Kill Rate {kill_rate:.1f}% ({total_killed}/{total_mutants}) < 85.0%; survivors={all_survivors[:15]}",
        )


# =============================================================================
# 2. Stateful / Model-Based Testing (Hypothesis + stdlib 이중 호환)
# =============================================================================


class StatefulModelTests(unittest.TestCase):
    """[고급 2] 상태 전이 모델 기반 테스트 (워크스페이스·cases·VLM격리·다라운드 표본)."""

    def test_workspace_lifecycle_state_machine(self) -> None:
        if HAS_HYPOTHESIS:
            self._run_hypothesis_workspace_machine()
            return
        self._run_stdlib_workspace_machine()

    def _run_stdlib_workspace_machine(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            _write_sample_book(root)
            book = catalog.discover_books(layout)[0]
            report = book.load()
            generator.generate_book(book, report.items, root=root, force=False)
            item_dir = book.practice_dir / "01_기초" / "01_덧셈_함수"
            _seed_skeleton(item_dir)
            main_file = item_dir / "main.py"
            skeleton_bytes = (item_dir / ".skeleton" / "main.py").read_bytes()

            learner_marker = "# LEARNER_CUSTOM_SOLUTION\nprint(5)\n"
            main_file.write_text(learner_marker, encoding="utf-8")
            generator.generate_book(book, report.items, root=root, force=False)
            self.assertIn("LEARNER_CUSTOM_SOLUTION", main_file.read_text(encoding="utf-8"))

            frontmatter.apply_all(layout)
            self.assertIn("LEARNER_CUSTOM_SOLUTION", main_file.read_text(encoding="utf-8"))

            self.assertEqual(runner.reset(layout, str(item_dir.relative_to(layout.practice))), 0)
            self.assertEqual(main_file.read_bytes(), skeleton_bytes)
            self.assertEqual(stat.S_IMODE(main_file.stat().st_mode), 0o644)
            self.assertEqual(list(layout.practice.rglob(".*.tmp.*")), [])

    def _run_hypothesis_workspace_machine(self) -> None:
        class WorkspaceMachine(RuleBasedStateMachine):
            def __init__(self) -> None:
                super().__init__()
                self._tmp = tempfile.TemporaryDirectory()
                self.root = Path(self._tmp.name)
                self.layout = Layout(self.root)
                _write_sample_book(self.root)
                self.book = catalog.discover_books(self.layout)[0]
                self.report = self.book.load()
                generator.generate_book(self.book, self.report.items, root=self.root, force=False)
                self.item_dir = self.book.practice_dir / "01_기초" / "01_덧셈_함수"
                _seed_skeleton(self.item_dir)
                self.main_file = self.item_dir / "main.py"
                self.learner_edited = False

            def teardown(self) -> None:
                self._tmp.cleanup()

            @rule(force=booleans())
            def regenerate(self, force: bool) -> None:
                generator.generate_book(self.book, self.report.items, root=self.root, force=force)
                if force:
                    self.learner_edited = False

            @rule()
            def learner_edit(self) -> None:
                self.main_file.write_text("# LEARNER_MARKER\nprint(5)\n", encoding="utf-8")
                self.learner_edited = True

            @rule()
            def apply_fm(self) -> None:
                frontmatter.apply_all(self.layout)

            @rule()
            def reset_item(self) -> None:
                rc = runner.reset(self.layout, str(self.item_dir.relative_to(self.layout.practice)))
                assert rc == 0
                self.learner_edited = False

            @invariant()
            def verify_workspace_invariants(self) -> None:
                content = self.main_file.read_text(encoding="utf-8")
                if self.learner_edited:
                    assert "LEARNER_MARKER" in content
                assert list(self.layout.practice.rglob(".*.tmp.*")) == []

        WorkspaceMachine.TestCase.settings = settings(
            max_examples=12,
            stateful_step_count=8,
            deadline=None,
            suppress_health_check=[HealthCheck.too_slow],
        )
        res = unittest.TextTestRunner(verbosity=0).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(WorkspaceMachine.TestCase)
        )
        self.assertTrue(res.wasSuccessful(), f"Hypothesis WorkspaceMachine failed: {res.errors + res.failures}")

    def test_cases_lifecycle_zero_stale_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            for case_count in (0, 3, 1, 0, 2):
                cases = [{"input": f"{i}\n", "output": f"{i * 2}"} for i in range(case_count)]
                _write_sample_book(
                    root,
                    items=[{
                        "section_dir": "01_입출력",
                        "section_title": "1장. 입출력",
                        "num": "01",
                        "title": "두배",
                        "concept": "입력 정수를 두 배로 출력합니다.",
                        "target_code": "n = int(input())\nprint(n * 2)\n",
                        "cases": cases,
                    }],
                )
                book = catalog.discover_books(layout)[0]
                report = book.load()
                self.assertTrue(report.ok, [str(i) for i in report.issues])
                generator.generate_book(book, report.items, root=root, force=False)
                cases_dir = book.practice_dir / "01_입출력" / "01_두배" / "cases"
                if case_count == 0:
                    self.assertFalse(cases_dir.exists())
                else:
                    found = sorted(p.name for p in cases_dir.iterdir())
                    expected = sorted(f"{i:02d}.{ext}" for i in range(1, case_count + 1) for ext in ("in", "out"))
                    self.assertEqual(found, expected)

    def test_vlm_quarantine_state_invariants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "contents" / "book" / ".ocr" / "book"
            out_dir.mkdir(parents=True)
            ctx = vlm_pipeline._PageExecutionContext(
                layout=Layout(root),
                relative_pdf_path=PurePosixPath("book/book.pdf"),
                book_name="book",
                output_dir=out_dir,
                vlm_client=vlm.Vlm(provider="vllm", model="stub"),
                gold_codes=(),
                is_adp_book=False,
                no_self_correct=False,
                style="strict",
            )
            # EC-16: stage2_verdict.page_passed=True 이더라도 전체 page_passed=False면 격리 불변식 일치
            for page_passed, s2_verdict_passed in ((True, True), (False, True), (False, False), (True, True)):
                verdict = AutoPageVerdict("vlm", s2_verdict_passed, 1, 1, 1.0, {"R6": s2_verdict_passed}, {}, [], [])
                page_res = TwoStagePageResult(
                    vlm_txt="hello",
                    markdown="# hello",
                    stage1_verdict=verdict,
                    stage2_verdict=verdict,
                    lexical_diff=LexicalDiffReport(True, 1.0, 1.0, 1.0, [], [], False),
                    page_passed=page_passed,
                )
                vlm_pipeline._persist_stage2_artifacts(ctx, 1, page_res)
                md_ok = (out_dir / "page_0001.md").exists()
                md_fail = (out_dir / "page_0001.failed.md").exists()
                self.assertEqual(md_ok ^ md_fail, True)
                self.assertEqual(md_ok, page_passed)
                eval_data = json.loads((out_dir / "page_0001.md.eval.json").read_text(encoding="utf-8"))
                self.assertEqual(eval_data["page_passed"], page_passed)
                self.assertEqual(eval_data["quarantined"], not page_passed)

    def test_sampling_multi_round_hamilton_and_disjoint_invariants(self) -> None:
        books = [
            sampling.SampledPdfBook("A", "a.pdf", 120),
            sampling.SampledPdfBook("B", "b.pdf", 80),
            sampling.SampledPdfBook("C", "c.pdf", 40),
        ]
        prev_alloc: dict[str, int] = {}
        seen_pages: set[tuple[str, int]] = set()
        for _round_idx in range(1, 5):
            avail = {b.name: b.pages - prev_alloc.get(b.name, 0) for b in books}
            alloc = sampling.allocate(books, 15, min_per_book=1, prev_allocated=prev_alloc, avail_pages=avail)
            self.assertEqual(sum(alloc.values()), 15)
            for b in books:
                self.assertGreaterEqual(alloc[b.name], 0)
                self.assertLessEqual(alloc[b.name], avail[b.name])
                remaining = [p for p in range(1, b.pages + 1) if (b.name, p) not in seen_pages]
                picked = remaining[: alloc[b.name]]
                for p in picked:
                    self.assertNotIn((b.name, p), seen_pages)
                    seen_pages.add((b.name, p))
                prev_alloc[b.name] = prev_alloc.get(b.name, 0) + alloc[b.name]


# =============================================================================
# 3. Metamorphic Testing (MT-01 ~ MT-04)
# =============================================================================


class MetamorphicTests(unittest.TestCase):
    """[고급 3] 변성 관계(대칭·단조·표현 불변) 테스트."""

    def test_mt01_metrics_latex_code_table_invariances(self) -> None:
        self.assertEqual(metrics_latex.norm_latex(r"x_i^2"), metrics_latex.norm_latex(r"x^2_i"))
        self.assertEqual(metrics_latex.norm_latex(r"\dfrac{a}{b}"), metrics_latex.norm_latex(r"\frac{a}{b}"))
        self.assertAlmostEqual(
            metrics_latex.formula_cdm_f1(r"\frac{x+1}{y}", r"\frac{x+2}{y}"),
            metrics_latex.formula_cdm_f1(r"\frac{x+2}{y}", r"\frac{x+1}{y}"),
            places=6,
        )

        orig_code = "def add(x, y):\n    return x + y\n"
        commented = "# 주석\ndef add(x, y):\n\n    return x + y  # 합\n"
        renamed = "def add(alpha, beta):\n    return alpha + beta\n"
        unrelated = "class Foo:\n    pass\n"
        self.assertAlmostEqual(metrics_code.compute_codebleu(orig_code, commented)["codebleu"], 1.0, places=3)
        self.assertGreater(
            metrics_code.compute_codebleu(orig_code, renamed)["codebleu"],
            metrics_code.compute_codebleu(orig_code, unrelated)["codebleu"],
        )

        table_full = "| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n| 5 | 6 |"
        table_minus1 = "| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |"
        table_minus2 = "| a | b |\n|---|---|\n| 1 | 2 |"
        self.assertAlmostEqual(metrics_table.teds_score(table_full, table_full), 1.0, places=6)
        self.assertAlmostEqual(
            metrics_table.teds_score(table_full, table_minus1),
            metrics_table.teds_score(table_minus1, table_full),
            places=6,
        )
        self.assertGreaterEqual(
            metrics_table.teds_score(table_full, table_minus1),
            metrics_table.teds_score(table_full, table_minus2),
        )

    def test_mt02_statistics_symmetries_and_monotonicity(self) -> None:
        lo1, hi1 = stats.clopper_pearson(8, 10, alpha=0.05)
        lo2, hi2 = stats.clopper_pearson(2, 10, alpha=0.05)
        self.assertAlmostEqual(lo1, 1.0 - hi2, places=6)
        self.assertAlmostEqual(hi1, 1.0 - lo2, places=6)
        lo_strict, hi_strict = stats.clopper_pearson(8, 10, alpha=0.01)
        self.assertLessEqual(lo_strict, lo1)
        self.assertGreaterEqual(hi_strict, hi1)

        diffs = [1.2, -0.3, 2.4, 0.8, 1.5, -0.1, 3.0]
        p_orig = stats.wilcoxon_signed_rank(diffs, alternative="two-sided")["p_value"]
        p_flip = stats.wilcoxon_signed_rank([-d for d in diffs], alternative="two-sided")["p_value"]
        p_scaled = stats.wilcoxon_signed_rank([7.5 * d for d in diffs], alternative="two-sided")["p_value"]
        self.assertAlmostEqual(p_orig, p_flip, places=6)
        self.assertAlmostEqual(p_orig, p_scaled, places=6)

        pass_rates = [0.60, 0.70, 0.80, 0.90, 0.95, 1.00]
        self.assertLessEqual(stats.stratum_cvar(pass_rates, beta=0.25), stats.stratum_cvar(pass_rates, beta=0.50))

    def test_mt03_unicode_nfc_nfd_and_limit_monotonicity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            _write_sample_book(root, book_name="파이썬-도서")
            book = catalog.discover_books(layout)[0]
            generator.generate_book(book, book.load().items, root=root)

            nfc_q = unicodedata.normalize("NFC", "파이썬-도서")
            nfd_q = unicodedata.normalize("NFD", "파이썬-도서")
            self.assertEqual(catalog.find_book(layout, nfc_q).rel, catalog.find_book(layout, nfd_q).rel)
            hits_nfc = locate.search(layout, unicodedata.normalize("NFC", "덧셈"))
            hits_nfd = locate.search(layout, unicodedata.normalize("NFD", "덧셈"))
            self.assertEqual([h.path for h in hits_nfc], [h.path for h in hits_nfd])
            self.assertLessEqual(len(locate.search(layout, "덧셈", limit=1)), len(locate.search(layout, "덧셈", limit=5)))

    def test_mt04_frontmatter_bom_newline_pep263_yaml_comment_safety(self) -> None:
        py_rel = PurePosixPath("book/01/main.py")
        py_src = "\ufeff#!/usr/bin/env python3\r\n# -*- coding: utf-8 -*-\r\nprint(1)\r\n"
        once = frontmatter.apply_banner(py_src, py_rel, "도서\n--> 악성")
        twice = frontmatter.apply_banner(once, py_rel, "도서\n--> 악성")
        self.assertEqual(once, twice)
        self.assertTrue(once.splitlines()[0].startswith("#!/usr/bin/env python3"))
        self.assertIn("coding: utf-8", once.splitlines()[1])

        md_rel = PurePosixPath("book/README.md")
        md_src = "---\ntitle: demo\n---\n\n# 본문\n"
        md_once = frontmatter.apply_banner(md_src, md_rel, "저자 --> 주입")
        md_twice = frontmatter.apply_banner(md_once, md_rel, "저자 --> 주입")
        self.assertEqual(md_once, md_twice)
        self.assertTrue(md_once.startswith("---\ntitle: demo\n---\n"))
        self.assertEqual(md_once.count("-->"), 1)  # 배너 닫기 태그 1개만 존재 (EC-12)


# =============================================================================
# 4. Differential Testing (DT-01 ~ DT-04)
# =============================================================================


class DifferentialTests(unittest.TestCase):
    """[고급 4] 중복 진입점·구현체 간 동등성 차분 테스트."""

    def test_dt01_validate_cli_vs_script_parity_including_empty_expected_crash(self) -> None:
        scenarios = [
            ("정상", 'print("ok")\n', "ok", []),
            ("빈기대값크래시", "1 / 0\n", "", []),  # EC-25 핵심 회귀!
            ("출력불일치", 'print("wrong")\n', "right", []),
            ("케이스불일치", 'print(input().strip())\n', "", [{"input": "a\n", "output": "b"}]),
        ]
        for label, code, expected, cases in scenarios:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _write_sample_book(
                    root,
                    book_name="차분-도서",
                    items=[{
                        "section_dir": "01_기초",
                        "section_title": "1장",
                        "num": "01",
                        "title": label,
                        "concept": "차분 테스트 항목입니다.",
                        "target_code": code,
                        "expected_output": expected,
                        "cases": cases,
                    }],
                )
                p_hc = subprocess.run(
                    [sys.executable, "-B", str(SCRIPTS_DIR / "hc"), "--root", str(root), "validate", "--run"],
                    capture_output=True,
                    text=True,
                )
                p_val = subprocess.run(
                    [sys.executable, "-B", str(SCRIPTS_DIR / "validate_content_data.py"), "--root", str(root), "--run"],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(p_hc.returncode, p_val.returncode, f"DT-01 mismatch on {label}")
                expected_rc = 0 if label == "정상" else 1
                self.assertEqual(p_hc.returncode, expected_rc, f"Unexpected rc on {label}: {p_hc.stdout}")

    def test_dt02_generate_entrypoints_sha256_tree_parity(self) -> None:
        snapshots: list[dict[str, str]] = []
        commands = [
            [str(SCRIPTS_DIR / "hc"), "generate", "--all", "--no-doctree"],
            [str(SCRIPTS_DIR / "generate.py")],
            [str(SCRIPTS_DIR / "generate_all.py")],
        ]
        for cmd in commands:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _write_sample_book(root)
                proc = subprocess.run(
                    [sys.executable, "-B", cmd[0], "--root", str(root), *cmd[1:]],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
                snapshots.append(_snapshot_tree_hashes(root / "practice"))
        self.assertEqual(snapshots[0], snapshots[1])
        self.assertEqual(snapshots[1], snapshots[2])

    def test_dt03_edit_distance_pure_python_vs_exact_oracle_long_strings(self) -> None:
        # EC-28: 4,000자 이상에서도 비대칭 절단 없이 정확한 거리 계산
        prefix = "a" * 4500
        s1 = prefix + "xyz"
        s2 = prefix + "xQz"
        with patch.object(metrics_text, "_RAPIDFUZZ_LEVENSHTEIN", None):
            dist_py = metrics_text.edit_distance(s1, s2)
        self.assertEqual(dist_py, 1)
        if metrics_text._RAPIDFUZZ_LEVENSHTEIN is not None:
            self.assertEqual(metrics_text.edit_distance(s1, s2), dist_py)

    def test_dt04_stats_and_ir_loader_parity(self) -> None:
        # 독립 이항분포 합산 오라클 vs binom_test_greater
        n, k, p0 = 12, 10, 0.5
        exact_oracle = sum(math.comb(n, i) * (p0**i) * ((1 - p0) ** (n - i)) for i in range(k, n + 1))
        self.assertAlmostEqual(stats.binom_test_greater(k, n, p0), exact_oracle, places=10)

        # .txt IR vs .py 모듈 로더 결과 동등성
        with tempfile.TemporaryDirectory() as tmp:
            r_txt = Path(tmp) / "t"
            r_py = Path(tmp) / "p"
            _write_sample_book(r_txt, as_py=False)
            _write_sample_book(r_py, as_py=True)
            item_txt = catalog.discover_books(Layout(r_txt))[0].load().items[0]
            item_py = catalog.discover_books(Layout(r_py))[0].load().items[0]
            self.assertEqual(item_txt.title, item_py.title)
            self.assertEqual(item_txt.target_code, item_py.target_code)
            self.assertEqual(item_txt.expected_output, item_py.expected_output)


# =============================================================================
# 5. Combinatorial Pairwise Testing (PW-01 ~ PW-04)
# =============================================================================


def _generate_pairwise(factors: list[list[object]]) -> list[tuple[object, ...]]:
    """순수 stdlib 탐욕적 2-way 페어와이즈 커버링 배열 생성기."""
    uncovered: set[tuple[int, int, object, object]] = set()
    for i in range(len(factors)):
        for j in range(i + 1, len(factors)):
            for vi in factors[i]:
                for vj in factors[j]:
                    uncovered.add((i, j, vi, vj))

    all_combos = list(itertools.product(*factors))
    chosen: list[tuple[object, ...]] = []
    while uncovered:
        best_combo = max(
            all_combos,
            key=lambda c: sum(1 for i in range(len(c)) for j in range(i + 1, len(c)) if (i, j, c[i], c[j]) in uncovered),
        )
        chosen.append(best_combo)
        for i in range(len(best_combo)):
            for j in range(i + 1, len(best_combo)):
                uncovered.discard((i, j, best_combo[i], best_combo[j]))
    return chosen


class PairwiseTests(unittest.TestCase):
    """[고급 5] 2-way 쌍대 조합 테스트."""

    def test_pw01_frontmatter_2way_matrix(self) -> None:
        combos = _generate_pairwise([
            [".py", ".md"],
            [False, True],
            ["\n", "\r\n"],
            ["none", "shebang", "pep263", "yaml"],
            ["단순 도서", "줄바꿈\n도서", "주석종료 --> 테스트"],
        ])
        for ext, has_bom, nl, header, citation in combos:
            prefix = "\ufeff" if has_bom else ""
            if ext == ".py" and header == "shebang":
                body = f"#!/usr/bin/env python3{nl}print(1){nl}"
            elif ext == ".py" and header == "pep263":
                body = f"# -*- coding: utf-8 -*-{nl}print(1){nl}"
            elif ext == ".md" and header == "yaml":
                body = f"---{nl}title: x{nl}---{nl}# Heading{nl}"
            else:
                body = f"print(1){nl}" if ext == ".py" else f"# Heading{nl}"
            rel_path = PurePosixPath(f"b/f{ext}")
            out1 = frontmatter.apply_banner(prefix + body, rel_path, str(citation))
            out2 = frontmatter.apply_banner(out1, rel_path, str(citation))
            self.assertEqual(out1, out2)
            if ext == ".md":
                self.assertEqual(out1.count("-->"), 1)

    def test_pw02_cli_generate_flags_and_env_2way_matrix(self) -> None:
        combos = _generate_pairwise([
            [False, True],  # force
            [False, True],  # learner_edit
            ["", "1"],      # NO_COLOR
            ["ascii-book", "한글 도서 공백"],
        ])
        for force, learner_edit, no_color, book_name in combos:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _write_sample_book(root, book_name=str(book_name))
                env = os.environ.copy()
                if no_color:
                    env["NO_COLOR"] = str(no_color)
                base_cmd = [sys.executable, "-B", str(SCRIPTS_DIR / "hc"), "--root", str(root), "generate", "--all", "--no-doctree"]
                p1 = subprocess.run(base_cmd, capture_output=True, text=True, env=env)
                self.assertEqual(p1.returncode, 0, p1.stderr)
                main_py = root / "practice" / str(book_name) / "01_기초" / "01_덧셈_함수" / "main.py"
                if learner_edit:
                    main_py.write_text("# EDITED\n", encoding="utf-8")
                cmd2 = [*base_cmd, "--force"] if force else base_cmd
                p2 = subprocess.run(cmd2, capture_output=True, text=True, env=env)
                self.assertEqual(p2.returncode, 0, p2.stderr)
                if learner_edit and not force:
                    self.assertIn("# EDITED", main_py.read_text(encoding="utf-8"))

    def test_pw03_schema_validate_2way_matrix(self) -> None:
        combos = _generate_pairwise([
            ["python", "sql"],
            [False, True],  # has_cases
            [False, True],  # has_extra_files
            [True, False],  # valid_code
        ])
        for lang, has_cases, has_extra, valid_code in combos:
            if lang == "python":
                code = "print(1)\n" if valid_code else "def broken(:\n"
            else:
                code = "SELECT 1;" if valid_code else ""
            raw = {
                "section_dir": "01_ch",
                "section_title": "1장",
                "num": "01",
                "title": "예제",
                "lang": lang,
                "concept": "충분히 긴 설명 텍스트입니다.",
                "target_code": code,
                "cases": [{"input": "1\n", "output": "1"}] if has_cases else [],
                "extra_files": {"data.txt": "123"} if has_extra else {},
            }
            rep = schema.ValidationReport()
            schema.validate_items([raw], "test.txt", rep)
            self.assertEqual(rep.ok, bool(valid_code))

    def test_pw04_vlm_cli_parser_2way_matrix(self) -> None:
        parser = cli.build_parser()
        combos = _generate_pairwise([
            ["A", "B", "only", "none"],
            ["gemini", "vllm"],
            [(1, 3), (2, 2)],
            [False, True],
        ])
        for method, provider, (start_p, end_p), no_sc in combos:
            argv = ["vlm", "book", "--method", str(method), "--provider", str(provider), "--start", str(start_p), "--end", str(end_p)]
            if no_sc:
                argv.append("--no-self-correct")
            parsed = parser.parse_args(argv)
            self.assertEqual(parsed.method, method)
            self.assertEqual(parsed.provider, provider)
            self.assertEqual(parsed.no_self_correct, no_sc)


# =============================================================================
# 6. Fault-Injection / Signal Chaos + Phase 1A Critical/High Regressions
# =============================================================================


class _ChaosVlmHandler(http.server.BaseHTTPRequestHandler):
    """VLM HTTP 장애 시나리오를 반환하는 로컬 루프백 테스트 서버."""

    mode = "html"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(length)
        if self.mode == "429_http_date":
            future = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(seconds=3)
            self.send_response(429)
            self.send_header("Retry-After", future.strftime("%a, %d %b %Y %H:%M:%S GMT"))
            self.end_headers()
            self.wfile.write(b'{"error":"rate_limited"}')
        elif self.mode == "429_huge":
            self.send_response(429)
            self.send_header("Retry-After", "999999")
            self.end_headers()
            self.wfile.write(b'{"error":"rate_limited"}')
        elif self.mode == "html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html>502 Bad Gateway</html>")
        elif self.mode == "null_content":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"candidates":[{"content":null,"finishReason":"STOP"}]}')
        elif self.mode == "empty_choices":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"choices":[]}')


class FaultAndSignalChaosTests(unittest.TestCase):
    """[고급 6] 장애 주입(ENOSPC/EACCES/SIGPIPE/SIGINT/HTTP Chaos) + Phase 1A Critical/High 회귀."""

    def test_fi01_enospc_atomic_write_preserves_original_and_zero_tmp_leaks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "data.txt"
            target.write_text("ORIGINAL_CONTENT\n", encoding="utf-8")
            with patch("os.fsync", side_effect=OSError(errno.ENOSPC, "No space left on device")):
                with self.assertRaises(OSError):
                    atomic.atomic_write_text(target, "NEW_CORRUPT_CONTENT\n")
            self.assertEqual(target.read_text(encoding="utf-8"), "ORIGINAL_CONTENT\n")
            self.assertEqual(list(Path(tmp).glob(".*.tmp.*")), [])

    def test_fi02_eacces_broken_symlinks_and_binary_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            _write_sample_book(root)
            book = catalog.discover_books(layout)[0]
            generator.generate_book(book, book.load().items, root=root)

            # 비UTF-8 + NUL 바이트 파일
            bad_json = root / "bad.json"
            bad_json.write_bytes(b"\xff\xfe\x00not-json")
            self.assertFalse(atomic.valid_json_file(bad_json))

            bad_py = book.practice_dir / "01_기초" / "01_덧셈_함수" / "corrupt.py"
            bad_py.write_bytes(b"\x80\xff# binary\n")
            broken_sym = book.practice_dir / "01_기초" / "01_덧셈_함수" / "broken.py"
            broken_sym.symlink_to(root / "does_not_exist.py")

            fm_res = frontmatter.apply_all_detailed(layout)
            self.assertGreaterEqual(len(fm_res.warnings), 1)
            self.assertEqual(bad_py.read_bytes(), b"\x80\xff# binary\n")

            _, refs = extlibs.write_index(layout)
            self.assertIsInstance(refs, dict)

            results = audit.audit_all(layout, run_tests=False)
            self.assertIsInstance(results, list)

            # 읽기 권한 제거 (0o000) 테스트
            no_read = book.practice_dir / "01_기초" / "01_덧셈_함수" / "secret.md"
            no_read.write_text("# secret\n", encoding="utf-8")
            no_read.chmod(0o000)
            try:
                fm_res2 = frontmatter.apply_all_detailed(layout)
                self.assertGreaterEqual(len(fm_res2.warnings), 2)
            finally:
                no_read.chmod(0o644)

    def test_fi03_sigpipe_zero_stderr_and_sigint_not_swallowed(self) -> None:
        # SIGPIPE: 하류 파이프 조기 종료 시 0B stderr
        with subprocess.Popen(
            [sys.executable, "-B", str(SCRIPTS_DIR / "hc"), "help"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as proc:
            assert proc.stdout is not None and proc.stderr is not None
            first_line = proc.stdout.readline()
            proc.stdout.close()
            stderr_data = proc.stderr.read()
            proc.stderr.close()
            proc.wait(timeout=5)
        self.assertTrue(len(first_line) > 0)
        self.assertEqual(stderr_data, b"")

        # EC-05: courseware_audit_20 import 시 임시 디렉토리 생성 부작용 0건
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env["TMPDIR"] = tmp
            before = set(os.listdir(tmp))
            imp = subprocess.run(
                [sys.executable, "-B", "-c", f"import sys; sys.path.insert(0, {str(SCRIPTS_DIR)!r}); import handcrafted.courseware_audit_20"],
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(imp.returncode, 0, imp.stderr)
            self.assertEqual(set(os.listdir(tmp)), before)

        # EC-05: KeyboardInterrupt는 절대 삼키지 않고 전파되어야 함
        with patch("subprocess.run", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                courseware_audit.verify_code_isolated("print(1)")

    def test_fi04_vlm_http_chaos_and_url_scheme_guard(self) -> None:
        # file:// 스킴 차단 (Bandit B310 / CWE-918)
        with self.assertRaises(vlm.VlmPreconditionError):
            vlm._post("file:///etc/passwd", {}, {}, timeout=1.0, retries=0)
        with self.assertRaises(vlm.VlmPreconditionError):
            vlm._get("file:///etc/passwd", {}, timeout=1.0)

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ChaosVlmHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{port}/v1"
        try:
            sleeps: list[float] = []
            with patch("time.sleep", side_effect=lambda sec: sleeps.append(sec)):
                _ChaosVlmHandler.mode = "429_http_date"
                with self.assertRaises(vlm.VlmTransientError):
                    vlm._post(f"{base_url}/chat/completions", {}, {}, timeout=2.0, retries=1)
                self.assertEqual(len(sleeps), 1)
                self.assertLessEqual(sleeps[0], vlm.MAX_RETRY_DELAY)

                sleeps.clear()
                _ChaosVlmHandler.mode = "429_huge"
                with self.assertRaises(vlm.VlmTransientError):
                    vlm._post(f"{base_url}/chat/completions", {}, {}, timeout=2.0, retries=1)
                self.assertEqual(len(sleeps), 1)
                self.assertLessEqual(sleeps[0], vlm.MAX_RETRY_DELAY)

                _ChaosVlmHandler.mode = "html"
                with self.assertRaises(vlm.VlmTransientError):
                    vlm._post(f"{base_url}/chat/completions", {}, {}, timeout=2.0, retries=0)

                _ChaosVlmHandler.mode = "empty_choices"
                with self.assertRaises(vlm.VlmTransientError):
                    vlm._vllm_chat(base_url, "stub", [{"type": "text", "text": "hi"}], timeout=2.0, temperature=0.0)

                _ChaosVlmHandler.mode = "null_content"
                with (
                    patch.object(vlm, "GEMINI_BASE", f"http://127.0.0.1:{port}"),
                    patch.object(vlm, "gemini_key", return_value="fake-key"),
                ):
                    with self.assertRaises(vlm.VlmTransientError):
                        vlm._gemini_generate("stub", [{"text": "hi"}], timeout=2.0, temperature=0.0)
        finally:
            server.shutdown()
            server.server_close()

    def test_phase1a_critical_and_high_regressions(self) -> None:
        # EC-01: check_environment 코드 인젝션 원천 차단 + PEP 508 scikit-learn 매핑
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pwn_canary = root / "PWNED"
            evil_req = f"os; import pathlib; pathlib.Path({str(pwn_canary)!r}).write_text('x')"
            book = catalog.Book(
                rel=PurePosixPath("sec"),
                title="보안",
                author="저자",
                publisher="출판사",
                data_dir=root / "content_data" / "sec",
                contents_dir=root / "contents" / "sec",
                practice_dir=root / "practice" / "sec",
                requires=[evil_req],
            )
            missing = book.check_environment(Layout(root))
            self.assertFalse(pwn_canary.exists())
            self.assertEqual(missing, [evil_req])

        # EC-03: 다중 항목 ITEMS 보존 & 학습자 main.py 보존
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            mod_path = _write_sample_book(
                root,
                items=[
                    {
                        "section_dir": "01_ch",
                        "section_title": "1장",
                        "num": "01",
                        "title": "첫째",
                        "concept": "첫째 항목 설명입니다.",
                        "target_code": "print(1)\n",
                        "expected_output": "1",
                    },
                    {
                        "section_dir": "01_ch",
                        "section_title": "1장",
                        "num": "02",
                        "title": "둘째",
                        "concept": "둘째 항목 설명입니다.",
                        "target_code": "print(2)\n",
                        "expected_output": "2",
                    },
                ],
                as_py=True,
            )
            book = catalog.discover_books(layout)[0]
            raw_list = courseware_audit.fast_load_items_dict(mod_path)
            records = [courseware_audit.UnitRecord(book, book.rel.name, mod_path, 10, i, raw) for i, raw in enumerate(raw_list, 1)]
            learner_main = book.practice_dir / "01_ch" / "01_첫째" / "main.py"
            learner_main.parent.mkdir(parents=True, exist_ok=True)
            learner_main.write_text("# MY_WORK\n", encoding="utf-8")
            courseware_audit.flush_module_records(mod_path, records, dirty_records=[records[0]])
            reloaded = courseware_audit.fast_load_items_dict(mod_path)
            self.assertEqual(len(reloaded), 2)
            self.assertIn("# MY_WORK", learner_main.read_text(encoding="utf-8"))

        # EC-04: structurer 기본 exec_capture=False 및 경로 순회 section_dir 차단
        with self.assertRaises(ValueError):
            structurer._validate_section_dir("../evil")

        # EC-06 & EC-07 & EC-19: HTML rowspan OOM 차단, Hungarian NaN 가드, 깊은 재귀 가드
        huge_html = '<table><tr><td rowspan="999999">x</td></tr></table>'
        parsed_tbl = metrics_table._parse_html_table(huge_html)
        self.assertLessEqual(len(parsed_tbl.grid), metrics_table.MAX_TABLE_SPAN)
        with self.assertRaises(ValueError):
            metrics_table.hungarian_min_cost_match([[float("nan")]])
        self.assertIsInstance(metrics_latex.norm_latex("{" * 2000 + "x" + "}" * 2000), str)
        self.assertIn("ast_match", metrics_code.compute_codebleu("(" * 400 + "1" + ")" * 400, "1"))

        # EC-14: 손상된 도서 __init__.py 격벽 격리
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_sample_book(root, book_name="정상-도서")
            broken_dir = root / "content_data" / "깨진-도서"
            broken_dir.mkdir(parents=True)
            (broken_dir / "__init__.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
            books = catalog.discover_books(Layout(root))
            healthy = [b for b in books if b.rel.name == "정상-도서"]
            broken = [b for b in books if b.rel.name == "깨진-도서"]
            self.assertEqual(len(healthy), 1)
            self.assertEqual(len(broken), 1)
            self.assertTrue(bool(broken[0].meta_error))

        # EC-23 & EC-33 & EC-36 & EC-38 & EC-39
        with self.assertRaises((TypeError, ValueError)):
            stats.ppi_rectified_ci(True, [1.0], [1.0])  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            stats.clopper_pearson(1, 5, alpha=1.0)
        with self.assertRaises(sampling.SamplingError):
            exp_two_stage._load_round_bundle(Layout(REPO_ROOT), "../escape")
        with self.assertRaises(sampling.SamplingError):
            sampling.allocate([], 5)
        self.assertEqual(sampling.allocate([], 0), {})

        # EC-38: R→Python 기본 폴백 빈 리스트 안전성
        r_res = newbook.translate_r_to_python("x <- c(1, 2)")
        ns: dict[str, object] = {}
        exec(r_res.target_code, ns)  # noqa: S102
        self.assertEqual(ns["run_r_equivalent"]([])["count"], 0.0)  # type: ignore[operator,index]

        # EC-24: `hc --root <tmp> run <target> -- --root /tmp/user_arg`
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_sample_book(
                root,
                items=[{
                    "section_dir": "01_cli",
                    "section_title": "1장",
                    "num": "01",
                    "title": "인자출력",
                    "concept": "sys.argv를 그대로 출력합니다.",
                    "target_code": "import sys\nprint('|'.join(sys.argv[1:]))\n",
                    "expected_output": "",
                }],
            )
            layout = Layout(root)
            book = catalog.discover_books(layout)[0]
            items = book.load().items
            generator.generate_book(book, items, root=root)
            main_script = book.practice_dir / "01_cli" / "01_인자출력" / "main.py"
            main_script.write_text(items[0].target_code, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS_DIR / "hc"), "--root", str(root), "run", "테스트-도서/01_cli/01_인자출력", "--", "--root", "/tmp/user_arg"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), "--root|/tmp/user_arg")


# =============================================================================
# 7. Concurrency / TOCTOU Race Testing (CC-01 ~ CC-04)
# =============================================================================


class ConcurrencyAndToctouTests(unittest.TestCase):
    """[고급 7] 다중 프로세스 동시성 경합 및 심링크 TOCTOU 방어 테스트."""

    def test_cc01_concurrent_sync_and_generate_multiprocess(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_sample_book(root)
            workers = [
                f"import sys; from handcrafted import cli; sys.exit(cli.main(['--root', {str(root)!r}, 'sync', '--no-doctree', '--no-tests']))\n",
                f"import sys; from handcrafted import cli; sys.exit(cli.main(['--root', {str(root)!r}, 'generate', '--all', '--no-doctree']))\n",
            ]
            results = _run_synchronized_subprocesses(workers)
            self.assertEqual([rc for rc, _, _ in results], [0, 0], results)
            self.assertEqual(list((root / "practice").rglob(".*.tmp.*")), [])

    def test_cc02_concurrent_generate_force_and_reset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_sample_book(root)
            self.assertEqual(cli.main(["--root", str(root), "generate", "--all", "--no-doctree"]), 0)
            _seed_skeleton(root / "practice" / "테스트-도서" / "01_기초" / "01_덧셈_함수")
            workers = [
                f"import sys; from handcrafted import cli; sys.exit(cli.main(['--root', {str(root)!r}, 'generate', '--all', '--no-doctree', '--force']))\n",
                f"import sys; from handcrafted import cli; sys.exit(cli.main(['--root', {str(root)!r}, 'reset', '테스트-도서/01_기초/01_덧셈_함수']))\n",
            ]
            results = _run_synchronized_subprocesses(workers)
            self.assertEqual([rc for rc, _, _ in results], [0, 0], results)
            main_py = root / "practice" / "테스트-도서" / "01_기초" / "01_덧셈_함수" / "main.py"
            self.assertEqual(stat.S_IMODE(main_py.stat().st_mode), 0o644)

    def test_cc03_concurrent_manifest_updates_and_active_tmp_protection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "ocr"
            out_dir.mkdir()
            workers = [
                (
                    "from pathlib import Path\n"
                    "from handcrafted import vlm_pipeline\n"
                    f"record = {{'page': {pno}, 'page_passed': True, 'visual_consulted': {pno % 2 == 0!r}, "
                    "'escalated_to_stage1': False, 'visual_consult_log': [], 'escalation_log': []}\n"
                    f"vlm_pipeline._save_visual_consult_manifest(Path({str(out_dir)!r}), 'book/test.pdf', [record])\n"
                )
                for pno in range(1, 5)
            ]
            results = _run_synchronized_subprocesses(workers)
            self.assertEqual([rc for rc, _, _ in results], [0, 0, 0, 0], results)
            manifest = json.loads((out_dir / vlm_pipeline.MANIFEST_NAME).read_text(encoding="utf-8"))
            self.assertEqual([entry["page"] for entry in manifest["pages"]], [1, 2, 3, 4])

            # EC-08: 현재 실행 중인 PID 임시 파일은 보호, 죽은 PID 임시 파일은 정리
            active_tmp = out_dir / f".live.json.tmp.{os.getpid()}.1"
            dead_tmp = out_dir / ".dead.json.tmp.999999.1"
            active_tmp.write_text("in-flight", encoding="utf-8")
            dead_tmp.write_text("orphan", encoding="utf-8")
            removed = atomic.cleanup_stale_temps(out_dir, max_age_seconds=600.0)
            self.assertEqual(removed, 1)
            self.assertTrue(active_tmp.exists())
            self.assertFalse(dead_tmp.exists())

    def test_cc04_symlink_toctou_rejected_in_reset_and_frontmatter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            _write_sample_book(root)
            book = catalog.discover_books(layout)[0]
            generator.generate_book(book, book.load().items, root=root)
            outside = root / "canary.txt"
            outside.write_text("CANARY_INTACT", encoding="utf-8")

            item_dir = book.practice_dir / "01_기초" / "01_덧셈_함수"
            _seed_skeleton(item_dir)
            evil_skel = item_dir / ".skeleton" / "evil.py"
            evil_skel.symlink_to(outside)
            self.assertEqual(runner.reset(layout, str(item_dir.relative_to(layout.practice))), 1)
            self.assertEqual(outside.read_text(encoding="utf-8"), "CANARY_INTACT")

            evil_skel.unlink()
            main_py = item_dir / "main.py"
            main_py.unlink()
            main_py.symlink_to(outside)
            frontmatter.apply_all(layout)
            self.assertEqual(outside.read_text(encoding="utf-8"), "CANARY_INTACT")
            self.assertEqual(runner.reset(layout, str(item_dir.relative_to(layout.practice))), 1)
            self.assertEqual(outside.read_text(encoding="utf-8"), "CANARY_INTACT")


# =============================================================================
# 8. Automated Architectural Fitness Functions (Code Complete 2 + Neal Ford)
# =============================================================================


def _max_real_nesting(node: ast.AST, depth: int = 0) -> int:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return depth
    if isinstance(node, ast.If):
        best = depth + 1
        for stmt in node.body:
            best = max(best, _max_real_nesting(stmt, depth + 1))
        orelse = node.orelse
        while len(orelse) == 1 and isinstance(orelse[0], ast.If):
            elif_node = orelse[0]
            for stmt in elif_node.body:
                best = max(best, _max_real_nesting(stmt, depth + 1))
            orelse = elif_node.orelse
        for stmt in orelse:
            best = max(best, _max_real_nesting(stmt, depth + 1))
        return best
    if isinstance(node, (ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.Match)):
        best = depth + 1
        for sub in ast.iter_child_nodes(node):
            best = max(best, _max_real_nesting(sub, depth + 1))
        return best
    best = depth
    for sub in ast.iter_child_nodes(node):
        best = max(best, _max_real_nesting(sub, depth))
    return best


def _tarjan_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    index_counter = [0]
    stack: list[str] = []
    index: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    cycles: list[list[str]] = []

    def strongconnect(vertex: str) -> None:
        index[vertex] = lowlink[vertex] = index_counter[0]
        index_counter[0] += 1
        stack.append(vertex)
        on_stack.add(vertex)
        for neighbor in graph.get(vertex, ()):
            if neighbor not in index:
                strongconnect(neighbor)
                lowlink[vertex] = min(lowlink[vertex], lowlink[neighbor])
            elif neighbor in on_stack:
                lowlink[vertex] = min(lowlink[vertex], index[neighbor])
        if lowlink[vertex] == index[vertex]:
            comp: list[str] = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                comp.append(member)
                if member == vertex:
                    break
            if len(comp) > 1:
                cycles.append(comp)

    for node in list(graph):
        if node not in index:
            strongconnect(node)
    return cycles


_FITNESS_REFACTORED_PACKAGES = ("domain", "adapters", "services", "metrics", "statistics", "exercises", "courseware_audit", "cli")
_FITNESS_REFACTORED_MODULES = (
    "atomic.py",
    "audit.py",
    "benchmark.py",
    "catalog.py",
    "context_exercises.py",
    "courseware_audit_20.py",
    "docs.py",
    "doctree_bridge.py",
    "evaluate.py",
    "exp_two_stage.py",
    "extlibs.py",
    "frontmatter.py",
    "generator.py",
    "ingest.py",
    "masters.py",
    "newbook.py",
    "paths.py",
    "render.py",
    "runner.py",
    "sampling.py",
    "schema.py",
    "stats.py",
    "structurer.py",
    "two_stage_vlm.py",
    "verify_rules.py",
    "vlm.py",
    "vlm_pipeline.py",
    "vlm_prompts.py",
)


def _mccabe_cc(func_node: ast.AST) -> int:
    """AST 기반 McCabe 순환 복잡도(FF-03)를 산출한다."""
    complexity = 1
    for child in ast.walk(func_node):
        if child is func_node:
            continue
        if isinstance(child, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.With, ast.AsyncWith)):
            complexity += 1
        elif isinstance(child, ast.BoolOp):
            complexity += max(0, len(child.values) - 1)
        elif isinstance(child, ast.comprehension):
            complexity += 1 + len(child.ifs)
    return complexity


class ArchitecturalFitnessTests(unittest.TestCase):
    """[아키텍처 피트니스] 함수 ≤65줄 · 파라미터 ≤7개 · 중첩 ≤3단 · CC ≤12 · Ce ≤12 · Py3.9 · 순환/경계 0건."""

    def test_refactored_modules_meet_code_complete_limits(self) -> None:
        hc_dir = SCRIPTS_DIR / "handcrafted"
        target_files: list[Path] = [hc_dir / name for name in _FITNESS_REFACTORED_MODULES]
        for pkg in _FITNESS_REFACTORED_PACKAGES:
            target_files.extend(sorted((hc_dir / pkg).rglob("*.py")))
        target_files.extend([
            SCRIPTS_DIR / "hc",
            SCRIPTS_DIR / "generate.py",
            SCRIPTS_DIR / "generate_all.py",
            SCRIPTS_DIR / "validate_content_data.py",
            SCRIPTS_DIR / "apply_file_frontmatter.py",
            SCRIPTS_DIR / "audit_and_verify_all.py",
            SCRIPTS_DIR / "generate_external_libs_index.py",
            SCRIPTS_DIR / "help.py",
            SCRIPTS_DIR / "locate.py",
            SCRIPTS_DIR / "new_content.py",
            SCRIPTS_DIR / "ocr.py",
            SCRIPTS_DIR / "reset.py",
            SCRIPTS_DIR / "run.py",
            SCRIPTS_DIR / "snippets.py",
            SCRIPTS_DIR / "sync_all.py",
            SCRIPTS_DIR / "test.py",
        ])

        violations: list[str] = []
        for file_path in target_files:
            tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                length = (node.end_lineno or node.lineno) - node.lineno + 1
                args = list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs)
                if args and args[0].arg in ("self", "cls"):
                    args = args[1:]
                param_count = len(args) + (1 if node.args.vararg else 0) + (1 if node.args.kwarg else 0)
                nesting = max((_max_real_nesting(stmt, 0) for stmt in node.body), default=0)
                rel = file_path.relative_to(REPO_ROOT)
                if length > 65:
                    violations.append(f"LEN({length}>65): {rel}:{node.lineno} {node.name}")
                if param_count > 7:
                    violations.append(f"PARAMS({param_count}>7): {rel}:{node.lineno} {node.name}")
                if nesting > 3:
                    violations.append(f"NEST({nesting}>3): {rel}:{node.lineno} {node.name}")
        self.assertEqual(violations, [], "\n".join(violations))

    def test_refactored_packages_meet_cc_fanout_py39_and_boundary_fitness(self) -> None:
        """FF-03(CC≤12), FF-06(Ce≤12), FF-07(Py3.9 호환), ACL/캡슐화 경계를 전수 검증한다."""
        hc_dir = SCRIPTS_DIR / "handcrafted"
        pkg_files: list[Path] = []
        for pkg in _FITNESS_REFACTORED_PACKAGES:
            pkg_files.extend(sorted((hc_dir / pkg).rglob("*.py")))
        pkg_files.extend([
            hc_dir / "frontmatter.py",
            hc_dir / "runner.py",
            hc_dir / "benchmark.py",
            hc_dir / "stats.py",
            hc_dir / "context_exercises.py",
            hc_dir / "courseware_audit_20.py",
            hc_dir / "doctree_bridge.py",
        ])

        violations: list[str] = []
        for file_path in pkg_files:
            rel = file_path.relative_to(REPO_ROOT)
            tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
            internal_targets: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    cc = _mccabe_cc(node)
                    if cc > 12:
                        violations.append(f"CC({cc}>12): {rel}:{node.lineno} {node.name}")
                elif isinstance(node, ast.Call):
                    func_name = node.func.id if isinstance(node.func, ast.Name) else (
                        node.func.attr if isinstance(node.func, ast.Attribute) else ""
                    )
                    if func_name == "dataclass" and any(kw.arg == "slots" for kw in node.keywords):
                        violations.append(f"PY39_SLOTS: {rel}:{node.lineno}")
                    if func_name == "zip" and any(kw.arg == "strict" for kw in node.keywords):
                        violations.append(f"PY39_ZIP_STRICT: {rel}:{node.lineno}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if node.module.startswith("handcrafted."):
                        internal_targets.add(node.module)
                    if "adapters" not in file_path.parts and (
                        node.module == "doctree" or node.module.startswith("doctree.")
                    ):
                        violations.append(f"DIRECT_DOCTREE: {rel}:{node.lineno} {node.module}")
                    if ("adapters" in file_path.parts or file_path.name == "doctree_bridge.py") and (
                        "cli" in node.module.split(".")
                    ):
                        violations.append(f"ADAPTER_TO_CLI: {rel}:{node.lineno} {node.module}")
                    if any(part in ("metrics", "statistics") for part in file_path.parts) and (
                        node.module.startswith(("handcrafted.metrics.", "handcrafted.statistics."))
                    ):
                        for alias in node.names:
                            if alias.name.startswith("_"):
                                violations.append(f"PRIVATE_CROSS_IMPORT: {rel}:{node.lineno} {node.module}.{alias.name}")
            if len(internal_targets) > 12:
                violations.append(f"CE({len(internal_targets)}>12): {rel}")
        self.assertEqual(violations, [], "\n".join(violations))

    def test_zero_runtime_circular_imports_across_handcrafted(self) -> None:
        hc_dir = SCRIPTS_DIR / "handcrafted"
        mod_files: dict[str, Path] = {}
        for path in sorted(hc_dir.rglob("*.py")):
            parts = list(path.relative_to(SCRIPTS_DIR).with_suffix("").parts)
            if parts[-1] == "__init__":
                parts = parts[:-1]
            mod_files[".".join(parts)] = path

        graph: dict[str, set[str]] = defaultdict(set)
        for mod_name, path in mod_files.items():
            graph.setdefault(mod_name, set())
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in tree.body:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name in mod_files and alias.name != mod_name:
                            graph[mod_name].add(alias.name)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if node.module in mod_files and node.module != mod_name:
                        graph[mod_name].add(node.module)
                    for alias in node.names:
                        sub = f"{node.module}.{alias.name}"
                        if sub in mod_files and sub != mod_name:
                            graph[mod_name].add(sub)
        self.assertEqual(_tarjan_cycles(graph), [])

    def test_statistics_and_refactored_slices_pass_ff05_naming(self) -> None:
        """FF-05: 통계 및 리팩터링 패키지에 1글자 파라미터·전역·클래스 필드가 없고 arch-fitness --strict를 통과한다."""
        hc_dir = SCRIPTS_DIR / "handcrafted"
        strict_dirs = [
            hc_dir / "adapters",
            hc_dir / "cli",
            hc_dir / "courseware_audit",
            hc_dir / "domain",
            hc_dir / "exercises",
            hc_dir / "services",
            hc_dir / "statistics",
        ]
        strict_files = [
            *(path for directory in strict_dirs for path in sorted(directory.rglob("*.py"))),
            hc_dir / "stats.py",
            hc_dir / "verify_rules.py",
        ]
        single_letter_violations: list[str] = []
        for file_path in strict_files:
            tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
            rel = file_path.relative_to(REPO_ROOT)
            for stmt in tree.body:
                if isinstance(stmt, ast.Assign):
                    for target in stmt.targets:
                        if isinstance(target, ast.Name) and len(target.id) == 1 and target.id != "_":
                            single_letter_violations.append(f"GLOBAL({target.id}): {rel}:{stmt.lineno}")
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    params = list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs)
                    for param in params:
                        if param.arg not in ("self", "cls", "_") and len(param.arg) == 1:
                            single_letter_violations.append(f"PARAM({param.arg}): {rel}:{node.lineno} {node.name}")
                elif isinstance(node, ast.ClassDef):
                    for body_stmt in node.body:
                        if isinstance(body_stmt, ast.AnnAssign) and isinstance(body_stmt.target, ast.Name):
                            if len(body_stmt.target.id) == 1 and body_stmt.target.id != "_":
                                single_letter_violations.append(
                                    f"FIELD({body_stmt.target.id}): {rel}:{body_stmt.lineno} {node.name}"
                                )
        self.assertEqual(single_letter_violations, [], "\n".join(single_letter_violations))

        arch_fitness_bin = REPO_ROOT.parents[1] / "dev-tools" / "engineering-baselines" / "arch-fitness.py"
        if arch_fitness_bin.is_file():
            proc = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(arch_fitness_bin),
                    "--repo-root",
                    str(SCRIPTS_DIR),
                    "--target-python",
                    "3.9",
                    "--strict",
                    *[str(directory) for directory in strict_dirs],
                    str(hc_dir / "stats.py"),
                    str(hc_dir / "verify_rules.py"),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


# =============================================================================
# 9. Round 1 Defect Regressions (25 Independent Verification Findings)
# =============================================================================


class Round1DefectRegressionTests(unittest.TestCase):
    """독립 검증 보고 결함 25건 전수 회귀 테스트."""

    def test_r1_pass16_preserves_raw_strings_and_ground_truth_expected_output(self) -> None:
        from handcrafted.courseware_audit.corpus import BookCorpusIndex
        from handcrafted.courseware_audit.models import AuditPassContext, UnitRecord
        from handcrafted.courseware_audit.passes import _pass_16_hygiene_and_escapes

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            _write_sample_book(root)
            book = catalog.discover_books(layout)[0]
            raw_item: dict[str, object] = {
                "concept": "정규식 raw 문자열 테스트입니다.",
                "target_code": 'import re\nmsg = "\\s"\nprint(bool(re.match(r"\\d+", "123")))\n',
                "expected_output": "True",
                "test_code": "def test_execution(capsys):\n    pass\n",
            }
            record = UnitRecord(book, book.rel.name, book.data_dir / "sample.txt", 1, 1, raw_item)
            ctx = AuditPassContext(
                corpus=BookCorpusIndex(layout),
                canonical_section_titles={},
                exec_cache={},
                python_for_book=layout.find_python,
            )
            _pass_16_hygiene_and_escapes(record, ctx, 1)
            self.assertIn(r'r"\d+"', str(raw_item["target_code"]))
            self.assertIn(r'"\\s"', str(raw_item["target_code"]))
            self.assertEqual(raw_item["expected_output"], "True")

            # ground-truth expected_output이 비어있지 않을 때 출력이 어긋나면 절대 덮어쓰지 않음
            raw_mismatch: dict[str, object] = {
                "concept": "불일치 보호 테스트",
                "target_code": 'msg = "\\s"\nprint("ACTUAL")\n',
                "expected_output": "GROUND_TRUTH",
            }
            rec_mismatch = UnitRecord(book, book.rel.name, book.data_dir / "sample2.txt", 1, 2, raw_mismatch)
            _pass_16_hygiene_and_escapes(rec_mismatch, ctx, 2)
            self.assertEqual(raw_mismatch["expected_output"], "GROUND_TRUTH")
            self.assertEqual(raw_mismatch["target_code"], 'msg = "\\s"\nprint("ACTUAL")\n')

    def test_r1_atomic_lock_upgrade_mode_preserve_and_streaming_nonempty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # mode=None preserves existing 0o755
            exec_file = root / "script.sh"
            exec_file.write_text("v1\n", encoding="utf-8")
            exec_file.chmod(0o755)
            self.assertTrue(atomic.atomic_write_text(exec_file, "v2\n"))
            self.assertEqual(stat.S_IMODE(exec_file.stat().st_mode), 0o755)

            # valid_nonempty_file handles content beyond 4096 bytes of whitespace
            padded = root / "padded.txt"
            padded.write_bytes(b" " * 4096 + b"real_content")
            self.assertTrue(atomic.valid_nonempty_file(padded))

            # workspace_lock upgrades shared -> exclusive so another process cannot acquire LOCK_SH|LOCK_NB
            lock_file = root / ".test.lock"
            probe_code = (
                "import fcntl, sys\n"
                f"fd = open({str(lock_file)!r}, 'a+')\n"
                "try:\n"
                "    fcntl.flock(fd.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)\n"
                "    sys.exit(0)\n"
                "except BlockingIOError:\n"
                "    sys.exit(42)\n"
            )
            with atomic.workspace_lock(lock_file, shared=True):
                with atomic.workspace_lock(lock_file, shared=False):
                    probe = subprocess.run([sys.executable, "-B", "-c", probe_code], capture_output=True)
                    self.assertEqual(probe.returncode, 42)
                # After inner exclusive block exits, shared lock allows concurrent LOCK_SH
                probe_sh = subprocess.run([sys.executable, "-B", "-c", probe_code], capture_output=True)
                self.assertEqual(probe_sh.returncode, 0)

    def test_r1_runner_symlink_test_guard_reset_dir_collision_hyphen_and_extra_args(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            item_dir = root / "practice" / "book" / "01_ch" / "01_item"
            item_dir.mkdir(parents=True)
            (item_dir / "main.py").write_text("print('ok')\n", encoding="utf-8")

            # CWE-59: symlinked test_main.py outside practice/ must be refused
            outside_canary = root / "OUTSIDE_RAN"
            outside_test = root / "outside_test.py"
            outside_test.write_text(
                f"from pathlib import Path\nPath({str(outside_canary)!r}).write_text('pwn')\n",
                encoding="utf-8",
            )
            (item_dir / "test_main.py").symlink_to(outside_test)
            self.assertEqual(runner._run_single_test(layout, item_dir, None, Path(sys.executable)), 1)
            self.assertFalse(
                runner._run_batch_item_test(
                    layout, item_dir, use_pytest=False, pytest_executable=None, python_executable=Path(sys.executable)
                )
            )
            self.assertFalse(outside_canary.exists())
            (item_dir / "test_main.py").unlink()

            # Hyphen script name + zero __pycache__ creation
            (item_dir / "helper.py").write_text("VAL = 7\n", encoding="utf-8")
            (item_dir / "-V.py").write_text("import helper\nprint(helper.VAL)\n", encoding="utf-8")
            env_backup = os.environ.pop("PYTHONDONTWRITEBYTECODE", None)
            try:
                rc_run = runner.run(layout, "book/01_ch/01_item/-V.py", [])
            finally:
                if env_backup is not None:
                    os.environ["PYTHONDONTWRITEBYTECODE"] = env_backup
            self.assertEqual(rc_run, 0)
            self.assertFalse((item_dir / "__pycache__").exists())

            # extra_args forwarded in runner.test()
            (item_dir / "test_main.py").write_text(
                "def test_a():\n    assert True\n\ndef test_b():\n    assert False\n",
                encoding="utf-8",
            )
            if layout.find_pytest() is not None:
                self.assertEqual(runner.test(layout, "book/01_ch/01_item", extra_args=["-k", "test_a"]), 0)

            # reset() directory collision handled cleanly with rc=1 (no IsADirectoryError crash)
            skel_dir = item_dir / ".skeleton"
            skel_dir.mkdir()
            (skel_dir / "main.py").write_text("print('restored')\n", encoding="utf-8")
            (item_dir / "main.py").unlink()
            (item_dir / "main.py").mkdir()
            self.assertEqual(runner.reset(layout, "book/01_ch/01_item"), 1)

    def test_r1_frontmatter_pep263_line2_and_yaml_comments_lists(self) -> None:
        py_src = "# file comment\n# -*- coding: latin-1 -*-\nprint(1)\n"
        py_out = frontmatter.apply_banner(py_src, PurePosixPath("b/01/main.py"), "cite")
        self.assertEqual(py_out.splitlines()[1], "# -*- coding: latin-1 -*-")
        self.assertEqual(frontmatter.apply_banner(py_out, PurePosixPath("b/01/main.py"), "cite"), py_out)

        for md_src in (
            "---\ntitle: demo\ntags:\n- python\n- ml\n---\n# Body\n",
            "---\n# yaml comment\ntitle: demo\n---\n# Body\n",
            '---\n"제목": 데모\n저자: 홍길동\n---\n# Body\n',
        ):
            md_out = frontmatter.apply_banner(md_src, PurePosixPath("b/README.md"), "cite")
            self.assertTrue(md_out.startswith("---\n"), md_out)
            self.assertEqual(frontmatter.apply_banner(md_out, PurePosixPath("b/README.md"), "cite"), md_out)

    def test_r1_validation_service_and_courseware_audit_hygiene(self) -> None:
        from handcrafted.courseware_audit import corpus as ca_corpus
        from handcrafted.courseware_audit import verifier as ca_verifier
        from handcrafted.courseware_audit import writer as ca_writer
        from handcrafted.services import validation_service

        # Workspace isolation (no CWD file leak), OSError guard, stdout error fallback, empty-output case
        leak_name = "hc_r1_should_not_leak_in_cwd.txt"
        leak_path = Path.cwd() / leak_name
        rc_ok, out_ok = validation_service.run_target_code(
            f'open({leak_name!r}, "w").write("oops")\nprint("ok")\n'
        )
        self.assertEqual((rc_ok, out_ok), (0, "ok"))
        self.assertFalse(leak_path.exists())

        rc_missing, err_missing = validation_service.run_target_code("print(1)", python_executable=Path("/nonexistent/python_xyz"))
        self.assertEqual(rc_missing, -1)
        self.assertTrue(bool(err_missing))

        rc_stdout, err_stdout = validation_service.run_target_code('import sys; print("detail on stdout"); sys.exit(1)')
        self.assertEqual((rc_stdout, err_stdout), (1, "detail on stdout"))

        item_empty_case = schema.Item(
            section_dir="01_ch",
            section_title="1장",
            num="01",
            title="빈출력케이스",
            slug="빈출력케이스",
            concept="빈 출력 케이스 검증",
            target_code='print("UNEXPECTED")\n',
            cases=[("in\n", "")],
            source="test.txt",
        )
        issues = validation_service.verify_item_execution(item_empty_case)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].field, "cases")

        # courseware_audit: mode sync on unchanged content, unreadable OCR page skip, per-book python
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target_f = root / "same.txt"
            target_f.write_text("same content", encoding="utf-8")
            target_f.chmod(0o644)
            self.assertFalse(ca_writer.write_if_changed(target_f, "same content", 0o444))
            self.assertEqual(stat.S_IMODE(target_f.stat().st_mode), 0o444)
            target_f.chmod(0o644)

            ocr_dir = root / "contents" / "book1" / ".ocr" / "book1"
            ocr_dir.mkdir(parents=True)
            unreadable = ocr_dir / "page_0001.md"
            unreadable.write_text("# page 1\n", encoding="utf-8")
            unreadable.chmod(0o000)
            try:
                idx = ca_corpus.BookCorpusIndex(Layout(root))
                self.assertEqual(idx.get_page("book1", 1), None)
            finally:
                unreadable.chmod(0o644)

            clean_env = {"PATH": os.environ.get("PATH", ""), "GEMINI_API_KEY": "SHOULD_NOT_LEAK"}
            with patch.dict(os.environ, clean_env, clear=True):
                iso_res = validation_service.run_isolated_python(
                    "import os; print(os.environ.get('PYTHONDONTWRITEBYTECODE'), os.environ.get('PYTHONUTF8'), os.environ.get('MPLBACKEND'), os.environ.get('GEMINI_API_KEY'))",
                    python_executable=Path(sys.executable),
                )
                vres_env = ca_verifier.verify_code_isolated(
                    "import os; print(os.environ.get('GEMINI_API_KEY', ''))",
                    python_executable=Path(sys.executable),
                )
            self.assertEqual(iso_res.returncode, 0)
            self.assertEqual(iso_res.stdout.strip(), "1 1 Agg None")
            self.assertFalse(vres_env.ok)

    def test_r1_statistics_and_metrics_guards_and_nan_safety(self) -> None:
        with self.assertRaises(ValueError):
            stats.paired_permutation_test([1.0] * 17, n_perms=-1)
        with self.assertRaises(ValueError):
            stats.plan(1000, element_classes=0)
        with self.assertRaises(ValueError):
            stats.sequential_p_and_ci([10, 20], [8], stop_round=2, k_obs=15)
        with self.assertRaises(ValueError):
            stats.finite_population_correction(100.0, 0)
        with self.assertRaises(ValueError):
            stats.wilcoxon_signed_rank([float("nan"), 1.0])
        with self.assertRaises(ValueError):
            stats.paired_permutation_test([float("nan"), 1.0])
        with self.assertRaises(ValueError):
            stats.holm_stepdown({"h1": float("nan")}, alpha=0.05)
        with self.assertRaises(ValueError):
            stats.holm({"h1": float("nan")}, alpha=0.05)
        with self.assertRaises(ValueError):
            stats.normal_quantile(float("nan"))
        with self.assertRaises(ValueError):
            stats._student_t_quantile(float("nan"), 5.0)
        with self.assertRaises(ValueError):
            stats.hierarchical_gatekeeping(seq_p=0.0001, unit_p=float("nan"), stratum_gate_passed=True)

        huge_digits_html = '<table><tr><td rowspan="' + "9" * 5000 + '">x</td></tr></table>'
        parsed = metrics_table._parse_html_table(huge_digits_html)
        self.assertEqual(len(parsed.grid), metrics_table.MAX_TABLE_SPAN)
        self.assertEqual(metrics_document.split_parts("$$x = `a`$$").formulas, ["x = `a`"])
        with self.assertRaises(ValueError):
            metrics_text.hungarian_min_cost_match([[], [1.0]])

    def test_r1_cli_contracts_sigpipe_posix_delimiters_and_packaging(self) -> None:
        # Packaging metadata matches existing scripts
        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertNotIn('"sample"', pyproject_text)

        # SIGPIPE on --help for hc and standalone scripts (rc=0, 0B stderr)
        for script_name in ("hc", "generate.py", "new_content.py", "validate_content_data.py", "ocr.py"):
            with subprocess.Popen(
                [sys.executable, "-B", str(SCRIPTS_DIR / script_name), "--help"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ) as proc:
                assert proc.stdout is not None and proc.stderr is not None
                proc.stdout.close()
                stderr_bytes = proc.stderr.read()
                proc.stderr.close()
                rc = proc.wait(timeout=5)
            self.assertEqual(rc, 0, f"{script_name} --help SIGPIPE rc={rc}, stderr={stderr_bytes!r}")
            self.assertEqual(stderr_bytes, b"", f"{script_name} --help SIGPIPE leaked stderr={stderr_bytes!r}")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # --root "" rejected
            p_empty_root = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS_DIR / "hc"), "--root", "", "books"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(p_empty_root.returncode, 2)

            # POSIX -- on 0-operand commands
            for subcmd in ("books", "frontmatter", "extlibs", "help"):
                p_dash = subprocess.run(
                    [sys.executable, "-B", str(SCRIPTS_DIR / "hc"), "--root", str(root), subcmd, "--"],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(p_dash.returncode, 0, f"{subcmd} -- failed: {p_dash.stderr}")

            # locate --json not-found -> valid JSON [] on stdout + error on stderr
            p_loc = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS_DIR / "hc"), "--root", str(root), "locate", "--json", "nonexistent_xyz"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(p_loc.returncode, 1)
            self.assertEqual(json.loads(p_loc.stdout), [])
            self.assertTrue(bool(p_loc.stderr.strip()))

            # hc new with page but missing line -> rc=2 on stderr
            p_new_bad = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS_DIR / "hc"), "--root", str(root), "new", "mybook", "10"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(p_new_bad.returncode, 2)
            self.assertFalse((root / "content_data" / "mybook").exists())

            # hc doc --list "" -> rc=0
            p_doc_empty = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS_DIR / "hc"), "--root", str(root), "doc", "--list", ""],
                capture_output=True,
                text=True,
            )
            self.assertEqual(p_doc_empty.returncode, 0, p_doc_empty.stderr)

            # new_content.py with hyphenated --title and POSIX `--` forwarding in validate/generate/ocr
            p_nc = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS_DIR / "new_content.py"), "--root", str(root), "mybook", "--title=-intro"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(p_nc.returncode, 0, p_nc.stderr + p_nc.stdout)

            p_val_dash = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS_DIR / "validate_content_data.py"), "--root", str(root), "--", "-book"],
                capture_output=True,
                text=True,
            )
            self.assertNotIn("unrecognized arguments", p_val_dash.stderr)

            p_gen_dash = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS_DIR / "generate.py"), "--root", str(root), "--", "-book"],
                capture_output=True,
                text=True,
            )
            self.assertNotIn("unrecognized arguments", p_gen_dash.stderr)

            (root / "contents").mkdir(parents=True, exist_ok=True)
            p_ocr = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS_DIR / "ocr.py"), "status", "--root", str(root)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(p_ocr.returncode, 0, p_ocr.stderr)

            # Symlink .hc_practice.lock handled cleanly by CLI (rc=2, no traceback)
            (root / "practice").mkdir(parents=True, exist_ok=True)
            (root / "practice" / ".hc_practice.lock").symlink_to(root / "outside.lock")
            p_eloop = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS_DIR / "hc"), "--root", str(root), "sync", "--no-run", "--no-tests", "--no-doctree"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(p_eloop.returncode, 2)
            self.assertNotIn("Traceback", p_eloop.stderr)

            # KeyboardInterrupt inside snippets returns EXIT_INTERRUPTED (130)
            with patch("handcrafted.cli.snippets_cmds.run_snippets_cli", side_effect=KeyboardInterrupt):
                self.assertEqual(cli.main(["--root", str(root), "snippets"]), atomic.EXIT_INTERRUPTED)


# =============================================================================
# 10. Round 2 Defect Regressions (20 Independent Verification Findings)
# =============================================================================


class Round2DefectRegressionTests(unittest.TestCase):
    """Round 2 독립 검증 보고 결함 20건 전수 회귀 테스트."""

    def test_r2_01_pass19_preserves_multi_item_ir_and_flush_guards_truncation(self) -> None:
        from handcrafted.courseware_audit import (
            AuditPass,
            AuditPassContext,
            BookCorpusIndex,
            UnitRecord,
            apply_pass_to_record,
            fast_load_items_dict,
            flush_record_to_disk,
        )
        from handcrafted.courseware_audit import writer as audit_writer

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            mod_path = _write_sample_book(root, book_name="demo-book", as_py=False)
            book = catalog.discover_books(layout)[0]
            two_items = [
                {
                    "section_dir": "01_ch",
                    "section_title": "1장. 기초",
                    "num": "01",
                    "title": "첫 번째 항목",
                    "page": "1",
                    "line": "1",
                    "concept": "충분히 긴 첫 번째 개념 설명 문단입니다.",
                    "target_code": "print(1)\n",
                    "expected_output": "1",
                    "test_code": "def test_a(): assert True\n",
                },
                {
                    "section_dir": "01_ch",
                    "section_title": "1장. 기초",
                    "num": "02",
                    "title": "두 번째 항목",
                    "page": "1",
                    "line": "2",
                    "concept": "충분히 긴 두 번째 개념 설명 문단입니다.",
                    "target_code": "print(2)\n",
                    "expected_output": "2",
                    "test_code": "def test_b(): assert True\n",
                },
            ]
            from handcrafted.loader import format_items_txt

            mod_path.write_text(format_items_txt(two_items), encoding="utf-8")
            rec1 = UnitRecord(book, "demo-book", mod_path, 1, 1, dict(two_items[0]))
            ctx = AuditPassContext(corpus=BookCorpusIndex(layout), canonical_section_titles={}, exec_cache={})
            with patch.object(audit_writer, "_serialize_module_records", wraps=audit_writer._serialize_module_records) as spy_ser:
                changed = apply_pass_to_record(AuditPass.SYNC_README, rec1, ctx)
                self.assertTrue(changed)
                self.assertEqual(spy_ser.call_count, 0)
            self.assertEqual(len(fast_load_items_dict(mod_path)), 2)

            with self.assertRaises(ValueError):
                flush_record_to_disk(rec1, module_records=None)
            self.assertEqual(len(fast_load_items_dict(mod_path)), 2)

    def test_r2_02_nested_books_audit_no_collision_and_corpus_indexed(self) -> None:
        from handcrafted.courseware_audit.corpus import BookCorpusIndex
        from handcrafted.courseware_audit.engine import _load_all_records, _verify_item_count_invariant
        from handcrafted.courseware_audit.writer import sync_book_and_section_indexes
        from handcrafted.loader import format_items_txt

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            for series in ("seriesA", "seriesB"):
                data_dir = root / "content_data" / series / "guide"
                data_dir.mkdir(parents=True, exist_ok=True)
                (data_dir / "_meta.py").write_text(
                    f'META = {{"title": "{series}-guide", "author": "A", "publisher": "P"}}\n', encoding="utf-8"
                )
                item = {
                    "section_dir": "01_ch",
                    "section_title": "1장. 기초",
                    "num": "01",
                    "title": f"{series} 예제",
                    "page": "1",
                    "line": "1",
                    "concept": f"{series} 원문 핵심 문단 설명입니다.",
                    "target_code": "print(1)\n",
                    "expected_output": "1",
                    "test_code": "def test_ok(): assert True\n",
                }
                (data_dir / "guide_001_01.txt").write_text(format_items_txt([item]), encoding="utf-8")
                ocr_dir = root / "contents" / series / "guide" / ".ocr" / "guide"
                ocr_dir.mkdir(parents=True, exist_ok=True)
                (ocr_dir / "page_0001.md").write_text(f"# 1장. {series} 소개\n\n{series} 본문 문장입니다.\n", encoding="utf-8")

            books = catalog.discover_books(layout)
            self.assertEqual(len(books), 2)
            records, records_by_book, _, baseline_counts = _load_all_records(books)
            self.assertEqual(len(records), 2)
            self.assertEqual(set(records_by_book.keys()), {"seriesA/guide", "seriesB/guide"})
            self.assertEqual(_verify_item_count_invariant(records_by_book, baseline_counts, 2), 2)

            corpus = BookCorpusIndex(layout)
            self.assertIsNotNone(corpus.get_page("seriesA/guide", 1))
            self.assertIsNotNone(corpus.get_page("seriesB/guide", 1))
            self.assertIn("seriesA", corpus.get_page("seriesA/guide", 1).raw_text)
            self.assertIn("seriesB", corpus.get_page("seriesB/guide", 1).raw_text)
            self.assertGreater(sync_book_and_section_indexes(books, records_by_book), 0)

    def test_r2_03_04_cli_contracts_dir_and_no_synthetic_namespace(self) -> None:
        from handcrafted.cli.common import classify_cli_error, extract_root_args
        from handcrafted.domain.errors import PreconditionError, TransientError

        # build_parser contracts for sample & snippets & test
        p = cli.build_parser()
        ns_sample = p.parse_args(["sample", "run"])
        self.assertTrue(callable(getattr(ns_sample, "func", None)))
        ns_snip = p.parse_args(["snippets", "--list"])
        self.assertTrue(callable(getattr(ns_snip, "func", None)) and ns_snip.list is True)
        ns_test = p.parse_args(["test", "book/01_ch", "-k", "test_pass"])
        self.assertEqual(ns_test.extra_args, ["-k", "test_pass"])

        # Empty --root rejected consistently before --version across sample/books/snippets
        for subcmd in ("sample", "books", "snippets"):
            with self.assertRaises(SystemExit) as cm:
                with io.StringIO() as err_buf, contextlib.redirect_stderr(err_buf):
                    p.parse_args(["--root", "", subcmd, "--version"])
            self.assertEqual(cm.exception.code, 2)

        # --rounds and --tree handled cleanly in extract_root_args
        self.assertEqual(extract_root_args(["sample", "run", "--rounds", "--root", "/x"]), ([], ["sample", "run", "--rounds", "--root", "/x"]))
        self.assertEqual(extract_root_args(["locate", "--tree", "--root", "/tmp"]), (["--root", "/tmp"], ["locate", "--tree"]))
        self.assertEqual(extract_root_args(["locate", "--tree", "bk", "--root", "/tmp"]), (["--root", "/tmp"], ["locate", "--tree", "bk"]))

        # Polymorphic error classification (no sys.modules string lookup)
        self.assertEqual(classify_cli_error(TransientError("api"))[0], atomic.EXIT_TRANSIENT)
        self.assertEqual(classify_cli_error(PreconditionError("bad"))[0], atomic.EXIT_PRECONDITION)

        # PEP 562 __dir__ on cli exposes all __all__ + cmd_ocr_*
        cli_dir = set(dir(cli))
        self.assertTrue(set(cli.__all__).issubset(cli_dir))
        for ocr_cmd in ("cmd_ocr_extract", "cmd_ocr_search", "cmd_ocr_status", "cmd_ocr_export", "cmd_ocr_toc"):
            self.assertIn(ocr_cmd, cli_dir)
            self.assertTrue(callable(getattr(cli, ocr_cmd)))

        # No synthetic argparse.Namespace in catalog_cmds / sync_cmds / practice_cmds
        for cmd_file in ("catalog_cmds.py", "sync_cmds.py", "practice_cmds.py"):
            src = (SCRIPTS_DIR / "handcrafted" / "cli" / cmd_file).read_text(encoding="utf-8")
            self.assertNotIn("argparse.Namespace(", src)

    def test_r2_05_domain_values_direct_validation_and_deterministic_cwd(self) -> None:
        from handcrafted.domain.values import PackageRequirement, SafePracticePath

        with self.assertRaises(ValueError):
            PackageRequirement(raw_spec="os; import sys", dist_name="", import_name="os; __import__('os').system('id')")
        with self.assertRaises(ValueError):
            PackageRequirement(raw_spec="numpy", dist_name="numpy", import_name="os; exec('1')")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prac = root / "practice"
            nested = prac / "bookA" / "ch1"
            nested.mkdir(parents=True)
            old_cwd = os.getcwd()
            try:
                os.chdir(prac / "bookA")
                with self.assertRaises(FileNotFoundError):
                    SafePracticePath.resolve_within(root, prac, "ch1")
                explicit = SafePracticePath.resolve_within(root, prac, "ch1", cwd=prac / "bookA")
                self.assertEqual(explicit.resolved, nested.resolve())
            finally:
                os.chdir(old_cwd)

    def test_r2_06_doctree_adapter_no_sys_modules_pollution_and_thread_safe(self) -> None:
        import importlib.util
        from concurrent.futures import ThreadPoolExecutor

        from handcrafted.adapters import doctree_adapter

        real_find_spec = importlib.util.find_spec
        saved_bs = sys.modules.pop("doctree.pipeline.book_structurer", None)
        saved_tm = sys.modules.pop("doctree.runtime_env.track_manifest", None)
        saved_iso = doctree_adapter._ISOLATED_STRUCTURER_MODULE
        saved_iso_mod = sys.modules.pop(doctree_adapter._ISOLATED_STRUCTURER_NAME, None)
        doctree_adapter._ISOLATED_STRUCTURER_MODULE = None
        try:
            with patch.object(
                importlib.util,
                "find_spec",
                side_effect=lambda name, *a, **kw: None if name == "yaml" else real_find_spec(name, *a, **kw),
            ):
                with ThreadPoolExecutor(max_workers=4) as pool:
                    mods = list(pool.map(lambda _: doctree_adapter.load_book_structurer(), range(8)))
            self.assertTrue(all(m is mods[0] for m in mods))
            self.assertNotIn("doctree.runtime_env.track_manifest", sys.modules)
            self.assertNotIn("doctree.pipeline.book_structurer", sys.modules)
            self.assertIs(mods[0].load_track_manifest, doctree_adapter._lazy_load_track_manifest)
            with patch.object(
                importlib, "import_module", side_effect=ModuleNotFoundError("No module named 'yaml'")
            ):
                with self.assertRaises(ModuleNotFoundError):
                    mods[0].load_track_manifest(REPO_ROOT)
        finally:
            doctree_adapter._ISOLATED_STRUCTURER_MODULE = saved_iso
            if saved_iso_mod is not None:
                sys.modules[doctree_adapter._ISOLATED_STRUCTURER_NAME] = saved_iso_mod
            else:
                sys.modules.pop(doctree_adapter._ISOLATED_STRUCTURER_NAME, None)
            if saved_bs is not None:
                sys.modules["doctree.pipeline.book_structurer"] = saved_bs
            if saved_tm is not None:
                sys.modules["doctree.runtime_env.track_manifest"] = saved_tm

    def test_r2_08_09_audit_verifier_and_exercises_immutability_and_facades(self) -> None:
        from handcrafted import context_exercises, courseware_audit, courseware_audit_20, exercises
        from handcrafted.courseware_audit.verifier import VerificationResult, exec_verify_cached, verify_code_isolated

        # Runtime SyntaxWarning captured from stderr & VerificationResult cached directly
        res = verify_code_isolated("import warnings; warnings.warn('bad', SyntaxWarning); print('ok')")
        self.assertTrue(res.ok and res.stdout == "ok" and res.has_syntax_warning)
        cache: dict[str, VerificationResult] = {}
        cached = exec_verify_cached("print(7)", cache)
        self.assertIsInstance(cached, VerificationResult)
        self.assertIsInstance(next(iter(cache.values())), VerificationResult)

        # Immutable & hashable ContextualExerciseSpec, ExerciseContext API, __all__ parity
        spec = exercises.ContextualExerciseSpec("tag", "print(1)", "1", "def test_x(): pass", "note", ["p1"])
        self.assertIsInstance(spec.pitfalls, tuple)
        self.assertIsInstance(hash(spec), int)
        ctx_obj = exercises.ExerciseContext("demo", 1, 1, "1장", "표", "혼동 행렬 TP FP", tables=("|a|b|\n|---|---|\n|1|2|",))
        tbl_spec = exercises.synthesize_table_exercise(ctx_obj)
        self.assertIsNotNone(tbl_spec)
        self.assertNotIn("_parse_md_table", exercises.__all__)
        self.assertTrue(set(exercises.__all__).issubset(set(context_exercises.__all__)))
        self.assertTrue(set(courseware_audit.__all__).issubset(set(courseware_audit_20.__all__)))

    def test_r2_10_metrics_imports_cleanly_without_doctree(self) -> None:
        code = (
            "import importlib, sys; "
            f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
            "sys.modules['doctree'] = None; "
            "mods = ('handcrafted.metrics', 'handcrafted.metrics.text', 'handcrafted.metrics.latex', "
            "'handcrafted.metrics.table', 'handcrafted.metrics.code', 'handcrafted.metrics.document', "
            "'handcrafted.metrics.scorer', 'handcrafted.benchmark'); "
            "[importlib.import_module(m) for m in mods]; "
            "print('OK')"
        )
        proc = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "OK")

    def test_r2_11_12_frontmatter_fifo_guard_and_pep263_docstring_preservation(self) -> None:
        # FIFO hang prevention
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prac_book = root / "practice" / "book"
            prac_book.mkdir(parents=True)
            os.mkfifo(prac_book / "hang.py")
            (prac_book / "good.py").write_text("print(1)\n", encoding="utf-8")
            script = (
                f"import sys; sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
                "from pathlib import Path; from handcrafted import frontmatter; from handcrafted.paths import Layout; "
                f"r = frontmatter.apply_all_detailed(Layout(Path({str(root)!r}))); "
                "print(r.scanned, r.updated)"
            )
            proc = subprocess.run([sys.executable, "-B", "-c", script], capture_output=True, text=True, timeout=5)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), "1 1")

        # PEP 263 line-2 cookie inside docstring/multiline string must NOT inject banner inside literal
        rel = PurePosixPath("book", "01", "main.py")
        src_str = 'S = """hello\n# coding: utf-8\nworld"""\n'
        out_str = frontmatter.apply_banner(src_str, rel, "cite")
        ns_orig: dict[str, object] = {}
        ns_out: dict[str, object] = {}
        exec(compile(src_str, "<orig>", "exec"), ns_orig)
        exec(compile(out_str, "<out>", "exec"), ns_out)
        self.assertEqual(ns_orig["S"], ns_out["S"])

        src_doc = '"""Module doc\n# coding: utf-8\nrest of doc\n"""\nprint(1)\n'
        out_doc = frontmatter.apply_banner(src_doc, rel, "cite")
        self.assertEqual(ast.get_docstring(ast.parse(src_doc)), ast.get_docstring(ast.parse(out_doc)))
        self.assertEqual(frontmatter.apply_banner(out_doc, rel, "cite"), out_doc)

    def test_r2_13_runner_reset_atomic_split_phase_and_parent_file_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            item_dir = root / "practice" / "book" / "01_ch" / "01_a"
            skel = item_dir / ".skeleton"
            skel.mkdir(parents=True)
            outside = root / "outside.txt"
            outside.write_text("SECRET\n", encoding="utf-8")
            (skel / "a_user_code.py").write_text("SKELETON_A\n", encoding="utf-8")
            (skel / "z_evil_link.py").symlink_to(outside)
            (item_dir / "a_user_code.py").write_text("MY_UNSAVED_WORK\n", encoding="utf-8")

            rc_sym = runner.reset(layout, "book/01_ch/01_a")
            self.assertEqual(rc_sym, 1)
            self.assertEqual((item_dir / "a_user_code.py").read_text(encoding="utf-8"), "MY_UNSAVED_WORK\n")

            # Regular file blocking nested skeleton parent directory returns rc=1 cleanly (no FileExistsError)
            item2 = root / "practice" / "book" / "01_ch" / "02_b"
            (item2 / ".skeleton" / "sub").mkdir(parents=True)
            (item2 / ".skeleton" / "sub" / "nested.py").write_text("x = 1\n", encoding="utf-8")
            (item2 / "sub").write_text("blocking regular file\n", encoding="utf-8")
            rc_col = runner.reset(layout, "book/01_ch/02_b")
            self.assertEqual(rc_col, 1)
            self.assertEqual((item2 / "sub").read_text(encoding="utf-8"), "blocking regular file\n")

    def test_r2_15_16_18_metrics_statistics_guards_and_facades(self) -> None:
        import ocr
        from handcrafted import benchmark, metrics, stats
        from handcrafted.metrics import code as metrics_code
        from handcrafted.metrics import text as metrics_text
        from handcrafted.statistics import exact_tests, paired_tests, sample_size, sequential, survey_calibration

        # CodeBLEU weight validation
        for bad_w in ((0.5, 0.5), (float("nan"), 0.25, 0.25, 0.25), (-0.1, 0.5, 0.3, 0.3), (0.0, 0.0, 0.0, 0.0)):
            with self.assertRaises(ValueError):
                metrics_code.compute_codebleu("x = 1", "x = 1", weights=bad_w)

        # check_stratum_gate ci/alpha/ci95 honesty
        g_custom = survey_calibration.check_stratum_gate({"b": [True] * 4}, alpha=0.0005)
        self.assertIn("ci", g_custom["strata"]["b"])
        self.assertEqual(g_custom["strata"]["b"]["alpha"], 0.0005)
        self.assertNotIn("ci95", g_custom["strata"]["b"])
        g_95 = survey_calibration.check_stratum_gate({"b": [True] * 4}, alpha=0.05)
        self.assertIn("ci95", g_95["strata"]["b"])

        # All 16 NaN / precondition guards
        nan = float("nan")
        for call in (
            lambda: sequential.lan_demets_alpha_star(nan, 0.05),
            lambda: sequential.lan_demets_alpha_star(0.5, 0.05, spending="INVALID"),
            lambda: sequential.lan_demets_boundaries([10, 20], 0.9, population=5),
            lambda: sequential.lan_demets_boundaries([10, 20], 0.9, population=-10),
            lambda: survey_calibration.korn_graubard_beta_ci(nan, 0.0, 10),
            lambda: survey_calibration.ppi_rectified_ci(nan, (0.8, 0.99), gold_y=[1, 1], gold_f=[1, 1]),
            lambda: survey_calibration.check_stratum_gate({"b": [False] * 3}, min_pass_rate=nan),
            lambda: survey_calibration.cluster_ratio_test([1, 2], [2, 3], r0=nan),
            lambda: survey_calibration.cluster_ratio_ci([1], [1, 2, 3]),
            lambda: survey_calibration.cluster_ratio_ci([5, 0], [2, 2]),
            lambda: survey_calibration.stratum_cvar([0.2, 0.8], weights=[-1.0, 2.0]),
            lambda: survey_calibration.stratum_cvar([0.2, 0.8], beta=nan),
            lambda: exact_tests.sign_test_less([nan] * 3),
            lambda: paired_tests.bowker_symmetry_test([[0, -2], [-2, 0]]),
            lambda: paired_tests.stuart_maxwell_test([[0, -1, 0], [0, 0, 0], [0, 0, 0]]),
            lambda: sample_size.finite_population_correction(-99, 100),
        ):
            with self.assertRaises(ValueError):
                call()

        # PEP 562 facades & exports
        self.assertTrue(hasattr(benchmark, "__all__") and "auto_verify_page" in dir(benchmark))
        self.assertNotIn("Any", dir(benchmark))
        self.assertNotIn("annotations", dir(benchmark))
        self.assertIn("parse_markdown_table", metrics.__all__)
        self.assertIn("split_markdown_table_row", metrics.__all__)
        self.assertIn("parse_markdown_table", benchmark.__all__)
        self.assertFalse(hasattr(metrics_text, "_RF"))
        self.assertTrue(hasattr(stats, "__all__") and "annotations" not in dir(stats))
        self.assertTrue(hasattr(ocr, "__all__") and "cmd_extract" in dir(ocr) and "Any" not in dir(ocr))

    def test_r2_19_20_runner_test_extra_args_and_wrapper_cli_contracts(self) -> None:
        import ocr
        import snippets as snippets_script

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            for item_name in ("01_a", "02_b"):
                item_dir = root / "practice" / "book" / "01_ch" / item_name
                item_dir.mkdir(parents=True)
                (item_dir / "main.py").write_text("def ok(): return 1\n", encoding="utf-8")
                (item_dir / "test_main.py").write_text(
                    "def test_pass(): assert True\ndef test_fail(): assert False\n", encoding="utf-8"
                )
            pytest_bin = layout.find_pytest(None)
            if pytest_bin is not None:
                rc_batch = runner.test(layout, "book/01_ch", extra_args=["-k", "test_pass"])
                self.assertEqual(rc_batch, 0)
                p_wrap = subprocess.run(
                    [sys.executable, "-B", str(SCRIPTS_DIR / "test.py"), "--root", str(root), "book/01_ch/01_a", "-k", "test_pass"],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(p_wrap.returncode, 0, p_wrap.stderr + p_wrap.stdout)

            # scripts/snippets.py accepts --root before options
            old_env = os.environ.get("HANDCRAFTED_DOCTREE")
            os.environ["HANDCRAFTED_DOCTREE"] = ""
            try:
                err_buf = io.StringIO()
                with contextlib.redirect_stderr(err_buf):
                    rc_snip = snippets_script.main(["--root", str(root), "--list"])
                self.assertEqual(rc_snip, 1)
                self.assertIn("--list", err_buf.getvalue())
                self.assertNotIn("--root", err_buf.getvalue())
            finally:
                if old_env is None:
                    os.environ.pop("HANDCRAFTED_DOCTREE", None)
                else:
                    os.environ["HANDCRAFTED_DOCTREE"] = old_env

            # scripts/ocr.py maps KeyboardInterrupt -> 130 and OSError/ValueError -> 2
            with patch("handcrafted.cli.pipeline_cmds.handle_ocr_status", side_effect=KeyboardInterrupt):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(ocr.main(["--root", str(root), "status"]), atomic.EXIT_INTERRUPTED)
            with patch("handcrafted.cli.pipeline_cmds.handle_ocr_status", side_effect=OSError("disk")):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(ocr.main(["--root", str(root), "status"]), atomic.EXIT_PRECONDITION)
            with patch("handcrafted.cli.pipeline_cmds.handle_ocr_status", side_effect=ValueError("bad")):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(ocr.main(["--root", str(root), "status"]), atomic.EXIT_PRECONDITION)

            # scripts/audit_and_verify_all.py ignores --help after `--` when deciding --report
            import audit_and_verify_all

            captured_argv: list[list[str]] = []
            with patch.object(audit_and_verify_all, "hc_main", side_effect=lambda argv: captured_argv.append(argv) or 0):
                audit_and_verify_all.main(["--root", str(root), "--", "--help"])
            self.assertEqual(captured_argv, [["audit", "--report", "--root", str(root), "--", "--help"]])


class Round3DefectRegressionTests(unittest.TestCase):
    """[Round 3 회귀 스위트] ACL 격리·source-header·PEP 484·Dead Code 제거·FF-05 명명·래퍼 계약 검증."""

    def test_r3_01_09_doctree_verify_rules_acl_and_ocr_vlm_smoke(self) -> None:
        from handcrafted import verify_rules
        from handcrafted.adapters import doctree_adapter

        adapter = doctree_adapter.load_verify_rules()
        self.assertIsInstance(adapter, doctree_adapter.VerifyRulesAdapter)
        self.assertTrue(callable(adapter.homoglyph_norm))
        self.assertTrue(callable(adapter.anchor_matches))
        self.assertIs(verify_rules.homoglyph_norm, adapter.homoglyph_norm)
        self.assertIs(verify_rules.anchor_matches, adapter.anchor_matches)
        self.assertTrue(
            verify_rules.anchor_matches("MartalStatus", "maritalstatusincome", ["marital_status", "income"])
        )

        # 업스트림 모듈이 공개 homoglyph_norm만 노출하고 비공개 _homoglyph_norm/_anchor_matches가 없어도 ACL이 정상 동작
        upstream_public_only = types.SimpleNamespace(
            RULE_KO=adapter.RULE_KO,
            RULE_NAMES=adapter.RULE_NAMES,
            AutoPageVerdict=adapter.AutoPageVerdict,
            PageVerifyOptions=adapter.PageVerifyOptions,
            UnitTest=adapter.UnitTest,
            homoglyph_norm=lambda text: f"SENTINEL:{text.lower()}",
            diagnose_formula_syntax=adapter.diagnose_formula_syntax,
            diagnose_python_block=adapter.diagnose_python_block,
            edit_distance=adapter.edit_distance,
            extract_page_figure_captions=adapter.extract_page_figure_captions,
            figure_schema_ok=adapter.figure_schema_ok,
            formula_syntax_ok=adapter.formula_syntax_ok,
            norm_compact=adapter.norm_compact,
            normalize_compact=adapter.norm_compact,
            parse_figure_fields=adapter.parse_figure_fields,
            similarity=adapter.similarity,
            split_page_parts=adapter.split_page_parts,
            auto_verify_page=adapter.auto_verify_page,
            compute_reading_order_metrics=adapter.compute_reading_order_metrics,
            deplot_rnss=adapter.deplot_rnss,
            extract_anchors=adapter.extract_anchors,
            has_repetition_loop=adapter.has_repetition_loop,
            select_stratified_anchors=adapter.select_stratified_anchors,
            verify_python_static_semantics=adapter.verify_python_static_semantics,
        )
        wrapped_public = doctree_adapter._wrap_verify_rules_module(upstream_public_only)
        self.assertTrue(wrapped_public.anchor_matches("MartalStatus", "maritalstatusincome", ["marital_status"]))
        self.assertFalse(wrapped_public.anchor_matches("CompletelyUnrelated", "maritalstatusincome", ["marital_status"]))
        self.assertFalse(wrapped_public.anchor_matches("42.5", "maritalstatusincome", ["42.4"]))
        self.assertFalse(wrapped_public.anchor_matches("ab", "xyz", ["ac"]))
        self.assertEqual(wrapped_public.homoglyph_norm("AbC"), "SENTINEL:abc")

        # scripts/ocr.py vlm 및 hc sample run 스모크 테스트: AttributeError 없이 사전조건(2) 반환
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "contents").mkdir()
            (root / "content_data").mkdir()
            (root / "practice").mkdir()

            ocr_proc = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS_DIR / "ocr.py"), "vlm", "--root", str(root), "dummy_book"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(ocr_proc.returncode, atomic.EXIT_PRECONDITION, ocr_proc.stderr + ocr_proc.stdout)
            self.assertNotIn("AttributeError", ocr_proc.stderr)

            with contextlib.redirect_stderr(io.StringIO()):
                sample_rc = cli.main(["--root", str(root), "sample", "run", "--rounds", "flash_round1"])
            self.assertEqual(sample_rc, atomic.EXIT_PRECONDITION)

    def test_r3_02_05_08_10_source_header_config_no_dangling_audit_refs_and_wrappers(self) -> None:
        import importlib

        config_path = REPO_ROOT / ".source-header.json"
        self.assertTrue(config_path.is_file())
        config_data = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertIn("scripts/*.py", config_data.get("include", []))
        self.assertIn("scripts/handcrafted/**", config_data.get("include", []))
        self.assertIn("scripts/tests/**", config_data.get("include", []))
        self.assertIn("practice/**", config_data.get("exclude", []))
        self.assertIn("sample/**", config_data.get("exclude", []))

        # 존재하지 않는 audit-handcrafted-python.md 참조 0건 검증
        dangling_hits: list[str] = []
        for py_path in sorted((SCRIPTS_DIR / "handcrafted").rglob("*.py")):
            text = py_path.read_text(encoding="utf-8")
            if "audit-handcrafted-python.md" in text:
                dangling_hits.append(str(py_path.relative_to(REPO_ROOT)))
        self.assertEqual(dangling_hits, [])

        # 최상위 6개 래퍼 스크립트(help/locate/reset/run/sync_all/test) main(argv) 계약 및 source-header 검증
        for wrapper_name, expected_cmd in (
            ("help", "help"),
            ("locate", "locate"),
            ("reset", "reset"),
            ("run", "run"),
            ("sync_all", "sync"),
            ("test", "test"),
        ):
            wrapper_path = SCRIPTS_DIR / f"{wrapper_name}.py"
            source = wrapper_path.read_text(encoding="utf-8")
            self.assertIn("# [왜]", source, wrapper_name)
            self.assertIn("def main(", source, wrapper_name)
            self.assertIn("if str(SCRIPTS_DIR) not in sys.path:", source, wrapper_name)
            mod = importlib.import_module(wrapper_name)
            captured: list[list[str]] = []
            with patch.object(
                mod,
                "hc_main",
                side_effect=lambda argv, sink=captured: sink.append(argv) or 0,
            ):
                self.assertEqual(mod.main(["--help"]), 0)
            self.assertEqual(captured, [[expected_cmd, "--help"]])

        source_header_bin = REPO_ROOT.parents[1] / "bin" / "source-header"
        if source_header_bin.is_file():
            proc = subprocess.run(
                [str(source_header_bin), "lint", "--strict", "."],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_r3_03_06_07_exercises_tuple_pitfalls_and_clean_learner_templates(self) -> None:
        from handcrafted import exercises

        exercises_dir = SCRIPTS_DIR / "handcrafted" / "exercises"
        list_pitfall_calls: list[str] = []
        for py_path in sorted(exercises_dir.glob("*.py")):
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "ContextualExerciseSpec"
                ):
                    for kw in node.keywords:
                        if kw.arg == "pitfalls" and isinstance(kw.value, ast.List):
                            list_pitfall_calls.append(f"{py_path.name}:{node.lineno}")
        self.assertEqual(list_pitfall_calls, [])

        # 생성 코드 템플릿이 구형 1글자·암호 축약어 없이 유효한 Python 코드와 tuple pitfalls를 생성
        conf_spec = exercises.synthesize_table_exercise(
            exercises.ExerciseContext("demo", 2, 1, "1장", "표", "혼동 행렬 TP FP", tables=("|a|b|\n|---|---|\n|1|2|",))
        )
        self.assertIsNotNone(conf_spec)
        assert conf_spec is not None
        ast.parse(conf_spec.target_code)
        self.assertIsInstance(conf_spec.pitfalls, tuple)
        self.assertNotIn("tp: int", conf_spec.target_code)
        self.assertIn("true_positives: int", conf_spec.target_code)

        dpo_spec = exercises.synthesize_contextual_exercise(
            exercises.ExerciseContext("LLM-실전", 5, 1, "5장", "DPO", "DPO 선호도 보상 모델")
        )
        ast.parse(dpo_spec.target_code)
        self.assertNotIn("m, l_val", dpo_spec.target_code)
        self.assertIn("reward_margin, dpo_loss", dpo_spec.target_code)

        # 레거시 full_ctx 키워드 호환 유지 확인 (table_rules.py:164 legacy_context 살상)
        legacy_tbl = exercises.synthesize_table_exercise(
            page=2, full_ctx="혼동 행렬 TP FP", tables=("|a|b|\n|---|---|\n|1|2|",)
        )
        self.assertIsNotNone(legacy_tbl)
        assert legacy_tbl is not None
        self.assertEqual(legacy_tbl.topic_tag, "table_confusion_metrics")

    def test_r3_04_dead_cli_helpers_removed_and_live_sync_service_formatter_tested(self) -> None:
        from handcrafted.cli import common as cli_common
        from handcrafted.cli import validators as cli_validators
        from handcrafted.services import sync_service

        self.assertFalse(hasattr(cli_validators, "select_books"))
        self.assertFalse(hasattr(cli_validators, "print_issues"))
        self.assertFalse(hasattr(cli_common, "select_books"))
        self.assertFalse(hasattr(cli_common, "print_issues"))

        buf30 = io.StringIO()
        sync_service.print_validation_issues([f"issue-{index}" for index in range(30)], stream=buf30)
        self.assertEqual(len(buf30.getvalue().strip().splitlines()), 30)
        self.assertNotIn("... 외", buf30.getvalue())

        buf31 = io.StringIO()
        sync_service.print_validation_issues([f"issue-{index}" for index in range(31)], stream=buf31)
        rendered31 = buf31.getvalue()
        self.assertEqual(len(rendered31.strip().splitlines()), 31)
        self.assertNotIn("issue-30", rendered31)
        self.assertIn("... 외 1건", rendered31)

    def test_r3_11_statistics_ff05_naming_and_legacy_compat_preserved(self) -> None:
        import inspect

        from handcrafted import statistics
        from handcrafted.statistics import exact_tests, martingale, sample_size, sequential, survey_calibration

        # PEP 562 레거시 z 호환 유지
        self.assertIs(stats.z, exact_tests.normal_quantile)
        self.assertIs(statistics.z, exact_tests.normal_quantile)
        self.assertIs(exact_tests.z, exact_tests.normal_quantile)
        self.assertAlmostEqual(stats.z(0.975), 1.959964, places=4)

        # BettingProcessResult.sample_size 정준 필드 + 레거시 .n 호환
        bet_res = martingale.betting_cs_without_replacement([1, 1, 1, 0, 1], p0=0.5, population=100, alpha=0.05)
        self.assertEqual(bet_res.sample_size, 5)
        self.assertEqual(bet_res.n, 5)

        # rao_wu_rescaled_bootstrap num_replicates 신규 인자 및 B 레거시 키워드 동치
        strata = {"b1": [(9, 10), (10, 10)], "b2": [(8, 8), (14, 15)]}
        ci_new = survey_calibration.rao_wu_rescaled_bootstrap(strata, num_replicates=40, seed=7)
        ci_legacy = survey_calibration.rao_wu_rescaled_bootstrap(strata, B=40, seed=7)
        self.assertEqual(ci_new, ci_legacy)

        # 기술적 파라미터명 검증 (1글자 파라미터 0건)
        for fn in (
            exact_tests.binom_sf,
            exact_tests.binom_cdf,
            exact_tests.clopper_pearson,
            exact_tests.binom_test_greater,
            exact_tests.mcnemar_exact,
            sample_size.n_estimate,
            sequential.lan_demets_alpha_star,
            sequential.sequential_type1_and_power,
            survey_calibration.rao_wu_rescaled_bootstrap,
        ):
            for param_name in inspect.signature(fn).parameters:
                self.assertGreater(len(param_name), 1, f"{fn.__name__} still has 1-letter param {param_name!r}")


class Round5DefectRegressionTests(unittest.TestCase):
    """[Round 5 회귀 스위트] 독립 검증 보고 19건(CWE-94/59/526/200/88/1333/918/22/732/62/367/400/RFC 8259) 전수 검증."""

    def test_r5_01_09_cwe94_rce_docstring_escape_book_rel_path_and_filename_parse(self) -> None:
        from handcrafted.courseware_audit.models import UnitRecord
        from handcrafted.courseware_audit.writer import _serialize_module_records
        from handcrafted.domain.values import BookRelPath, PageLineRef

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "rce_marker.txt"
            payload = f'x""";open({str(marker)!r},"w").write("RCE_EXECUTED");"""'
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cli.main(["--root", str(root), "new", "victimbook", "--title", payload])
            self.assertEqual(rc, 0)
            self.assertFalse(marker.exists(), "CWE-94 RCE payload executed!")
            init_tree = ast.parse((root / "content_data" / "victimbook" / "__init__.py").read_text(encoding="utf-8"))
            self.assertEqual(len(init_tree.body), 2)
            self.assertIsInstance(init_tree.body[0], ast.Expr)
            self.assertIsInstance(init_tree.body[1], ast.Assign)

            # BookRelPath strict rejection (quotes, controls, unicode line sep, leading '-', .bak)
            for bad_rel in (
                'evil""";__import__("os").system("id");"""',
                "bad'quote",
                "ctrl\x07char",
                "del\x7fchar",
                "sep\u2028line",
                "-dashbook",
                "secret.bak",
            ):
                with self.assertRaises(ValueError):
                    BookRelPath.parse(bad_rel)

            # _serialize_module_records refuses injected book_name and emits safe AST for normal book
            _write_sample_book(root, "safebook")
            book = catalog.discover_books(Layout(root))[0]
            evil_rec = UnitRecord(book, 'evil""";1/0;"""', book.data_dir / "evil_001_01.py", 1, 1, {"title": "t"})
            with self.assertRaises(ValueError):
                _serialize_module_records(book.data_dir / "evil_001_01.py", [evil_rec])

        # PageLineRef.parse_filename rejects traversal & trailing newline
        self.assertIsNone(PageLineRef.parse_filename("../../etc/passwd_001_00.py"))
        self.assertIsNone(PageLineRef.parse_filename("book_001_00.py\n"))
        self.assertEqual(PageLineRef.parse_filename("book_001_00.py"), ("book", PageLineRef(1, 0)))

    def test_r5_02_04_cwe59_writer_ancestor_escape_corpus_toc_and_snippets_symlink(self) -> None:
        from handcrafted.adapters import doctree_cli
        from handcrafted.cli import pipeline_cmds
        from handcrafted.courseware_audit.corpus import BookCorpusIndex
        from handcrafted.courseware_audit.models import UnitRecord
        from handcrafted.courseware_audit.writer import (
            is_disk_readme_synced,
            sync_book_and_section_indexes,
            sync_practice_files,
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "proj"
            proj.mkdir()
            outside_victim = root / "outside_victim"
            outside_victim.mkdir()
            victim_readme = outside_victim / "README.md"
            victim_readme.write_text("ORIGINAL_SENSITIVE_DATA\n", encoding="utf-8")

            layout = Layout(proj)
            _write_sample_book(proj, "normalbook")
            book = catalog.discover_books(layout)[0]
            raw_item = book.load().items[0]
            rec = UnitRecord(
                book,
                "normalbook",
                book.data_dir / "normalbook_010_01.txt",
                10,
                1,
                {
                    "section_dir": raw_item.section_dir,
                    "section_title": raw_item.section_title,
                    "num": raw_item.num,
                    "title": raw_item.title,
                    "page": "p.10",
                    "line": "1",
                    "concept": raw_item.concept,
                    "target_code": raw_item.target_code,
                    "expected_output": raw_item.expected_output,
                    "test_code": raw_item.test_code,
                },
            )
            sec_dir = book.practice_dir / raw_item.section_dir
            sec_dir.mkdir(parents=True)
            (sec_dir / raw_item.item_dir).symlink_to(outside_victim)

            with self.assertRaises(PermissionError):
                sync_practice_files(rec, force_work_files=True)
            self.assertEqual(victim_readme.read_text(encoding="utf-8"), "ORIGINAL_SENSITIVE_DATA\n")
            self.assertFalse(is_disk_readme_synced(rec))

            # Section symlink escape in sync_book_and_section_indexes
            ext_idx = root / "ext_idx"
            ext_idx.mkdir()
            (ext_idx / "README.md").write_text("KEEP_ME\n", encoding="utf-8")
            (sec_dir / raw_item.item_dir).unlink()
            sec_dir.rmdir()
            sec_dir.symlink_to(ext_idx)
            with self.assertRaises(PermissionError):
                sync_book_and_section_indexes([book], {"normalbook": [rec]})
            self.assertEqual((ext_idx / "README.md").read_text(encoding="utf-8"), "KEEP_ME\n")

            # corpus.py & pipeline_cmds.handle_ocr_toc reject symlinks & *.bak
            secret_bak = root / "outside_secret.md.bak"
            secret_bak.write_text("# OUTSIDE\nSENTINEL=fixture-value\n", encoding="utf-8")
            ocr_dir = proj / "contents" / "mybook" / ".ocr" / "mybook"
            ocr_dir.mkdir(parents=True)
            (proj / "contents" / "mybook" / "mybook.pdf").write_bytes(b"%PDF-1.4\n")
            (ocr_dir / "page_0001.md").symlink_to(secret_bak)
            (ocr_dir / "TOC.md").symlink_to(secret_bak)
            self.assertIsNone(BookCorpusIndex(layout).get_page("mybook", 1))
            out_toc = io.StringIO()
            err_toc = io.StringIO()
            with contextlib.redirect_stdout(out_toc), contextlib.redirect_stderr(err_toc):
                toc_rc = pipeline_cmds.handle_ocr_toc(layout, types.SimpleNamespace(book="mybook"))
            self.assertEqual(toc_rc, 1)
            self.assertEqual(out_toc.getvalue(), "")

            # doctree_cli.iter_local_snippet_matches rejects symlinked tips/ directory
            ext_tips = root / "ext_tips"
            ext_tips.mkdir()
            (ext_tips / "leak.py").write_text("# @snippet SECRET_TOKEN=ghp_12345\n", encoding="utf-8")
            (proj / "tips").symlink_to(ext_tips)
            self.assertEqual(list(doctree_cli.iter_local_snippet_matches(proj, "SECRET_TOKEN")), [])

    def test_r5_03_10_env_isolation_pass16_secret_block_and_dotenv_permissions(self) -> None:
        from handcrafted.courseware_audit.corpus import BookCorpusIndex
        from handcrafted.courseware_audit.models import AuditPassContext, UnitRecord
        from handcrafted.courseware_audit.passes import _pass_16_hygiene_and_escapes
        from handcrafted.services.validation_service import run_isolated_python

        secret_val = "SECRET_GEMINI_TOKEN_XYZ_9876"
        with patch.dict(os.environ, {"GEMINI_API_KEY": secret_val, "AWS_SECRET_ACCESS_KEY": "aws_sec"}, clear=False):
            res = run_isolated_python(
                "import os, sys; print(os.environ.get('GEMINI_API_KEY', 'MISSING'), os.environ.get('AWS_SECRET_ACCESS_KEY', 'MISSING'), sys.flags.isolated, '' in sys.path)"
            )
            self.assertEqual(res.returncode, 0)
            self.assertEqual(res.stdout.strip(), "MISSING MISSING 1 False")

            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                layout = Layout(root)
                _write_sample_book(root)
                book = catalog.discover_books(layout)[0]
                raw_rec: dict[str, object] = {
                    "concept": "env leak check",
                    "target_code": 'import os\nx = "\\d"\nprint(os.environ.get("GEMINI_API_KEY", ""))\n',
                    "expected_output": "",
                    "test_code": "def test_execution(capsys):\n    pass\n",
                }
                rec = UnitRecord(book, book.rel.name, book.data_dir / "leak.txt", 1, 1, raw_rec)
                ctx = AuditPassContext(BookCorpusIndex(layout), {}, {})
                _pass_16_hygiene_and_escapes(rec, ctx, 1)
                self.assertEqual(raw_rec["expected_output"], "")
                self.assertNotIn(secret_val, str(raw_rec["test_code"]))

        # .env permissions: 0644 refused, 0600 accepted; repo .env is not group/world-readable
        repo_dotenv = REPO_ROOT / ".env"
        if repo_dotenv.is_file():
            self.assertEqual(stat.S_IMODE(repo_dotenv.stat().st_mode) & 0o077, 0)
        with tempfile.TemporaryDirectory() as tmp:
            world_env = Path(tmp) / "world.env"
            world_env.write_text("TEST_R5_DOTENV_KEY=exposed\n", encoding="utf-8")
            world_env.chmod(0o644)
            priv_env = Path(tmp) / "priv.env"
            priv_env.write_text("TEST_R5_DOTENV_KEY=private_ok\n", encoding="utf-8")
            priv_env.chmod(0o600)
            with patch.dict(os.environ, {}, clear=True):
                with contextlib.redirect_stderr(io.StringIO()):
                    vlm._load_single_dotenv_file(world_env)
                self.assertNotIn("TEST_R5_DOTENV_KEY", os.environ)
                vlm._load_single_dotenv_file(priv_env)
                self.assertEqual(os.environ.get("TEST_R5_DOTENV_KEY"), "private_ok")

    def test_r5_05_11_12_13_runner_safe_practice_symlinks_extra_args_and_bak_quarantine(self) -> None:
        from handcrafted.domain.values import SafePracticePath

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            item_a = layout.practice / "bookA" / "01_ch" / "001"
            item_b = layout.practice / "bookB" / "01_ch" / "001"
            bak_dir = layout.practice / "bookA" / "01_ch" / "001.bak"
            for directory in (item_a, item_b, bak_dir):
                (directory / ".skeleton").mkdir(parents=True)
                (directory / "main.py").write_text("print('ok')\n", encoding="utf-8")
                (directory / ".skeleton" / "main.py").write_text("print('skel')\n", encoding="utf-8")

            (item_a / "test_main.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
            (item_a / ".skeleton" / "secret.py.bak").write_text("BAK_SECRET\n", encoding="utf-8")
            (bak_dir / "main.py").write_text("KEEP_BAK_MAIN\n", encoding="utf-8")
            bak_canary = root / "BAK_RAN.txt"
            (bak_dir / "test_main.py").write_text(
                f"from pathlib import Path\ndef test_bak():\n    Path({str(bak_canary)!r}).write_text('RAN')\n",
                encoding="utf-8",
            )
            direct_bak = item_a / "quarantined.py.bak"
            direct_bak.write_text(f"from pathlib import Path\nPath({str(bak_canary)!r}).write_text('RAN')\n", encoding="utf-8")
            (item_a / "link_to_bak.py").symlink_to(direct_bak)
            (item_a / "link_to_b").symlink_to(item_b)
            (layout.practice / "dangling_link").symlink_to(layout.practice / "does_not_exist.py")
            (layout.practice / "loop_a").symlink_to(layout.practice / "loop_b")
            (layout.practice / "loop_b").symlink_to(layout.practice / "loop_a")

            # SafePracticePath rejects intra-practice symlinks, .bak, dangling, and symlink loops
            for bad in (
                "bookA/01_ch/001/link_to_bak.py",
                "bookA/01_ch/001/quarantined.py.bak",
                "bookA/01_ch/001/link_to_b",
                "dangling_link",
                "loop_a",
            ):
                with self.assertRaises(ValueError):
                    SafePracticePath.resolve_within(root, layout.practice, bad)

            # runner.test rejects outside test paths, --, and plugin/config override flags
            outside_test = root / "outside_evil_test.py"
            outside_test.write_text("def test_evil(): assert False\n", encoding="utf-8")
            for bad_extra in (
                ["../../../../../outside_evil_test.py"],
                ["--", str(outside_test)],
                ["-c", "/dev/null"],
                ["-p", "evil_plugin"],
                ["--rootdir=/tmp"],
                ["-o", "addopts=-s"],
            ):
                with self.assertRaises(ValueError):
                    runner.test(layout, "bookA/01_ch/001", extra_args=bad_extra)

            # runner.test / reset / frontmatter / atomic respect *.bak quarantine
            self.assertEqual(runner.test(layout, "bookA"), 0)
            self.assertFalse(bak_canary.exists())
            self.assertEqual(runner.reset(layout, "bookA"), 0)
            self.assertEqual((bak_dir / "main.py").read_text(encoding="utf-8"), "KEEP_BAK_MAIN\n")
            self.assertFalse((item_a / "secret.py.bak").exists())

            fm_res = frontmatter.apply_all_detailed(layout)
            self.assertNotIn("@file:", (bak_dir / "main.py").read_text(encoding="utf-8"))
            self.assertGreater(fm_res.scanned, 0)

            bak_tmp = root / ".keep.tmp.999999.bak"
            bak_tmp.write_text("quarantined", encoding="utf-8")
            self.assertEqual(atomic.cleanup_stale_temps(root, max_age_seconds=0.0), 0)
            self.assertTrue(bak_tmp.exists())

            # _restore_skeleton_dir rejects symlinked item_dir outside practice/
            outside_victim = root / "outside_victim"
            outside_victim.mkdir()
            (outside_victim / "main.py").write_text("SAFE_OUTSIDE\n", encoding="utf-8")
            (outside_victim / ".skeleton").mkdir()
            (outside_victim / ".skeleton" / "main.py").write_text("OVERWRITTEN\n", encoding="utf-8")
            link_dir = layout.practice / "bookA" / "item_link"
            link_dir.symlink_to(outside_victim)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse(runner._restore_skeleton_dir(layout, link_dir / ".skeleton"))
            self.assertEqual((outside_victim / "main.py").read_text(encoding="utf-8"), "SAFE_OUTSIDE\n")

    def test_r5_06_08_17_snippets_doctree_model_and_wrapper_argument_injection(self) -> None:
        import generate as generate_script
        import new_content as new_content_script
        import ocr as ocr_script
        import validate_content_data as validate_script
        from handcrafted.adapters import doctree_cli
        from handcrafted.cli import snippets_cmds

        # snippets -- delimiter preservation & multi-positional rejection + flag-value confusion
        ns_inj = cli.build_parser().parse_args(
            ["snippets", "--", "foo", "--path", "/tmp/outside", "--export-blog", "--export-blog-dir", "/tmp/pwn"]
        )
        built = snippets_cmds.build_snippet_argv_from_namespace(ns_inj)
        self.assertEqual(built[0], "--")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch("handcrafted.adapters.doctree_cli.invoke_doctree_snippet") as mock_inv:
                res_multi = doctree_cli.execute_snippet_command(root, built)
                self.assertEqual(res_multi.returncode, 2)
                mock_inv.assert_not_called()

                mock_inv.return_value = 0
                res_rev = doctree_cli.execute_snippet_command(root, ["--reviewer=--path"])
                self.assertEqual(res_rev.returncode, 0)
                self.assertFalse(mock_inv.call_args.kwargs["has_explicit_path"])

                res_ver = doctree_cli.execute_snippet_command(root, ["--verify=--help"])
                self.assertEqual(res_ver.returncode, 0)
                self.assertFalse(res_ver.wants_help)

            # practice_check rejects leading '-' & invoke_doctree_snippet enforces timeout
            with patch("handcrafted.adapters.doctree_cli.call_doctree") as mock_call:
                chk = doctree_cli.practice_check(Path("--help"))
                self.assertFalse(chk.ok)
                mock_call.assert_not_called()
            with (
                patch("handcrafted.adapters.doctree_cli.doctree_bin", return_value="/bin/dt"),
                patch("handcrafted.adapters.doctree_cli.subprocess.call", side_effect=subprocess.TimeoutExpired("dt", 60)),
            ):
                self.assertEqual(doctree_cli.invoke_doctree_snippet(root, ["--list"], has_explicit_path=False), 124)

        # CWE-918 --model validation in CLI & vlm.py
        with self.assertRaises(SystemExit) as cm:
            with contextlib.redirect_stderr(io.StringIO()):
                cli.build_parser().parse_args(["vlm", "book", "--model", "../../v1beta/files?alt=media#"])
        self.assertEqual(cm.exception.code, 2)
        with self.assertRaises(vlm.VlmPreconditionError):
            vlm.Vlm(provider="gemini", model="../../v1beta/files?alt=media#")

        # Wrapper --root=--version forwarding & ocr.py search keyword --root isolation
        for mod, argv, expected_prefix in (
            (generate_script, ["--root=--version"], "--root=--version"),
            (validate_script, ["--root=--version"], "--root=--version"),
            (new_content_script, ["--root=--version", "mybook"], "--root=--version"),
        ):
            captured: list[list[str]] = []
            with patch.object(mod, "hc_main", side_effect=lambda fwd, sink=captured: sink.append(fwd) or 0):
                self.assertEqual(mod.main(argv), 0)
            self.assertEqual(captured[0][0], expected_prefix)

        root_args, rem_args = ocr_script._extract_ocr_root_args(["--root", "/proj", "search", "mybook", "--root=/evil"])
        self.assertEqual(root_args, ["--root=/proj"])
        self.assertEqual(rem_args, ["search", "mybook", "--root=/evil"])

    def test_r5_07_14_15_16_18_19_redos_atomic_frontmatter_metrics_and_statistics(self) -> None:
        from handcrafted.courseware_audit.models import FAKE_GLOSS_FORMULA_RE
        from handcrafted.courseware_audit.passes import _strip_title_decorations, derive_clean_section_title
        from handcrafted.domain.text_norm import ADP_R_CODE_RE
        from handcrafted.exercises import r_translator, table_rules
        from handcrafted.statistics import exact_tests, survey_calibration

        # ReDoS linear-time bounds across all 7 reported regex hotspots
        t0 = time.monotonic()
        self.assertIsNone(ADP_R_CODE_RE.search("a." * 8000))
        self.assertIsNone(FAKE_GLOSS_FORMULA_RE.match("^" + " " * 8000 + "!"))
        self.assertEqual(_strip_title_decorations(" " * 8000 + "a"), "a")
        self.assertEqual(derive_clean_section_title("·" * 8000 + "a", "01_ch", None), "1장. ch")
        self.assertIsNotNone(
            table_rules.synthesize_table_exercise(
                tables=("| a | b |\n|---|---|\n| 아이디어" + "시간" * 4000 + " | x |",)
            )
        )
        self.assertIsNone(
            table_rules.synthesize_table_exercise(
                tables=("| 아이디어 | 시간 | 공간 |\n|---|---|---|\n| a | b | c |",)
            )
        )
        self.assertEqual(r_translator.extract_r_code_from_text(" " * 8000 + "a"), "")
        self.assertIsNone(frontmatter._YAML_KEY_LINE_RE.match("a" + " " * 20000))
        frontmatter.apply_banner("---\na" + " " * 20000 + "\n---\nbody\n", PurePosixPath("b/README.md"), "cite")
        metrics_table.parse_table_grid("<table>" + "<tr><td>" * 4000 + "</table>")
        metrics_table.parse_markdown_table(["a | b", "---|---", "a | b | " + "<br>" * 4000 + " c"])
        metrics_document.split_parts("```" * 8000)
        self.assertLess(time.monotonic() - t0, 1.5)

        # MAX_TABLE_CELLS DOM & Markdown budget caps
        huge_dom = metrics_table.parse_table_grid("<table><tr>" + "<td>a</td>" * 12000 + "</tr></table>")
        self.assertLessEqual(sum(len(row.children) for row in huge_dom.root.children), metrics_table.MAX_TABLE_CELLS)
        huge_md = metrics_table.parse_table_grid([["x"] * 500] * 200)
        self.assertLessEqual(huge_md.num_rows * huge_md.num_cols, metrics_table.MAX_TABLE_CELLS)

        # atomic.py O_EXCL pre-existing preservation, symlink root escape, hardlink CWE-62, RFC 8259 JSON
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "data.txt"
            with patch("handcrafted.atomic._next_tmp_suffix", return_value="fixed.suffix"):
                predicted = root / ".data.txt.tmp.fixed.suffix"
                predicted.write_text("PREEXISTING", encoding="utf-8")
                with self.assertRaises(FileExistsError):
                    atomic.atomic_write_bytes(target, b"new")
                self.assertEqual(predicted.read_text(encoding="utf-8"), "PREEXISTING")

            outside = root / "outside"
            outside.mkdir()
            victim_tmp = outside / ".secret.tmp.999999"
            victim_tmp.write_text("keep", encoding="utf-8")
            link_root = root / "link_root"
            link_root.symlink_to(outside)
            self.assertEqual(atomic.cleanup_stale_temps(link_root, max_age_seconds=0.0), 0)
            self.assertTrue(victim_tmp.exists())

            orig_ro = root / "orig_ro.txt"
            orig_ro.write_bytes(b"same_content\n")
            orig_ro.chmod(0o444)
            hardlink = root / "hardlink.txt"
            os.link(orig_ro, hardlink)
            try:
                atomic.atomic_write_bytes(hardlink, b"same_content\n", mode=0o644)
                self.assertEqual(stat.S_IMODE(orig_ro.stat().st_mode), 0o444)
                self.assertEqual(stat.S_IMODE(hardlink.stat().st_mode), 0o644)
            finally:
                orig_ro.chmod(0o644)

            # RFC 8259 JSON rejects NaN/Infinity on write and read
            nan_json = root / "nan.json"
            with self.assertRaises(ValueError):
                atomic.atomic_write_json(nan_json, {"x": float("nan"), "y": float("inf")})
            nan_json.write_text('{"x": NaN, "y": Infinity}\n', encoding="utf-8")
            self.assertFalse(atomic.valid_json_file(nan_json))

            # frontmatter symlinked practice/ root rejected
            fm_proj = root / "fm_proj"
            fm_proj.mkdir()
            (outside / "victim.py").write_text("print(1)\n", encoding="utf-8")
            (fm_proj / "practice").symlink_to(outside)
            fm_res = frontmatter.apply_all_detailed(Layout(fm_proj))
            self.assertEqual((fm_res.scanned, fm_res.updated), (0, 0))
            self.assertEqual((outside / "victim.py").read_text(encoding="utf-8"), "print(1)\n")

        # statistics fail-closed NaN/inf & non-integer guards
        for bad_call in (
            lambda: survey_calibration.neyman_optimal_allocation_diagnostics({"A": 100, "B": 100}, {"A": 10, "B": 10}, {"A": float("nan"), "B": 0.2}),
            lambda: survey_calibration.neyman_optimal_allocation_diagnostics({"A": 100, "B": 100}, {"A": 10, "B": 10}, {"A": float("inf"), "B": 0.2}),
            lambda: exact_tests.mcnemar_exact(float("nan"), 5),  # type: ignore[arg-type]
            lambda: exact_tests.mcnemar_exact(1.5, 2),  # type: ignore[arg-type]
            lambda: exact_tests.clopper_pearson(1.9, 10.9),  # type: ignore[arg-type]
            lambda: exact_tests.binom_sf(1.5, 5, 0.5),  # type: ignore[arg-type]
            lambda: exact_tests.binom_cdf(1, 5.5, 0.5),  # type: ignore[arg-type]
            lambda: survey_calibration.dawid_skene_em([(1, 1, 1)], tol=float("nan")),
            lambda: survey_calibration.dawid_skene_em([(1, 1, 1)], max_iters=0),
        ):
            with self.assertRaises(ValueError):
                bad_call()


if __name__ == "__main__":
    unittest.main()
