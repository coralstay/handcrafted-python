# ---
# title: handcrafted.audit
# description: practice/ 전수 무결성 감사(NFC 도서 필터, 도서 단위 배치 ruff JSON 린트, 구문·RecursionError·타임아웃 격리)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 audit.py는 (1) audit_all 필터에 NFC 정규화가 빠져 macOS NFD 한글 도서명이 매칭 실패했고,
#   (2) 파일마다 ruff 서브프로세스를 20,000회 개별 기동하며 타임아웃도 없었고(EC-35),
#   (3) 극단 중첩 구문의 RecursionError를 미포착하며 exe 축약어를 사용했다(#9).
#   참고: 스티브 맥코넬 『Code Complete 2』 §11·§25(배치 성능 튜닝),
#   대니얼 J. 바렛 『Efficient Linux at the Command Line』(배치 파이프라인),
#   Unicode UAX #15 (https://www.unicode.org/reports/tr15/).
# [동작] 도서별 항목 누락·구문 오류·도서 단위 배치 ruff 경고·선택적 pytest 실행을 병렬 수행하고 보고서를 원자 저장한다.
# [확인] scripts/tests/test_handcrafted.py, test_reliability_pbt.py, test_advanced_quality.py(NFD·권한거부·피트니스)로 검증한다.
# [한계] ruff가 PATH 또는 .venv에 없으면 린트 경고 단계는 건너뛰고 구문·누락·테스트 감사만 수행한다.

"""practice/ 전수 감사 (구문, 배치 ruff 린트, 전체 테스트, audit_report.txt)."""

from __future__ import annotations

import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from handcrafted.atomic import atomic_write_text
from handcrafted.catalog import Book, discover_books
from handcrafted.domain.text_norm import normalize_nfc
from handcrafted.generator import SKELETON_DIR, WORK_FILES
from handcrafted.paths import Layout

REQUIRED_FILES = ("README.md", *WORK_FILES)
REPORT_NAME = "audit_report.txt"
_RUFF_BATCH_SIZE = 400
_RUFF_TIMEOUT_SECONDS = 60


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
    except (ValueError, UnicodeDecodeError, OSError, RecursionError) as err:
        return str(err)
    return None


def _tool_available(executable_path: Path | None) -> bool:
    if not executable_path or not executable_path.is_file():
        return False
    try:
        result = subprocess.run([str(executable_path), "--version"], capture_output=True, timeout=3)
        return result.returncode == 0
    except Exception:
        return False


def _ruff_lint_batch(ruff_executable: Path | None, file_paths: list[Path], layout: Layout) -> list[str]:
    """파일 목록을 청크 단위 단일 ruff JSON 호출로 일괄 린트한다 (EC-35)."""  # ---- 1
    if not ruff_executable or not file_paths:
        return []
    warnings_out: list[str] = []
    for start_idx in range(0, len(file_paths), _RUFF_BATCH_SIZE):
        chunk = [str(file_path) for file_path in file_paths[start_idx : start_idx + _RUFF_BATCH_SIZE]]
        command = [str(ruff_executable), "check", "--no-cache", "--output-format=json", *chunk]
        try:
            completed = subprocess.run(command, capture_output=True, text=True, timeout=_RUFF_TIMEOUT_SECONDS)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if completed.returncode == 0 or not completed.stdout.strip():
            continue
        warnings_out.extend(_parse_ruff_json_output(completed.stdout, layout))
    return warnings_out


def _parse_ruff_json_output(raw_stdout: str, layout: Layout) -> list[str]:
    try:
        entries = json.loads(raw_stdout)
    except json.JSONDecodeError:
        return [line.strip() for line in raw_stdout.splitlines() if line.strip()]
    if not isinstance(entries, list):
        return []
    formatted: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        filename = str(entry.get("filename") or "")
        rel_label = layout.rel(Path(filename)) if filename else "-"
        location = entry.get("location") or {}
        row = location.get("row", 0) if isinstance(location, dict) else 0
        code = entry.get("code") or "RUFF"
        message = entry.get("message") or ""
        formatted.append(f"{rel_label}: {code} (줄 {row}) {message}")
    return formatted


def _run_test(item_path: Path, runner_executable: Path, *, use_pytest: bool = False) -> str | None:
    test_file = item_path / "test_main.py" if (item_path / "test_main.py").is_file() else item_path / "test.py"
    if not test_file.is_file():
        return "테스트 파일 없음"
    command = (
        [str(runner_executable), "-p", "no:cacheprovider", test_file.name]
        if use_pytest
        else [str(runner_executable), test_file.name]
    )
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


