# ---
# title: handcrafted.exercises.mutation_gate
# description: Gate 4 AST 변이 테스트 어댑터 (공용 dev-tools mut-audit.py 연동 및 생존 변이 진단)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-15'
# updated_date: '2026-12-15'
# ---
# [왜] Gate 3(pytest 통과)만으로는 약한 단언(Weak Assertions)이나 핵심 로직을 검증하지 않는 테스트를
#   걸러낼 수 없어, 공용 AST 변이 테스트 도구(mut-audit.py)를 Gate 4로 연동해 실제 변이 살해율을 검증한다.
#   참고: Vladimir Khorikov 『유닛 테스팅』, Papadakis et al. 2019 (Mutation Testing Survey),
#   dev-tools/engineering-baselines/mut-audit.py.
# [동작] 격리 임시 디렉터리에 main.py와 test_main.py를 기록한 뒤 mut-audit.py --sandbox shadow --json을
#   실행해 변이 살해율(mutation_score)과 생존 변이(survivors) 요약을 파싱한다.
# [확인] scripts/tests/test_golden_producer.py 실실행 단위 테스트 및 arch-fitness 통과.
# [한계] mut-audit.py가 없는 환경에서는 실행 실패 오류를 명확히 반환하며(Fail-Closed), 항목당 최대 25개 변이로 상한을 둔다.

"""Gate 4 AST 변이 테스트 어댑터 (`mut-audit.py` 서브프로세스 연동)."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from handcrafted.exercises.synth_gate import TEST_HARNESS_HEADER
from handcrafted.paths import Layout

MUT_AUDIT_ENV = "HANDCRAFTED_MUT_AUDIT"


@dataclass(frozen=True)
class MutationGateResult:
    """단일 항목의 Gate 4 AST 변이 테스트 실측 결과."""

    passed: bool
    mutation_score: float
    killed: int
    survived: int
    total: int
    surviving_summary: tuple[str, ...] = ()
    error: str = ""


def find_mut_audit_script(layout: Layout | None = None) -> Path | None:
    """공용 mut-audit.py 진입점을 환경 변수 또는 워크스페이스 상대 경로에서 탐색한다."""
    env_override = os.environ.get(MUT_AUDIT_ENV, "").strip()
    if env_override:
        candidate = Path(env_override).expanduser()
        return candidate if candidate.is_file() else None
    roots: list[Path] = []
    if layout is not None:
        roots.append(layout.root)
    roots.append(Path(__file__).resolve().parents[3])
    for base_root in roots:
        for ancestor in (base_root.parent, base_root.parent.parent):
            candidate = ancestor / "dev-tools" / "engineering-baselines" / "mut-audit.py"
            if candidate.is_file():
                return candidate
    return None


def _parse_survivors(raw_survivors: Any) -> tuple[str, ...]:
    if not isinstance(raw_survivors, list):
        return ()
    entries: list[str] = []
    for entry in raw_survivors[:5]:
        if not isinstance(entry, dict):
            continue
        line_number = entry.get("line_number", "?")
        diff_text = str(entry.get("diff") or entry.get("description") or "").strip()
        if diff_text:
            entries.append(f"L{line_number}: {diff_text}")
    return tuple(entries)


def _parse_mut_audit_payload(raw_stdout: str, min_score: float) -> MutationGateResult:
    try:
        payload = json.loads(raw_stdout)
    except json.JSONDecodeError as exc:
        return MutationGateResult(False, 0.0, 0, 0, 0, error=f"mut-audit JSON 파싱 실패: {exc}")
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        return MutationGateResult(False, 0.0, 0, 0, 0, error="mut-audit 응답에 summary 필드가 없습니다.")
    total = int(summary.get("total_candidates", 0) or 0)
    killed = int(summary.get("killed", 0) or 0) + int(summary.get("timeout", 0) or 0)
    survived = int(summary.get("survived", 0) or 0)
    score = float(summary.get("mutation_score_percent", 0.0) or 0.0)
    survivors = _parse_survivors(payload.get("survivors"))
    passed = str(payload.get("verdict", "")).upper() == "PASS" and score >= min_score
    return MutationGateResult(passed, round(score, 2), killed, survived, total, survivors)


def verify_candidate_mutation(
    target_code: str,
    test_code: str,
    python_executable: Path,
    *,
    layout: Layout | None = None,
    min_score: float = 80.0,
    max_mutants: int = 25,
    timeout_seconds: int = 45,
) -> MutationGateResult:
    """격리 디렉터리에서 target_code를 AST 변이시켜 test_code의 변이 살해율을 실측한다."""
    mut_audit = find_mut_audit_script(layout)
    if mut_audit is None:
        return MutationGateResult(False, 0.0, 0, 0, 0, error="mut-audit.py 실행 파일을 찾을 수 없습니다.")
    try:
        with tempfile.TemporaryDirectory(prefix="hc_mut_gate_") as sandbox_text:
            sandbox = Path(sandbox_text)
            (sandbox / "main.py").write_text(target_code.rstrip() + "\n", encoding="utf-8")
            (sandbox / "test_main.py").write_text(TEST_HARNESS_HEADER + test_code.rstrip() + "\n", encoding="utf-8")
            command = [
                str(python_executable),
                str(mut_audit),
                "main.py",
                "--repo-root",
                str(sandbox),
                "--python",
                str(python_executable),
                "--test-cmd",
                "-m pytest -q test_main.py",
                "--sandbox",
                "shadow",
                "--no-coverage-guided",
                "--max-mutants",
                str(max(1, max_mutants)),
                "--min-score",
                f"{min_score:.1f}",
                "--json",
            ]
            completed = subprocess.run(
                command,
                cwd=sandbox,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
            if not completed.stdout.strip():
                detail = (completed.stderr or "").strip()[-240:]
                return MutationGateResult(False, 0.0, 0, 0, 0, error=f"mut-audit 실행 실패(rc={completed.returncode}): {detail}")
            return _parse_mut_audit_payload(completed.stdout, min_score)
    except subprocess.TimeoutExpired:
        return MutationGateResult(False, 0.0, 0, 0, 0, error="mut-audit 변이 테스트 시간 초과")
    except OSError as exc:
        return MutationGateResult(False, 0.0, 0, 0, 0, error=f"mut-audit 환경 오류: {exc}")


def format_survivor_diagnostic(result: MutationGateResult, min_score: float = 80.0) -> str:
    """변이 게이트 미달 시 LLM 자가수정 프롬프트용 생존 변이 진단 문구를 생성한다."""
    if result.error:
        return f"변이 테스트 실행 오류: {result.error}"
    lines = [
        f"변이 살해율 미달 ({result.mutation_score:.1f}% < {min_score:.1f}%, killed={result.killed}/{result.total}).",
        "아래 코드 변이가 테스트를 통과해 살아남았습니다. 해당 경계·분기 조건을 검증하는 assertion을 추가하세요:",
    ]
    for survivor in result.surviving_summary:
        lines.append(f"  - {survivor}")
    return "\n".join(lines)


__all__ = [
    "MUT_AUDIT_ENV",
    "MutationGateResult",
    "find_mut_audit_script",
    "format_survivor_diagnostic",
    "verify_candidate_mutation",
]
