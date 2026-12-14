# ---
# title: tests.test_mut_core
# description: atomic·runner·frontmatter 핵심 인프라 모듈 변이 살상 단위 테스트 스위트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 테스트는 atomic.py(51.06%)·runner.py(62.42%)·frontmatter.py(77.45%)의 핵심 분기(LOCK_EX/LOCK_SH,
#   공백 판정, 심링크 가드, EXCLUDE_DIRS, file_id, 배치 PASS/FAIL 출력)를 충분히 검증하지 못해 치명 변이가 생존했다.
#   참고: Papadakis et al. (2019) Mutation Testing Advances, 블라디미르 코리코프 『유닛 테스팅 단위 테스트』 Ch.4,
#   ISO/IEC/IEEE 29119-4 (Boundary Value Analysis · Decision Testing), CWE-59.
# [동작] atomic·runner·frontmatter의 정상·경계·오류·보안 파티션을 빠르고 결정적인 격리 단위 테스트로 검증한다.
# [확인] Python 3.13(.venv) `pytest`/`unittest` 전수 통과 및 `mut-audit.py --sandbox metapath --min-score 85` 실측(atomic+runner 합산 90.73%, CWE-59 `runner.py:286` 살상 확인).
# [한계] POSIX 환경(fcntl.flock, os.mkfifo, symlink)을 전제로 실행된다.

"""핵심 인프라 모듈(atomic, runner, frontmatter) 변이 살상 단위 테스트."""

from __future__ import annotations

import contextlib
import dataclasses
import errno
import fcntl
import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from handcrafted import atomic, frontmatter, runner  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402


@dataclasses.dataclass
class _SamplePayload:
    name: str
    path: Path


def _probe_flock_in_subprocess(lock_file: Path, *, shared: bool) -> int:
    """별도 open file description에서 비블로킹 flock 가능 여부를 확인한다 (0=획득, 42=경합 거부)."""
    flag = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
    fd = os.open(str(lock_file), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, flag | fcntl.LOCK_NB)
        return 0
    except BlockingIOError:
        return 42
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


