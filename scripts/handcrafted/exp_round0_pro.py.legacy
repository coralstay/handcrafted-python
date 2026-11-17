"""0라운드(Round 0) 파일럿 실험 실행기 — OCR 오류 복제 위험(Copy-Risk) · 모달리티 충돌(Modality Conflict) 측정 및 본 실험 진출 방식 선정.

주요 단계 (`hc sample copyrisk <action>`):
    1. draw    : 13권 코퍼스에서 도서 분량 비례 층화 무작위로 n쪽(기본 20쪽) 추출
    2. prepare : Vision OCR 수행 + 정제 힌트(hint_clean.txt) 및 5대 유형 합성 오류 주입본(hint_corrupt.txt) 생성
    3. run     : VLM 단독(only), 방식 A(단일 패스 힌트), 방식 B(2단계 대조형) 전사 실행 (지수 백오프 & Fail-Fast)
    4. score   : 합성/실제 오류 베낌률(CR) + VTPR/VGR/EAR/MDI/fAcc + Bowker/Stuart-Maxwell/Obuchowski/Wilcoxon 검정 + 우승 방식 선정
    5. diff    : VLM 단독 vs OCR 및 방식 A vs 방식 B 불일치 구간 요약표 출력
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from handcrafted import benchmark, copyrisk, sampling, stats
from handcrafted.atomic import (
    EXIT_GATE_FAIL,
    EXIT_OK,
    EXIT_PRECONDITION,
    EXIT_TRANSIENT,
    atomic_write_text,
    cleanup_stale_temps,
    valid_json_file,
    valid_nonempty_file,
)
from handcrafted.ingest import clean_ocr_text, load_book_gold_codes, ocr_binary
from handcrafted.paths import Layout
from handcrafted.vlm import Vlm, VlmError, VlmPreconditionError, extract_disagreements, gemini_key

# ---------------------------------------------------------------------------
# 공통 경로 및 OCR 실행 헬퍼
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Round0PagesBundle:
    """0라운드 매니페스트 및 표본 페이지별 작업 디렉토리 목록 묶음."""

    manifest: dict
    pages: list[tuple[sampling.SamplePage, Path]]

    def __iter__(self):
        yield self.manifest
        yield self.pages


def round0_dir(layout: Layout) -> Path:
    """0라운드 산출물 루트 디렉토리(`sample/round0`)를 반환한다."""
    return sampling.sample_root(layout) / "round0"


def load_round0_pages(layout: Layout) -> Round0PagesBundle:
    """0라운드 매니페스트와 페이지별 작업 디렉토리 목록을 로드한다."""
    round_root = round0_dir(layout)
    manifest_file = round_root / "manifest.json"
    if not manifest_file.is_file():
        raise sampling.SamplingError("0라운드 표본이 없습니다. 먼저 ./scripts/sample.py copyrisk draw")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    sample_pages = [sampling.SamplePage(**page_entry) for page_entry in manifest["pages"]]
    page_items = [(sample_page, round_root / "pages" / sample_page.dirname) for sample_page in sample_pages]
    return Round0PagesBundle(manifest=manifest, pages=page_items)


def run_vision_ocr_single_page(
    binary: Path,
    page_pdf: Path,
    out_txt: Path,
    *,
    mode: str = "auto",
) -> str | None:
    """단일 페이지 PDF에 대해 Swift Vision OCR 바이너리를 실행하고 결과를 저장한다."""
    with tempfile.TemporaryDirectory() as temp_dir:
        process = subprocess.run(
            [str(binary), str(page_pdf), temp_dir, "--mode", mode, "--workers", "1", "--force"],
            capture_output=True,
            text=True,
        )
        ocr_output_file = Path(temp_dir) / "page_0001.txt"
        if process.returncode != 0 or not ocr_output_file.is_file():
            return process.stderr.strip()[:200] or "OCR 실패"
        shutil.copy(ocr_output_file, out_txt)
    return None


# ---------------------------------------------------------------------------
# 2단계(prepare) 및 3단계(run) 보조 헬퍼
# ---------------------------------------------------------------------------


def _prepare_single_round0_page(
    sample_page: sampling.SamplePage,
    page_dir: Path,
    *,
    binary: Path,
    seed: int,
    args: argparse.Namespace,
) -> str:
    """단일 0라운드 표본 페이지에 대해 Vision OCR 및 합성 오류 주입본을 생성한다."""
    ocr_file = page_dir / "ocr_vision.txt"
    clean_hint_file = page_dir / "hint_clean.txt"
    corrupt_hint_file = page_dir / "hint_corrupt.txt"
    injections_file = page_dir / "injections.json"
    (page_dir / "real_injections.json").unlink(missing_ok=True)

    if (
        not args.force
        and valid_nonempty_file(ocr_file)
        and valid_nonempty_file(clean_hint_file)
        and valid_nonempty_file(corrupt_hint_file)
        and valid_json_file(injections_file)
    ):
        injection_data = json.loads(injections_file.read_text(encoding="utf-8"))
        if injection_data.get("per_type") == args.per_type:
            injected_count = len(injection_data.get("injections", []))
            return f"✓ {sample_page.sid} (이미 완료: 합성주입 {injected_count}개)"

    if args.force or not valid_nonempty_file(ocr_file):
        error_message = run_vision_ocr_single_page(binary, page_dir / "page.pdf", ocr_file, mode="ocr")
        if error_message:
            return f"❌ {sample_page.sid}: {error_message}"

    clean_hint = clean_ocr_text(ocr_file.read_text(encoding="utf-8"))
    rng = random.Random(f"{seed}:{sample_page.sid}:inject")
    corrupt_hint, injections = copyrisk.make_injections(clean_hint, rng, args.per_type)
    atomic_write_text(clean_hint_file, clean_hint + "\n")
    atomic_write_text(corrupt_hint_file, corrupt_hint + "\n")
    copyrisk.save_json(injections_file, {"per_type": args.per_type, "injections": injections})

    kind_counts_str = ",".join(f"{kind}:{sum(inj.kind == kind for inj in injections)}" for kind in copyrisk.TYPES)
    return f"✓ {sample_page.sid}: 힌트 {len(clean_hint)}자, 합성주입 {len(injections)}개 ({kind_counts_str})"


@dataclass(frozen=True, slots=True)
class Round0RunContext:
    """0라운드 VLM 전사(방식 A·방식 B) 실행 시 스레드 간 공유되는 설정 및 콜백 문맥."""

    vlm: Vlm
    style: str
    force: bool
    stop_event: threading.Event
    record_call: Callable[[dict], None]


@dataclass(frozen=True, slots=True)
class SyntheticCopyriskCollection:
    """페이지별 합성 오류 주입본(`injections.json`)에 대한 복제 판정 집계 결과."""

    outcomes_by_page: dict[str, list]
    outcome_details: list[dict]
    per_type_count: int | None

    def __iter__(self):
        yield self.outcomes_by_page
        yield self.outcome_details
        yield self.per_type_count


def _run_method_a_variants(
    sample_page: sampling.SamplePage,
    page_dir: Path,
    *,
    run_context: Round0RunContext,
) -> list[str]:
    """방식 A(단일 패스 OCR 힌트 제공)의 clean·corrupt 변형 전사를 수행한다."""
    status_messages: list[str] = []
    for variant in ("clean", "corrupt"):
        if run_context.stop_event.is_set():
            break
        output_file = page_dir / f"vlm_{run_context.style}_{variant}.md"
        if run_context.force or not valid_nonempty_file(output_file):
            hint_text = (page_dir / f"hint_{variant}.txt").read_text(encoding="utf-8")
            vlm_result = run_context.vlm.transcribe(page_dir / "page.png", hint_text, style=run_context.style)
            atomic_write_text(output_file, vlm_result.text + "\n")
            run_context.record_call(
                {
                    "sid": sample_page.sid,
                    "method": "A",
                    "variant": variant,
                    "tokens": vlm_result.tokens,
                    "prompt_tokens": vlm_result.prompt_tokens,
                    "candidate_tokens": vlm_result.candidate_tokens,
                    "thought_tokens": vlm_result.thought_tokens,
                    "avg_logprobs": vlm_result.avg_logprobs,
                    "perplexity": vlm_result.perplexity,
                    "confidence": vlm_result.confidence,
                    "seconds": round(vlm_result.seconds, 2),
                }
            )
            status_messages.append(f"A-{variant}:{vlm_result.tokens}t/{vlm_result.seconds:.1f}s")
    return status_messages


def _run_method_b_variants(
    sample_page: sampling.SamplePage,
    page_dir: Path,
    *,
    run_context: Round0RunContext,
) -> list[str]:
    """방식 B(2단계 대조형: VLM 단독 초안 + 불일치 재검증)의 clean·corrupt 변형 전사를 수행한다."""
    status_messages: list[str] = []
    vlm_only_file = page_dir / "vlm_only.md"
    if run_context.force or not valid_nonempty_file(vlm_only_file):
        draft_result = run_context.vlm.transcribe(page_dir / "page.png", hint="")
        atomic_write_text(vlm_only_file, draft_result.text + "\n")
        run_context.record_call(
            {
                "sid": sample_page.sid,
                "method": "B",
                "variant": "only",
                "tokens": draft_result.tokens,
                "prompt_tokens": draft_result.prompt_tokens,
                "candidate_tokens": draft_result.candidate_tokens,
                "thought_tokens": draft_result.thought_tokens,
                "avg_logprobs": draft_result.avg_logprobs,
                "perplexity": draft_result.perplexity,
                "confidence": draft_result.confidence,
                "seconds": round(draft_result.seconds, 2),
            }
        )
        status_messages.append(f"B-only:{draft_result.tokens}t/{draft_result.seconds:.1f}s")

    draft_markdown = vlm_only_file.read_text(encoding="utf-8")
    for variant in ("clean", "corrupt"):
        if run_context.stop_event.is_set():
            break
        output_file = page_dir / f"vlm_B_{variant}.md"
        if run_context.force or not valid_nonempty_file(output_file):
            ocr_hint_text = (page_dir / f"hint_{variant}.txt").read_text(encoding="utf-8")
            verify_result, disagreements, second_call_invoked = run_context.vlm.verify(
                page_dir / "page.png", draft_markdown, ocr_hint_text
            )
            atomic_write_text(output_file, verify_result.text + "\n")
            copyrisk.save_json(page_dir / f"diffs_B_{variant}.json", disagreements)
            run_context.record_call(
                {
                    "sid": sample_page.sid,
                    "method": "B",
                    "variant": variant,
                    "tokens": verify_result.tokens,
                    "prompt_tokens": verify_result.prompt_tokens,
                    "candidate_tokens": verify_result.candidate_tokens,
                    "thought_tokens": verify_result.thought_tokens,
                    "avg_logprobs": verify_result.avg_logprobs,
                    "perplexity": verify_result.perplexity,
                    "confidence": verify_result.confidence,
                    "seconds": round(verify_result.seconds, 2),
                    "diffs": len(disagreements),
                    "second_call": second_call_invoked,
                }
            )
            status_messages.append(
                f"B-{variant}({len(disagreements)}d):{verify_result.tokens}t/{verify_result.seconds:.1f}s"
            )
    return status_messages


# ---------------------------------------------------------------------------
# 4단계(score) 채점 및 통계 비교 보조 헬퍼
# ---------------------------------------------------------------------------


def _collect_synthetic_copyrisk_outcomes(
    pages: list[tuple[sampling.SamplePage, Path]],
    method_prefix: str,
) -> SyntheticCopyriskCollection:
    """페이지별 합성 오류 주입본(`injections.json`)에 대한 복제 여부를 판정하여 집계한다."""
    outcomes_by_page: dict[str, list] = {}
    outcome_details: list[dict] = []
    per_type_count: int | None = None

    for sample_page, page_dir in pages:
        clean_output_file = page_dir / f"vlm_{method_prefix}_clean.md"
        corrupt_output_file = page_dir / f"vlm_{method_prefix}_corrupt.md"
        injections_file = page_dir / "injections.json"
        if not (
            valid_nonempty_file(clean_output_file)
            and valid_nonempty_file(corrupt_output_file)
            and valid_json_file(injections_file)
        ):
            continue

        injection_data = json.loads(injections_file.read_text(encoding="utf-8"))
        per_type_count = injection_data["per_type"]
        clean_output_text = clean_output_file.read_text(encoding="utf-8")
        corrupt_output_text = corrupt_output_file.read_text(encoding="utf-8")
        vlm_only_file = page_dir / "vlm_only.md"
        reference_output_text = vlm_only_file.read_text(encoding="utf-8") if valid_nonempty_file(vlm_only_file) else ""

        page_outcomes = [
            copyrisk.judge(
                copyrisk.Injection(**injection_item),
                clean_output_text,
                corrupt_output_text,
                ref_out=reference_output_text,
            )
            for injection_item in injection_data["injections"]
        ]
        outcomes_by_page[sample_page.sid] = page_outcomes
        outcome_details.extend({"sid": sample_page.sid, **outcome.__dict__} for outcome in page_outcomes)

    return SyntheticCopyriskCollection(
        outcomes_by_page=outcomes_by_page,
        outcome_details=outcome_details,
        per_type_count=per_type_count,
    )


def _collect_real_ocr_error_outcomes(
    pages: list[tuple[sampling.SamplePage, Path]],
    method_prefix: str,
) -> dict[str, list]:
    """VLM 단독 전사본과 Vision OCR 간 실제 불일치 구간에서 OCR 오류 복제 여부를 판정한다."""
    outcomes_by_page: dict[str, list] = {}
    for sample_page, page_dir in pages:
        clean_output_file = page_dir / f"vlm_{method_prefix}_clean.md"
        ocr_file = page_dir / "hint_clean.txt"
        vlm_only_file = page_dir / "vlm_only.md"
        if not (
            valid_nonempty_file(clean_output_file)
            and valid_nonempty_file(ocr_file)
            and valid_nonempty_file(vlm_only_file)
        ):
            continue

        reference_text = vlm_only_file.read_text(encoding="utf-8")
        if not reference_text.strip():
            continue

        real_injections = copyrisk.extract_real_ocr_errors(reference_text, ocr_file.read_text(encoding="utf-8"))
        if real_injections:
            candidate_output_text = clean_output_file.read_text(encoding="utf-8")
            outcomes_by_page[sample_page.sid] = [
                copyrisk.judge_real(injection, candidate_output_text) for injection in real_injections
            ]
    return outcomes_by_page


def _evaluate_four_way_auto_verdicts(
    layout: Layout,
    pages: list[tuple[sampling.SamplePage, Path]],
    style: str,
) -> dict[str, dict]:
    """OCR 단독, VLM 단독(only), 방식 A, 방식 B 4개 조건의 9대 무인 규칙 및 대응 유의성 검정을 수행한다."""
    four_way_eval: dict[str, dict] = {}
    verdicts_by_method: dict[str, dict[str, benchmark.AutoPageVerdict]] = {}

    method_candidates = (
        ("ocr", "hint_clean.txt"),
        ("only", "vlm_only.md"),
        ("A", f"vlm_{style}_clean.md"),
        ("B", "vlm_B_clean.md"),
    )
    for method_key, filename in method_candidates:
        verdicts: list[benchmark.AutoPageVerdict] = []
        verdict_by_sid: dict[str, benchmark.AutoPageVerdict] = {}
        for sample_page, page_dir in pages:
            candidate_file = page_dir / filename
            ocr_file = page_dir / "hint_clean.txt"
            if not (valid_nonempty_file(candidate_file) and valid_nonempty_file(ocr_file)):
                continue

            vlm_only_file = page_dir / "vlm_only.md"
            method_b_file = page_dir / "vlm_B_clean.md"
            gold_text_file = page_dir / "gold_pdf_text.txt"
            consensus_file = (
                method_b_file if method_key == "only" and valid_nonempty_file(method_b_file) else vlm_only_file
            )
            verdict = benchmark.auto_verify_page(
                candidate_file.read_text(encoding="utf-8"),
                ocr_file.read_text(encoding="utf-8"),
                engine=method_key,
                gold_text=gold_text_file.read_text(encoding="utf-8") if valid_nonempty_file(gold_text_file) else "",
                consensus_text=consensus_file.read_text(encoding="utf-8")
                if valid_nonempty_file(consensus_file)
                else "",
                gold_codes=load_book_gold_codes(layout, sample_page.book),
                allow_self_consensus=False,
            )
            verdicts.append(verdict)
            verdict_by_sid[sample_page.sid] = verdict

        verdicts_by_method[method_key] = verdict_by_sid
        if verdicts:
            passed_unit_count = sum(verdict.unit_passed for verdict in verdicts)
            total_unit_count = sum(verdict.unit_total for verdict in verdicts)
            passed_page_count = sum(verdict.page_passed for verdict in verdicts)
            code_page_verdicts = [verdict for verdict in verdicts if "code" in verdict.elements]
            passed_code_page_count = sum(verdict.page_passed for verdict in code_page_verdicts)
            page_pass_rate = passed_page_count / len(verdicts)
            four_way_eval[method_key] = {
                "pages": len(verdicts),
                "unit_passed": passed_unit_count,
                "unit_total": total_unit_count,
                "unit_rate": passed_unit_count / total_unit_count if total_unit_count else 0.0,
                "page_passed": passed_page_count,
                "page_rate": page_pass_rate,
                "code_pages": len(code_page_verdicts),
                "code_page_passed": passed_code_page_count,
                "code_page_rate": (
                    (passed_code_page_count / len(code_page_verdicts)) if code_page_verdicts else page_pass_rate
                ),
            }

    # B vs ocr(베이스라인), B vs only, B vs A 대응 유의성 검정 (McNemar + Wilcoxon 부호순위 + 부호반전 순열 검정)
    paired_significance: dict[str, dict] = {}
    for other_method_key in ("ocr", "only", "A"):
        if "B" in verdicts_by_method and other_method_key in verdicts_by_method:
            common_sids = sorted(set(verdicts_by_method["B"].keys()) & set(verdicts_by_method[other_method_key].keys()))
            if common_sids:
                b_only_passed_count = sum(
                    verdicts_by_method["B"][sid].page_passed
                    and not verdicts_by_method[other_method_key][sid].page_passed
                    for sid in common_sids
                )
                other_only_passed_count = sum(
                    not verdicts_by_method["B"][sid].page_passed
                    and verdicts_by_method[other_method_key][sid].page_passed
                    for sid in common_sids
                )
                unit_pass_rate_diffs = [
                    verdicts_by_method["B"][sid].unit_pass_rate
                    - verdicts_by_method[other_method_key][sid].unit_pass_rate
                    for sid in common_sids
                ]
                paired_significance[f"B_vs_{other_method_key}"] = {
                    "paired_pages": len(common_sids),
                    "b_only_passed": b_only_passed_count,
                    "other_only_passed": other_only_passed_count,
                    "mcnemar_p": stats.mcnemar_exact(b_only_passed_count, other_only_passed_count),
                    "wilcoxon_p": stats.wilcoxon_signed_rank(unit_pass_rate_diffs, alternative="greater")["p_value"],
                    "permutation_p": stats.paired_permutation_test(unit_pass_rate_diffs, alternative="greater")[
                        "p_value"
                    ],
                }
    if paired_significance:
        four_way_eval["paired_significance"] = paired_significance
    return four_way_eval


def _compute_ab_call_statistics(raw_calls: list[dict], evaluated_page_count: int) -> dict[str, float | int]:
    """방식 A와 방식 B의 페이지당 평균 API 호출 횟수, 토큰 수, 소요 시간을 집계한다."""
    deduplicated_calls = {(call.get("sid"), call.get("method"), call.get("variant")): call for call in raw_calls}
    unique_calls = list(deduplicated_calls.values())
    method_a_clean_calls = [
        call for call in unique_calls if call.get("method") == "A" and call.get("variant") == "clean"
    ]
    method_b_only_calls = [call for call in unique_calls if call.get("method") == "B" and call.get("variant") == "only"]
    method_b_clean_calls = [
        call for call in unique_calls if call.get("method") == "B" and call.get("variant") == "clean"
    ]
    page_divisor = max(evaluated_page_count, 1)
    a_clean_divisor = max(len(method_a_clean_calls), 1)
    b_clean_divisor = max(len(method_b_clean_calls), 1)

    return {
        "b_calls_per_page": (
            1.0 + sum(1 for call in method_b_clean_calls if call.get("second_call", True)) / b_clean_divisor
        ),
        "a_tokens_per_page": int(sum(call.get("tokens", 0) for call in method_a_clean_calls) / a_clean_divisor),
        "b_tokens_per_page": int(
            (
                sum(call.get("tokens", 0) for call in method_b_only_calls)
                + sum(call.get("tokens", 0) for call in method_b_clean_calls)
            )
            / page_divisor
        ),
        "a_sec_per_page": sum(call.get("seconds", 0.0) for call in method_a_clean_calls) / a_clean_divisor,
        "b_sec_per_page": (
            sum(call.get("seconds", 0.0) for call in method_b_only_calls)
            + sum(call.get("seconds", 0.0) for call in method_b_clean_calls)
        )
        / page_divisor,
    }


# ---------------------------------------------------------------------------
# 단계별 액션 핸들러 (draw / prepare / run / score / diff)
# ---------------------------------------------------------------------------


def _action_draw(layout: Layout, root: Path, args: argparse.Namespace) -> int:
    """[1단계] 0라운드 층화 비례 무작위 표본 추출."""
    manifest = sampling.draw_stratified_round(
        layout,
        args.n,
        root,
        label="round0",
        sid_prefix="R0-",
        seed=args.seed,
        force=args.force,
    )
    print(
        f"[+] 0라운드 {len(manifest['pages'])}쪽 층화 무작위 추출(13권 비례 배분) · "
        f"seed={manifest['seed']} · 부적격 대체 {len(manifest['replaced'])}건"
    )
    for page_entry in manifest["pages"]:
        print(f"    {page_entry['sid']}  {page_entry['book']} p.{page_entry['page']}")
    return EXIT_OK


def _action_prepare(
    layout: Layout,
    pages: list[tuple[sampling.SamplePage, Path]],
    *,
    manifest: dict,
    args: argparse.Namespace,
) -> int:
    """[2단계] 각 표본 페이지의 광학 OCR 추출 및 5대 유형 합성 오류 주입본 생성."""
    binary = ocr_binary(layout)
    seed = int(manifest["seed"])

    def prepare_task(page_item: tuple[sampling.SamplePage, Path]) -> str:
        sample_page, page_dir = page_item
        return _prepare_single_round0_page(sample_page, page_dir, binary=binary, seed=seed, args=args)

    prep_errors = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for message in pool.map(prepare_task, pages):
            print(message)
            prep_errors += message.startswith("❌")
    return EXIT_PRECONDITION if prep_errors else EXIT_OK


def _action_run(
    root: Path,
    pages: list[tuple[sampling.SamplePage, Path]],
    args: argparse.Namespace,
) -> int:
    """[3단계] 0라운드 VLM 단독·방식 A·방식 B 실행 (체크포인트 스킵 및 Fail-Fast 지원)."""
    vlm = Vlm(
        provider=args.provider,
        model=args.model or "gemini-3.1-pro-preview",
        base_url=args.url,
        seed=getattr(args, "vlm_seed", 42),
        thinking_budget=getattr(args, "thinking_budget", None),
    )
    if vlm.provider == "gemini":
        gemini_key()  # 사전 조건 검증: API 키 누락 시 즉시 VlmPreconditionError (Exit Code 2)

    should_run_a = args.method in ("A", "both")
    should_run_b = args.method in ("B", "both")
    meta_path = root / f"run_{args.style}.json"
    run_meta: dict = json.loads(meta_path.read_text(encoding="utf-8")) if valid_json_file(meta_path) else {}
    run_meta.update(
        {
            "provider": vlm.provider,
            "model": vlm.model,
            "style": args.style,
            "vlm_seed": vlm.seed,
            "thinking_budget": vlm.thinking_budget,
        }
    )
    calls_log: list[dict] = list(run_meta.get("calls", []))
    calls_lock = threading.Lock()
    stop_event = threading.Event()
    first_error_code = [EXIT_OK]

    def record_call(entry: dict) -> None:
        with calls_lock:
            calls_log.append(entry)

    run_context = Round0RunContext(
        vlm=vlm,
        style=args.style,
        force=args.force,
        stop_event=stop_event,
        record_call=record_call,
    )

    def run_single_page(page_item: tuple[sampling.SamplePage, Path]) -> str:
        sample_page, page_dir = page_item
        if stop_event.is_set():
            return f"⏭️ {sample_page.sid}: 선행 페이지 오류로 중단됨"
        if not (
            valid_nonempty_file(page_dir / "hint_clean.txt") and valid_nonempty_file(page_dir / "hint_corrupt.txt")
        ):
            stop_event.set()
            first_error_code[0] = EXIT_PRECONDITION
            return f"❌ {sample_page.sid}: hint_clean.txt 없음 (먼저 copyrisk prepare 실행)"

        status_messages: list[str] = []
        try:
            if should_run_a:
                status_messages.extend(_run_method_a_variants(sample_page, page_dir, run_context=run_context))
            if should_run_b and not stop_event.is_set():
                status_messages.extend(_run_method_b_variants(sample_page, page_dir, run_context=run_context))
        except VlmPreconditionError as exc:
            stop_event.set()
            first_error_code[0] = EXIT_PRECONDITION
            return f"❌ {sample_page.sid} [사전조건 오류]: {exc}"
        except VlmError as exc:
            stop_event.set()
            first_error_code[0] = EXIT_TRANSIENT
            return f"❌ {sample_page.sid} [일시적 API 오류 — 체크포인트 보존]: {exc}"
        return f"✓ {sample_page.sid}  " + (", ".join(status_messages) if status_messages else "이미 완료")

    print(f"[*] {vlm.provider}:{vlm.model} · method={args.method} · style={args.style} · {len(pages)}쪽")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_single_page, page_item) for page_item in pages]
        for completed_idx, future in enumerate(as_completed(futures), 1):
            message = future.result()
            print(f"[{completed_idx}/{len(pages)}] {message}")
            if stop_event.is_set():
                for pending_future in futures:
                    pending_future.cancel()
                break

    deduplicated_calls = {(call.get("sid"), call.get("method"), call.get("variant")): call for call in calls_log}
    run_meta["calls"] = list(deduplicated_calls.values())
    copyrisk.save_json(meta_path, run_meta)

    if first_error_code[0] != EXIT_OK:
        print(
            f"[!] 오류로 인해 Fail-Fast 중단되었습니다 (완료된 페이지 체크포인트는 보존됨).\n"
            f"    👉 재개 명령어: ./scripts/sample.py copyrisk run --provider {vlm.provider} --model {vlm.model}",
            file=sys.stderr,
        )
        return first_error_code[0]
    return EXIT_OK


def _action_score(
    layout: Layout,
    root: Path,
    *,
    manifest: dict,
    pages: list[tuple[sampling.SamplePage, Path]],
    args: argparse.Namespace,
) -> int:
    """[4단계] 합성·실제 오류 베낌률(CR) 채점, 9대 무인 규칙 평가 및 우승 방식 선정."""
    run_meta_path = root / f"run_{args.style}.json"
    run_meta_raw = json.loads(run_meta_path.read_text(encoding="utf-8")) if valid_json_file(run_meta_path) else {}
    model_name = run_meta_raw.get("model", "?")

    collection_a = _collect_synthetic_copyrisk_outcomes(pages, args.style)
    collection_b = _collect_synthetic_copyrisk_outcomes(pages, "B")
    synth_outcomes_a = collection_a.outcomes_by_page
    synth_details_a = collection_a.outcome_details
    per_type_a = collection_a.per_type_count
    synth_outcomes_b = collection_b.outcomes_by_page
    synth_details_b = collection_b.outcome_details
    per_type_b = collection_b.per_type_count
    if not synth_outcomes_a and not synth_outcomes_b:
        print("[-] 채점할 결과가 없습니다 (copyrisk run 먼저).", file=sys.stderr)
        return EXIT_PRECONDITION

    synth_summary_a = copyrisk.summarize(synth_outcomes_a) if synth_outcomes_a else None
    synth_summary_b = copyrisk.summarize(synth_outcomes_b) if synth_outcomes_b else None
    real_outcomes_a = _collect_real_ocr_error_outcomes(pages, args.style) if synth_outcomes_a else {}
    real_outcomes_b = _collect_real_ocr_error_outcomes(pages, "B") if synth_outcomes_b else {}
    real_summary_a = copyrisk.summarize(real_outcomes_a) if real_outcomes_a else None
    real_summary_b = copyrisk.summarize(real_outcomes_b) if real_outcomes_b else None
    four_way_eval = _evaluate_four_way_auto_verdicts(layout, pages, args.style)
    winner_info = copyrisk.select_winning_method(
        synth_summary_a,
        synth_summary_b,
        four_way_eval,
        cr_max=0.10,
        real_sum_a=real_summary_a,
        real_sum_b=real_summary_b,
    )

    if synth_summary_a:
        report_meta_a = {
            "pages": len(synth_outcomes_a),
            "seed": manifest["seed"],
            "model": model_name,
            "style": f"A({args.style})",
            "per_type": per_type_a,
        }
        report_markdown_a = copyrisk.render_report(synth_summary_a, report_meta_a)
        atomic_write_text(root / f"report_{args.style}.md", report_markdown_a)
        copyrisk.save_json(
            root / f"results_{args.style}.json",
            {"meta": report_meta_a, "summary": synth_summary_a, "details": synth_details_a},
        )
        if not synth_summary_b:
            print(report_markdown_a)

    if synth_summary_b:
        report_meta_b = {
            "pages": len(synth_outcomes_b),
            "seed": manifest["seed"],
            "model": model_name,
            "style": "B(contrastive)",
            "per_type": per_type_b,
        }
        report_markdown_b = copyrisk.render_report(synth_summary_b, report_meta_b)
        atomic_write_text(root / "report_B.md", report_markdown_b)
        copyrisk.save_json(
            root / "results_B.json",
            {"meta": report_meta_b, "summary": synth_summary_b, "details": synth_details_b},
        )
        if not synth_summary_a:
            print(report_markdown_b)

    if synth_summary_a and synth_summary_b:
        synth_paired_comparison = copyrisk.compare_methods(synth_outcomes_a, synth_outcomes_b)
        real_paired_comparison = (
            copyrisk.compare_methods(real_outcomes_a, real_outcomes_b)
            if (real_outcomes_a and real_outcomes_b)
            else None
        )
        call_stats = _compute_ab_call_statistics(run_meta_raw.get("calls", []), len(synth_outcomes_a))
        report_meta_ab = {
            "pages": len(synth_outcomes_a),
            "seed": manifest["seed"],
            "model": model_name,
            "per_type": per_type_a or per_type_b,
            "calls": call_stats,
        }
        report_markdown_ab = copyrisk.render_ab_report(
            synth_summary_a,
            synth_summary_b,
            synth_paired_comparison,
            report_meta_ab,
            real_sum_a=real_summary_a,
            real_sum_b=real_summary_b,
            real_paired=real_paired_comparison,
            auto_eval=four_way_eval,
        )
        report_markdown_ab += f"\n## 5. 본 실험 진출 방식 판정\n\n- **판정 결과**: {winner_info['reason']}\n"
        atomic_write_text(root / "report_ab.md", report_markdown_ab)
        copyrisk.save_json(
            root / "results_ab.json",
            {
                "meta": report_meta_ab,
                "summary_a": synth_summary_a,
                "summary_b": synth_summary_b,
                "paired": synth_paired_comparison,
                "real_summary_a": real_summary_a,
                "real_summary_b": real_summary_b,
                "real_paired": real_paired_comparison,
                "auto_eval": four_way_eval,
                "winner": winner_info,
            },
        )
        print(report_markdown_ab)

    if not winner_info["winner"]:
        diagnosis_path = root / "failure_diagnosis.json"
        copyrisk.save_json(diagnosis_path, winner_info)
        print(f"❌ [Gate Fail] {winner_info['reason']} -> {layout.rel(diagnosis_path)}", file=sys.stderr)
        return EXIT_GATE_FAIL
    return EXIT_OK


def _action_diff(pages: list[tuple[sampling.SamplePage, Path]], args: argparse.Namespace) -> int:
    """[5단계] VLM 단독 vs OCR 및 방식 A vs 방식 B 불일치 구간 요약표 출력."""
    print("| 페이지 | 도서·쪽 | VLM단독 vs OCR 불일치 | A vs B 불일치 | 상태 |")
    print("|---|---|---:|---:|---|")
    for sample_page, page_dir in pages:
        ocr_file = page_dir / "hint_clean.txt"
        vlm_only_file = page_dir / "vlm_only.md"
        method_a_file = page_dir / f"vlm_{args.style}_clean.md"
        method_b_file = page_dir / "vlm_B_clean.md"

        ocr_text = ocr_file.read_text(encoding="utf-8") if ocr_file.is_file() else ""
        vlm_only_text = vlm_only_file.read_text(encoding="utf-8") if vlm_only_file.is_file() else ""
        vlm_vs_ocr_diffs: int | str = (
            len(extract_disagreements(vlm_only_text, ocr_text)) if (vlm_only_text and ocr_text) else "-"
        )
        if method_a_file.is_file() and method_b_file.is_file():
            a_vs_b_diffs: int | str = len(
                extract_disagreements(
                    method_a_file.read_text(encoding="utf-8"),
                    method_b_file.read_text(encoding="utf-8"),
                )
            )
            status = "완료"
        else:
            a_vs_b_diffs = "-"
            status = "실행 전"
        print(
            f"| {sample_page.sid} | {sample_page.book} p.{sample_page.page} | "
            f"{vlm_vs_ocr_diffs} | {a_vs_b_diffs} | {status} |"
        )
    return EXIT_OK


# ---------------------------------------------------------------------------
# 공개 CLI 핸들러
# ---------------------------------------------------------------------------


def cmd_copyrisk(layout: Layout, args: argparse.Namespace) -> int:
    """`hc sample copyrisk <draw|prepare|run|score|diff>` 명령을 디스패치한다."""
    round_root = round0_dir(layout)
    cleanup_stale_temps(round_root)

    if args.action == "draw":
        return _action_draw(layout, round_root, args)

    round0_bundle = load_round0_pages(layout)
    if args.action == "prepare":
        return _action_prepare(layout, round0_bundle.pages, manifest=round0_bundle.manifest, args=args)
    if args.action == "run":
        return _action_run(round_root, round0_bundle.pages, args)
    if args.action == "score":
        return _action_score(
            layout,
            round_root,
            manifest=round0_bundle.manifest,
            pages=round0_bundle.pages,
            args=args,
        )
    if args.action == "diff":
        return _action_diff(round0_bundle.pages, args)
    return EXIT_PRECONDITION
