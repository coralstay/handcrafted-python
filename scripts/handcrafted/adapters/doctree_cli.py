# ---
# title: handcrafted.adapters.doctree_cli
# description: 외부 doctree CLI 실행 파일 탐색·타임아웃 방어 호출 및 순수 로컬 스니펫 파일 검색 어댑터
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 doctree_bridge.py가 하위 어댑터 계층에서 상위 handcrafted.cli.common.CLI_VERSION을 역방향 임포트하고
#   CLI UI 사용법 문자열(_SNIPPETS_USAGE)을 내장해 계층 역전(adapter -> cli)이 발생했으며,
#   스니펫 옵션 스캐너의 플래그-값 혼동(`--reviewer=--path`, `--verify=--help`)·다중 위치 인자·타임아웃 누락·
#   practice_check `--` 종결자 누락(CWE-88) 및 심링크 폴더(tips/practice) 경계 탈출 읽기(CWE-59)가 존재했다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』 Ch.7~8 (Dependency Rule · Ports & Adapters),
#   로버트 C. 마틴 『클린 소프트웨어』 Ch.11 (DIP · SDP), 스티브 맥코넬 『Code Complete 2』 §8·§11.7,
#   톰 롱 『굳코드 배드코드』 §4/§6, MITRE CWE-59/CWE-88, OWASP ASVS v5.0 V5.2.5/V5.3.2,
#   POSIX.1-2024 XBD §12.2 Guideline 10, ISO/IEC/IEEE 42010:2022.
# [동작] 외부 doctree 실행 파일 탐색, `--` 옵션 종결·단일 옵션-값 인식 스캐너·타임아웃(60s) 격리 호출 및
#   비심링크·비.bak·root 경계 검증 기반 로컬 스니펫 검색 결과(파일·줄번호·내용) 생성을 수행한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_reliability_pbt.py,
#   test_advanced_quality.py 및 계층 의존 검사 전수 통과.
# [한계] CLI 사용법 출력·버전 표시·옵션 파싱은 상위 계층 handcrafted.cli.snippets_cmds가 전담한다.

