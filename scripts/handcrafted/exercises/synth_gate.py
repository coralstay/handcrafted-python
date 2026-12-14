# ---
# title: handcrafted.exercises.synth_gate
# description: Stage 3 LLM 합성 후보의 JSON 파싱 및 3계층 정적·중복·격리 실실행 검증 게이트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-15'
# updated_date: '2026-12-15'
# ---
# [왜] 대규모 언어 모델이 합성한 실습 코드의 구문 오류·보일러플레이트 재유입·비결정성·중복 지문·
#   테스트 실패를 본 데이터(content_data/) 승격 전에 순수 검증 게이트로 원천 차단한다.
#   참고: 톰 롱 『굳코드 배드코드』 §4(Fail-Fast), 마틴 파울러 『리팩터링 2판』,
#   Python ast/subprocess 표준 문서 (https://docs.python.org/3/library/subprocess.html).
# [동작] JSON 응답을 SynthCandidate로 파싱하고 Gate 1(AST·반보일러플레이트·결정성),
#   Gate 2(AST 구조 지문 중복), Gate 3(격리 디렉터리 main.py 실실행 + pytest 통과)을 수행한다.
# [확인] scripts/tests/test_curate_llm.py 단위·실실행 테스트 및 arch-fitness 통과.
# [한계] Gate 3은 로컬 Python/pytest 가상환경을 서브프로세스로 호출하며 항목당 8초/12초 타임아웃을 적용한다.

"""Stage 3 LLM 합성 후보 파싱 및 3계층 정적·중복·실실행 검증 게이트."""

from __future__ import annotations

import ast
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from handcrafted.exercises.dedup import (
    ast_structural_fingerprint,
    extract_defined_symbols,
    is_boilerplate_code,
)

_FORBIDDEN_RUNTIME_RE = re.compile(
    r"\b(?:input|open|eval|exec|urllib|requests|httpx|subprocess|os\.system|os\.popen|"
    r"pickle\.loads|datetime\.now|datetime\.today|time\.time|time\.sleep|uuid4)\b|shell\s*=\s*True"
)

TEST_HARNESS_HEADER = (
    "from __future__ import annotations\n"
    "import importlib.util\n"
    "import pathlib\n"
    "import sys\n\n"
    "try:\n"
    "    import pytest\n"
    "except ImportError:\n"
    "    pytest = None\n\n"
    "HERE = pathlib.Path(__file__).resolve().parent\n\n\n"
    "def load_main():\n"
    '    spec = importlib.util.spec_from_file_location("kata_main", HERE / "main.py")\n'
    "    assert spec is not None and spec.loader is not None\n"
    "    module = importlib.util.module_from_spec(spec)\n"
    "    sys.modules[spec.name] = module\n"
    "    spec.loader.exec_module(module)\n"
    "    return module\n\n\n"
)


