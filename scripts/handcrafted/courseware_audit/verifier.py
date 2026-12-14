# ---
# title: handcrafted.courseware_audit.verifier
# description: target_code 서브프로세스 격리 검증기
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 courseware_audit_20의 모듈 import 시 tempfile.mkdtemp() 부작용과
#   인프로세스 exec() + except BaseException(SIGINT 삼킴) 결함, validation_service와의 격리 실행기 중복,
#   미사용 -W SyntaxWarning stderr 무시, 원시 3-튜플 캐시 위치 결합,
#   및 환경변수·시크릿 토큰 출력의 expected_output 영구 저장 위험(CWE-526 · CWE-200)을 제거한다.
#   참고: CWE-94/CWE-526/CWE-200, OWASP ASVS v5.0, NIST SP 800-218 SSDF PW.7/PW.8,
#   PEP 352 BaseException 계층 (https://peps.python.org/pep-0352/),
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(최소 권한 · 격리),
#   마틴 파울러 『리팩터링 2판』 Ch.3 (Remove Duplicate Code), 톰 롱 『굳 코드 배드 코드』 §6.
# [동작] services.validation_service.run_isolated_python 격리 실행기를 공유해 target_code를 실행하고,
#   컴파일 및 런타임 stderr의 SyntaxWarning을 모두 반영한 VerificationResult 값 객체를 반환·캐시한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py(FI-03 SIGINT 전파·격리 검증) 통과.
# [한계] 서브프로세스 실행은 OS 샌드박스(seccomp/seatbelt) 수준의 권한 격리를 대신하지 않는다.

"""target_code 서브프로세스 격리 검증기."""

from __future__ import annotations

import re
import warnings
from pathlib import Path

from handcrafted.courseware_audit.models import (
    NONDETERMINISTIC_CODE_RE,
    NONDETERMINISTIC_OUT_RE,
    VerificationResult,
)
from handcrafted.services.validation_service import run_isolated_python

_SECRET_LIKE_OUTPUT_RE = re.compile(
    r"\b(?:AIza[0-9A-Za-z\-_]{20,}|sk-[A-Za-z0-9\-_]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b"
)


def detect_syntax_warning(code: str) -> tuple[bool, bool]:
    """코드를 컴파일해 (문법유효여부, SyntaxWarning존재여부)를 반환한다."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", SyntaxWarning)
        try:
            compile(code, "<audit_verify>", "exec")
        except (SyntaxError, ValueError, TypeError):
            return False, False
    has_warning = any(issubclass(warning.category, SyntaxWarning) for warning in caught)
    return True, has_warning


def verify_code_isolated(
    code: str,
    *,
    timeout: float = 2.0,
    python_executable: Path | None = None,
) -> VerificationResult:
    """임시 작업 디렉토리에서 도서별(또는 기본) Python 서브프로세스로 코드를 실행 검증한다."""
    if NONDETERMINISTIC_CODE_RE.search(code):
        return VerificationResult(ok=False, stdout="", has_syntax_warning=False)

    syntax_ok, compile_syntax_warning = detect_syntax_warning(code)
    if not syntax_ok:
        return VerificationResult(ok=False, stdout="", has_syntax_warning=compile_syntax_warning)

    run_result = run_isolated_python(  # ---- 1
        code,
        python_executable=python_executable,
        timeout_seconds=timeout,
        extra_python_args=("-W", "default::SyntaxWarning"),
    )
    if run_result.timed_out or run_result.os_error:
        return VerificationResult(ok=False, stdout="", has_syntax_warning=compile_syntax_warning)

    has_syntax_warning = compile_syntax_warning or ("SyntaxWarning:" in run_result.stderr)
    stdout_clean = run_result.stdout.strip()
    if _SECRET_LIKE_OUTPUT_RE.search(stdout_clean):
        return VerificationResult(ok=False, stdout="", has_syntax_warning=has_syntax_warning)
    if run_result.returncode != 0 or NONDETERMINISTIC_OUT_RE.search(stdout_clean):
        return VerificationResult(ok=False, stdout=stdout_clean, has_syntax_warning=has_syntax_warning)
    return VerificationResult(ok=True, stdout=stdout_clean, has_syntax_warning=has_syntax_warning)


def exec_verify_cached(
    code: str,
    cache: dict[str, VerificationResult],
    *,
    timeout: float = 2.0,
    python_executable: Path | None = None,
) -> VerificationResult:
    """VerificationResult를 서브프로세스 실행 후 캐시·반환한다."""
    cache_key = code if python_executable is None else f"{python_executable}\x00{code}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    result = verify_code_isolated(code, timeout=timeout, python_executable=python_executable)
    cache[cache_key] = result
    return result


# ======== 노트 ========
# 1 컴파일+런타임 이중 SyntaxWarning 격리 검출
#   설명: 정적 compile() 단계와 격리 서브프로세스 `-W default::SyntaxWarning` stderr를 모두 검사해
#     동적 실행 중 발생하는 잘못된 이스케이프 경고까지 빠짐없이 포착한다.
#   관련: scripts/handcrafted/services/validation_service.py, https://cwe.mitre.org/data/definitions/94.html
#   개념: Subprocess Isolation · Dual-Stage Warning Detection
