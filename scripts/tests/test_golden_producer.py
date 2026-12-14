# ---
# title: tests.test_golden_producer
# description: Gate 4 변이 어댑터 · Gate 5 승인 레지스트리 · golden_pack.v1.json 계약 공급 모듈 테스트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-15'
# updated_date: '2026-12-15'
# ---
# [왜] freeride 정답지 공급 모듈의 5계층 게이트(변이 살해율 실측, 사람 승인, 변조 시 OUTDATED 강등,
#   golden_pack.v1.json 해시 봉인·미승인 혼입 차단) 계약을 자동 회귀 검증한다.
#   참고: 제라드 메자로스 『xUnit Test Patterns』, 톰 롱 『굳코드 배드코드』 §10.
# [동작] 임시 워크스페이스에서 mut-audit.py 실실행, golden_registry, golden_pack, hc golden CLI를 검증한다.
# [확인] .venv/bin/python -m pytest scripts/tests/test_golden_producer.py 전수 통과.
# [한계] mut-audit.py가 없는 환경에서는 실실행 변이 테스트를 건너뛴다.

"""Gate 4 변이 · Gate 5 승인 · golden_pack.v1.json 공급 모듈 단위·통합 테스트."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from handcrafted.cli import main as hc_main
from handcrafted.exercises.dedup import pending_root
from handcrafted.exercises.golden_pack import (
    PACK_KIND_CONTROL,
    PACK_KIND_VERIFIED,
    PACK_SCHEMA_VERSION,
    export_golden_pack,
    extract_runtime_deps,
    verify_golden_pack,
)
from handcrafted.exercises.golden_registry import (
    STATUS_OUTDATED,
    STATUS_PENDING,
    STATUS_VERIFIED,
    approve_golden_entries,
    load_golden_registry,
    mutate_and_record_books,
    render_review_sheet,
    sync_registry_drift,
)
from handcrafted.exercises.mutation_gate import (
    find_mut_audit_script,
    format_survivor_diagnostic,
    verify_candidate_mutation,
)
from handcrafted.loader import format_items_txt
from handcrafted.paths import Layout

_STRONG_CODE = """\
def apply_tier_fee(amount: int, is_vip: bool) -> int:
    if amount <= 0:
        raise ValueError("amount must be positive")
    rate = 2 if is_vip else 5
    fee = (amount * rate) // 100
    return amount + fee


if __name__ == "__main__":
    print(apply_tier_fee(1000, False))
"""

_STRONG_TEST = """\
def test_apply_tier_fee_boundaries() -> None:
    mod = load_main()
    assert mod.apply_tier_fee(1000, False) == 1050
    assert mod.apply_tier_fee(1000, True) == 1020
    assert mod.apply_tier_fee(100, False) == 105
    assert mod.apply_tier_fee(1, False) == 1
    with pytest.raises(ValueError):
        mod.apply_tier_fee(0, False)
    with pytest.raises(ValueError):
        mod.apply_tier_fee(-10, True)
"""

_WEAK_TEST = """\
def test_apply_tier_fee_weak() -> None:
    mod = load_main()
    assert mod.apply_tier_fee(1000, False) > 0
