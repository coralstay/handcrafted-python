# ---
# title: handcrafted.runner
# description: 학습자 실습 실행(run)·pytest 일괄 검증(test, 타임아웃)·.skeleton/ 원자적 초기화(reset, 심링크 탈출 차단 및 락)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 runner.py는 (1) reset 시 .skeleton/·대상·상위 디렉터리 심링크 탈출(EC-02 · CWE-59), _plan_skeleton_restore의 practice/ 루트 경계 누락, 검증 전 부분 덮어쓰기,
#   상위 경로에 일반 파일이 디렉터리 생성을 막는 FileExistsError 충돌이 발생했고,
#   (2) test()의 무검증 extra_args를 통한 practice/ 외부 임의 테스트 파일 실행(CWE-22 · CWE-88), 심링크 test_main.py 경계 탈출 실행(CWE-59),
#   (3) run()/test()/reset()의 *.bak 격리 파일/디렉터리 실행·복원·덮어쓰기 우회 및 비-.py/.skeleton/ 직접 실행 허용,
#   (4) run/test의 -B/-- 누락으로 인한 하이픈 옵션 인젝션·__pycache__ 오염(POSIX Guideline 10)과 배치 무한대기(EC-35)가 존재했다.
#   참고: 마틴 파울러 『리팩터링 2판』(Split Phase · Parameterize Function), 스티브 맥코넬 『Code Complete 2』 §8(방어적 프로그래밍),
#   마틴 클레프만 『데이터 중심 어플리케이션 설계』 §7, 톰 롱 『굳코드 배드코드』 §6,
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』, 대니얼 J. 바렛 『Efficient Linux at the Command Line』,
#   OWASP ASVS v5.0 V5.2.5/V5.3.2, NIST SP 800-218 SSDF PW.7/PW.8,
#   POSIX.1-2024 XBD 12.2 Guideline 10 / rename(2) / mkdir(2) EEXIST, clig.dev (#errors), CWE-22/CWE-59/CWE-88, ISO/IEC 25010:2023.
# [동작] SafePracticePath와 상위 심링크·*.bak·.py·.skeleton/ 가드 하에서 안전 대상만 python -B -- 및 pytest -- 로 실행하고,
#   test()는 화이트리스트 허용 필터·리포팅 옵션만 통과시키며(외부 경로·--·플러그인/설정 주입 차단, 배치 30s 타임아웃),
#   reset()은 workspace_lock 하에서 practice/ 루트·상위 심링크·*.bak·충돌을 사전 검증한 뒤 원자 복원한다.
# [확인] scripts/tests/test_handcrafted.py, test_reliability_pbt.py, test_advanced_quality.py(동시성·TOCTOU·장애주입)로 검증한다.
# [한계] 단일 항목 대화형 run/test는 학습자 입력을 위해 고정 타임아웃을 강제하지 않고 배치 모드에만 30초 제한을 적용한다.

