"""practice/ 전수 감사 (handcrafted-cpp audit_and_verify_all.py 대응).

도서별로 content_data 항목과 practice/ 실습 패키지를 대조한다.
    - 항목 디렉토리·README.md·main.py·test_main.py 누락
    - main.py·test_main.py 파이썬 구문 오류 및 ruff 린트 오류 (cpp: clang++ -fsyntax-only)
    - --run-tests: pytest 실행 실패
    - 데이터에 없는 practice/ 항목 디렉토리 (보고만 하고 건드리지 않음)
PITFALLS.md 등 4대 표준 파일 검사는 doctree practice --check 가 담당한다.
"""

from __future__ import annotations

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from handcrafted.atomic import atomic_write_text
from handcrafted.catalog import Book, discover_books
from handcrafted.generator import SKELETON_DIR, WORK_FILES
from handcrafted.paths import Layout

REQUIRED_FILES = ("README.md", *WORK_FILES)
REPORT_NAME = "audit_report.txt"


@dataclass
class BookAudit:
    book: Book
    items: int = 0
    data_issues: int = 0
    missing: list[str] = field(default_factory=list)
    syntax_errors: list[str] = field(default_factory=list)
    lint_warnings: list[str] = field(default_factory=list)
    test_failures: list[str] = field(default_factory=list)
    untracked: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.data_issues or self.missing or self.syntax_errors or self.test_failures)


def _syntax_error(path: Path) -> str | None:
    try:
        compile(path.read_text(encoding="utf-8"), str(path), "exec")
    except SyntaxError as syntax_err:
        return f"줄 {syntax_err.lineno}: {syntax_err.msg}"
    except (ValueError, UnicodeDecodeError, OSError) as err:
        return str(err)
    return None


def _tool_available(exe: Path | None) -> bool:
    if not exe or not exe.is_file():
        return False
    try:
        result = subprocess.run([str(exe), "--version"], capture_output=True, timeout=3)
        return result.returncode == 0
    except Exception:
        return False


def _ruff_lint(ruff_exe: Path | None, path: Path) -> list[str]:
    if not ruff_exe or not path.is_file():
        return []
    result = subprocess.run([str(ruff_exe), "check", "--no-cache", str(path), "--quiet"], capture_output=True, text=True)
    if result.returncode != 0 and result.stdout.strip():
        return [line.strip() for line in result.stdout.strip().splitlines() if line.strip()]
    return []