"""


def _write_golden_txt(book_dir: Path, filename: str, *, code: str, test_code: str, title: str = "001. 클램프") -> Path:
    book_dir.mkdir(parents=True, exist_ok=True)
    item = {
        "section_dir": "01_core",
        "section_title": "1장 코어",
        "num": "001",
        "slug": "clamp",
        "title": title,
        "page": "p.12",
        "concept": "값 범위 제한 경계 조건 처리 원리 " * 6,
        "problem": "양수 범위로 값을 제한하는 함수를 작성하세요.",
        "target_code": code,
        "expected_output": "5",
        "test_code": test_code,
        "steps": ["Step 1: 하한 검사", "Step 2: 상한 검사"],
        "pitfalls": ["경계값 0과 limit 정확 비교 주의"],
    }
    path = book_dir / filename
    path.write_text(format_items_txt([item], header_comment="golden test"), encoding="utf-8")
    return path


class GoldenProducerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repo_layout = Layout.resolve(Path(__file__).resolve().parents[2])
        self.python_executable = self.repo_layout.find_python()
        self.mut_audit = find_mut_audit_script(self.repo_layout)

    def test_extract_runtime_deps_and_mutation_gate_distinguishes_strong_vs_weak(self) -> None:
        deps = extract_runtime_deps("import math\nfrom collections.abc import Sequence\nimport numpy as np\n")
        self.assertEqual(deps, ("collections", "math", "numpy"))
        if self.mut_audit is None:
            self.skipTest("mut-audit.py not found in workspace")
        strong = verify_candidate_mutation(
            _STRONG_CODE, _STRONG_TEST, self.python_executable, layout=self.repo_layout, min_score=80.0,
        )
        self.assertTrue(strong.passed, strong)
        self.assertGreaterEqual(strong.mutation_score, 80.0)

        weak = verify_candidate_mutation(
            _STRONG_CODE, _WEAK_TEST, self.python_executable, layout=self.repo_layout, min_score=80.0,
        )
        self.assertFalse(weak.passed)
        self.assertLess(weak.mutation_score, 80.0)
        self.assertIn("변이 살해율 미달", format_survivor_diagnostic(weak, 80.0))

    def test_registry_approval_drift_and_pack_contract_integrity(self) -> None:
        if self.mut_audit is None:
            self.skipTest("mut-audit.py not found in workspace")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout.resolve(root)
            strong_file = _write_golden_txt(
                layout.content_data / "core-track", "001_strong.txt", code=_STRONG_CODE, test_code=_STRONG_TEST,
            )
            _write_golden_txt(
                layout.content_data / "core-track", "002_weak.txt", code=_STRONG_CODE, test_code=_WEAK_TEST, title="002. 약한테스트",
            )
            _write_golden_txt(
                pending_root(layout) / "core-track", "009_stub.txt", code=_STRONG_CODE, test_code=_WEAK_TEST, title="009. 미검증스텁",
            )

            with (
                patch.object(Layout, "find_python", return_value=self.python_executable),
                patch("handcrafted.exercises.mutation_gate.find_mut_audit_script", return_value=self.mut_audit),
            ):
                recorded = mutate_and_record_books(layout, all_books=True, min_score=80.0, workers=2)
                self.assertEqual(len(recorded), 2)
                registry = load_golden_registry(layout)
                self.assertEqual(registry["core-track/001_strong"].status, STATUS_PENDING)
                self.assertGreaterEqual(registry["core-track/001_strong"].mutation_score, 80.0)
                self.assertLess(registry["core-track/002_weak"].mutation_score, 80.0)

                # 승인 전 verified_golden 내보내기는 Fail-Closed 거부
                with self.assertRaises(ValueError):
                    export_golden_pack(layout, root / "exports" / "empty.json")

                # 변이 점수 미달 항목 단독 승인 거부
                with self.assertRaises(ValueError):
                    approve_golden_entries(layout, entry_id="core-track/002_weak", reviewer="coralstay", min_score=80.0)

                # 통과 항목만 일괄 승인 -> VERIFIED
                approved = approve_golden_entries(layout, all_passing=True, reviewer="coralstay", min_score=80.0)
                self.assertEqual([entry.entry_id for entry in approved], ["core-track/001_strong"])
                self.assertEqual(load_golden_registry(layout)["core-track/001_strong"].status, STATUS_VERIFIED)
                self.assertIn("core-track/001_strong", render_review_sheet(layout))

                # VERIFIED 팩 내보내기 & 검증 통과
                pack_file = root / "exports" / "golden_pack.v1.json"
                summary = export_golden_pack(layout, pack_file, min_score=80.0)
                self.assertEqual(summary.pack_kind, PACK_KIND_VERIFIED)
                self.assertEqual(summary.entry_count, 1)
                ok, issues = verify_golden_pack(pack_file)
                self.assertTrue(ok, issues)

                # 1바이트 변조 시 pack_sha256 및 code_sha256 검증 즉시 실패
                tampered = json.loads(pack_file.read_text(encoding="utf-8"))
                self.assertEqual(tampered["schema_version"], PACK_SCHEMA_VERSION)
                tampered["entries"][0]["target_code"] += "\n# tampered"
                tampered_file = root / "exports" / "tampered.json"
                tampered_file.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
                ok_tampered, issues_tampered = verify_golden_pack(tampered_file)
                self.assertFalse(ok_tampered)
                self.assertTrue(any("pack_sha256" in msg for msg in issues_tampered))

                # Negative Control 대조군 팩 내보내기 & 검증 통과
                ctrl_file = root / "exports" / "control.json"
                ctrl_summary = export_golden_pack(layout, ctrl_file, negative_control=True)
                self.assertEqual(ctrl_summary.pack_kind, PACK_KIND_CONTROL)
                ok_ctrl, ctrl_issues = verify_golden_pack(ctrl_file)
                self.assertTrue(ok_ctrl, ctrl_issues)

                # 원본 파일 수정 시 VERIFIED -> OUTDATED 자동 강등
                _write_golden_txt(
                    layout.content_data / "core-track",
                    strong_file.name,
                    code=_STRONG_CODE.replace("fee", "charge"),
                    test_code=_STRONG_TEST,
                )
                drifted = sync_registry_drift(layout)
                self.assertEqual(drifted["core-track/001_strong"].status, STATUS_OUTDATED)

    def test_cli_golden_dispatch_end_to_end(self) -> None:
        if self.mut_audit is None:
            self.skipTest("mut-audit.py not found in workspace")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = Layout.resolve(root)
            _write_golden_txt(layout.content_data / "cli-track", "001_ok.txt", code=_STRONG_CODE, test_code=_STRONG_TEST)
            with (
                patch.object(Layout, "find_python", return_value=self.python_executable),
                patch("handcrafted.exercises.mutation_gate.find_mut_audit_script", return_value=self.mut_audit),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(hc_main(["--root", str(root), "golden", "mutate", "--all", "--workers", "1"]), 0)
                self.assertEqual(hc_main(["--root", str(root), "golden", "status"]), 0)
                self.assertEqual(hc_main(["--root", str(root), "golden", "review-sheet", "--output", "exports/sheet.md"]), 0)
                self.assertEqual(hc_main(["--root", str(root), "golden", "approve", "--all-passing", "--reviewer", "coralstay"]), 0)
                self.assertEqual(hc_main(["--root", str(root), "golden", "export", "--output", "exports/pack.json"]), 0)
                self.assertEqual(hc_main(["--root", str(root), "golden", "verify-pack", "exports/pack.json"]), 0)
            self.assertTrue((root / "exports" / "sheet.md").is_file())
            self.assertTrue((root / "exports" / "pack.json").is_file())


if __name__ == "__main__":
    unittest.main()
