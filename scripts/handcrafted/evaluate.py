# ---
# title: handcrafted.evaluate
# description: 표본 평가 집계, 통계 검정 및 마크다운·JSON 보고서 원자 생성기
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] results.json·report.md 비원자 직접 쓰기(EC-22)로 인한 중단 시 손상 위험을
#   제거하고 160줄 단일 함수(evaluate)를 응집된 단계별 헬퍼로 분해한다.
#   참고: 마틴 파울러 『리팩터링 2판』(Split Phase / Extract Function),
#   스티브 맥코넬 『Code Complete 2』(루틴 길이 ≤65줄·중첩 ≤3단).
# [동작] 검증 완료된 표본 페이지의 엔진별 출력을 채점하고 Clopper-Pearson·Holm·
#   McNemar·부호검정 결과를 atomic_write_json/atomic_write_text로 저장한다.
# [확인] scripts/tests/test_handcrafted.py 및 Fitness 테스트(≤65줄·≤3중첩) 통과.
# [한계] labels.json의 verified=True 및 gt.md가 없는 페이지는 미검증으로 건너뛴다.

"""표본 평가 집계와 통계 검정 → sample/reports/report.md, results.json."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from handcrafted import stats
from handcrafted.atomic import atomic_write_json, atomic_write_text
from handcrafted.benchmark import PageScore, score_page
from handcrafted.ingest import clean_ocr_text
from handcrafted.paths import Layout
from handcrafted.sampling import (
    ELEMENT_KO,
    ELEMENTS,
    load_manifest,
    manifest_pages,
    page_dir,
    read_labels,
    sample_root,
)

VISION_FILE = "ocr_vision.txt"


def engine_outputs(directory: Path) -> dict[str, tuple[Path, bool]]:
    """페이지 디렉토리의 엔진 출력 파일 → {엔진명: (경로, 구조화 여부)}."""
    found_outputs: dict[str, tuple[Path, bool]] = {}
    vision_path = directory / VISION_FILE
    if vision_path.is_file():
        found_outputs["vision"] = (vision_path, False)
    for vlm_file_path in sorted(directory.glob("vlm_*.md")):
        engine_name = vlm_file_path.stem.removeprefix("vlm_")
        found_outputs[engine_name] = (vlm_file_path, True)
    return found_outputs


@dataclass
class EngineSummary:
    engine: str
    n: int = 0
    passed: int = 0
    ci: tuple[float, float] = (0.0, 1.0)
    p_value: float = 1.0
    significant: bool = False
    mean_cer: float = 0.0
    zero_failure_claim: str = ""
    elements: dict[str, dict] = field(default_factory=dict)
    biased_pages: int = 0


def _score_verified_pages(
    layout: Layout,
    manifest: dict,
    engines: list[str] | None,
) -> tuple[dict[str, dict[str, PageScore]], dict[str, int], list[str], dict[str, set[str]]]:
    scores_by_engine: dict[str, dict[str, PageScore]] = {}
    phase_by_page: dict[str, int] = {}
    skipped_page_ids: list[str] = []
    biased_by_engine: dict[str, set[str]] = {}
    criteria = manifest["criteria"]

    for sample_page in manifest_pages(manifest):
        page_directory = page_dir(layout, sample_page)
        labels = read_labels(layout, sample_page)
        gt_file = page_directory / "gt.md"
        if not labels.get("verified") or not gt_file.is_file():
            skipped_page_ids.append(sample_page.sid)
            continue
        phase_by_page[sample_page.sid] = sample_page.phase
        ground_truth_text = gt_file.read_text(encoding="utf-8")
        gt_source_engine = str(labels.get("gt_source") or "")

        for engine_name, (output_path, is_structured) in engine_outputs(page_directory).items():
            if engines and engine_name not in engines:
                continue
            candidate_text = output_path.read_text(encoding="utf-8")
            if engine_name == "vision":
                candidate_text = clean_ocr_text(candidate_text)
            scores_by_engine.setdefault(engine_name, {})[sample_page.sid] = score_page(
                candidate_text, ground_truth_text, labels, criteria, engine=engine_name, structured=is_structured
            )
            if gt_source_engine and gt_source_engine == engine_name:
                biased_by_engine.setdefault(engine_name, set()).add(sample_page.sid)
    return scores_by_engine, phase_by_page, skipped_page_ids, biased_by_engine


def _summarize_engine(
    engine_name: str,
    scores_by_page: dict[str, PageScore],
    phase_by_page: dict[str, int],
    biased_pages: set[str],
    size_params: tuple[float, float, float],
) -> EngineSummary:
    alpha, null_pass_rate, zero_failure_max_rate = size_params
    summary = EngineSummary(engine=engine_name, biased_pages=len(biased_pages))
    phase1_ids = [page_id for page_id in scores_by_page if phase_by_page[page_id] == 1]
    summary.n = len(phase1_ids)
    summary.passed = sum(scores_by_page[page_id].passed for page_id in phase1_ids)

    if summary.n:
        summary.ci = stats.clopper_pearson(summary.passed, summary.n, alpha)
        summary.p_value = stats.binom_test_greater(summary.passed, summary.n, null_pass_rate)
        summary.significant = summary.p_value <= alpha
        summary.mean_cer = sum(scores_by_page[pid].metrics["page_cer"] for pid in phase1_ids) / summary.n
        required_n = stats.n_zero_failure(zero_failure_max_rate, alpha)
        if summary.passed == summary.n and summary.n >= required_n:
            summary.zero_failure_claim = f"실패율 < {zero_failure_max_rate:.0%} 입증 (n={summary.n} ≥ {required_n}, 실패 0)"
        elif summary.passed == summary.n:
            summary.zero_failure_claim = f"실패 0 이지만 n={summary.n} < {required_n} — 표본 부족"
        else:
            summary.zero_failure_claim = f"실패 {summary.n - summary.passed}건 — 무결점 주장 불가"

    element_p_values: dict[str, float] = {}
    for element_name in ELEMENTS:
        relevant = [score for score in scores_by_page.values() if element_name in score.checks]
        if not relevant:
            continue
        passed_count = sum(score.checks[element_name] for score in relevant)
        valid_count = len(relevant)
        p_val = stats.binom_test_greater(passed_count, valid_count, null_pass_rate)
        element_p_values[element_name] = p_val
        summary.elements[element_name] = {
            "n": valid_count,
            "passed": passed_count,
            "ci": stats.clopper_pearson(passed_count, valid_count, alpha),
            "p": p_val,
        }
    for element_name, is_sig in stats.holm(element_p_values, alpha).items():
        summary.elements[element_name]["holm_significant"] = is_sig
    return summary


def _compare_engine_pairs(
    scores_by_engine: dict[str, dict[str, PageScore]],
    phase_by_page: dict[str, int],
    alpha: float,
) -> list[dict]:
    comparisons: list[dict] = []
    engine_names = sorted(scores_by_engine)
    for idx, engine_a in enumerate(engine_names):
        for engine_b in engine_names[idx + 1 :]:
            common_ids = [
                pid for pid in scores_by_engine[engine_a] if pid in scores_by_engine[engine_b] and phase_by_page[pid] == 1
            ]
            if not common_ids:
                continue
            a_only = sum(scores_by_engine[engine_a][p].passed and not scores_by_engine[engine_b][p].passed for p in common_ids)
            b_only = sum(scores_by_engine[engine_b][p].passed and not scores_by_engine[engine_a][p].passed for p in common_ids)
            better, worse, better_only, worse_only = (
                (engine_a, engine_b, a_only, b_only) if a_only >= b_only else (engine_b, engine_a, b_only, a_only)
            )
            mcnemar_p = stats.mcnemar_exact(better_only, worse_only)
            cer_diffs = [
                scores_by_engine[better][p].metrics["page_cer"] - scores_by_engine[worse][p].metrics["page_cer"]
                for p in common_ids
            ]
            sign_p = stats.sign_test_less(cer_diffs)
            comparisons.append({
                "better": better,
                "worse": worse,
                "n": len(common_ids),
                "better_only": better_only,
                "worse_only": worse_only,
                "mcnemar_p": mcnemar_p,
                "mcnemar_significant": mcnemar_p <= alpha,
                "sign_p_cer": sign_p,
                "sign_significant": sign_p <= alpha,
            })
    return comparisons


def evaluate(layout: Layout, engines: list[str] | None = None) -> dict:
    """표본 페이지에 대한 엔진별 인식 성능을 채점하고 통계 검정 요약 및 보고서를 원자 생성한다."""
    manifest = load_manifest(layout)
    size_plan = manifest.get("size_plan", {})
    alpha = float(size_plan.get("alpha", stats.DEFAULT_ALPHA))
    null_pass_rate = float(size_plan.get("exact_p0", 0.90))
    zero_failure_max_rate = float(size_plan.get("zero_failure_pmax", 0.05))
    size_params = (alpha, null_pass_rate, zero_failure_max_rate)

    scores_by_engine, phase_by_page, skipped_ids, biased_by_engine = _score_verified_pages(layout, manifest, engines)
    summaries = {
        name: _summarize_engine(name, scores, phase_by_page, biased_by_engine.get(name, set()), size_params)
        for name, scores in scores_by_engine.items()
    }
    result = {
        "alpha": alpha,
        "p0": null_pass_rate,
        "criteria": manifest["criteria"],
        "skipped_unverified": skipped_ids,
        "summaries": {name: asdict(summary) for name, summary in summaries.items()},
        "pairs": _compare_engine_pairs(scores_by_engine, phase_by_page, alpha),
        "pages": {
            name: {pid: asdict(score) for pid, score in scores.items()}
            for name, scores in scores_by_engine.items()
        },
        "plan": size_plan,
    }
    reports_dir = sample_root(layout) / "reports"
    atomic_write_json(reports_dir / "results.json", result)
    atomic_write_text(reports_dir / "report.md", render_report(result, manifest))
    return result


def _pct(ratio: float) -> str:
    return f"{ratio * 100:.1f}%"


def _render_element_sections(summaries: dict[str, dict]) -> list[str]:
    lines = ["", "## 2. 요소별 합격률 (1·2단계, Holm 보정)", ""]
    for engine_name, engine_summary in sorted(summaries.items()):
        if not engine_summary["elements"]:
            continue
        lines += [f"### `{engine_name}`", "", "| 요소 | n | 합격 | 합격률 | CI | p | Holm |", "|---|---:|---:|---:|---|---:|:---:|"]
        for element_name in ELEMENTS:
            element_stats = engine_summary["elements"].get(element_name)
            if not element_stats:
                continue
            ci_low, ci_high = element_stats["ci"]
            rate = element_stats["passed"] / element_stats["n"]
            holm_verdict = "✅" if element_stats.get("holm_significant") else "—"
            lines.append(
                f"| {ELEMENT_KO[element_name]} | {element_stats['n']} | {element_stats['passed']} | "
                f"{_pct(rate)} | [{_pct(ci_low)}, {_pct(ci_high)}] | {element_stats['p']:.3g} | {holm_verdict} |"
            )
        lines.append("")
    return lines


def render_report(result: dict, manifest: dict) -> str:
    """평가 집계 결과를 마크다운 검증 보고서로 렌더링한다."""
    report_lines = [
        "# OCR / VLM 인식률 검증 보고서",
        "",
        f"- 표본: 층화 무작위, seed `{manifest['seed']}`, 모집단 N={manifest['population']}, 1단계 n={manifest['n']}",
        f"- 유의수준 α = {result['alpha']}  ·  귀무가설 합격률 p0 = {result['p0']}",
        f"- 미검증(평가 제외) 페이지: {len(result['skipped_unverified'])}개",
        "",
        "## 1. 엔진별 페이지 합격률 (1단계 표본)",
        "",
        "| 엔진 | n | 합격 | 합격률 | 99.95% 정확 CI | p-value (H0: p≤p0) | 판정 | 평균 CER | 무결점 주장 | GT 편향 주의 |",
        "|---|---:|---:|---:|---|---:|:---:|---:|---|---:|",
    ]
    for engine_name, summary in sorted(result["summaries"].items()):
        pass_rate = summary["passed"] / summary["n"] if summary["n"] else 0
        ci_low, ci_high = summary["ci"]
        verdict = "✅ 유의" if summary["significant"] else "—"
        report_lines.append(
            f"| `{engine_name}` | {summary['n']} | {summary['passed']} | {_pct(pass_rate)} | "
            f"[{_pct(ci_low)}, {_pct(ci_high)}] | {summary['p_value']:.3g} | {verdict} | "
            f"{_pct(summary['mean_cer'])} | {summary['zero_failure_claim']} | {summary['biased_pages'] or ''} |"
        )

    report_lines.extend(_render_element_sections(result["summaries"]))
    report_lines += [
        "## 3. 엔진 쌍 비교 (같은 페이지, 1단계)",
        "",
        "| 우세 | 열세 | n | 우세만 통과 | 열세만 통과 | McNemar p | 부호검정 p (CER) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for pair in result["pairs"]:
        mc_mark = " ✅" if pair["mcnemar_significant"] else ""
        sign_mark = " ✅" if pair["sign_significant"] else ""
        report_lines.append(
            f"| `{pair['better']}` | `{pair['worse']}` | {pair['n']} | {pair['better_only']} | {pair['worse_only']} | "
            f"{pair['mcnemar_p']:.3g}{mc_mark} | {pair['sign_p_cer']:.3g}{sign_mark} |"
        )
    report_lines += [
        "",
        "## 4. 사전 등록 합격 기준",
        "",
        "```json",
        json.dumps(result["criteria"], ensure_ascii=False, indent=2),
        "```",
        "",
        "> GT 편향 주의: 해당 엔진 출력으로 GT 초안을 만든 페이지 수. 비교 평가에는 다른 엔진 초안 또는 직접 작성한 GT 를 권장합니다.",
        "",
    ]
    return "\n".join(report_lines)


def page_status(layout: Layout) -> list[dict]:
    """표본 매니페스트의 각 페이지별 엔진 출력 및 GT 검증 상태를 조회한다."""
    manifest = load_manifest(layout)
    status_rows: list[dict] = []
    for sample_page in manifest_pages(manifest):
        page_directory = page_dir(layout, sample_page)
        labels = read_labels(layout, sample_page)
        status_rows.append({
            "sid": sample_page.sid,
            "book": sample_page.book,
            "page": sample_page.page,
            "phase": sample_page.phase,
            "engines": sorted(engine_outputs(page_directory)),
            "gt": (page_directory / "gt.md").is_file(),
            "verified": bool(labels.get("verified")),
            "elements": labels.get("elements", []),
        })
    return status_rows