class AtomicMutationTests(unittest.TestCase):
    """handcrafted.atomic 변이 살상 단위 테스트."""

    def test_tmp_suffix_and_json_default(self) -> None:
        self.assertEqual(atomic.EXIT_OK, 0)
        self.assertEqual(atomic.EXIT_GATE_FAIL, 1)
        self.assertEqual(atomic.EXIT_PRECONDITION, 2)
        self.assertEqual(atomic.EXIT_TRANSIENT, 3)
        self.assertEqual(atomic.EXIT_INTERRUPTED, 130)
        first = atomic._next_tmp_suffix()
        second = atomic._next_tmp_suffix()
        self.assertIsInstance(first, str)
        self.assertIsInstance(second, str)
        self.assertNotEqual(first, second)
        self.assertTrue(first.startswith(f"{os.getpid()}."))
        first_parts = first.split(".")
        second_parts = second.split(".")
        self.assertEqual(int(second_parts[-2]), int(first_parts[-2]) + 1)
        self.assertEqual(len(first_parts[-1]), 12)
        self.assertEqual(len(second_parts[-1]), 12)

        sample = _SamplePayload("demo", Path("a/b.py"))
        self.assertEqual(atomic._json_default(sample), {"name": "demo", "path": Path("a/b.py")})
        self.assertEqual(atomic._json_default(Path("x/y")), "x/y")
        with self.assertRaises(TypeError):
            atomic._json_default(_SamplePayload)
        with self.assertRaises(TypeError):
            atomic._json_default(object())

    def test_fsync_directory_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dir_path = Path(tmp)
            with (
                patch("handcrafted.atomic.os.open", return_value=99) as mock_open,
                patch("handcrafted.atomic.os.fsync") as mock_fsync,
                patch("handcrafted.atomic.os.close") as mock_close,
            ):
                atomic._fsync_directory(dir_path)
                mock_open.assert_called_once()
                mock_fsync.assert_called_once_with(99)
                mock_close.assert_called_once_with(99)

            with (
                patch("handcrafted.atomic.os.open", side_effect=OSError("no dir")),
                patch("handcrafted.atomic.os.fsync") as mock_fsync,
            ):
                atomic._fsync_directory(dir_path)
                mock_fsync.assert_not_called()

            with (
                patch("handcrafted.atomic.os.open", return_value=77),
                patch("handcrafted.atomic.os.fsync", side_effect=OSError("einval")),
                patch("handcrafted.atomic.os.close") as mock_close,
            ):
                atomic._fsync_directory(dir_path)
                mock_close.assert_called_once_with(77)

    def test_atomic_write_bytes_text_json_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "sub" / "data.bin"

            with patch("handcrafted.atomic._fsync_directory") as mock_fsync:
                self.assertTrue(atomic.atomic_write_bytes(target, b"hello", mode=0o600))
                mock_fsync.assert_called_once_with(target.parent)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)

            # 동일 내용·상이 mode -> False 반환 + chmod 동기화
            self.assertFalse(atomic.atomic_write_bytes(target, b"hello", mode=0o644))
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)

            # 동일 내용·동일 mode -> False 반환 + chmod 미호출
            with patch.object(Path, "chmod") as mock_chmod:
                self.assertFalse(atomic.atomic_write_bytes(target, b"hello", mode=0o644))
                mock_chmod.assert_not_called()

            # 내용 변경 + mode=None -> 기존 권한(0o640) 보존, fsync_dir=False 시 _fsync_directory 미호출
            target.chmod(0o640)
            with patch("handcrafted.atomic._fsync_directory") as mock_fsync:
                self.assertTrue(atomic.atomic_write_bytes(target, b"world", mode=None, fsync_dir=False))
                mock_fsync.assert_not_called()
            self.assertEqual(target.read_bytes(), b"world")
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)

            # 심링크 거부(기본) vs refuse_symlink=False 허용 + _inspect_existing_file 심링크 거부(L98)
            sym = root / "sym.bin"
            sym.symlink_to(target)
            self.assertEqual(atomic._inspect_existing_file(sym, b"world", None), (False, None))
            with self.assertRaises(OSError) as ctx:
                atomic.atomic_write_bytes(sym, b"x")
            self.assertEqual(ctx.exception.errno, errno.ELOOP)
            self.assertTrue(atomic.atomic_write_bytes(sym, b"replaced", refuse_symlink=False))
            self.assertFalse(sym.is_symlink())
            self.assertEqual(sym.read_bytes(), b"replaced")

            # os.replace 실패 시 임시 파일 정리
            fail_target = root / "fail.bin"
            with patch("handcrafted.atomic.os.replace", side_effect=OSError("boom")):
                with self.assertRaises(OSError):
                    atomic.atomic_write_bytes(fail_target, b"temp")
            self.assertEqual(list(root.glob(".*.tmp.*")), [])

            # atomic_write_text & atomic_write_json
            txt = root / "note.txt"
            self.assertTrue(atomic.atomic_write_text(txt, "안녕\n"))
            self.assertFalse(atomic.atomic_write_text(txt, "안녕\n"))
            self.assertEqual(txt.read_text(encoding="utf-8"), "안녕\n")

            js = root / "meta.json"
            payload = _SamplePayload("book", Path("p/q"))
            self.assertTrue(atomic.atomic_write_json(js, payload))
            self.assertFalse(atomic.atomic_write_json(js, payload))
            js_text = js.read_text(encoding="utf-8")
            self.assertTrue(js_text.endswith("\n"))
            self.assertIn('{\n  "name": "book"', js_text)

            # _write_temp_exclusive mode=None 기본 권한 0o666 전달 검증
            captured_modes: list[int] = []
            real_open = os.open

            def _spy_open(p: str, flags: int, mode: int = 0o777) -> int:
                captured_modes.append(mode)
                return real_open(p, flags, mode)

            with patch("handcrafted.atomic.os.open", side_effect=_spy_open):
                atomic.atomic_write_bytes(root / "default_mode.bin", b"abc", mode=None, fsync_dir=False)
            self.assertIn(0o666, captured_modes)

            # _inspect_existing_file OSError 및 디렉터리 처리
            self.assertEqual(atomic._inspect_existing_file(root, b"x", None), (False, None))
            with patch("handcrafted.atomic.os.open", side_effect=OSError("denied")):
                self.assertEqual(atomic._inspect_existing_file(target, b"world", None), (False, None))

    def test_valid_nonempty_and_json_file_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = root / "missing.txt"
            self.assertFalse(atomic.valid_nonempty_file(missing))
            self.assertFalse(atomic.valid_nonempty_file(root))

            ws_only = root / "ws.txt"
            ws_only.write_bytes(b" \t\r\n" * 1500)
            self.assertFalse(atomic.valid_nonempty_file(ws_only))

            one_char = root / "one.txt"
            one_char.write_bytes(b"x")
            self.assertTrue(atomic.valid_nonempty_file(one_char))
            self.assertTrue(atomic.valid_nonempty_file(one_char, min_bytes=1))
            self.assertFalse(atomic.valid_nonempty_file(one_char, min_bytes=2))

            late_char = root / "late.txt"
            late_char.write_bytes(b" " * 4096 + b"Z")
            self.assertTrue(atomic.valid_nonempty_file(late_char, min_bytes=1))

            sym_valid = root / "sym_valid.txt"
            sym_valid.symlink_to(one_char)
            self.assertFalse(atomic.valid_nonempty_file(sym_valid))

            with patch("handcrafted.atomic.os.open", side_effect=OSError("open err")):
                self.assertFalse(atomic.valid_nonempty_file(one_char))
                self.assertFalse(atomic.valid_json_file(one_char))
            with patch("handcrafted.atomic.os.fstat", side_effect=OSError("fstat err")):
                self.assertFalse(atomic.valid_nonempty_file(one_char))
                self.assertFalse(atomic.valid_json_file(one_char))

            locked_dir = root / "locked_dir"
            locked_dir.mkdir()
            locked_txt = locked_dir / "data.txt"
            locked_txt.write_text("ok", encoding="utf-8")
            locked_json = locked_dir / "data.json"
            locked_json.write_text('{"ok": true}\n', encoding="utf-8")
            try:
                os.chmod(locked_dir, 0o000)
                if os.geteuid() != 0:
                    self.assertFalse(atomic.valid_nonempty_file(locked_txt))
                    self.assertFalse(atomic.valid_json_file(locked_json))
            finally:
                os.chmod(locked_dir, 0o755)

            # valid_json_file
            ok_json = root / "ok.json"
            ok_json.write_text('{"k": 1}\n', encoding="utf-8")
            self.assertTrue(atomic.valid_json_file(ok_json))
            self.assertFalse(atomic.valid_json_file(missing))
            self.assertFalse(atomic.valid_json_file(root))

            sym_json = root / "sym.json"
            sym_json.symlink_to(ok_json)
            self.assertFalse(atomic.valid_json_file(sym_json))

            blank_json = root / "blank.json"
            blank_json.write_text("   \n\t ", encoding="utf-8")
            self.assertFalse(atomic.valid_json_file(blank_json))

            bad_json = root / "bad.json"
            bad_json.write_text("{broken", encoding="utf-8")
            self.assertFalse(atomic.valid_json_file(bad_json))

            bad_utf8 = root / "bad_utf8.json"
            bad_utf8.write_bytes(b"\xff\xfe")
            self.assertFalse(atomic.valid_json_file(bad_utf8))

    def test_process_alive_and_cleanup_stale_temps(self) -> None:
        self.assertFalse(atomic._is_owned_process_alive(0))
        self.assertFalse(atomic._is_owned_process_alive(-5))
        self.assertTrue(atomic._is_owned_process_alive(os.getpid()))
        with patch("handcrafted.atomic.os.kill", return_value=None):
            self.assertTrue(atomic._is_owned_process_alive(1))
        with patch("handcrafted.atomic.os.kill", side_effect=ProcessLookupError):
            self.assertFalse(atomic._is_owned_process_alive(12345))
        with patch("handcrafted.atomic.os.kill", side_effect=PermissionError):
            self.assertTrue(atomic._is_owned_process_alive(12345))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(atomic.cleanup_stale_temps(root / "no_such_dir"), 0)

            now = 10_000.0
            active_tmp = root / f".a.tmp.{os.getpid()}.1"
            active_tmp.write_text("live", encoding="utf-8")
            os.utime(active_tmp, (now - 10.0, now - 10.0))

            dead_tmp = root / ".b.tmp.999999.1"
            dead_tmp.write_text("dead", encoding="utf-8")
            os.utime(dead_tmp, (now - 10.0, now - 10.0))

            non_pid_fresh = root / ".c.tmp.nopid"
            non_pid_fresh.write_text("fresh", encoding="utf-8")
            os.utime(non_pid_fresh, (now - 10.0, now - 10.0))

            exact_old = root / f".d.tmp.{os.getpid()}.2"
            exact_old.write_text("old", encoding="utf-8")
            os.utime(exact_old, (now - 600.0, now - 600.0))

            real_victim = root / "victim.txt"
            real_victim.write_text("keep", encoding="utf-8")
            sym_tmp = root / ".e.tmp.999999.3"
            sym_tmp.symlink_to(real_victim)

            dir_tmp = root / ".f.tmp.999999.4"
            dir_tmp.mkdir()

            self.assertFalse(atomic._is_temp_file_stale(root / "missing.tmp", max_age_seconds=600.0, now_epoch=now))
            self.assertTrue(atomic._is_temp_file_stale(exact_old, max_age_seconds=600.0, now_epoch=now))
            self.assertFalse(atomic._is_temp_file_stale(non_pid_fresh, max_age_seconds=600.0, now_epoch=now))

            with (
                patch("handcrafted.atomic.time.time", return_value=now),
                patch("handcrafted.atomic._is_owned_process_alive", side_effect=lambda pid: pid == os.getpid()),
            ):
                removed = atomic.cleanup_stale_temps(root, max_age_seconds=600.0)
            self.assertEqual(removed, 2)
            self.assertTrue(active_tmp.exists())
            self.assertFalse(dead_tmp.exists())
            self.assertTrue(non_pid_fresh.exists())
            self.assertFalse(exact_old.exists())
            self.assertTrue(sym_tmp.is_symlink())
            self.assertTrue(real_victim.exists())

            # unlink OSError 무시 경로
            err_tmp = root / ".g.tmp.999999.5"
            err_tmp.write_text("x", encoding="utf-8")
            with (
                patch("handcrafted.atomic._is_temp_file_stale", return_value=True),
                patch.object(Path, "unlink", side_effect=OSError("perm")),
            ):
                self.assertEqual(atomic.cleanup_stale_temps(root), 0)

    def test_workspace_lock_modes_reentry_and_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lock_file = root / "locks" / "ws.lock"
            sym_lock = root / "sym.lock"
            sym_lock.symlink_to(lock_file)

            with self.assertRaises(OSError) as ctx:
                with atomic.workspace_lock(sym_lock):
                    pass
            self.assertEqual(ctx.exception.errno, errno.ELOOP)

            # 1) 단독 배타 락(shared=False): 서브프로세스 LOCK_SH 거부(42)
            with atomic.workspace_lock(lock_file, shared=False):
                self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=True), 42)
                self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=False), 42)
            self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=False), 0)

            # 2) 단독 공유 락(shared=True): 서브프로세스 LOCK_SH 허용(0), LOCK_EX 거부(42)
            with atomic.workspace_lock(lock_file, shared=True):
                self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=True), 0)
                self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=False), 42)
                # 3) shared -> exclusive 승격 후 종료 시 shared 복귀
                with atomic.workspace_lock(lock_file, shared=False):
                    self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=True), 42)
                self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=True), 0)
                self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=False), 42)

            # 4) exclusive -> exclusive 재진입 종료 후에도 외부 배타 락 유지 + count 정확 추적
            key = str(lock_file.resolve())
            with atomic.workspace_lock(lock_file, shared=False):
                held = atomic._get_thread_lock_map()
                self.assertEqual(held[key].count, 1)
                with atomic.workspace_lock(lock_file, shared=False):
                    self.assertEqual(held[key].count, 2)
                    self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=True), 42)
                self.assertEqual(held[key].count, 1)
                self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=True), 42)
            self.assertNotIn(key, atomic._get_thread_lock_map())

            # count==0 잔여 상태가 있어도 새 락 획득(L303 Gt->GtE 살상) + 0o644 open mode 검증
            held_map = atomic._get_thread_lock_map()
            held_map[key] = atomic._ThreadLockState(count=0, exclusive=False, fd=-1)
            open_modes: list[int] = []
            real_open = os.open

            def _spy_lock_open(p: str, flags: int, mode: int = 0o777) -> int:
                open_modes.append(mode)
                return real_open(p, flags, mode)

            with patch("handcrafted.atomic.os.open", side_effect=_spy_lock_open):
                with atomic.workspace_lock(lock_file, shared=False):
                    self.assertEqual(held_map[key].count, 1)
                    self.assertGreaterEqual(held_map[key].fd, 0)
            self.assertEqual(open_modes, [0o644])

            # 5) exclusive -> shared 재진입 종료 후에도 배타 유지
            with atomic.workspace_lock(lock_file, shared=False):
                with atomic.workspace_lock(lock_file, shared=True):
                    self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=True), 42)
                self.assertEqual(_probe_flock_in_subprocess(lock_file, shared=True), 42)

    def test_run_with_clean_sigpipe(self) -> None:
        self.assertEqual(atomic.run_with_clean_sigpipe(lambda: 7), 7)
        self.assertEqual(atomic.run_with_clean_sigpipe(lambda: 0), 0)

        with patch("handcrafted.atomic._silence_broken_stdout") as mock_silence:
            def _raise_bp() -> int:
                raise BrokenPipeError

            self.assertEqual(atomic.run_with_clean_sigpipe(_raise_bp), atomic.EXIT_OK)
            mock_silence.assert_called_once()

        with (
            patch("handcrafted.atomic._silence_broken_stdout") as mock_silence,
            patch.object(sys.stdout, "flush", side_effect=BrokenPipeError),
        ):
            def _raise_exit() -> int:
                raise SystemExit(3)

            with self.assertRaises(SystemExit) as ctx:
                atomic.run_with_clean_sigpipe(_raise_exit)
            self.assertEqual(ctx.exception.code, 3)
            mock_silence.assert_called_once()


