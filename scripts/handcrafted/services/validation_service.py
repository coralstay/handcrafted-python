# ---
# title: handcrafted.services.validation_service
# description: hc validate --run과 validate_content_data.py --run이 공유하는 단일 목표 코드 실행 검증 서비스
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 hc validate --run과 scripts/validate_content_data.py --run의 드리프트(EC-25)를 제거하고,
#   CWD 작업공간 오염(임시 격리 디렉터리 미사용), 전체 os.environ 자격증명 누출(CWE-526 · CWE-200),
#   Python 격리 모드(-I) 미적용, OSError 미포착, 비정상 종료 시 stdout 오류 유실,
#   명시적 cases의 빈 예상 출력("") 검증 생략 결함을 원천 차단한다.
#   참고: 스티브 맥코넬 『Code Complete 2』 §8(방어적 프로그래밍),
#   데이비드 토머스/앤드류 헌트 『실용주의 프로그래머』(최소 권한 · 직교성 · 부수효과 격리 · DRY/SSOT),
#   마틴 파울러 『리팩터링 2판』(중복 코드 제거 · 함수 추출),
#   MITRE CWE-526/CWE-200, OWASP ASVS v5.0, NIST SP 800-218 SSDF PW.7/PW.8.
# [동작] 모든 Python 항목의 target_code를 최소 화이트리스트 환경변수(자격증명·PYTHONPATH 제거, HOME/TMPDIR=샌드박스)와
#   격리 모드(`python -I -B -X utf8`) 서브프로세스로 실행해 종료 코드·stdout/stderr 폴백·cases 출력을 단일 규약으로 검증한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py(차등 DT-01) 및 test_handcrafted.py 전수 통과.
# [한계] 비파이썬(SQL 등) 항목은 스키마 정적 검증만 수행하고 Python 인터프리터 실행은 건너뛴다.

"""단일 목표 코드 실행 검증 도메인 서비스 (SSOT, EC-25 해결)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from handcrafted.schema import Item, ValidationIssue

DEFAULT_RUN_TIMEOUT_SECONDS = 10
_ALLOWLIST_ENV_KEYS: tuple[str, ...] = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "SYSTEMROOT")


@dataclass(frozen=True)
class IsolatedPythonResult:
    """격리된 임시 작업 디렉터리 Python 서브프로세스 실행 결과."""

    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    os_error: str = ""


def _build_isolated_env(sandbox_dir: str | None = None) -> dict[str, str]:
    """최소 실행 환경변수만 화이트리스트로 구성하고 호스트 자격증명·PYTHONPATH를 차단한다 (CWE-526/200)."""
    env: dict[str, str] = {}
    for key in _ALLOWLIST_ENV_KEYS:
        value = os.environ.get(key)
        if value is not None:
            env[key] = value
    if sandbox_dir is not None:
        env["HOME"] = sandbox_dir
        env["TMPDIR"] = sandbox_dir
        env["TEMP"] = sandbox_dir
        env["TMP"] = sandbox_dir
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    env["MPLBACKEND"] = "Agg"
    return env


def run_isolated_python(
    code: str,
    *,
    stdin_text: str | None = None,
    python_executable: Path | None = None,
    timeout_seconds: float = DEFAULT_RUN_TIMEOUT_SECONDS,
    extra_python_args: Sequence[str] = (),
) -> IsolatedPythonResult:
    """임시 격리 디렉터리에서 격리 모드(-I -B -X utf8) Python 서브프로세스로 코드를 실행한다."""
    executable = str(python_executable) if python_executable is not None else sys.executable
    command = [executable, "-I", "-B", "-X", "utf8", *extra_python_args, "-c", code]
    with tempfile.TemporaryDirectory(prefix="hc_validate_") as sandbox_dir:
        try:
            completed_process = subprocess.run(
                command,
                cwd=sandbox_dir,
                input=stdin_text,
                stdin=subprocess.DEVNULL if stdin_text is None else None,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                env=_build_isolated_env(sandbox_dir),
            )
        except subprocess.TimeoutExpired:
            return IsolatedPythonResult(returncode=-1, stdout="", stderr="", timed_out=True)
        except OSError as exc:
            return IsolatedPythonResult(returncode=-1, stdout="", stderr="", os_error=str(exc))
    return IsolatedPythonResult(
        returncode=completed_process.returncode,
        stdout=completed_process.stdout,
        stderr=completed_process.stderr,
    )


def run_target_code(
    code: str,
    stdin_text: str = "",
    *,
    python_executable: Path | None = None,
    timeout_seconds: int = DEFAULT_RUN_TIMEOUT_SECONDS,
) -> tuple[int, str]:
    """목표 파이썬 코드를 임시 격리 디렉터리 서브프로세스로 실행하고 `(종료코드, 출력/오류)`를 반환한다."""
    run_result = run_isolated_python(
        code,
        stdin_text=stdin_text,
        python_executable=python_executable,
        timeout_seconds=timeout_seconds,
    )
    if run_result.timed_out:
        return -1, f"시간 초과 (>{timeout_seconds}s)"
    if run_result.os_error:
        return -1, run_result.os_error
    if run_result.returncode == 0:
        return 0, run_result.stdout.strip()
    error_output = run_result.stderr.strip() or run_result.stdout.strip()
    return run_result.returncode, error_output


def verify_item_execution(
    item: Item,
    *,
    python_executable: Path | None = None,
    timeout_seconds: int = DEFAULT_RUN_TIMEOUT_SECONDS,
) -> list[ValidationIssue]:
    """항목의 목표 코드를 실행해 종료 코드 0 및 expected_output/cases 일치 여부를 단일 규약으로 검증한다."""  # ---- 1
    if item.lang != "python":
        return []
    has_explicit_cases = bool(item.cases)
    runs = [
        (f"예제 {case_num}", stdin_text, expected_output)
        for case_num, (stdin_text, expected_output) in enumerate(item.cases, 1)
    ] or [("실행", "", item.expected_output)]

    issues: list[ValidationIssue] = []
    for label, stdin_text, expected_output in runs:
        exit_code, actual_output = run_target_code(
            item.target_code,
            stdin_text,
            python_executable=python_executable,
            timeout_seconds=timeout_seconds,
        )
        if exit_code != 0:
            last_line = actual_output.splitlines()[-1] if actual_output else f"종료 코드 {exit_code}"
            issues.append(ValidationIssue(item.source, 0, item.title, "target_code", f"{label} 실행 실패: {last_line}"))
        elif (has_explicit_cases or expected_output) and actual_output != expected_output.strip():
            field_name = "cases" if has_explicit_cases else "expected_output"
            detail = f"{label} 출력 불일치: 실제 {actual_output!r} != 예상 {expected_output.strip()!r}"
            issues.append(ValidationIssue(item.source, 0, item.title, field_name, detail))
    return issues


# ======== 노트 ========
# 1 빈 expected_output 크래시 누락 방지
#   설명: cases와 expected_output이 모두 비어 있어도 항상 1회 실행해 ZeroDivisionError 등 런타임 크래시를 검출한다.
#   관련: scripts/tests/test_advanced_quality.py, 『실용주의 프로그래머』 Ch.2 DRY/SSOT
#   개념: 단일 진실 원천 (SSOT)