def _run_test(item_path: Path, runner_exe: Path, *, use_pytest: bool = False) -> str | None:
    test_file = item_path / "test_main.py" if (item_path / "test_main.py").is_file() else item_path / "test.py"
    if not test_file.is_file():
        return "테스트 파일 없음"
    command = [str(runner_exe), "-p", "no:cacheprovider", test_file.name] if use_pytest else [str(runner_exe), test_file.name]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(item_path) + (os.pathsep + env.get("PYTHONPATH", "") if env.get("PYTHONPATH") else "")
    addopts = env.get("PYTEST_ADDOPTS", "")
    if "no:cacheprovider" not in addopts:
        env["PYTEST_ADDOPTS"] = f"{addopts} -p no:cacheprovider".strip()
    try:
        process = subprocess.run(command, cwd=item_path, env=env, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return "시간 초과 (>30s)"
    if process.returncode == 0:
        return None
    output_lines = (process.stderr or process.stdout).strip().splitlines()
    return output_lines[-1] if output_lines else f"종료 코드 {process.returncode}"


def audit_book(layout: Layout, book: Book, *, run_tests: bool = False) -> BookAudit:
    report = book.load()
    result = BookAudit(book=book, items=len(report.items), data_issues=len(report.issues))
    expected_items: set[tuple[str, str]] = set()
    runnable_dirs: list[Path] = []
    found_ruff = layout.find_ruff()
    ruff_exe = found_ruff if _tool_available(found_ruff) else None
    python_exe = layout.find_python(book.rel.name)
    pytest_exe = layout.find_pytest(book.rel.name)
    use_pytest = _tool_available(pytest_exe)
    runner_exe = pytest_exe if use_pytest and pytest_exe is not None else python_exe

    for item in report.items:
        expected_items.add((item.section_dir, item.item_dir))
        item_path = book.practice_dir / item.section_dir / item.item_dir
        if not item_path.is_dir():
            result.missing.append(f"{layout.rel(item_path)}/ (미생성)")
            continue
        result.missing += [
            layout.rel(item_path / required_name)
            for required_name in REQUIRED_FILES
            if not (item_path / required_name).is_file()
        ]
        for file_name in ("main.py", "test_main.py"):
            work_file = item_path / file_name
            if work_file.is_file():
                if error_msg := _syntax_error(work_file):
                    result.syntax_errors.append(f"{layout.rel(work_file)} ({error_msg})")
                lint_issues = _ruff_lint(ruff_exe, work_file)
                for issue in lint_issues:
                    result.lint_warnings.append(f"{layout.rel(work_file)}: {issue}")
        if (item_path / "test_main.py").is_file() or (item_path / "test.py").is_file():
            runnable_dirs.append(item_path)

    if run_tests:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(_run_test, item_dir, runner_exe, use_pytest=use_pytest) for item_dir in runnable_dirs]
            for item_dir, future in zip(runnable_dirs, futures, strict=True):
                error_msg = future.result()
                if error_msg:
                    result.test_failures.append(f"{layout.rel(item_dir)} ({error_msg})")

    if book.practice_dir.is_dir():
        for main_file in sorted(book.practice_dir.rglob("main.py")):
            rel_parts = main_file.parent.relative_to(book.practice_dir).parts
            if SKELETON_DIR in rel_parts:
                continue
            if len(rel_parts) != 2 or tuple(rel_parts) not in expected_items:
                result.untracked.append(layout.rel(main_file.parent))
    return result


def audit_all(layout: Layout, book_filter: str | None = None, *, run_tests: bool = False) -> list[BookAudit]:
    books = discover_books(layout)
    if book_filter:
        books = [book for book in books if book_filter.lower() in f"{book.rel} {book.title}".lower()]
    return [audit_book(layout, book, run_tests=run_tests) for book in books]


def format_audit(results: list[BookAudit]) -> str:
    lines = [
        "| 도서 | 항목 | 데이터 오류 | 누락 | 구문 오류 | 린트 경고 | 테스트 실패 | 데이터 외 항목 |",
        "|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
    ]
    for audit_result in results:
        cells = (
            audit_result.book.rel,
            audit_result.items,
            audit_result.data_issues,
            len(audit_result.missing),
            len(audit_result.syntax_errors),
            len(audit_result.lint_warnings),
            len(audit_result.test_failures),
            len(audit_result.untracked),
        )
        lines.append("| " + " | ".join(map(str, cells)) + " |")
    for audit_result in results:
        sections = (
            ("누락", audit_result.missing),
            ("구문 오류", audit_result.syntax_errors),
            ("린트 경고", audit_result.lint_warnings),
            ("테스트 실패", audit_result.test_failures),
            ("데이터 외 항목(변경 안 함)", audit_result.untracked),
        )
        for label, entries in sections:
            if entries:
                lines.append(f"\n[{audit_result.book.rel}] {label} {len(entries)}건")
                lines += [f"  - {entry}" for entry in entries]
    if not results:
        lines.append("\n감사할 도서가 없습니다 (content_data/<도서>/*.txt 없음).")
    return "\n".join(lines)


def write_report(layout: Layout, text: str) -> Path:
    """cpp와 같이 프로젝트 루트에 audit_report.txt 를 저장한다."""
    path = layout.root / REPORT_NAME
    atomic_write_text(path, text + "\n")
    return path