class RunnerMutationTests(unittest.TestCase):
    """handcrafted.runner 변이 살상 단위 테스트."""

    def _make_item(self, practice_dir: Path, rel: str, main_code: str = "print('ok')\n", test_code: str | None = None) -> Path:
        item_dir = practice_dir / rel
        item_dir.mkdir(parents=True, exist_ok=True)
        (item_dir / "main.py").write_text(main_code, encoding="utf-8")
        if test_code is not None:
            (item_dir / "test_main.py").write_text(test_code, encoding="utf-8")
        return item_dir

    def test_item_dirs_filters_skeleton_symlinks_and_hidden(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item_a = self._make_item(root, "01_a")
            self.assertEqual(runner._item_dirs(item_a), [item_a])

            # 직접 디렉터리에 심링크 main.py는 항목으로 인정하지 않음
            sym_direct = root / "02_sym_direct"
            sym_direct.mkdir()
            (sym_direct / "main.py").symlink_to(item_a / "main.py")
            self.assertEqual(runner._item_dirs(sym_direct), [])

            # .skeleton, .hidden, 하위 심링크 main.py 모두 제외
            skel_dir = item_a / ".skeleton"
            skel_dir.mkdir()
            (skel_dir / "main.py").write_text("print('skel')\n", encoding="utf-8")

            hidden_dir = root / ".hidden"
            hidden_dir.mkdir()
            (hidden_dir / "main.py").write_text("print('hidden')\n", encoding="utf-8")

            self.assertEqual(runner._item_dirs(root), [item_a])

    def test_item_env_and_pytest_available_and_check_env(self) -> None:
        item_dir = Path("/tmp/demo_item")
        with patch.dict(os.environ, {}, clear=True):
            env = runner._item_env(item_dir)
        self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")
        self.assertEqual(env["PYTHONPATH"], str(item_dir))
        self.assertEqual(env["PYTEST_ADDOPTS"], "-p no:cacheprovider")

        with patch.dict(os.environ, {"PYTHONPATH": "/existing", "PYTEST_ADDOPTS": "-q"}, clear=True):
            env2 = runner._item_env(item_dir)
        self.assertEqual(env2["PYTHONPATH"], f"{item_dir}{os.pathsep}/existing")
        self.assertEqual(env2["PYTEST_ADDOPTS"], "-q -p no:cacheprovider")

        with patch.dict(os.environ, {"PYTEST_ADDOPTS": "-p no:cacheprovider -v"}, clear=True):
            env3 = runner._item_env(item_dir)
        self.assertEqual(env3["PYTEST_ADDOPTS"], "-p no:cacheprovider -v")

        # _pytest_available
        self.assertFalse(runner._pytest_available(None))
        self.assertFalse(runner._pytest_available(Path("/nonexistent/pytest_bin")))
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "pytest"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            with patch("handcrafted.runner.subprocess.run", return_value=subprocess.CompletedProcess([], 0)):
                self.assertTrue(runner._pytest_available(fake_bin))
            with patch("handcrafted.runner.subprocess.run", return_value=subprocess.CompletedProcess([], 1)):
                self.assertFalse(runner._pytest_available(fake_bin))
            with patch("handcrafted.runner.subprocess.run", side_effect=OSError("bad")):
                self.assertFalse(runner._pytest_available(fake_bin))

        # _check_env missing packages warning (extras non-empty and empty)
        with tempfile.TemporaryDirectory() as tmp:
            layout = Layout(Path(tmp))
            fake_book = unittest.mock.MagicMock()
            fake_book.title = "DemoBook"
            fake_book.check_environment.return_value = ["numpy"]
            fake_book.extras = ("ml",)
            err = io.StringIO()
            with (
                patch("handcrafted.runner.book_for_practice_path", return_value=(fake_book, Path("book"))),
                contextlib.redirect_stderr(err),
            ):
                runner._check_env(layout, Path(tmp))
            self.assertIn("DemoBook", err.getvalue())
            self.assertIn(".[ml]", err.getvalue())

            fake_book.extras = ()
            err2 = io.StringIO()
            with (
                patch("handcrafted.runner.book_for_practice_path", return_value=(fake_book, Path("book"))),
                contextlib.redirect_stderr(err2),
            ):
                runner._check_env(layout, Path(tmp))
            self.assertIn(".[data]", err2.getvalue())

    def test_safe_practice_file_and_select_test_file_cwe59(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            item_a = self._make_item(layout.practice, "book/01_a", test_code="assert True\n")
            item_b = self._make_item(layout.practice, "book/02_b")
            outside = root / "outside.py"
            outside.write_text("print(1)\n", encoding="utf-8")

            self.assertTrue(runner._is_safe_practice_file(layout, item_a / "main.py"))
            self.assertFalse(runner._is_safe_practice_file(layout, item_a))
            self.assertFalse(runner._is_safe_practice_file(layout, outside))

            # practice/ 내부 파일을 가리키는 심링크도 거부 (CWE-59, or->and 살상)
            internal_sym_main = item_b / "sym_main.py"
            internal_sym_main.symlink_to(item_a / "main.py")
            self.assertFalse(runner._is_safe_practice_file(layout, internal_sym_main))

            # _select_item_test_file: test_main.py 우선, 내부 심링크 거부, 깨진 심링크 거부, test.py 폴백, 미존재
            selected, err = runner._select_item_test_file(layout, item_a)
            self.assertEqual(selected, item_a / "test_main.py")
            self.assertIsNone(err)

            (item_b / "test_main.py").symlink_to(item_a / "test_main.py")
            selected_sym, err_sym = runner._select_item_test_file(layout, item_b)
            self.assertIsNone(selected_sym)
            self.assertIn("거부", err_sym or "")

            (item_b / "test_main.py").unlink()
            (item_b / "test_main.py").symlink_to(root / "no_such_target.py")
            selected_broken, err_broken = runner._select_item_test_file(layout, item_b)
            self.assertIsNone(selected_broken)
            self.assertIn("거부", err_broken or "")

            (item_b / "test_main.py").unlink()
            (item_b / "test.py").write_text("assert True\n", encoding="utf-8")
            selected_fb, err_fb = runner._select_item_test_file(layout, item_b)
            self.assertEqual(selected_fb, item_b / "test.py")
            self.assertIsNone(err_fb)

            (item_b / "test.py").unlink()
            selected_none, err_none = runner._select_item_test_file(layout, item_b)
            self.assertIsNone(selected_none)
            self.assertIn("찾을 수 없습니다", err_none or "")

    def test_build_test_command_and_run_and_test_modes(self) -> None:
        tf = Path("/tmp/item/test_main.py")
        py = Path("/usr/bin/python3")
        pt = Path("/usr/bin/pytest")

        self.assertEqual(
            runner._build_test_command(tf, pytest_executable=pt, python_executable=py, base_pytest_args=["-q"], extra_args=["-k", "x"]),
            ["/usr/bin/pytest", "-p", "no:cacheprovider", "-q", "-k", "x", "--", "./test_main.py"],
        )
        with self.assertRaises(ValueError):
            runner._build_test_command(
                tf, pytest_executable=pt, python_executable=py, base_pytest_args=["-v"], extra_args=["-k", "a", "--", "pos"]
            )
        self.assertEqual(
            runner._build_test_command(tf, pytest_executable=None, python_executable=py, base_pytest_args=["-v"], extra_args=["arg1"]),
            ["/usr/bin/python3", "-B", "--", "./test_main.py", "arg1"],
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            item_ok = self._make_item(layout.practice, "book/01_ok", "print('hello')\n", "import sys; sys.exit(0)\n")
            item_fail = self._make_item(
                layout.practice,
                "book/02_fail",
                "import sys; sys.exit(5)\n",
                "import sys; print('boom_out'); print('boom_err', file=sys.stderr); sys.exit(1)\n",
            )
            item_notest = self._make_item(layout.practice, "book/03_notest")
            empty_dir = layout.practice / "book" / "99_empty"
            empty_dir.mkdir(parents=True)

            # run(): 정상 실행, 비영 종료코드 전파, 누락 main.py 거부
            self.assertEqual(runner.run(layout, "book/01_ok", []), 0)
            self.assertEqual(runner.run(layout, "book/02_fail/main.py", []), 5)
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                self.assertEqual(runner.run(layout, "book/99_empty", []), 1)
            self.assertIn("main.py", err_buf.getvalue())

            # test(): 단일 파일, 심링크 단일 파일 거부, 빈 디렉터리, 단일 항목(정상/미존재), 배치(PASS/FAIL/미존재/타임아웃)
            with patch("handcrafted.runner._pytest_available", return_value=False):
                self.assertEqual(runner.test(layout, "book/01_ok/test_main.py"), 0)

                sym_tf = item_ok / "sym_test.py"
                sym_tf.symlink_to(item_ok / "test_main.py")
                err_sym = io.StringIO()
                with (
                    patch.object(Layout, "practice_target", return_value=sym_tf),
                    contextlib.redirect_stderr(err_sym),
                ):
                    self.assertEqual(runner.test(layout, "book/01_ok/sym_test.py"), 1)
                self.assertIn("거부", err_sym.getvalue())
                sym_tf.unlink()

                err_empty = io.StringIO()
                with contextlib.redirect_stderr(err_empty):
                    self.assertEqual(runner.test(layout, "book/99_empty"), 1)
                self.assertIn("실습 항목", err_empty.getvalue())

                self.assertEqual(runner.test(layout, "book/01_ok"), 0)
                err_nt = io.StringIO()
                with contextlib.redirect_stderr(err_nt):
                    self.assertEqual(runner.test(layout, "book/03_notest"), 1)
                self.assertIn("테스트 파일", err_nt.getvalue())

                # 배치 모드 PASS/FAIL 라벨 + 실패 stderr 출력 + 요약 + rc=1
                out_batch = io.StringIO()
                err_batch = io.StringIO()
                with contextlib.redirect_stdout(out_batch), contextlib.redirect_stderr(err_batch):
                    rc_batch = runner.test(layout, "book")
                self.assertEqual(rc_batch, 1)
                self.assertIn("[PASS] practice/book/01_ok", out_batch.getvalue())
                self.assertIn("[FAIL] practice/book/02_fail", out_batch.getvalue())
                self.assertIn("[FAIL] practice/book/03_notest", out_batch.getvalue())
                self.assertIn("총 3개 · 통과 1개 · 실패 2개", out_batch.getvalue())
                self.assertIn("boom_err", err_batch.getvalue())

                # 실패 stdout만 있는 경우에도 stderr로 출력됨
                (item_fail / "test_main.py").write_text("import sys; print('only_stdout_fail'); sys.exit(1)\n", encoding="utf-8")
                out_b2 = io.StringIO()
                err_b2 = io.StringIO()
                with contextlib.redirect_stdout(out_b2), contextlib.redirect_stderr(err_b2):
                    passed = runner._run_batch_item_test(
                        layout,
                        item_fail,
                        use_pytest=False,
                        pytest_executable=None,
                        python_executable=Path(sys.executable),
                    )
                self.assertFalse(passed)
                self.assertIn("[FAIL]", out_b2.getvalue())
                self.assertIn("only_stdout_fail", err_b2.getvalue())

                # TimeoutExpired 분기
                out_to = io.StringIO()
                with (
                    patch("handcrafted.runner.subprocess.run", side_effect=subprocess.TimeoutExpired("cmd", 30)),
                    contextlib.redirect_stdout(out_to),
                ):
                    self.assertFalse(
                        runner._run_batch_item_test(
                            layout,
                            item_ok,
                            use_pytest=False,
                            pytest_executable=None,
                            python_executable=Path(sys.executable),
                        )
                    )
                self.assertIn("시간 초과", out_to.getvalue())

                # 배치 전원 통과 시 rc=0 + 통과 테스트 stdout이 stderr로 누출되지 않음(L219)
                (item_ok / "test_main.py").write_text("print('quiet_pass_out')\n", encoding="utf-8")
                (item_fail / "test_main.py").write_text("assert True\n", encoding="utf-8")
                (item_notest / "test_main.py").write_text("assert True\n", encoding="utf-8")
                out_all_ok = io.StringIO()
                err_all_ok = io.StringIO()
                with contextlib.redirect_stdout(out_all_ok), contextlib.redirect_stderr(err_all_ok):
                    self.assertEqual(runner.test(layout, "book"), 0)
                self.assertIn("총 3개 · 통과 3개 · 실패 0개", out_all_ok.getvalue())
                self.assertNotIn("quiet_pass_out", err_all_ok.getvalue())

    def test_reset_guards_and_broken_skeleton_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            item_ok = self._make_item(layout.practice, "book/01_ok", "modified\n")
            skel = item_ok / ".skeleton"
            (skel / "sub").mkdir(parents=True)
            (skel / "main.py").write_text("original\n", encoding="utf-8")
            (skel / "sub" / "helper.py").write_text("x = 1\n", encoding="utf-8")

            # 파일 대상 거부
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(runner.reset(layout, "book/01_ok/main.py"), 1)

            # 정상 복원
            out_ok = io.StringIO()
            with contextlib.redirect_stdout(out_ok):
                self.assertEqual(runner.reset(layout, "book/01_ok"), 0)
            self.assertEqual((item_ok / "main.py").read_text(encoding="utf-8"), "original\n")
            self.assertEqual((item_ok / "sub" / "helper.py").read_text(encoding="utf-8"), "x = 1\n")
            self.assertIn("초기화 완료", out_ok.getvalue())

            # 깨진 .skeleton 심링크(직접 및 하위) 모두 심링크 사유로 거부 (L345-346 or->and 살상)
            broken_item = self._make_item(layout.practice, "book/02_broken")
            (broken_item / ".skeleton").symlink_to(root / "does_not_exist_dir")
            err_b1 = io.StringIO()
            with contextlib.redirect_stderr(err_b1):
                self.assertEqual(runner.reset(layout, "book/02_broken"), 1)
            self.assertIn("심볼릭 링크", err_b1.getvalue())
            err_b2 = io.StringIO()
            with contextlib.redirect_stderr(err_b2):
                self.assertEqual(runner.reset(layout, "book"), 1)
            self.assertIn("심볼릭 링크", err_b2.getvalue())

            # .skeleton 없는 디렉터리 거부
            no_skel = self._make_item(layout.practice, "book/03_noskel")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(runner.reset(layout, "book/03_noskel"), 1)

            # 대상 파일 위치에 디렉터리 충돌 시 거부
            dir_conflict = self._make_item(layout.practice, "book/04_dirconflict")
            (dir_conflict / ".skeleton").mkdir()
            (dir_conflict / ".skeleton" / "conflict.py").write_text("x = 1\n", encoding="utf-8")
            (dir_conflict / "conflict.py").mkdir()
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(runner.reset(layout, "book/04_dirconflict"), 1)

            # 대상 파일이 심링크면 거부
            sym_dest = self._make_item(layout.practice, "book/05_symdest")
            (sym_dest / ".skeleton").mkdir()
            (sym_dest / ".skeleton" / "main.py").write_text("clean\n", encoding="utf-8")
            (sym_dest / "main.py").unlink()
            (sym_dest / "main.py").symlink_to(no_skel / "main.py")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(runner.reset(layout, "book/05_symdest"), 1)

            # 상위 경로가 외부 심링크면 거부
            sym_anc = self._make_item(layout.practice, "book/06_symanc")
            (sym_anc / ".skeleton" / "sub").mkdir(parents=True)
            (sym_anc / ".skeleton" / "sub" / "a.py").write_text("a = 1\n", encoding="utf-8")
            (sym_anc / "sub").symlink_to(no_skel)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(runner.reset(layout, "book/06_symanc"), 1)

            # 상위 경로가 item_dir 내부를 가리키는 심링크여도 거부 (CWE-59 _validate_dest_ancestors:286 살상)
            sym_internal = self._make_item(layout.practice, "book/07_syminternal")
            (sym_internal / ".skeleton" / "sub").mkdir(parents=True)
            (sym_internal / ".skeleton" / "sub" / "a.py").write_text("a = 1\n", encoding="utf-8")
            (sym_internal / "internal_dir").mkdir()
            (sym_internal / "sub").symlink_to(sym_internal / "internal_dir")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(runner.reset(layout, "book/07_syminternal"), 1)
            self.assertFalse((sym_internal / "internal_dir" / "a.py").exists())


class FrontmatterMutationTests(unittest.TestCase):
    """handcrafted.frontmatter 변이 살상 단위 테스트."""

    def test_file_id_banner_and_clean_field(self) -> None:
        self.assertEqual(frontmatter.file_id(PurePosixPath("main.py")), "main.py")
        self.assertEqual(frontmatter.file_id(PurePosixPath("book/main.py")), "book-main.py")
        self.assertEqual(frontmatter.file_id(PurePosixPath("book/01_ch/01_item/main.py")), "book-01_ch_01_item_main.py")

        self.assertEqual(frontmatter._clean_field("a\r\nb --> c"), "a b --&gt; c")

        py_b = frontmatter.banner(PurePosixPath("book/01/main.py"), "Book Title")
        self.assertTrue(py_b.startswith("# ===="))
        self.assertIn("# @file: book-01_main.py\n", py_b)
        self.assertIn("# @path: practice/book/01/main.py\n", py_b)
        self.assertIn("# @book: Book Title\n", py_b)

        md_b = frontmatter.banner(PurePosixPath("book/01/README.md"), "A --> B")
        self.assertTrue(md_b.startswith("<!--\n===="))
        self.assertIn("@book: A --&gt; B\n", md_b)
        self.assertTrue(md_b.endswith("-->\n\n"))

    def test_preserved_headers_pep263_yaml_and_body_blanks(self) -> None:
        rel_py = PurePosixPath("book/01/main.py")
        rel_md = PurePosixPath("book/01/README.md")

        # 1) PEP 263 모든 분기
        shebang_only = frontmatter.apply_banner("#!/usr/bin/env python3\nprint(1)\n", rel_py, "cite")
        self.assertTrue(shebang_only.startswith("#!/usr/bin/env python3\n# ===="))

        shebang_cookie = frontmatter.apply_banner("#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\nprint(1)\n", rel_py, "cite")
        self.assertTrue(shebang_cookie.startswith("#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\n# ===="))

        line1_cookie = frontmatter.apply_banner("# coding: utf-8\nprint(1)\n", rel_py, "cite")
        self.assertTrue(line1_cookie.startswith("# coding: utf-8\n# ===="))

        blank_then_cookie = frontmatter.apply_banner("\n# coding=utf-8\nprint(1)\n", rel_py, "cite")
        self.assertTrue(blank_then_cookie.startswith("\n# coding=utf-8\n# ===="))

        comment_then_cookie = frontmatter.apply_banner("# intro\n# coding: utf-8\nprint(1)\n", rel_py, "cite")
        self.assertTrue(comment_then_cookie.startswith("# intro\n# coding: utf-8\n# ===="))

        code_then_cookie = frontmatter.apply_banner("x = 1\n# coding: utf-8\n", rel_py, "cite")
        self.assertTrue(code_then_cookie.startswith("# ===="))

        single_comment = frontmatter._extract_py_preserved_header("# just comment")
        self.assertEqual(single_comment, ("", "# just comment"))

        already = frontmatter.banner(rel_py, "cite") + "print(1)\n"
        self.assertEqual(frontmatter._extract_py_preserved_header(already), ("", already))

        # 2) Markdown YAML 모든 분기 (L119, L125, L128, L131-135)
        self.assertEqual(frontmatter._extract_md_yaml_header(""), ("", ""))
        non_yaml = "# Title\nkey: val\n---\nbody\n"
        self.assertEqual(frontmatter._extract_md_yaml_header(non_yaml), ("", non_yaml))

        no_key_yaml = "---\n# comment only\n- item\n---\nbody\n"
        self.assertEqual(frontmatter._extract_md_yaml_header(no_key_yaml), ("", no_key_yaml))

        invalid_line_yaml = "---\ntitle: ok\nnot a valid yaml line\n---\nbody\n"
        self.assertEqual(frontmatter._extract_md_yaml_header(invalid_line_yaml), ("", invalid_line_yaml))

        unclosed_yaml = "---\ntitle: ok\nbody\n"
        self.assertEqual(frontmatter._extract_md_yaml_header(unclosed_yaml), ("", unclosed_yaml))

        # 개행 없는 닫힘 `---` -> 끝에 \n 보장 (L128 살상)
        no_trailing_nl = "---\n# note\n\n  indented\n- list_item\ntitle: demo\n---"
        yaml_hdr, yaml_rest = frontmatter._extract_md_yaml_header(no_trailing_nl)
        self.assertTrue(yaml_hdr.endswith("---\n"))
        self.assertEqual(yaml_rest, "")

        # 기타 확장자
        self.assertEqual(frontmatter._extract_preserved_header("hello", ".txt"), ("", "hello"))

        # 3) 본문 선행 빈 줄 보존(L154) 및 중복 배너 제거 + BOM/CRLF 정규화
        banner_once = frontmatter.banner(rel_py, "cite")
        with_leading_blank = banner_once + "\n\nprint(1)\n"
        self.assertEqual(frontmatter.apply_banner(with_leading_blank, rel_py, "cite"), with_leading_blank)

        doubled = "\ufeff" + banner_once + "\n\n" + banner_once + "print(1)\r\n"
        cleaned = frontmatter.apply_banner(doubled, rel_py, "cite")
        self.assertEqual(cleaned, banner_once + "print(1)\n")

        md_applied = frontmatter.apply_banner("---\ntitle: T\n---\n# Hi\n", rel_md, "cite")
        self.assertTrue(md_applied.startswith("---\ntitle: T\n---\n<!--\n===="))
        self.assertEqual(frontmatter.apply_banner(md_applied, rel_md, "cite"), md_applied)

    def test_apply_all_detailed_excludes_dirs_and_warns_symlinks_and_fifo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout(root)
            # practice/ 미존재 시 빈 결과
            empty_res = frontmatter.apply_all_detailed(layout)
            self.assertEqual((empty_res.scanned, empty_res.updated, empty_res.warnings), (0, 0, []))

            book_dir = layout.practice / "book" / "01_ch"
            book_dir.mkdir(parents=True)
            real_py = book_dir / "main.py"
            real_py.write_text("print(1)\n", encoding="utf-8")
            real_md = book_dir / "README.md"
            real_md.write_text("# Doc\n", encoding="utf-8")
            (book_dir / "notes.txt").write_text("ignore\n", encoding="utf-8")

            # EXCLUDE_DIRS 및 점(.) 디렉터리 내부 파일에는 배너가 주입되면 안 됨 (L223 살상)
            excluded_files: list[Path] = []
            for ex_dir in ("assets", "cases", "__pycache__", ".skeleton", ".hidden"):
                sub = book_dir / ex_dir
                sub.mkdir()
                ex_py = sub / "skip.py"
                ex_md = sub / "skip.md"
                ex_py.write_text("x = 1\n", encoding="utf-8")
                ex_md.write_text("# skip\n", encoding="utf-8")
                excluded_files.extend([ex_py, ex_md])

            # 심링크와 FIFO는 warnings에 기록되고 scanned에는 포함되지 않음 (L188-190 도달 실증)
            sym_py = book_dir / "link.py"
            sym_py.symlink_to(real_py)
            fifo_py = book_dir / "pipe.py"
            os.mkfifo(fifo_py)

            # 비UTF-8 파일
            bad_utf8 = book_dir / "bad.py"
            bad_utf8.write_bytes(b"\xff\xfe# bad\n")

            res = frontmatter.apply_all_detailed(layout)
            self.assertEqual(res.scanned, 3)  # main.py, README.md, bad.py
            self.assertEqual(res.updated, 2)  # main.py, README.md
            self.assertEqual(len(res.warnings), 3)  # link.py, pipe.py, bad.py
            self.assertTrue(any("link.py" in w for w in res.warnings))
            self.assertTrue(any("pipe.py" in w for w in res.warnings))
            self.assertTrue(any("bad.py" in w for w in res.warnings))

            for ex_file in excluded_files:
                self.assertNotIn("@file:", ex_file.read_text(encoding="utf-8"), str(ex_file))

            # 2회차 멱등성 + apply_all 2-튜플 반환
            scanned2, updated2 = frontmatter.apply_all(layout)
            self.assertEqual((scanned2, updated2), (3, 0))

            # 쓰기 오류 시 warnings 기록
            real_py.write_text("print(2)\n", encoding="utf-8")
            with patch("handcrafted.frontmatter.atomic_write_text", side_effect=OSError("disk full")):
                res_err = frontmatter.apply_all_detailed(layout)
            self.assertTrue(any("쓰기 오류" in w for w in res_err.warnings))


if __name__ == "__main__":
    unittest.main()
