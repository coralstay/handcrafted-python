# ---
# title: handcrafted.atomic
# description: POSIX 원자적 파일 쓰기(O_EXCL·fsync·부모 디렉터리 fsync), 워크스페이스 파일 잠금, 고아 임시 파일 정리 및 SIGPIPE 안전 래퍼
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 atomic_write_bytes는 O_EXCL 미사용·부모 디렉터리 fsync 누락·심링크 추종 위험(EC-09)·O_EXCL 실패 시 기존 파일 삭제·예측 가능한 임시 파일명·하드링크 in-place chmod 오염(CWE-62)이 있었고,
#   mode=None 시 기존 파일 권한이 0o600으로 축소되거나, valid_nonempty_file/valid_json_file이 lstat-open TOCTOU(CWE-367) 및 비표준 NaN/Infinity JSON(RFC 8259 §6)을 허용했으며,
#   cleanup_stale_temps가 EPERM(살아있는 프로세스) 오판·심링크 루트 탈출·격리 *.bak 파일 삭제를 유발했고,
#   workspace_lock이 O_NOFOLLOW 누락 및 shared->exclusive 업그레이드 생략, run_with_clean_sigpipe가 SystemExit 경로의 BrokenPipeError를 누출했다.
#   참고: 마틴 클레프만 『데이터 중심 어플리케이션 설계』 §4·§7(데이터 인코딩·원자성·동시성 제어),
#   스티브 맥코넬 『Code Complete 2』 §8(방어적 프로그래밍)·§19.4(중첩 ≤3단), 톰 롱 『굳코드 배드코드』 §6,
#   마이클 페더스 『레거시코드활용전략』(방어적 경계 검증), ISO/IEC/IEEE 29119-4:2021,
#   IETF RFC 8259 §6 (https://www.rfc-editor.org/rfc/rfc8259#section-6),
#   POSIX.1-2024 fsync/open(O_NOFOLLOW)/kill(2)/flock/SIGPIPE (https://pubs.opengroup.org/onlinepubs/9799919799/),
#   CWE-59/CWE-62/CWE-367/CWE-377/CWE-378, clig.dev (#signals).
# [동작] 암호학적 난수 접미사 배타 임시 파일 생성(O_EXCL 실패 시 기존 파일 무삭제)→fsync→fchmod→os.replace→부모 디렉터리 fsync,
#   O_NOFOLLOW 단일 fd 검사·하드링크 원자 교체(CWE-62 방어)·RFC 8259 엄격 JSON(NaN/Infinity 차단)·EPERM 생존 판정 및 *.bak/심링크 격리 정리,
#   O_NOFOLLOW·shared->exclusive 승격 지원 fcntl.flock 워크스페이스 락, SystemExit 포함 SIGPIPE 무트레이스백 종료를 제공한다.
# [확인] scripts/tests/test_handcrafted.py, test_reliability_pbt.py, test_advanced_quality.py(변이·장애주입·동시성)로 검증한다.
# [한계] fcntl.flock과 디렉터리 fsync는 POSIX(macOS/Linux) 환경 대상이며, Windows 네이티브 잠금은 별도 어댑터가 필요하다.

"""원자적 파일 쓰기(Atomic Write), 워크스페이스 잠금, 멱등성 체크포인트 검증 및 표준 종료 코드 정의."""

from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import os
import re
import secrets
import stat
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, is_dataclass
from pathlib import Path
from typing import Any

EXIT_OK = 0
EXIT_GATE_FAIL = 1
EXIT_PRECONDITION = 2
EXIT_TRANSIENT = 3
EXIT_INTERRUPTED = 130

_TMP_COUNTER = 0
_TMP_LOCK = threading.Lock()
_TMP_PID_RE = re.compile(r"\.tmp\.(\d+)(?:\.[0-9a-f]+)*$")
_WHITESPACE_BYTES = frozenset(b" \t\r\n\x0b\x0c")
_READ_NOFOLLOW_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


def _next_tmp_suffix() -> str:
    global _TMP_COUNTER
    with _TMP_LOCK:
        _TMP_COUNTER += 1
        return f"{os.getpid()}.{threading.get_ident()}.{_TMP_COUNTER}.{secrets.token_hex(6)}"


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"RFC 8259 JSON에서 허용되지 않는 상수입니다: {token!r}")


def _json_default(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"JSON 직렬화 불가 타입: {type(value).__name__}")


