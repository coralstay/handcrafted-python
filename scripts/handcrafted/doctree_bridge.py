"""doctree CLI 호출 (handcrafted-cpp와 같은 doctree 종속 부분).

doctree practice <practice/<도서>>          PITFALLS.md · .skeleton/ 보강 (README·main·test가 이미 있으면 보존)
doctree practice <practice/<도서>> --check  README.md · PITFALLS.md · main.* · test.* 4대 파일 검사
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

DOCTREE_ENV = "HANDCRAFTED_DOCTREE"


@dataclass(frozen=True)
class DoctreeResult:
    ok: bool
    output: str


def doctree_bin() -> str | None:
    """doctree 실행 파일 경로 (HANDCRAFTED_DOCTREE 환경 변수 → PATH → 프로젝트/형제 .venv)."""
    if DOCTREE_ENV in os.environ:
        return os.environ[DOCTREE_ENV] or None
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


def _call(*args: str) -> DoctreeResult:
    exe = doctree_bin()
    if exe is None:
        return DoctreeResult(False, "doctree 실행 파일을 찾을 수 없습니다 (PATH 또는 HANDCRAFTED_DOCTREE 확인).")
    proc = subprocess.run([exe, *args], capture_output=True, text=True)
    return DoctreeResult(proc.returncode == 0, (proc.stdout + proc.stderr).strip())


def practice_check(target: Path) -> DoctreeResult:
    return _call("practice", str(target), "--check")


def practice_backfill(target: Path) -> DoctreeResult:
    """누락된 PITFALLS.md·.skeleton/ 을 doctree practice로 채우고 --check로 확인한다.

    doctree practice는 보강할 것이 없으면 종료 코드 1을 돌려주므로, 최종 판정은 --check 결과로 한다.
    """
    if practice_check(target).ok:
        return DoctreeResult(True, "이미 4대 표준 파일이 모두 있습니다.")
    filled = _call("practice", str(target))
    checked = practice_check(target)
    return DoctreeResult(checked.ok, "\n".join(x for x in (filled.output, checked.output) if x))


def run_snippets(root: Path, args: list[str] | None = None) -> int:
    """doctree snippet 명령을 위임 호출하거나, doctree 미설치 시 로컬에서 @snippet을 검색한다."""
    argv = list(args or [])
    exe = doctree_bin()
    if exe is not None:
        has_path = any(a == "--path" or a.startswith("--path=") for a in argv)
        is_help = any(a in ("-h", "--help") for a in argv)
        cmd = [exe, "snippet", *([] if (has_path or is_help) else ["--path", str(root)]), *argv]
        return subprocess.call(cmd, cwd=root)

    skip_parts = {".skeleton", "__pycache__", "cases"}
    positional = [arg for arg in argv if not arg.startswith("-")]
    query = positional[0] if positional else "@snippet"
    for folder in (root / "practice", root / "tips"):
        if not folder.is_dir():
            continue
        for fpath in sorted(folder.rglob("*")):
            if not fpath.is_file() or fpath.suffix not in {".py", ".md"}:
                continue
            rel_parts = fpath.relative_to(folder).parts
            if any(part in skip_parts or part.startswith(".") for part in rel_parts):
                continue
            for lineno, line in enumerate(fpath.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if query in line:
                    print(f"{fpath.relative_to(root)}:{lineno}:{line}")
    return 0