def _inspect_item_files(
    layout: Layout,
    item_path: Path,
    result: BookAudit,
    lint_targets: list[Path],
    runnable_dirs: list[Path],
) -> None:
    result.missing.extend(
        layout.rel(item_path / required_name)
        for required_name in REQUIRED_FILES
        if not (item_path / required_name).is_file()
    )
    for file_name in ("main.py", "test_main.py"):
        work_file = item_path / file_name
        if not work_file.is_file():
            continue
        if error_msg := _syntax_error(work_file):
            result.syntax_errors.append(f"{layout.rel(work_file)} ({error_msg})")
        else:
            lint_targets.append(work_file)
    if (item_path / "test_main.py").is_file() or (item_path / "test.py").is_file():
        runnable_dirs.append(item_path)


def _find_untracked_items(layout: Layout, book: Book, expected_items: set[tuple[str, str]]) -> list[str]:
    if not book.practice_dir.is_dir():
        return []
    untracked: list[str] = []
    for main_file in sorted(book.practice_dir.rglob("main.py")):
        rel_parts = main_file.parent.relative_to(book.practice_dir).parts
        if SKELETON_DIR in rel_parts:
            continue
        if len(rel_parts) != 2 or tuple(rel_parts) not in expected_items:
            untracked.append(layout.rel(main_file.parent))
    return untracked


def _run_audit_test_batch(
    layout: Layout,
    runnable_dirs: list[Path],
    runner_executable: Path,
    *,
    use_pytest: bool,
) -> list[str]:
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(_run_test, item_dir, runner_executable, use_pytest=use_pytest) for item_dir in runnable_dirs]
        for item_dir, future in zip(runnable_dirs, futures):
            if error_msg := future.result():
                failures.append(f"{layout.rel(item_dir)} ({error_msg})")
    return failures


def audit_book(layout: Layout, book: Book, *, run_tests: bool = False) -> BookAudit:
    """단일 도서의 누락·구문·배치 린트·테스트·미추적 항목을 감사한다."""
    report = book.load()
    result = BookAudit(book=book, items=len(report.items), data_issues=len(report.issues))
    expected_items: set[tuple[str, str]] = set()
    lint_targets: list[Path] = []
    runnable_dirs: list[Path] = []

    found_ruff = layout.find_ruff()
    ruff_executable = found_ruff if _tool_available(found_ruff) else None
    python_executable = layout.find_python(book.rel.name)
    pytest_executable = layout.find_pytest(book.rel.name)
    use_pytest = _tool_available(pytest_executable)
    runner_executable = pytest_executable if use_pytest and pytest_executable is not None else python_executable

    for item in report.items:
        expected_items.add((item.section_dir, item.item_dir))
        item_path = book.practice_dir / item.section_dir / item.item_dir
        if not item_path.is_dir():
            result.missing.append(f"{layout.rel(item_path)}/ (미생성)")
            continue
        _inspect_item_files(layout, item_path, result, lint_targets, runnable_dirs)

    result.lint_warnings.extend(_ruff_lint_batch(ruff_executable, lint_targets, layout))

    if run_tests and runnable_dirs:
        result.test_failures.extend(
            _run_audit_test_batch(layout, runnable_dirs, runner_executable, use_pytest=use_pytest)
        )

    result.untracked.extend(_find_untracked_items(layout, book, expected_items))
    return result


def audit_all(layout: Layout, book_filter: str | None = None, *, run_tests: bool = False) -> list[BookAudit]:
    """전체 또는 NFC 정규화 필터 일치 도서를 감사한다 (EC-35)."""  # ---- 2
    books = discover_books(layout)
    if book_filter:
        normalized_filter = normalize_nfc(book_filter).lower()
        books = [
            book for book in books if normalized_filter in normalize_nfc(f"{book.rel} {book.title}").lower()
        ]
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
    """프로젝트 루트에 audit_report.txt 를 원자적으로 저장한다."""
    path = layout.root / REPORT_NAME
    atomic_write_text(path, text + "\n")
    return path


# ======== 노트 ========
# 1 도서 단위 배치 ruff JSON 실행
#   설명: 파일당 개별 서브프로세스(최대 20,000회)를 400파일 청크 배치 호출 + 60초 타임아웃으로 전환했다.
#   관련: scripts/tests/test_reliability_pbt.py, 『Code Complete 2』 §25
#   개념: 배치 서브프로세스 최적화
# 2 NFC 정규화 도서 필터링
#   설명: macOS NFD 한글 인자로 `hc audit`를 호출해도 NFC 도서명과 정확히 일치시킨다.
#   관련: https://www.unicode.org/reports/tr15/, scripts/tests/test_advanced_quality.py
#   개념: Unicode NFC 정규화