def _fsync_directory(directory: Path) -> None:
    """POSIX rename 내구성 보장을 위해 부모 디렉터리 파일 디스크립터를 fsync한다."""  # ---- 1
    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        dir_fd = os.open(str(directory), dir_flags)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def _write_temp_exclusive(temp_path: Path, data: bytes, *, mode: int | None) -> None:
    """O_CREAT|O_EXCL 배타 생성으로 임시 파일에 기록·fsync·fchmod한다 (CWE-377)."""  # ---- 2
    create_mode = 0o666 if mode is None else (mode | stat.S_IWUSR)
    open_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    file_descriptor = os.open(str(temp_path), open_flags, create_mode)
    try:
        with os.fdopen(file_descriptor, "wb") as file_handle:
            file_handle.write(data)
            file_handle.flush()
            os.fsync(file_handle.fileno())
            if mode is not None:
                os.fchmod(file_handle.fileno(), mode)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise


def _open_regular_nofollow(path: Path) -> tuple[int, os.stat_result] | None:
    """O_NOFOLLOW로 정규 파일을 단일 열기해 (fd, fstat)을 반환한다(심링크·비정규·TOCTOU 차단)."""
    try:
        file_descriptor = os.open(str(path), _READ_NOFOLLOW_FLAGS)
    except OSError:
        return None
    try:
        file_stat = os.fstat(file_descriptor)
        if not stat.S_ISREG(file_stat.st_mode):
            os.close(file_descriptor)
            return None
        return file_descriptor, file_stat
    except OSError:
        os.close(file_descriptor)
        return None


def _sync_mode_on_fd(file_descriptor: int, existing_mode: int, target_mode: int | None, nlink: int) -> bool:
    """내용 동일 정규 파일의 권한 동기화를 수행하며 하드링크(nlink>1)는 원자 교체를 유도한다(CWE-62)."""
    if target_mode is None or existing_mode == target_mode:
        return True
    if nlink > 1:
        return False
    os.fchmod(file_descriptor, target_mode)
    return True


def _inspect_existing_file(path: Path, data: bytes, mode: int | None) -> tuple[bool, int | None]:
    """O_NOFOLLOW 단일 fd로 기존 정규 파일 일치 여부와 권한을 확인하며 하드링크는 원자 교체를 강제한다(CWE-62/367)."""
    opened = _open_regular_nofollow(path)
    if opened is None:
        return False, None
    file_descriptor, file_stat = opened
    existing_mode = stat.S_IMODE(file_stat.st_mode)
    try:
        with os.fdopen(file_descriptor, "rb") as file_handle:
            if file_handle.read() != data:
                return False, existing_mode
            synced = _sync_mode_on_fd(file_handle.fileno(), existing_mode, mode, file_stat.st_nlink)
            return synced, existing_mode
    except OSError:
        return False, None


def atomic_write_bytes(
    path: Path,
    data: bytes,
    *,
    mode: int | None = None,
    fsync_dir: bool = True,
    refuse_symlink: bool = True,
) -> bool:
    """내용이 변경된 경우에만 배타 임시 파일 + fsync + fchmod + os.replace로 원자적으로 기록한다.

    반환값:
        True  : 파일을 새로 생성했거나 내용이 달라 갱신함
        False : 기존 파일과 바이트 단위로 동일하여 디스크 쓰기를 생략함 (멱등성 보장)
    """
    if refuse_symlink and path.is_symlink():
        raise OSError(errno.ELOOP, f"심볼릭 링크 대상 쓰기를 거부합니다: {path}")

    path.parent.mkdir(parents=True, exist_ok=True)
    unchanged, existing_mode = _inspect_existing_file(path, data, mode)
    if unchanged:
        return False

    effective_mode = mode if mode is not None else existing_mode
    temp_path = path.parent / f".{path.name}.tmp.{_next_tmp_suffix()}"
    temp_created = False
    try:
        _write_temp_exclusive(temp_path, data, mode=effective_mode)
        temp_created = True
        os.replace(temp_path, path)
        temp_created = False
        if fsync_dir:
            _fsync_directory(path.parent)
        return True
    finally:
        if temp_created and (temp_path.exists() or temp_path.is_symlink()):
            temp_path.unlink(missing_ok=True)


def atomic_write_text(
    path: Path,
    content: str,
    *,
    encoding: str = "utf-8",
    mode: int | None = None,
    fsync_dir: bool = True,
    refuse_symlink: bool = True,
) -> bool:
    """문자열이 변경된 경우에만 원자적으로 기록한다 (멱등성 보장)."""
    return atomic_write_bytes(
        path,
        content.encode(encoding),
        mode=mode,
        fsync_dir=fsync_dir,
        refuse_symlink=refuse_symlink,
    )


def atomic_write_json(
    path: Path,
    data: Any,
    *,
    mode: int | None = None,
    fsync_dir: bool = True,
) -> bool:
    """데이터를 RFC 8259 엄격 UTF-8 JSON(NaN/Infinity 거부) 문자열로 직렬화해 원자적으로 저장한다."""
    json_text = json.dumps(data, ensure_ascii=False, indent=2, default=_json_default, allow_nan=False) + "\n"
    return atomic_write_text(path, json_text, mode=mode, fsync_dir=fsync_dir)


