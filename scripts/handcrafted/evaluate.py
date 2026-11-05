"""표본 평가 집계와 통계 검정 → sample/reports/report.md, results.json."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from handcrafted import stats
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


def evaluate(layout: Layout, engines: list[str] | None = None) -> dict:
    """표본 페이지에 대한 엔진별 인식 성능을 채점하고 통계 검정 요약 및 보고서를 생성한다."""
    manifest = load_manifest(layout)
    size_plan = manifest.get("size_plan", {})
    alpha = float(size_plan.get("alpha", stats.DEFAULT_ALPHA))
    criteria = manifest["criteria"]
    null_pass_rate = float(size_plan.get("exact_p0", 0.90))
    zero_failure_max_rate = float(size_plan.get("zero_failure_pmax", 0.05))

    scores_by_engine: dict[str, dict[str, PageScore]] = {}
    phase_by_page: dict[str, int] = {}
    skipped_page_ids: list[str] = []
    biased_pages_by_engine: dict[str, set[str]] = {}

    for sample_page in manifest_pages(manifest):
        page_directory = page_dir(layout, sample_page)
        labels = read_labels(layout, sample_page)
        gt_file = page_directory / "gt.md"
        if not labels.get("verified") or not gt_file.is_file():
            skipped_page_ids.append(sample_page.sid)
            continue
        phase_by_page[sample_page.sid] = sample_page.phase
        ground_truth_text = gt_file.read_text(encoding="utf-8")

        for engine_name, (output_path, is_structured) in engine_outputs(page_directory).items():
            if engines and engine_name not in engines:
                continue
            candidate_text = output_path.read_text(encoding="utf-8")
            if engine_name == "vision":
                candidate_text = clean_ocr_text(candidate_text)
            scores_by_engine.setdefault(engine_name, {})[sample_page.sid] = score_page(
                candidate_text,
                ground_truth_text,
                labels,
                criteria,
                engine=engine_name,
                structured=is_structured,
            )
            gt_source_engine = str(labels.get("gt_source") or "")
            if gt_source_engine and gt_source_engine == engine_name:
                biased_pages_by_engine.setdefault(engine_name, set()).add(sample_page.sid)

    summaries: dict[str, EngineSummary] = {}
    for engine_name, scores_by_page in scores_by_engine.items():
        engine_summary = EngineSummary(engine=engine_name)
        phase1_page_ids = [page_id for page_id in scores_by_page if phase_by_page[page_id] == 1]
        engine_summary.n = len(phase1_page_ids)
        engine_summary.passed = sum(scores_by_page[page_id].passed for page_id in phase1_page_ids)

        if engine_summary.n:
            engine_summary.ci = stats.clopper_pearson(engine_summary.passed, engine_summary.n, alpha)
            engine_summary.p_value = stats.binom_test_greater(engine_summary.passed, engine_summary.n, null_pass_rate)
            engine_summary.significant = engine_summary.p_value <= alpha
            engine_summary.mean_cer = (
                sum(scores_by_page[page_id].metrics["page_cer"] for page_id in phase1_page_ids) / engine_summary.n
            )
            required_zero_failure_n = stats.n_zero_failure(zero_failure_max_rate, alpha)
            if engine_summary.passed == engine_summary.n and engine_summary.n >= required_zero_failure_n:
                engine_summary.zero_failure_claim = f"실패율 < {zero_failure_max_rate:.0%} 입증 (n={engine_summary.n} ≥ {required_zero_failure_n}, 실패 0)"
            elif engine_summary.passed == engine_summary.n:
                engine_summary.zero_failure_claim = (
                    f"실패 0 이지만 n={engine_summary.n} < {required_zero_failure_n} — 표본 부족"
                )
            else:
                engine_summary.zero_failure_claim = (
                    f"실패 {engine_summary.n - engine_summary.passed}건 — 무결점 주장 불가"
                )

        # 요소별 평가 집계 (1·2단계 모두 포함)
        element_p_values: dict[str, float] = {}
        for element_name in ELEMENTS:
            relevant_scores = [
                page_score for page_score in scores_by_page.values() if element_name in page_score.checks
            ]
            if not relevant_scores:
                continue
            passed_count = sum(page_score.checks[element_name] for page_score in relevant_scores)
            valid_count = len(relevant_scores)
            ci_low, ci_high = stats.clopper_pearson(passed_count, valid_count, alpha)
            element_p_value = stats.binom_test_greater(passed_count, valid_count, null_pass_rate)
            element_p_values[element_name] = element_p_value
            engine_summary.elements[element_name] = {
                "n": valid_count,
                "passed": passed_count,
                "ci": (ci_low, ci_high),
                "p": element_p_value,
            }

        for element_name, is_holm_significant in stats.holm(element_p_values, alpha).items():
            engine_summary.elements[element_name]["holm_significant"] = is_holm_significant

        engine_summary.biased_pages = len(biased_pages_by_engine.get(engine_name, set()))
        summaries[engine_name] = engine_summary

    # 엔진 쌍 비교 (1단계 공통 페이지 대상)
    pair_comparisons: list[dict] = []
    sorted_engine_names = sorted(summaries)
    for idx, engine_a in enumerate(sorted_engine_names):
        for engine_b in sorted_engine_names[idx + 1 :]:
            common_phase1_ids = [
                page_id
                for page_id in scores_by_engine[engine_a]
                if page_id in scores_by_engine[engine_b] and phase_by_page[page_id] == 1
            ]
            if not common_phase1_ids:
                continue
            a_only_passed = sum(
                scores_by_engine[engine_a][page_id].passed and not scores_by_engine[engine_b][page_id].passed
                for page_id in common_phase1_ids
            )
            b_only_passed = sum(
                scores_by_engine[engine_b][page_id].passed and not scores_by_engine[engine_a][page_id].passed
                for page_id in common_phase1_ids
            )
            if a_only_passed >= b_only_passed:
                better_engine, worse_engine = engine_a, engine_b
                better_only_count, worse_only_count = a_only_passed, b_only_passed
            else:
                better_engine, worse_engine = engine_b, engine_a
                better_only_count, worse_only_count = b_only_passed, a_only_passed

            mcnemar_p_value = stats.mcnemar_exact(better_only_count, worse_only_count)
            cer_differences = [
                scores_by_engine[better_engine][page_id].metrics["page_cer"]
                - scores_by_engine[worse_engine][page_id].metrics["page_cer"]
                for page_id in common_phase1_ids
            ]
            sign_test_p_value = stats.sign_test_less(cer_differences)
            pair_comparisons.append(
                {
                    "better": better_engine,
                    "worse": worse_engine,
                    "n": len(common_phase1_ids),
                    "better_only": better_only_count,
                    "worse_only": worse_only_count,
                    "mcnemar_p": mcnemar_p_value,
                    "mcnemar_significant": mcnemar_p_value <= alpha,
                    "sign_p_cer": sign_test_p_value,
                    "sign_significant": sign_test_p_value <= alpha,
                }
            )

    result = {
        "alpha": alpha,
        "p0": null_pass_rate,
        "criteria": criteria,
        "skipped_unverified": skipped_page_ids,
        "summaries": {engine_name: asdict(summary_obj) for engine_name, summary_obj in summaries.items()},
        "pairs": pair_comparisons,
        "pages": {
            engine_name: {page_id: asdict(page_score) for page_id, page_score in scores_by_page.items()}
            for engine_name, scores_by_page in scores_by_engine.items()
        },
        "plan": size_plan,
    }
    reports_dir = sample_root(layout) / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (reports_dir / "report.md").write_text(render_report(result, manifest), encoding="utf-8")
    return result


def _pct(x: float) -> str:
    """비율 값을 소수 첫째 자리 백분율 문자열로 변환한다."""
    return f"{x * 100:.1f}%"


def render_report(result: dict, manifest: dict) -> str:
    """평가 집계 결과를 마크다운 검증 보고서로 렌더링한다."""
    alpha = result["alpha"]
    report_lines = [
        "# OCR / VLM 인식률 검증 보고서",
        "",
        f"- 표본: 층화 무작위, seed `{manifest['seed']}`, 모집단 N={manifest['population']}, 1단계 n={manifest['n']}",
        f"- 유의수준 α = {alpha}  ·  귀무가설 합격률 p0 = {result['p0']}",
        f"- 미검증(평가 제외) 페이지: {len(result['skipped_unverified'])}개",
        "",
        "## 1. 엔진별 페이지 합격률 (1단계 표본)",
        "",
        "| 엔진 | n | 합격 | 합격률 | 99.95% 정확 CI | p-value (H0: p≤p0) | 판정 | 평균 CER | 무결점 주장 | GT 편향 주의 |",
        "|---|---:|---:|---:|---|---:|:---:|---:|---|---:|",
    ]
    for engine_name, engine_summary in sorted(result["summaries"].items()):
        pass_rate = engine_summary["passed"] / engine_summary["n"] if engine_summary["n"] else 0
        ci_low, ci_high = engine_summary["ci"]
        verdict_label = "✅ 유의" if engine_summary["significant"] else "—"
        report_lines.append(
            f"| `{engine_name}` | {engine_summary['n']} | {engine_summary['passed']} | {_pct(pass_rate)} | "
            f"[{_pct(ci_low)}, {_pct(ci_high)}] | {engine_summary['p_value']:.3g} | "
            f"{verdict_label} | {_pct(engine_summary['mean_cer'])} | {engine_summary['zero_failure_claim']} | "
            f"{engine_summary['biased_pages'] or ''} |"
        )

    report_lines += ["", "## 2. 요소별 합격률 (1·2단계, Holm 보정)", ""]
    for engine_name, engine_summary in sorted(result["summaries"].items()):
        if not engine_summary["elements"]:
            continue
        report_lines += [
            f"### `{engine_name}`",
            "",
            "| 요소 | n | 합격 | 합격률 | CI | p | Holm |",
            "|---|---:|---:|---:|---|---:|:---:|",
        ]
        for element_name in ELEMENTS:
            element_stats = engine_summary["elements"].get(element_name)
            if not element_stats:
                continue
            ci_low, ci_high = element_stats["ci"]
            element_pass_rate = element_stats["passed"] / element_stats["n"]
            holm_verdict = "✅" if element_stats.get("holm_significant") else "—"
            report_lines.append(
                f"| {ELEMENT_KO[element_name]} | {element_stats['n']} | {element_stats['passed']} | "
                f"{_pct(element_pass_rate)} | [{_pct(ci_low)}, {_pct(ci_high)}] | "
                f"{element_stats['p']:.3g} | {holm_verdict} |"
            )
        report_lines.append("")

    report_lines += [
        "## 3. 엔진 쌍 비교 (같은 페이지, 1단계)",
        "",
        "| 우세 | 열세 | n | 우세만 통과 | 열세만 통과 | McNemar p | 부호검정 p (CER) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for pair_comparison in result["pairs"]:
        mcnemar_suffix = " ✅" if pair_comparison["mcnemar_significant"] else ""
        sign_suffix = " ✅" if pair_comparison["sign_significant"] else ""
        report_lines.append(
            f"| `{pair_comparison['better']}` | `{pair_comparison['worse']}` | {pair_comparison['n']} | "
            f"{pair_comparison['better_only']} | {pair_comparison['worse_only']} | "
            f"{pair_comparison['mcnemar_p']:.3g}{mcnemar_suffix} | "
            f"{pair_comparison['sign_p_cer']:.3g}{sign_suffix} |"
        )
    report_lines += [
        "",
        "## 4. 사전 등록 합격 기준",
        "",
        "```json",
        json.dumps(result["criteria"], ensure_ascii=False, indent=2),
        "```",
        "",
        "> GT 편향 주의: 해당 엔진 출력으로 GT 초안을 만든 페이지 수. 사람이 검증했더라도 그 엔진에 유리할 수 있으므로,",
        "> 비교 평가에는 다른 엔진 초안 또는 직접 작성한 GT 를 권장합니다.",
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
        status_rows.append(
            {
                "sid": sample_page.sid,
                "book": sample_page.book,
                "page": sample_page.page,
                "phase": sample_page.phase,
                "engines": sorted(engine_outputs(page_directory)),
                "gt": (page_directory / "gt.md").is_file(),
                "verified": bool(labels.get("verified")),
                "elements": labels.get("elements", []),
            }
        )
    return status_rows
