"""실습 실행기 (scripts/run.py · scripts/test.py · scripts/reset.py 대응).

run    항목의 main.py 실행 (도서별 요구 환경 자동 검사)
test   항목의 test_main.py/test.py 를 pytest로 실행. 장·도서·practice/ 디렉토리를 주면 하위 항목 전체 일괄 실행
reset  항목(또는 장·도서 하위 전체)의 작업 파일을 .skeleton/ 초기 상태로 원자적 복원
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

from handcrafted.atomic import atomic_write_bytes
from handcrafted.catalog import book_for_practice_path
from handcrafted.generator import SKELETON_DIR
from handcrafted.paths import Layout


def _item_dirs(target: Path) -> list[Path]:
    """target이 실습 항목이면 [target], 상위 디렉토리면 main.py를 가진 하위 항목 전체를 반환한다."""
    if (target / "main.py").is_file():
        return [target]
    return sorted(
        main_file.parent
        for main_file in target.rglob("main.py")
        if SKELETON_DIR not in main_file.parts
        and not any(part.startswith(".") for part in main_file.relative_to(target).parts)
    )


def _check_env(layout: Layout, target: Path) -> None:
    """실습 대상의 도서 환경 종속성을 확인하고 누락된 패키지가 있으면 안내한다."""
    resolved = book_for_practice_path(layout, target)
    if not resolved:
        return
    book, _ = resolved
    missing = book.check_environment(layout)
    if missing:
        print(
            f"[!] 도서 '{book.title}' 실습에 필요한 패키지가 누락되어 있습니다: {', '.join(missing)}", file=sys.stderr
        )
        recommended_extra = book.extras[0] if book.extras else "data"
        print(
            f"[i] 권장 설치: uv pip install {' '.join(missing)} (또는 pip install -e .[{recommended_extra}])\n",
            file=sys.stderr,
        )


def _pytest_available(pytest_exe: Path | None) -> bool:
    if not pytest_exe or not pytest_exe.is_file():
        return False
    try:
        result = subprocess.run([str(pytest_exe), "--version"], capture_output=True, timeout=3)
        return result.returncode == 0
    except Exception:
        return False


def _item_env(item_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(item_dir) + (os.pathsep + env.get("PYTHONPATH", "") if env.get("PYTHONPATH") else "")
    addopts = env.get("PYTEST_ADDOPTS", "")
    if "no:cacheprovider" not in addopts:
        env["PYTEST_ADDOPTS"] = f"{addopts} -p no:cacheprovider".strip()
    return env


def run(layout: Layout, raw_target: str, args: list[str]) -> int:
    """항목의 main.py(또는 지정한 .py 파일)를 항목 디렉토리에서 실행한다."""
    target = layout.practice_target(raw_target)
    script = target if target.is_file() else target / "main.py"
    if not script.is_file():
        print(f"실행할 main.py를 찾을 수 없습니다: {layout.rel(target)}", file=sys.stderr)
        return 1

    _check_env(layout, script.parent)

    resolved = book_for_practice_path(layout, script.parent)
    book_name = resolved[0].rel.name if resolved else None
    python_exe = layout.find_python(book_name)

    return subprocess.call([str(python_exe), script.name, *args], cwd=script.parent, env=_item_env(script.parent))


def _run_single_test(layout: Layout, item_dir: Path, pytest_exe: Path | None, python_exe: Path) -> int:
    """항목 하나에 대해 pytest(또는 test_main.py)를 실행한다."""
    test_file = item_dir / "test_main.py"
    if not test_file.is_file():
        test_file = item_dir / "test.py"
    if not test_file.is_file():
        print(f"테스트 파일을 찾을 수 없습니다: {layout.rel(item_dir)}", file=sys.stderr)
        return 1

    env = _item_env(item_dir)
    if _pytest_available(pytest_exe):
        return subprocess.call([str(pytest_exe), "-p", "no:cacheprovider", test_file.name, "-v"], cwd=item_dir, env=env)
    return subprocess.call([str(python_exe), test_file.name], cwd=item_dir, env=env)


def test(layout: Layout, raw_target: str, extra_args: list[str] | None = None) -> int:
    """항목의 테스트를 실행한다. 장·도서 디렉토리를 주면 하위 항목 전체를 실행하고 요약한다."""
    target = layout.practice_target(raw_target)
    resolved = book_for_practice_path(layout, target if target.is_dir() else target.parent)
    book_name = resolved[0].rel.name if resolved else None

    _check_env(layout, target if target.is_dir() else target.parent)

    python_exe = layout.find_python(book_name)
    pytest_exe = layout.find_pytest(book_name)
    use_pytest = _pytest_available(pytest_exe)

    if target.is_file():
        cmd = (
            [str(pytest_exe), "-p", "no:cacheprovider", target.name, *(extra_args or [])]
            if use_pytest
            else [str(python_exe), target.name, *(extra_args or [])]
        )
        return subprocess.call(cmd, cwd=target.parent, env=_item_env(target.parent))

    item_dirs = _item_dirs(target)
    if not item_dirs:
        print(f"실습 항목(main.py)을 찾을 수 없습니다: {layout.rel(target)}", file=sys.stderr)
        return 1

    if len(item_dirs) == 1:
        return _run_single_test(layout, item_dirs[0], pytest_exe if use_pytest else None, python_exe)

    failed_items: list[str] = []
    for item_dir in item_dirs:
        test_file = item_dir / "test_main.py" if (item_dir / "test_main.py").is_file() else item_dir / "test.py"
        if not test_file.is_file():
            print(f"[FAIL] {layout.rel(item_dir)} (테스트 파일 없음)")
            failed_items.append(layout.rel(item_dir))
            continue

        command = (
            [str(pytest_exe), "-p", "no:cacheprovider", test_file.name, "-q"]
            if use_pytest
            else [str(python_exe), test_file.name]
        )
        process = subprocess.run(command, cwd=item_dir, env=_item_env(item_dir), capture_output=True, text=True)
        status_label = "PASS" if process.returncode == 0 else "FAIL"
        print(f"[{status_label}] {layout.rel(item_dir)}")
        if process.returncode != 0:
            failed_items.append(layout.rel(item_dir))
            if process.stderr.strip() or process.stdout.strip():
                print(process.stderr.rstrip() or process.stdout.rstrip(), file=sys.stderr)

    print(f"\n총 {len(item_dirs)}개 · 통과 {len(item_dirs) - len(failed_items)}개 · 실패 {len(failed_items)}개")
    return 1 if failed_items else 0


def reset(layout: Layout, raw_target: str) -> int:
    """실습 과제(main.py / test_main.py 등)를 초기 스켈레톤(.skeleton/) 상태로 원자적 복원한다."""
    target = layout.practice_target(raw_target)
    if not target.is_dir():
        print(f"실습 디렉토리를 찾을 수 없습니다: {raw_target}", file=sys.stderr)
        return 1

    skeleton_dirs = (
        [target / SKELETON_DIR]
        if (target / SKELETON_DIR).is_dir()
        else sorted(candidate for candidate in target.rglob(SKELETON_DIR) if candidate.is_dir())
    )
    if not skeleton_dirs:
        print(f"초기화할 {SKELETON_DIR}/ 디렉토리를 찾을 수 없습니다: {layout.rel(target)}", file=sys.stderr)
        return 1

    for skeleton_dir in skeleton_dirs:
        item_dir = skeleton_dir.parent
        for source_file in sorted(skeleton_dir.rglob("*")):
            if not source_file.is_file():
                continue
            rel_path = source_file.relative_to(skeleton_dir)
            dest_file = item_dir / rel_path
            atomic_write_bytes(dest_file, source_file.read_bytes())
            if stat.S_IMODE(dest_file.stat().st_mode) != 0o644:
                dest_file.chmod(0o644)
        print(f"초기화 완료: {layout.rel(item_dir)}")
    return 0