def _has_non_whitespace_bytes(file_handle: Any) -> bool:
    while chunk := file_handle.read(4096):
        if any(byte_val not in _WHITESPACE_BYTES for byte_val in chunk):
            return True
    return False


def valid_nonempty_file(path: Path, *, min_bytes: int = 1) -> bool:
    """O_NOFOLLOW 단일 fd로 정규 파일 존재·최소 크기·비공백 바이트를 스트리밍 검증한다 (CWE-367)."""
    opened = _open_regular_nofollow(path)
    if opened is None:
        return False
    file_descriptor, file_stat = opened
    try:
        with os.fdopen(file_descriptor, "rb") as file_handle:
            if file_stat.st_size < min_bytes:
                return False
            return _has_non_whitespace_bytes(file_handle)
    except OSError:
        return False


def valid_json_file(path: Path) -> bool:
    """O_NOFOLLOW 단일 fd로 UTF-8 및 RFC 8259 엄격 JSON(NaN/Infinity 거부) 유효성을 검증한다 (EC-10)."""
    opened = _open_regular_nofollow(path)
    if opened is None:
        return False
    file_descriptor, _ = opened
    try:
        with os.fdopen(file_descriptor, "rb") as file_handle:
            raw_text = file_handle.read().decode("utf-8")
        if not raw_text.strip():
            return False
        json.loads(raw_text, parse_constant=_reject_json_constant)
        return True
    except (OSError, UnicodeDecodeError, ValueError):
        return False