"""외부 doctree CLI 순수 서브프로세스·로컬 스니펫 검색 어댑터 (Layer 2, CLI 무의존)."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

DOCTREE_ENV = "HANDCRAFTED_DOCTREE"
DOCTREE_CALL_TIMEOUT_SECONDS = 60
_READ_NOFOLLOW_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
DOCTREE_VALUE_SNIPPET_FLAGS = frozenset({
    "--path",
    "--verify",
    "--reviewer",
    "--export-path",
    "--export-blog-dir",
})
DOCTREE_ONLY_SNIPPET_FLAGS = DOCTREE_VALUE_SNIPPET_FLAGS | frozenset({
    "--status",
    "--list",
    "--export",
    "--export-blog",
    "--include-unverified",
})
_SNIPPET_SKIP_PARTS = frozenset({".skeleton", "__pycache__", "cases"})


@dataclass(frozen=True)
class DoctreeResult:
    """외부 doctree CLI 호출 결과 값 객체."""

    ok: bool
    output: str


@dataclass(frozen=True)
class SnippetExecutionResult:
    """순수 스니펫 실행 결과(UI 포맷팅 없는 어댑터 반환 객체)."""

    returncode: int
    matches: tuple[tuple[Path, int, str], ...] = ()
    error_message: str = ""
    wants_help: bool = False
    wants_version: bool = False


def doctree_bin() -> str | None:
    """doctree 실행 파일 경로 (HANDCRAFTED_DOCTREE 환경 변수 → PATH → 프로젝트/형제 .venv)."""
    if DOCTREE_ENV in os.environ:
        return os.environ[DOCTREE_ENV].strip() or None
    which_bin = shutil.which("doctree")
    if which_bin:
        return which_bin
    from handcrafted.paths import DEFAULT_ROOT

    for candidate in (
        DEFAULT_ROOT / ".venv" / "bin" / "doctree",
        DEFAULT_ROOT.parent / "doctree" / ".venv" / "bin" / "doctree",
    ):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def call_doctree(*args: str) -> DoctreeResult:
    """외부 doctree CLI를 안전하게 호출하고 OSError·타임아웃을 DoctreeResult로 격리한다 (EC-35)."""  # ---- 1
    doctree_executable = doctree_bin()
    if doctree_executable is None:
        return DoctreeResult(False, "doctree 실행 파일을 찾을 수 없습니다 (PATH 또는 HANDCRAFTED_DOCTREE 확인).")
    try:
        completed_process = subprocess.run(
            [doctree_executable, *args],
            capture_output=True,
            text=True,
            timeout=DOCTREE_CALL_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return DoctreeResult(False, f"doctree 실행 시간 초과 (>{DOCTREE_CALL_TIMEOUT_SECONDS}s)")
    except OSError as exc:
        return DoctreeResult(False, f"doctree 실행 실패 ({doctree_executable}): {exc}")
    return DoctreeResult(completed_process.returncode == 0, (completed_process.stdout + completed_process.stderr).strip())


def _safe_practice_target_arg(target: Path) -> str | None:
    if str(target).startswith("-"):
        return None
    return str(target.resolve()) if not target.is_absolute() else str(target)


def practice_check(target: Path) -> DoctreeResult:
    """`doctree practice --check -- <target>`을 실행한다 (CWE-88 방어)."""
    safe_target = _safe_practice_target_arg(target)
    if safe_target is None:
        return DoctreeResult(False, f"하이픈(-)으로 시작하는 대상 경로는 거부합니다: {target}")
    return call_doctree("practice", "--check", "--", safe_target)


def practice_backfill(target: Path) -> DoctreeResult:
    """누락된 PITFALLS.md·.skeleton/ 을 doctree practice로 채우고 --check로 확인한다."""
    safe_target = _safe_practice_target_arg(target)
    if safe_target is None:
        return DoctreeResult(False, f"하이픈(-)으로 시작하는 대상 경로는 거부합니다: {target}")
    if practice_check(target).ok:
        return DoctreeResult(True, "이미 4대 표준 파일이 모두 있습니다.")
    filled = call_doctree("practice", "--", safe_target)
    checked = practice_check(target)
    return DoctreeResult(checked.ok, "\n".join(output_chunk for output_chunk in (filled.output, checked.output) if output_chunk))


def invoke_doctree_snippet(root: Path, argv: list[str], *, has_explicit_path: bool) -> int | None:
    """doctree 바이너리가 있으면 타임아웃 가드 하에 `doctree snippet`을 호출하고 종료코드를, 없으면 None을 반환한다."""
    doctree_executable = doctree_bin()
    if doctree_executable is None:
        return None
    command = [doctree_executable, "snippet", *([] if has_explicit_path else ["--path", str(root)]), *argv]
    try:
        return subprocess.call(command, cwd=root, timeout=DOCTREE_CALL_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return 124
    except OSError:
        return None


def _iter_matches_in_file(root: Path, file_path: Path, query: str) -> Iterator[tuple[Path, int, str]]:
    try:
        file_descriptor = os.open(str(file_path), _READ_NOFOLLOW_FLAGS)
    except OSError:
        return
    try:
        with os.fdopen(file_descriptor, "rb") as file_handle:
            if not stat.S_ISREG(os.fstat(file_handle.fileno()).st_mode):
                return
            lines = file_handle.read().decode("utf-8", errors="ignore").splitlines()
    except OSError:
        return
    relative_path = file_path.relative_to(root)
    for lineno, line in enumerate(lines, 1):
        if query in line:
            yield relative_path, lineno, line


def _should_descend_snippet_dir(parent_dir: Path, dir_name: str) -> bool:
    if dir_name in _SNIPPET_SKIP_PARTS or dir_name.startswith(".") or dir_name.casefold().endswith(".bak"):
        return False
    return not (parent_dir / dir_name).is_symlink()


def _is_safe_snippet_file(file_path: Path, resolved_root: Path) -> bool:
    if file_path.name.casefold().endswith(".bak"):
        return False
    if file_path.is_symlink() or not file_path.is_file() or file_path.suffix not in {".py", ".md"}:
        return False
    return file_path.resolve().is_relative_to(resolved_root)


def _iter_folder_snippet_matches(
    root: Path,
    resolved_root: Path,
    folder: Path,
    query: str,
) -> Iterator[tuple[Path, int, str]]:
    for walk_root, dir_names, file_names in os.walk(folder, followlinks=False):
        walk_path = Path(walk_root)
        dir_names[:] = sorted(dir_name for dir_name in dir_names if _should_descend_snippet_dir(walk_path, dir_name))
        for filename in sorted(file_names):
            file_path = walk_path / filename
            if _is_safe_snippet_file(file_path, resolved_root):
                yield from _iter_matches_in_file(root, file_path, query)


def iter_local_snippet_matches(root: Path, query: str) -> Iterator[tuple[Path, int, str]]:
    """practice/·tips/ 아래 비심링크·비.bak·경계 내 정규 .py/.md 파일에서 query 일치 줄을 순수 생성한다."""
    if root.is_symlink():
        return
    resolved_root = root.resolve()
    for folder in (root / "practice", root / "tips"):
        if folder.is_symlink() or not folder.is_dir() or not folder.resolve().is_relative_to(resolved_root):
            continue
        yield from _iter_folder_snippet_matches(root, resolved_root, folder, query)


@dataclass(frozen=True)
class _ScannedSnippetOptions:
    wants_help: bool
    wants_version: bool
    unknown_option: str | None
    has_explicit_path: bool
    positionals: tuple[str, ...]


def _split_delimiter(argv: list[str]) -> tuple[list[str], list[str]]:
    if "--" in argv:
        delimiter_index = argv.index("--")
        return argv[:delimiter_index], argv[delimiter_index + 1 :]
    return argv, []


def _scan_snippet_leading_options(leading_options: list[str]) -> _ScannedSnippetOptions:
    """값-소유 옵션을 인식하는 단일 스캐너로 도움말·버전·미등록 옵션·--path·위치 인자를 정확히 분류한다 (CWE-88)."""
    wants_help = False
    wants_version = False
    unknown_option: str | None = None
    has_explicit_path = False
    positionals: list[str] = []
    token_index = 0

    while token_index < len(leading_options):
        token = leading_options[token_index]
        if token in DOCTREE_VALUE_SNIPPET_FLAGS:
            has_explicit_path = has_explicit_path or (token == "--path")
            token_index += 2
            continue
        if token in ("-h", "--help"):
            wants_help = True
        elif token == "--version":
            wants_version = True
        elif token.startswith("-"):
            flag_name = token.split("=", 1)[0]
            if flag_name not in DOCTREE_ONLY_SNIPPET_FLAGS:
                unknown_option = unknown_option or token
            elif flag_name == "--path":
                has_explicit_path = True
        else:
            positionals.append(token)
        token_index += 1

    return _ScannedSnippetOptions(
        wants_help=wants_help,
        wants_version=wants_version,
        unknown_option=unknown_option,
        has_explicit_path=has_explicit_path,
        positionals=tuple(positionals),
    )


def _find_unknown_snippet_option(leading_options: list[str]) -> str | None:
    return _scan_snippet_leading_options(leading_options).unknown_option


def _parse_fallback_query(argv: list[str]) -> tuple[str | None, int, str]:
    if not argv:
        return "@snippet", 0, ""
    first = argv[0]
    flag_name = first.split("=", 1)[0]
    if flag_name in DOCTREE_ONLY_SNIPPET_FLAGS:
        return None, 1, f"doctree CLI가 설치되어 있지 않아 '{flag_name}' 옵션을 실행할 수 없습니다."
    if first == "--":
        rest = argv[1:]
        if not rest:
            return "@snippet", 0, ""
        if len(rest) != 1 or not rest[0] or "\n" in rest[0]:
            return None, 2, "스니펫 검색어는 개행 없는 단일 인자여야 합니다."
        return rest[0], 0, ""
    if first.startswith("-"):
        return None, 2, f"알 수 없는 옵션입니다: {first}"
    if len(argv) != 1 or not first or "\n" in first:
        return None, 2, "스니펫 검색어는 개행 없는 단일 인자여야 합니다."
    return first, 0, ""


def execute_snippet_command(root: Path, args: list[str] | None = None) -> SnippetExecutionResult:
    """doctree snippet 위임 또는 순수 오프라인 로컬 검색을 실행해 구조화 결과를 반환한다."""
    argv = list(args or [])
    leading_options, trailing_positionals = _split_delimiter(argv)
    scanned = _scan_snippet_leading_options(leading_options)
    if scanned.wants_help:
        return SnippetExecutionResult(returncode=0, wants_help=True)
    if scanned.wants_version:
        return SnippetExecutionResult(returncode=0, wants_version=True)
    if scanned.unknown_option is not None:
        return SnippetExecutionResult(returncode=2, error_message=f"알 수 없는 옵션입니다: {scanned.unknown_option}")

    all_positionals = [*scanned.positionals, *trailing_positionals]
    if len(all_positionals) > 1 or any(not operand or "\n" in operand for operand in all_positionals):
        return SnippetExecutionResult(returncode=2, error_message="스니펫 검색어는 개행 없는 단일 인자여야 합니다.")

    delegated_returncode = invoke_doctree_snippet(root, argv, has_explicit_path=scanned.has_explicit_path)
    if delegated_returncode is not None:
        return SnippetExecutionResult(returncode=delegated_returncode)

    query, status_code, error_message = _parse_fallback_query(argv)
    if query is None:
        return SnippetExecutionResult(returncode=status_code, error_message=error_message)
    return SnippetExecutionResult(returncode=0, matches=tuple(iter_local_snippet_matches(root, query)))


__all__ = [
    "DOCTREE_CALL_TIMEOUT_SECONDS",
    "DOCTREE_ENV",
    "DOCTREE_ONLY_SNIPPET_FLAGS",
    "DOCTREE_VALUE_SNIPPET_FLAGS",
    "DoctreeResult",
    "SnippetExecutionResult",
    "call_doctree",
    "doctree_bin",
    "execute_snippet_command",
    "invoke_doctree_snippet",
    "iter_local_snippet_matches",
    "practice_backfill",
    "practice_check",
]

# ======== 노트 ========
# 1 외부 실행 파일 장애 격리
#   설명: HANDCRAFTED_DOCTREE가 잘못된 경로일 때 FileNotFoundError로 중단되지 않고 DoctreeResult(False, ...)를 반환한다.
#   관련: scripts/tests/test_advanced_quality.py, 『Code Complete 2』 §8.1
#   개념: 경계 예외 격리