"""실습 실행기 (scripts/run.py · scripts/test.py · scripts/reset.py 대응)."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

from handcrafted.atomic import atomic_write_bytes, workspace_lock
from handcrafted.catalog import book_for_practice_path
from handcrafted.generator import PRACTICE_LOCK_NAME, SKELETON_DIR, WRITABLE
from handcrafted.paths import Layout

BATCH_TEST_TIMEOUT_SECONDS = 30
_READ_NOFOLLOW_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
_SAFE_PYTEST_BOOL_FLAGS = frozenset({
    "-v",
    "-vv",
    "-vvv",
    "-q",
    "-qq",
    "-s",
    "-x",
    "--exitfirst",
    "--lf",
    "--last-failed",
    "--ff",
    "--failed-first",
    "--no-header",
    "--no-summary",
    "--verbose",
    "--quiet",
})
_SAFE_PYTEST_VALUE_FLAGS = frozenset({
    "-k",
    "-m",
    "-r",
    "--maxfail",
    "--tb",
    "--durations",
    "--durations-min",
    "--capture",
})


def _has_bak_part(path: Path) -> bool:
    return any(part.casefold().endswith(".bak") for part in path.parts)


def _has_symlink_between(boundary_root: Path, target: Path) -> bool:
    if boundary_root.is_symlink():
        return True
    resolved_boundary = boundary_root.resolve()
    for anchor in (boundary_root, resolved_boundary):
        try:
            rel_parts = target.relative_to(anchor).parts
        except ValueError:
            continue
        current = anchor
        for part in rel_parts:
            current = current / part
            if current.is_symlink():
                return True
        return not target.resolve().is_relative_to(resolved_boundary)
    return True


def _read_regular_bytes_nofollow(file_path: Path) -> bytes | None:
    try:
        file_descriptor = os.open(str(file_path), _READ_NOFOLLOW_FLAGS)
    except OSError:
        return None
    try:
        with os.fdopen(file_descriptor, "rb") as file_handle:
            if not stat.S_ISREG(os.fstat(file_handle.fileno()).st_mode):
                return None
            return file_handle.read()
    except OSError:
        return None


def _should_descend_item_dir(walk_path: Path, dir_name: str) -> bool:
    if dir_name.startswith(".") or dir_name.casefold().endswith(".bak"):
        return False
    return not (walk_path / dir_name).is_symlink()


def _item_dirs(target: Path) -> list[Path]:
    """target이 실습 항목이면 [target], 상위 디렉토리면 .bak·심링크·숨김 경로를 제외한 하위 항목 전체를 반환한다."""
    if _has_bak_part(target) or target.is_symlink():
        return []
    main_direct = target / "main.py"
    if not main_direct.is_symlink() and main_direct.is_file():
        return [target]
    found_dirs: list[Path] = []
    for walk_root, dir_names, file_names in os.walk(target, followlinks=False):
        walk_path = Path(walk_root)
        dir_names[:] = sorted(dir_name for dir_name in dir_names if _should_descend_item_dir(walk_path, dir_name))
        if "main.py" in file_names:
            candidate = walk_path / "main.py"
            if not candidate.is_symlink() and candidate.is_file():
                found_dirs.append(walk_path)
    return sorted(found_dirs)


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


def _pytest_available(pytest_executable: Path | None) -> bool:
    if not pytest_executable or not pytest_executable.is_file():
        return False
    try:
        result = subprocess.run([str(pytest_executable), "--version"], capture_output=True, timeout=3)
        return result.returncode == 0
    except Exception:
        return False


def _item_env(item_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(item_dir) + (os.pathsep + env.get("PYTHONPATH", "") if env.get("PYTHONPATH") else "")
    addopts = env.get("PYTEST_ADDOPTS", "")
    if "no:cacheprovider" not in addopts:
        env["PYTEST_ADDOPTS"] = f"{addopts} -p no:cacheprovider".strip()
    return env


def _is_safe_practice_file(layout: Layout, file_path: Path) -> bool:
    """실행 대상이 심링크·.bak·.skeleton/이 아닌 practice/ 내부 정규 .py 파일인지 검증한다 (CWE-59/22)."""
    if _has_bak_part(file_path) or file_path.suffix.lower() != ".py":
        return False
    if file_path.is_symlink() or not file_path.is_file():
        return False
    if _has_symlink_between(layout.practice, file_path):
        return False
    resolved_target = file_path.resolve()
    resolved_practice = layout.practice.resolve()
    if not resolved_target.is_relative_to(resolved_practice):
        return False
    rel_parts = resolved_target.relative_to(resolved_practice).parts
    return SKELETON_DIR not in rel_parts


def _select_item_test_file(layout: Layout, item_dir: Path) -> tuple[Path | None, str | None]:
    """항목 디렉터리에서 심링크·.bak·경계 탈출이 없는 test_main.py 또는 test.py를 선택한다 (CWE-59)."""
    if _has_bak_part(item_dir) or _has_symlink_between(layout.practice, item_dir):
        return None, f"심볼릭 링크 또는 격리 경로 테스트 실행을 거부합니다: {layout.rel(item_dir)}"
    for candidate_name in ("test_main.py", "test.py"):
        candidate = item_dir / candidate_name
        if not candidate.exists() and not candidate.is_symlink():
            continue
        if candidate.is_symlink() or not candidate.resolve().is_relative_to(layout.practice.resolve()):
            return None, f"심볼릭 링크 또는 practice/ 경계 외부 테스트 파일 실행을 거부합니다: {layout.rel(candidate)}"
        if candidate.is_file():
            return candidate, None
    return None, f"테스트 파일을 찾을 수 없습니다: {layout.rel(item_dir)}"


def _validate_pytest_extra_args(extra_args: list[str] | None) -> list[str]:
    """허용된 pytest 필터·리포팅 옵션만 통과시키고 임의 경로·--·플러그인/설정 주입을 차단한다 (CWE-22/88)."""
    extras = list(extra_args or [])
    validated: list[str] = []
    token_idx = 0
    while token_idx < len(extras):
        token = extras[token_idx]
        if "\x00" in token or token == "--":
            raise ValueError(f"허용되지 않는 pytest 인자입니다: {token!r}")
        if token in _SAFE_PYTEST_BOOL_FLAGS:
            validated.append(token)
            token_idx += 1
            continue
        if token in _SAFE_PYTEST_VALUE_FLAGS:
            if token_idx + 1 >= len(extras) or "\x00" in extras[token_idx + 1]:
                raise ValueError(f"pytest 옵션 값이 누락되었거나 유효하지 않습니다: {token!r}")
            validated.extend([token, extras[token_idx + 1]])
            token_idx += 2
            continue
        flag_name, sep, flag_val = token.partition("=")
        if sep and flag_name in _SAFE_PYTEST_VALUE_FLAGS and flag_val:
            validated.append(token)
            token_idx += 1
            continue
        raise ValueError(f"허용되지 않는 pytest 인자 또는 경로입니다: {token!r}")
    return validated


def _build_test_command(
    test_file: Path,
    *,
    pytest_executable: Path | None,
    python_executable: Path,
    base_pytest_args: list[str],
    extra_args: list[str] | None = None,
) -> list[str]:
    """POSIX `--` 옵션 종결자와 허용 옵션 화이트리스트를 적용해 pytest 또는 python -B 테스트 명령을 조립한다."""
    safe_target = f"./{test_file.name}"
    if pytest_executable is not None:
        validated_extras = _validate_pytest_extra_args(extra_args)
        return [str(pytest_executable), "-p", "no:cacheprovider", *base_pytest_args, *validated_extras, "--", safe_target]
    return [str(python_executable), "-B", "--", safe_target, *list(extra_args or [])]


def run(layout: Layout, raw_target: str, args: list[str]) -> int:
    """항목의 main.py(또는 지정한 .py 파일)를 항목 디렉토리에서 바이트코드 무생성(-B) 및 `--` 가드 하에 실행한다."""
    target = layout.practice_target(raw_target)
    script = target if target.is_file() else target / "main.py"
    if not _is_safe_practice_file(layout, script):
        print(f"실행할 main.py를 찾을 수 없습니다: {layout.rel(target)}", file=sys.stderr)
        return 1

    _check_env(layout, script.parent)
    resolved = book_for_practice_path(layout, script.parent)
    book_name = resolved[0].rel.name if resolved else None
    python_executable = layout.find_python(book_name)
    command = [str(python_executable), "-B", "--", f"./{script.name}", *args]
    return subprocess.call(command, cwd=script.parent, env=_item_env(script.parent))


def _run_single_test(
    layout: Layout,
    item_dir: Path,
    pytest_executable: Path | None,
    python_executable: Path,
    extra_args: list[str] | None = None,
) -> int:
    """항목 하나에 대해 심링크 가드 하에서 pytest(또는 python -B test_main.py)를 실행한다."""
    test_file, error_msg = _select_item_test_file(layout, item_dir)
    if test_file is None:
        print(error_msg, file=sys.stderr)
        return 1

    env = _item_env(item_dir)
    active_pytest = pytest_executable if _pytest_available(pytest_executable) else None
    command = _build_test_command(
        test_file,
        pytest_executable=active_pytest,
        python_executable=python_executable,
        base_pytest_args=["-v"],
        extra_args=extra_args,
    )
    return subprocess.call(command, cwd=item_dir, env=env)


def _run_batch_item_test(
    layout: Layout,
    item_dir: Path,
    *,
    use_pytest: bool,
    pytest_executable: Path | None,
    python_executable: Path,
    extra_args: list[str] | None = None,
) -> bool:
    """배치 테스트 모드에서 단일 항목을 심링크·타임아웃(30s) 가드 하에 실행한다 (EC-35 · CWE-59)."""  # ---- 1
    test_file, error_msg = _select_item_test_file(layout, item_dir)
    if test_file is None:
        print(f"[FAIL] {layout.rel(item_dir)} ({error_msg or '테스트 파일 없음'})")
        return False

    command = _build_test_command(
        test_file,
        pytest_executable=pytest_executable if use_pytest else None,
        python_executable=python_executable,
        base_pytest_args=["-q"],
        extra_args=extra_args,
    )
    try:
        completed = subprocess.run(
            command,
            cwd=item_dir,
            env=_item_env(item_dir),
            capture_output=True,
            text=True,
            timeout=BATCH_TEST_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        print(f"[FAIL] {layout.rel(item_dir)} (시간 초과 >{BATCH_TEST_TIMEOUT_SECONDS}s)")
        return False

    passed = completed.returncode == 0
    print(f"[{'PASS' if passed else 'FAIL'}] {layout.rel(item_dir)}")
    if not passed and (completed.stderr.strip() or completed.stdout.strip()):
        print(completed.stderr.rstrip() or completed.stdout.rstrip(), file=sys.stderr)
    return passed


def test(layout: Layout, raw_target: str, extra_args: list[str] | None = None) -> int:
    """항목의 테스트를 실행한다. 장·도서 디렉토리를 주면 하위 항목 전체를 실행하고 요약한다."""
    validated_extras = _validate_pytest_extra_args(extra_args)
    target = layout.practice_target(raw_target)
    target_parent = target if target.is_dir() else target.parent
    resolved = book_for_practice_path(layout, target_parent)
    book_name = resolved[0].rel.name if resolved else None
    _check_env(layout, target_parent)

    python_executable = layout.find_python(book_name)
    pytest_executable = layout.find_pytest(book_name)
    use_pytest = _pytest_available(pytest_executable)
    active_pytest = pytest_executable if use_pytest else None

    if target.is_file():
        if not _is_safe_practice_file(layout, target):
            print(f"심볼릭 링크 또는 경계 외부 테스트 파일 실행을 거부합니다: {layout.rel(target)}", file=sys.stderr)
            return 1
        command = _build_test_command(
            target,
            pytest_executable=active_pytest,
            python_executable=python_executable,
            base_pytest_args=[],
            extra_args=validated_extras,
        )
        return subprocess.call(command, cwd=target.parent, env=_item_env(target.parent))

    item_dirs = _item_dirs(target)
    if not item_dirs:
        print(f"실습 항목(main.py)을 찾을 수 없습니다: {layout.rel(target)}", file=sys.stderr)
        return 1
    if len(item_dirs) == 1:
        return _run_single_test(
            layout,
            item_dirs[0],
            active_pytest,
            python_executable,
            extra_args=validated_extras,
        )

    failed_count = sum(
        0
        if _run_batch_item_test(
            layout,
            item_dir,
            use_pytest=use_pytest,
            pytest_executable=pytest_executable,
            python_executable=python_executable,
            extra_args=validated_extras,
        )
        else 1
        for item_dir in item_dirs
    )
    print(f"\n총 {len(item_dirs)}개 · 통과 {len(item_dirs) - failed_count}개 · 실패 {failed_count}개")
    return 1 if failed_count else 0


def _validate_dest_ancestors(layout: Layout, item_dir: Path, rel_parent: Path) -> bool:
    """대상 파일의 모든 상위 경로에 심링크나 일반 파일 충돌이 없는지 사전 검증한다 (POSIX mkdir EEXIST 방어)."""
    current = item_dir
    for part in rel_parent.parts:
        current = current / part
        if current.is_symlink():
            print(f"심볼릭 링크 대상 복원은 거부합니다: {layout.rel(current)}", file=sys.stderr)
            return False
        if current.exists() and not current.is_dir():
            print(f"충돌 오류: 상위 디렉터리 경로에 일반 파일이 존재합니다: {layout.rel(current)}", file=sys.stderr)
            return False
    return True


def _plan_single_skeleton_entry(
    layout: Layout,
    item_dir: Path,
    resolved_item_dir: Path,
    source_entry: Path,
    rel_path: Path,
) -> tuple[bool, tuple[Path, bytes] | None]:
    if _has_bak_part(rel_path):
        return True, None
    if source_entry.is_symlink():
        print(f"심볼릭 링크 스켈레톤 파일은 복원을 거부합니다: {layout.rel(source_entry)}", file=sys.stderr)
        return False, None
    if source_entry.is_dir():
        return _validate_dest_ancestors(layout, item_dir, rel_path), None
    if not source_entry.is_file():
        return True, None
    if not _validate_dest_ancestors(layout, item_dir, rel_path.parent):
        return False, None
    dest_file = item_dir / rel_path
    if dest_file.is_dir() and not dest_file.is_symlink():
        print(f"충돌 오류: 복원 대상 경로에 디렉터리가 존재합니다: {layout.rel(dest_file)}", file=sys.stderr)
        return False, None
    if dest_file.is_symlink() or not dest_file.parent.resolve().is_relative_to(resolved_item_dir):
        print(f"심볼릭 링크 대상 복원은 거부합니다: {layout.rel(dest_file)}", file=sys.stderr)
        return False, None
    payload = _read_regular_bytes_nofollow(source_entry)
    if payload is None:
        print(f"심볼릭 링크 스켈레톤 파일은 복원을 거부합니다: {layout.rel(source_entry)}", file=sys.stderr)
        return False, None
    return True, (dest_file, payload)


def _plan_skeleton_restore(layout: Layout, skeleton_dir: Path) -> list[tuple[Path, bytes]] | None:
    """1단계(검증 전용): practice/ 루트·상위 심링크·.bak 및 .skeleton/ 전체 복원 계획을 무결성 검증한다 (Split Phase)."""  # ---- 2
    item_dir = skeleton_dir.parent
    if _has_bak_part(skeleton_dir) or _has_bak_part(item_dir):
        print(f"격리된 .bak 경로 복원은 거부합니다: {layout.rel(item_dir)}", file=sys.stderr)
        return None
    if skeleton_dir.is_symlink() or item_dir.is_symlink() or _has_symlink_between(layout.practice, skeleton_dir):
        print(f"심볼릭 링크 또는 경계 외부 {SKELETON_DIR}/ 는 거부합니다: {layout.rel(skeleton_dir)}", file=sys.stderr)
        return None
    resolved_item_dir = item_dir.resolve()
    if not resolved_item_dir.is_relative_to(layout.practice.resolve()):
        print(f"practice/ 경계 외부 복원은 거부합니다: {layout.rel(item_dir)}", file=sys.stderr)
        return None
    planned_writes: list[tuple[Path, bytes]] = []
    for source_entry in sorted(skeleton_dir.rglob("*")):
        rel_path = source_entry.relative_to(skeleton_dir)
        entry_ok, planned = _plan_single_skeleton_entry(layout, item_dir, resolved_item_dir, source_entry, rel_path)
        if not entry_ok:
            return None
        if planned is not None:
            planned_writes.append(planned)
    return planned_writes


def _restore_skeleton_dir(layout: Layout, skeleton_dir: Path) -> bool:
    """단일 .skeleton/ 디렉터리를 2단계(사전 전수 검증 → 일괄 원자 쓰기)로 복원한다 (EC-02 · CWE-59)."""
    planned_writes = _plan_skeleton_restore(layout, skeleton_dir)
    if planned_writes is None:
        return False
    for dest_file, payload in planned_writes:
        atomic_write_bytes(dest_file, payload, mode=WRITABLE, refuse_symlink=True)
    print(f"초기화 완료: {layout.rel(skeleton_dir.parent)}")
    return True


def _discover_skeleton_dirs(target: Path) -> list[Path]:
    """심링크·*.bak 디렉터리를 건너뛰며 대상 하위 .skeleton/ 디렉터리(깨진 심링크 포함) 목록을 수집한다."""
    direct_skeleton = target / SKELETON_DIR
    if direct_skeleton.is_dir() or direct_skeleton.is_symlink():
        return [direct_skeleton]
    found: list[Path] = []
    for walk_root, dir_names, file_names in os.walk(target, followlinks=False):
        walk_path = Path(walk_root)
        next_dirs: list[str] = []
        for dir_name in sorted(dir_names):
            child = walk_path / dir_name
            if dir_name == SKELETON_DIR and (child.is_dir() or child.is_symlink()):
                found.append(child)
            elif _should_descend_item_dir(walk_path, dir_name):
                next_dirs.append(dir_name)
        if SKELETON_DIR in file_names and (walk_path / SKELETON_DIR).is_symlink():
            found.append(walk_path / SKELETON_DIR)
        dir_names[:] = next_dirs
    return found


def reset(layout: Layout, raw_target: str) -> int:
    """실습 과제(main.py / test_main.py 등)를 초기 스켈레톤(.skeleton/) 상태로 원자적 복원한다."""
    target = layout.practice_target(raw_target)
    if not target.is_dir():
        print(f"실습 디렉토리를 찾을 수 없습니다: {raw_target}", file=sys.stderr)
        return 1

    skeleton_dirs = _discover_skeleton_dirs(target)
    if not skeleton_dirs:
        print(f"초기화할 {SKELETON_DIR}/ 디렉토리를 찾을 수 없습니다: {layout.rel(target)}", file=sys.stderr)
        return 1

    with workspace_lock(layout.practice / PRACTICE_LOCK_NAME):
        all_ok = True
        for skeleton_dir in skeleton_dirs:
            if not _restore_skeleton_dir(layout, skeleton_dir):
                all_ok = False
    return 0 if all_ok else 1


# ======== 노트 ========
# 1 배치 테스트 타임아웃 가드
#   설명: 무한루프가 들어간 학습자 test_main.py로 인해 전체 장/도서 일괄 테스트가 영구 대기하지 않도록 30초 상한을 둔다.
#   관련: scripts/tests/test_reliability_pbt.py, 『Efficient Linux at the Command Line』 Ch.5
#   개념: 방어적 타임아웃
# 2 2단계 검증-쓰기(Split Phase) 및 심링크·파일-디렉터리 충돌 차단
#   설명: .skeleton/의 모든 파일·대상 경로·상위 디렉터리 충돌을 검증 완료한 뒤에만 atomic_write_bytes를 실행해 부분 덮어쓰기와 FileExistsError를 차단한다.
#   관련: https://cwe.mitre.org/data/definitions/59.html, POSIX.1-2024 mkdir(2) EEXIST, 『리팩터링 2판』 Ch.6 Split Phase
#   개념: Validate-Before-Mutate & CWE-59 방어