def _is_owned_process_alive(pid: int) -> bool:
    """POSIX kill(2) 규약에 따라 대상 PID 프로세스 생존 여부를 판정한다(EPERM은 생존으로 간주)."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _is_temp_file_stale(temp_file: Path, *, max_age_seconds: float, now_epoch: float) -> bool:
    """임시 파일이 종료된 프로세스의 고아 파일이거나 임계 연령을 초과했는지 판정한다."""  # ---- 3
    try:
        age_seconds = max(0.0, now_epoch - temp_file.lstat().st_mtime)
    except OSError:
        return False
    if age_seconds >= max_age_seconds:
        return True
    pid_match = _TMP_PID_RE.search(temp_file.name)
    if pid_match is None:
        return False
    owner_pid = int(pid_match.group(1))
    return not _is_owned_process_alive(owner_pid)


def _is_candidate_stale_temp(filename: str) -> bool:
    return filename.startswith(".") and ".tmp." in filename and not filename.casefold().endswith(".bak")


def _try_unlink_stale_temp(
    temp_file: Path,
    resolved_root: Path,
    *,
    max_age_seconds: float,
    now_epoch: float,
) -> bool:
    if temp_file.is_symlink() or not temp_file.is_file():
        return False
    if not temp_file.resolve().is_relative_to(resolved_root):
        return False
    if not _is_temp_file_stale(temp_file, max_age_seconds=max_age_seconds, now_epoch=now_epoch):
        return False
    try:
        temp_file.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def cleanup_stale_temps(root: Path, *, max_age_seconds: float = 600.0) -> int:
    """심링크·격리 *.bak·활성 프로세스 임시 파일을 보호하고 종료 프로세스의 고아 임시 파일만 제거한다 (EC-08)."""
    if root.is_symlink() or not root.is_dir():
        return 0
    resolved_root = root.resolve()
    now_epoch = time.time()
    removed_count = 0
    for walk_root, dir_names, file_names in os.walk(root, followlinks=False):
        walk_path = Path(walk_root)
        dir_names[:] = sorted(
            dir_name
            for dir_name in dir_names
            if not dir_name.casefold().endswith(".bak") and not (walk_path / dir_name).is_symlink()
        )
        for filename in sorted(file_names):
            if not _is_candidate_stale_temp(filename):
                continue
            if _try_unlink_stale_temp(
                walk_path / filename,
                resolved_root,
                max_age_seconds=max_age_seconds,
                now_epoch=now_epoch,
            ):
                removed_count += 1
    return removed_count


@dataclass
class _ThreadLockState:
    count: int
    exclusive: bool
    fd: int


_ACTIVE_THREAD_LOCKS = threading.local()


def _get_thread_lock_map() -> dict[str, _ThreadLockState]:
    held_locks: dict[str, _ThreadLockState] | None = getattr(_ACTIVE_THREAD_LOCKS, "locks", None)
    if held_locks is None:
        held_locks = {}
        _ACTIVE_THREAD_LOCKS.locks = held_locks
    return held_locks


@contextlib.contextmanager
def _reenter_thread_lock(state: _ThreadLockState, *, shared: bool) -> Iterator[None]:
    """동일 스레드 재진입 시 공유(LOCK_SH)→배타(LOCK_EX) 승격을 보장한다."""
    upgraded = (not shared) and (not state.exclusive)
    if upgraded:
        fcntl.flock(state.fd, fcntl.LOCK_EX)
        state.exclusive = True
    state.count += 1
    try:
        yield
    finally:
        state.count -= 1
        if upgraded:
            with contextlib.suppress(OSError):
                fcntl.flock(state.fd, fcntl.LOCK_SH)
            state.exclusive = False


@contextlib.contextmanager
def workspace_lock(lock_path: Path, *, shared: bool = False) -> Iterator[None]:
    """POSIX fcntl.flock 기반 프로세스 간(동일 스레드 재진입·승격 허용, O_NOFOLLOW) 워크스페이스 잠금 (EC-08 · EC-09)."""  # ---- 4
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if lock_path.is_symlink():
        raise OSError(errno.ELOOP, f"잠금 파일이 심볼릭 링크입니다: {lock_path}")
    resolved_key = str(lock_path.resolve())
    held_locks = _get_thread_lock_map()
    existing_state = held_locks.get(resolved_key)
    if existing_state is not None and existing_state.count > 0:
        with _reenter_thread_lock(existing_state, shared=shared):
            yield
        return
    open_flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    lock_fd = os.open(str(lock_path), open_flags, 0o644)
    lock_mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
    try:
        fcntl.flock(lock_fd, lock_mode)
        held_locks[resolved_key] = _ThreadLockState(count=1, exclusive=not shared, fd=lock_fd)
        yield
    finally:
        held_locks.pop(resolved_key, None)
        with contextlib.suppress(OSError):
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


def _silence_broken_stdout() -> None:
    devnull_fd = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull_fd, sys.stdout.fileno())
    except (OSError, ValueError):
        pass
    finally:
        os.close(devnull_fd)


def run_with_clean_sigpipe(entry_callable: Callable[[], int]) -> int:
    """하류 파이프 조기 종료(SIGPIPE/BrokenPipeError, SystemExit 포함) 시 트레이스백 없이 안전 종료한다."""  # ---- 5
    try:
        exit_code = int(entry_callable() or 0)
        sys.stdout.flush()
        return exit_code
    except SystemExit:
        try:
            sys.stdout.flush()
        except BrokenPipeError:
            _silence_broken_stdout()
        raise
    except BrokenPipeError:
        _silence_broken_stdout()
        return EXIT_OK


# ======== 노트 ========
# 1 POSIX rename 내구성(부모 디렉터리 fsync)
#   설명: os.replace 직후 부모 디렉터리 엔트리를 fsync해야 전원 장애 시 파일 이름 매핑 유실을 막는다.
#   관련: https://pubs.opengroup.org/onlinepubs/9799919799/functions/fsync.html, 『데이터 중심 어플리케이션 설계』 §7
#   개념: 충돌 일관성 (Crash Consistency)
# 2 배타 생성(O_CREAT|O_EXCL) 및 원자적 권한 설정(fchmod)
#   설명: 선점 심링크 추종(CWE-377)과 atomic_write 후 별도 chmod 사이의 비원자적 권한 노출 창을 제거한다.
#   관련: https://cwe.mitre.org/data/definitions/377.html, scripts/tests/test_advanced_quality.py
#   개념: TOCTOU 방어
# 3 PID·연령 가드 기반 고아 임시 파일 판정
#   설명: 동시 실행 중인 hc generate의 활성 임시 파일을 hc sync가 삭제하는 경합(EC-08)을 차단한다.
#   관련: https://cwe.mitre.org/data/definitions/367.html, scripts/tests/test_advanced_quality.py
#   개념: 동시성 안전 정리
# 4 fcntl.flock 프로세스 간 직렬화
#   설명: generate/reset/sync/매니페스트 갱신 간 찢어진 상태(torn state)와 Lost Update를 방지한다.
#   관련: https://pubs.opengroup.org/onlinepubs/9799919799/, scripts/tests/test_advanced_quality.py
#   개념: 직렬화 가능성 (Linearizability)
# 5 Python 공식 SIGPIPE 처리 규약
#   설명: `hc --help | head -n 1` 실행 시 stderr에 BrokenPipeError 트레이스백이 누출되지 않도록 표준출력을 /dev/null로 전환한다.
#   관련: https://docs.python.org/3/library/signal.html#note-on-sigpipe, scripts/tests/test_advanced_quality.py
#   개념: POSIX 파이프라인 계약