@dataclass(frozen=True)
class SynthCandidate:
    """LLM이 합성한 단일 연습 문제 후보."""

    skip: bool
    skip_reason: str
    title: str
    problem: str
    target_code: str
    test_code: str
    steps: tuple[str, ...]
    pitfalls: tuple[str, ...]


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    cleaned = raw_text.strip()
    fenced = re.search(r"```(?:json)?\s*\n(.*?)```", cleaned, re.DOTALL | re.IGNORECASE)
    if fenced:
        cleaned = fenced.group(1).strip()
    start_index = cleaned.find("{")
    end_index = cleaned.rfind("}")
    if start_index < 0 or end_index <= start_index:
        return None
    try:
        parsed = json.loads(cleaned[start_index : end_index + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _clean_text_tuple(raw_values: object) -> tuple[str, ...]:
    if not isinstance(raw_values, list):
        return ()
    return tuple(str(entry).strip() for entry in raw_values if str(entry).strip())


def _strip_trailing_whitespace(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.strip().splitlines())


def parse_synth_candidate(raw_text: str) -> SynthCandidate | None:
    """LLM JSON 응답에서 SynthCandidate를 파싱한다."""
    payload = _extract_json_object(raw_text)
    if payload is None:
        return None
    return SynthCandidate(
        skip=bool(payload.get("skip", False)),
        skip_reason=str(payload.get("skip_reason") or "").strip(),
        title=str(payload.get("title") or "").strip(),
        problem=str(payload.get("problem") or "").strip(),
        target_code=_strip_trailing_whitespace(str(payload.get("target_code") or "")),
        test_code=_strip_trailing_whitespace(str(payload.get("test_code") or "")),
        steps=_clean_text_tuple(payload.get("steps")),
        pitfalls=_clean_text_tuple(payload.get("pitfalls")),
    )


def _check_syntax_and_length(candidate: SynthCandidate) -> str | None:
    if not candidate.target_code or not candidate.test_code:
        return "target_code 또는 test_code가 비어 있습니다."
    code_lines = [
        line for line in candidate.target_code.splitlines() if line.strip() and not line.strip().startswith("#")
    ]
    if len(code_lines) < 6:
        return "target_code가 6줄 미만으로 지나치게 단순합니다."
    try:
        ast.parse(candidate.target_code)
        ast.parse(candidate.test_code)
    except SyntaxError as exc:
        return f"Python 구문 오류: {exc}"
    return None


def _check_test_contract(test_code: str) -> str | None:
    if "def test_" not in test_code or "load_main()" not in test_code:
        return "test_code는 반드시 def test_* 함수와 load_main() 호출을 포함해야 합니다."
    if "def load_main(" in test_code or "from main import" in test_code:
        return "load_main() 재정의 및 from main import는 금지됩니다(주입된 load_main()을 사용하세요)."
    if "test_execution(capsys)" in test_code:
        return "단순 stdout 문자열 비교(test_execution(capsys)) 대신 실제 함수 호출 단위 테스트를 작성하세요."
    return None


def verify_candidate_static(candidate: SynthCandidate, seen_fingerprints: set[str]) -> str | None:
    """Gate 1(AST·반보일러플레이트·결정성)과 Gate 2(AST 구조 중복)를 검증한다."""
    basic_error = _check_syntax_and_length(candidate)
    if basic_error is not None:
        return basic_error
    if not extract_defined_symbols(candidate.target_code):
        return "target_code에 재사용 가능한 def 함수 또는 class 정의가 없습니다."
    if is_boilerplate_code(candidate.target_code):
        return "금지된 규칙 폴백 보일러플레이트 심볼이 포함되어 있습니다."
    if _FORBIDDEN_RUNTIME_RE.search(candidate.target_code):
        return "비결정적·외부 I/O 호출(input/open/network/datetime.now 등)은 허용되지 않습니다."
    test_error = _check_test_contract(candidate.test_code)
    if test_error is not None:
        return test_error
    if ast_structural_fingerprint(candidate.target_code) in seen_fingerprints:
        return "기존 도서 항목과 AST 구조가 동일한 중복 코드입니다."
    return None


def verify_candidate_runtime(
    target_code: str,
    test_code: str,
    python_executable: Path,
    pytest_executable: Path,
) -> tuple[bool, str, str]:
    """Gate 3: 격리 디렉터리에서 main.py 실실행(stdout 캡처)과 pytest 통과를 검증한다."""
    try:
        with tempfile.TemporaryDirectory(prefix="hc_llm_gate_") as sandbox_str:
            sandbox = Path(sandbox_str)
            (sandbox / "main.py").write_text(target_code + "\n", encoding="utf-8")
            (sandbox / "test_main.py").write_text(TEST_HARNESS_HEADER + test_code + "\n", encoding="utf-8")
            run_process = subprocess.run(
                [str(python_executable), "main.py"],
                cwd=sandbox,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=8,
            )
            if run_process.returncode != 0:
                detail = (run_process.stderr or run_process.stdout)[-240:]
                return False, "", f"main.py 실행 실패(rc={run_process.returncode}): {detail}"
            captured_output = run_process.stdout.strip()
            if not captured_output:
                return False, "", "main.py가 stdout 출력을 생성하지 않았습니다 (if __name__ == '__main__'에서 print 필수)."
            test_process = subprocess.run(
                [str(pytest_executable), "-q", "test_main.py"],
                cwd=sandbox,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=12,
            )
            if test_process.returncode != 0:
                detail = (test_process.stdout + test_process.stderr)[-300:]
                return False, "", f"pytest 실패(rc={test_process.returncode}): {detail}"
            return True, captured_output, ""
    except subprocess.TimeoutExpired:
        return False, "", "실행 시간 초과(타임아웃)"
    except OSError as exc:
        return False, "", f"실행 환경 오류: {exc}"


__all__ = [
    "TEST_HARNESS_HEADER",
    "SynthCandidate",
    "parse_synth_candidate",
    "verify_candidate_runtime",
    "verify_candidate_static",
]
