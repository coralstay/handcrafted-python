# ---
# title: handcrafted.vlm_pipeline
# description: 프로덕션 2단 분리 VLM 전처리·구조화·게이트 격리·감사 매니페스트 파이프라인
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] _serialize_verdict_eval의 키 덮어쓰기 역전으로 발생한 page_passed=True/quarantined=True
#   모순(EC-16), 매니페스트 병합 동시 쓰기 유실(EC-17/CC-03), 음수·역전 페이지 범위 무시(EC-39),
#   미사용 죽은 코드 _is_valid_self_correction(EC-38)과 프라이빗 교차 접근을 제거한다.
#   참고: 마틴 파울러 『리팩터링 2판』(Introduce Parameter Object / Remove Dead Code),
#   스티브 맥코넬 『Code Complete 2』(루틴 길이 ≤65줄·파라미터 ≤7개),
#   CWE-362 (https://cwe.mitre.org/data/definitions/362.html).
# [동작] 도서 PDF와 OCR 텍스트를 128쪽 배치로 렌더링해 Stage 1-B/Stage 2 파이프라인을
#   병렬 실행하고, 파일 락 보호 하에 감사 매니페스트와 격리 산출물을 원자적으로 기록한다.
# [확인] scripts/tests/test_scenarios.py 및 scripts/tests/test_advanced_quality.py(CC-03/Stateful) 통과.
# [한계] 배치 내 VLM API 호출은 스레드풀 기반이며 프로세스 간 동시 페이지 중복 방지는 외부에서 제어한다.

"""프로덕션 2단 분리 VLM 전처리(.vlm.txt) · 구조화(.md) · 게이트 격리(Quarantine) 파이프라인."""

from __future__ import annotations

import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from handcrafted import benchmark, ingest, sampling, two_stage_vlm
from handcrafted.atomic import (
    EXIT_GATE_FAIL,
    EXIT_OK,
    EXIT_PRECONDITION,
    EXIT_TRANSIENT,
    atomic_write_json,
    atomic_write_text,
    cleanup_stale_temps,
    valid_json_file,
    valid_nonempty_file,
    workspace_lock,
)
from handcrafted.domain.text_norm import normalize_nfc
from handcrafted.paths import Layout
from handcrafted.vlm import Vlm, VlmError, VlmPreconditionError, gemini_key

MANIFEST_NAME = "_visual_consult_manifest.json"
MANIFEST_LOCK_NAME = ".manifest.lock"


@dataclass(frozen=True)
class TranscribeBookOptions:
    """2단 VLM 도서 전사 실행 옵션 매개변수 객체."""

    start: int | None = None
    end: int | None = None
    method: str = "A"
    provider: str = "gemini"
    model: str = "gemini-3.8-flash"
    no_self_correct: bool = False
    force: bool = False
    workers: int = 16


@dataclass(frozen=True)
class _PageExecutionContext:
    """단일 페이지 2단 VLM 실행 시 공유되는 불변 실행 컨텍스트."""

    layout: Layout
    relative_pdf_path: object
    book_name: str
    output_dir: Path
    vlm_client: Vlm
    gold_codes: tuple[str, ...]
    is_adp_book: bool
    no_self_correct: bool
    style: str


def _serialize_verdict_eval(verdict: benchmark.AutoPageVerdict, *, extra: dict[str, object]) -> dict[str, object]:
    """게이트 판정 객체를 JSON 직렬화하며 extra의 최종 page_passed/quarantined 오버라이드를 우선 적용한다."""
    return {
        "engine": verdict.engine,
        "page_passed": verdict.page_passed,
        "unit_passed": verdict.unit_passed,
        "unit_total": verdict.unit_total,
        "unit_pass_rate": verdict.unit_pass_rate,
        "rules": verdict.rules,
        "details": verdict.details,
        "failed_units": [
            {"rule": unit.rule, "name": unit.name, "detail": unit.detail} for unit in verdict.tests if not unit.passed
        ],
        **extra,
    }


def _load_existing_manifest_pages(manifest_path: Path) -> dict[int, dict[str, object]]:
    existing_by_page: dict[int, dict[str, object]] = {}
    if not valid_json_file(manifest_path):
        return existing_by_page
    try:
        old_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return existing_by_page
    for item in old_data.get("pages", []):
        if isinstance(item, dict) and isinstance(item.get("page"), int):
            existing_by_page[item["page"]] = item
    return existing_by_page


def _save_visual_consult_manifest(
    output_dir: Path,
    relative_pdf_path: Path | object,
    page_records: list[dict[str, object]],
) -> None:
    """도서별 `_visual_consult_manifest.json`을 파일 락 하에 병합·원자 저장한다."""
    manifest_path = output_dir / MANIFEST_NAME
    with workspace_lock(output_dir / MANIFEST_LOCK_NAME):
        existing_by_page = _load_existing_manifest_pages(manifest_path)
        for record in page_records:
            existing_by_page[int(record["page"])] = record

        ordered_records = [existing_by_page[page_no] for page_no in sorted(existing_by_page)]
        visual_events = [event for rec in ordered_records for event in rec.get("visual_consult_log", [])]
        escalation_events = [event for rec in ordered_records for event in rec.get("escalation_log", [])]
        payload = {
            "book": str(relative_pdf_path),
            "total_logged_pages": len(ordered_records),
            "visual_consult_pages": sum(1 for rec in ordered_records if rec.get("visual_consulted")),
            "visual_consult_events": len(visual_events),
            "escalated_pages": sum(1 for rec in ordered_records if rec.get("escalated_to_stage1")),
            "escalation_events": len(escalation_events),
            "visual_consult_log": visual_events,
            "escalation_log": escalation_events,
            "pages": ordered_records,
        }
        atomic_write_json(manifest_path, payload)


def _persist_stage1_artifacts(
    context: _PageExecutionContext,
    page_number: int,
    ocr_hint_text: str,
    page_result: two_stage_vlm.TwoStagePageResult,
) -> None:
    vlm_txt_path = context.output_dir / f"page_{page_number:04d}.vlm.txt"
    vlm_failed_path = context.output_dir / f"page_{page_number:04d}.vlm.failed.txt"
    vlm_eval_path = context.output_dir / f"page_{page_number:04d}.vlm.eval.json"

    stage1_eval = _serialize_verdict_eval(
        page_result.stage1_verdict,
        extra={
            "book": str(context.relative_pdf_path),
            "page": page_number,
            "stage": "stage1b",
            "model": context.vlm_client.model,
            "self_corrected": page_result.stage1_self_corrected,
            "quarantined": not page_result.stage1_verdict.page_passed,
            "stage1_tokens": page_result.stage1_tokens,
        },
    )
    atomic_write_json(vlm_eval_path, stage1_eval)
    if page_result.stage1_verdict.page_passed:
        atomic_write_text(vlm_txt_path, (page_result.vlm_txt.strip() or ocr_hint_text) + "\n")
        vlm_failed_path.unlink(missing_ok=True)
    else:
        atomic_write_text(vlm_failed_path, page_result.vlm_txt + "\n")
        vlm_txt_path.unlink(missing_ok=True)


def _write_stage2_markdown_and_log(
    context: _PageExecutionContext,
    page_number: int,
    page_result: two_stage_vlm.TwoStagePageResult,
    visual_count: int,
) -> None:
    md_path = context.output_dir / f"page_{page_number:04d}.md"
    md_failed_path = context.output_dir / f"page_{page_number:04d}.failed.md"
    if page_result.page_passed:
        atomic_write_text(md_path, page_result.markdown.strip() + "\n")
        md_failed_path.unlink(missing_ok=True)
        route_note = f"vis={visual_count}" if page_result.visual_consulted else "Zero-Vision"
        retry_note = " · 1회 자기교정" if (page_result.stage1_self_corrected or page_result.stage2_self_corrected) else ""
        esc_note = " · 역추적 해결" if page_result.escalated_to_stage1 else ""
        print(
            f"✅ {context.relative_pdf_path} p.{page_number}: Gate1+Gate2 "
            f"{page_result.stage2_verdict.unit_passed}/{page_result.stage2_verdict.unit_total} 통과 "
            f"[{route_note}{retry_note}{esc_note}] -> {context.layout.rel(md_path)}",
            flush=True,
        )
        return
    atomic_write_text(md_failed_path, page_result.markdown + "\n")
    md_path.unlink(missing_ok=True)
    failed_rules = ", ".join(rule for rule, passed in page_result.stage2_verdict.rules.items() if not passed)
    print(
        f"🚫 {context.relative_pdf_path} p.{page_number}: 게이트 불합격({failed_rules}) "
        f"— 정식 승격 차단 및 격리 -> {context.layout.rel(md_failed_path)}",
        flush=True,
    )


def _persist_stage2_artifacts(
    context: _PageExecutionContext,
    page_number: int,
    page_result: two_stage_vlm.TwoStagePageResult,
) -> dict[str, object]:
    md_eval_path = context.output_dir / f"page_{page_number:04d}.md.eval.json"
    visual_dicts = [trigger.to_dict() for trigger in page_result.visual_consult_log]
    escalation_dicts = [entry.to_dict() for entry in page_result.escalation_log]
    stage2_eval = _serialize_verdict_eval(
        page_result.stage2_verdict,
        extra={
            "book": str(context.relative_pdf_path),
            "page": page_number,
            "stage": "stage2",
            "model": context.vlm_client.model,
            "page_passed": page_result.page_passed,
            "self_corrected": page_result.stage1_self_corrected or page_result.stage2_self_corrected,
            "stage1_self_corrected": page_result.stage1_self_corrected,
            "stage2_self_corrected": page_result.stage2_self_corrected,
            "escalated_to_stage1": page_result.escalated_to_stage1,
            "visual_consulted": page_result.visual_consulted,
            "visual_consult_log": visual_dicts,
            "escalation_log": escalation_dicts,
            "lexical_diff": asdict(page_result.lexical_diff),
            "quarantined": not page_result.page_passed,
            "api_calls": page_result.api_calls,
            "vision_calls": page_result.vision_calls,
            "text_only_calls": page_result.text_only_calls,
            "total_tokens": page_result.total_tokens,
            "total_seconds": page_result.total_seconds,
        },
    )
    atomic_write_json(md_eval_path, stage2_eval)
    _write_stage2_markdown_and_log(context, page_number, page_result, len(visual_dicts))
    return {
        "page": page_number,
        "page_passed": page_result.page_passed,
        "visual_consulted": page_result.visual_consulted,
        "escalated_to_stage1": page_result.escalated_to_stage1,
        "visual_consult_log": visual_dicts,
        "escalation_log": escalation_dicts,
    }


def _process_two_stage_single_page(
    context: _PageExecutionContext,
    page_number: int,
    batch_temp_dir: Path,
    rendered_by_page: dict[int, dict],
) -> tuple[int, bool, dict[str, object]]:
    """단일 페이지에 대한 Stage 1-B(.vlm.txt) -> Stage 2(.md) 실행 및 파일 저장."""
    ocr_input_path = ingest.resolve_ocr_text_path(context.output_dir, page_number)
    ocr_raw = ocr_input_path.read_text(encoding="utf-8", errors="ignore") if ocr_input_path else ""
    ocr_hint_text = ingest.clean_ocr_text(ocr_raw)

    render_info = rendered_by_page.get(page_number, {})
    gold_text = (
        ingest.clean_ocr_text(str(render_info.get("text") or ""))
        if render_info and not context.is_adp_book
        else ""
    )
    page_image_path = batch_temp_dir / f"p_{page_number:04d}" / "page.png"

    page_result = two_stage_vlm.run_two_stage_page(
        context.vlm_client,
        page_image_path,
        ocr_hint_text,
        book=context.book_name,
        page=page_number,
        style=context.style,
        gold_text=gold_text,
        gold_codes=list(context.gold_codes),
        allow_self_correct=not context.no_self_correct,
        allow_escalation=True,
    )
    _persist_stage1_artifacts(context, page_number, ocr_hint_text, page_result)
    manifest_record = _persist_stage2_artifacts(context, page_number, page_result)
    return page_number, page_result.page_passed, manifest_record


def _resolve_transcribe_options(options: TranscribeBookOptions | None, overrides: dict[str, Any]) -> TranscribeBookOptions:
    allowed = {"start", "end", "method", "provider", "model", "no_self_correct", "force", "workers"}
    unknown = set(overrides) - allowed
    if unknown:
        raise TypeError(f"transcribe_book_pages() got unexpected keyword arguments: {sorted(unknown)}")
    base = options or TranscribeBookOptions()
    return TranscribeBookOptions(
        start=overrides.get("start", base.start),
        end=overrides.get("end", base.end),
        method=str(overrides.get("method", base.method)),
        provider=str(overrides.get("provider", base.provider)),
        model=str(overrides.get("model", base.model)),
        no_self_correct=bool(overrides.get("no_self_correct", base.no_self_correct)),
        force=bool(overrides.get("force", base.force)),
        workers=int(overrides.get("workers", base.workers)),
    )


def _validate_page_range(start: int | None, end: int | None, workers: int) -> str | None:
    if start is not None and start < 1:
        return f"시작 페이지는 1 이상이어야 합니다: start={start}"
    if end is not None and end < 1:
        return f"종료 페이지는 1 이상이어야 합니다: end={end}"
    if start is not None and end is not None and end < start:
        return f"종료 페이지({end})가 시작 페이지({start})보다 작습니다."
    if workers < 1:
        return f"workers는 1 이상이어야 합니다: workers={workers}"
    return None


def _collect_pending_pages(output_dir: Path, start_page: int, end_page: int, *, force: bool) -> list[int]:
    pending_pages: list[int] = []
    for page_number in range(start_page, end_page + 1):
        md_path = output_dir / f"page_{page_number:04d}.md"
        vlm_txt_path = output_dir / f"page_{page_number:04d}.vlm.txt"
        ocr_input = ingest.resolve_ocr_text_path(output_dir, page_number)
        if valid_nonempty_file(md_path) and valid_nonempty_file(vlm_txt_path) and not force:
            continue
        if ocr_input is not None:
            pending_pages.append(page_number)
    return pending_pages


def _run_batch(
    context: _PageExecutionContext,
    pdf_path: Path,
    batch_pages: list[int],
    effective_workers: int,
) -> list[tuple[int, bool, dict[str, object]]]:
    with tempfile.TemporaryDirectory() as batch_temp_dir_name:
        batch_temp_dir = Path(batch_temp_dir_name)
        render_specs: list[tuple[Path, int, Path]] = []
        for page_no in batch_pages:
            page_dir = batch_temp_dir / f"p_{page_no:04d}"
            page_dir.mkdir(parents=True, exist_ok=True)
            render_specs.append((pdf_path, page_no, page_dir))
        rendered_list = list(sampling.render_pages(context.layout, render_specs, scale=2.5))
        rendered_by_page = {
            page_no: (rendered_list[idx] if idx < len(rendered_list) else {})
            for idx, page_no in enumerate(batch_pages)
        }
        results: list[tuple[int, bool, dict[str, object]]] = []
        with ThreadPoolExecutor(max_workers=effective_workers) as pool:
            futures = [
                pool.submit(_process_two_stage_single_page, context, page_no, batch_temp_dir, rendered_by_page)
                for page_no in batch_pages
            ]
            for future in as_completed(futures):
                results.append(future.result())
        return results


def transcribe_book_pages(
    layout: Layout,
    book: str,
    *,
    options: TranscribeBookOptions | None = None,
    **overrides: Any,
) -> int:
    """지정된 도서 및 페이지 범위에 대해 2단 분리 VLM 전사·검증·자기교정·격리를 수행한다."""
    opts = _resolve_transcribe_options(options, overrides)
    range_error = _validate_page_range(opts.start, opts.end, opts.workers)
    if range_error:
        print(f"[-] [사전조건 오류] {range_error}", file=sys.stderr)
        return EXIT_PRECONDITION

    try:
        relative_pdf_path, pdf_path = ingest.resolve_book_pdf(layout, book)
        vlm_client = Vlm(provider=opts.provider, model=opts.model)
        if vlm_client.provider == "gemini":
            gemini_key()
    except (ingest.OcrError, VlmPreconditionError) as exc:
        print(f"[-] [사전조건 오류] {exc}", file=sys.stderr)
        return EXIT_PRECONDITION

    output_dir = ingest.ocr_book(layout, book, start=opts.start, end=opts.end, mode="auto", force=opts.force)
    cleanup_stale_temps(output_dir)
    start_page = opts.start or 1
    end_page = opts.end or sampling.count_pdf_pages([pdf_path]).get(str(pdf_path), start_page)
    pending_pages = _collect_pending_pages(output_dir, start_page, end_page, force=opts.force)
    if not pending_pages:
        print(f"[+] {relative_pdf_path}: 전체 {end_page - start_page + 1}페이지 2단 전사(.vlm.txt/.md) 이미 완료됨")
        return EXIT_OK

    context = _PageExecutionContext(
        layout=layout,
        relative_pdf_path=relative_pdf_path,
        book_name=relative_pdf_path.name,
        output_dir=output_dir,
        vlm_client=vlm_client,
        gold_codes=tuple(ingest.load_book_gold_codes(layout, relative_pdf_path.name)),
        is_adp_book="ADP-필기" in normalize_nfc(str(relative_pdf_path)),
        no_self_correct=opts.no_self_correct,
        style="none" if opts.method == "none" else "strict",
    )
    return _execute_batches_and_report(context, pdf_path, pending_pages, opts.workers)


def _run_and_tally_batch(
    context: _PageExecutionContext,
    pdf_path: Path,
    batch_pages: list[int],
    effective_workers: int,
    manifest_records: list[dict[str, object]],
) -> tuple[int, int]:
    batch_passed = 0
    batch_quarantined = 0
    for _page_no, page_ok, record in _run_batch(context, pdf_path, batch_pages, effective_workers):
        manifest_records.append(record)
        if page_ok:
            batch_passed += 1
        else:
            batch_quarantined += 1
    return batch_passed, batch_quarantined


def _execute_batches_and_report(
    context: _PageExecutionContext,
    pdf_path: Path,
    pending_pages: list[int],
    workers: int,
) -> int:
    passed_count = 0
    quarantined_count = 0
    manifest_records: list[dict[str, object]] = []
    effective_workers = 1 if len(pending_pages) <= 4 else max(1, workers)

    for batch_start in range(0, len(pending_pages), 128):
        batch_pages = pending_pages[batch_start : batch_start + 128]
        try:
            batch_ok, batch_bad = _run_and_tally_batch(context, pdf_path, batch_pages, effective_workers, manifest_records)
            passed_count += batch_ok
            quarantined_count += batch_bad
        except VlmPreconditionError as exc:
            if manifest_records:
                _save_visual_consult_manifest(context.output_dir, context.relative_pdf_path, manifest_records)
            print(f"❌ [사전조건 오류]: {exc}", file=sys.stderr)
            return EXIT_PRECONDITION
        except VlmError as exc:
            if manifest_records:
                _save_visual_consult_manifest(context.output_dir, context.relative_pdf_path, manifest_records)
            print(f"❌ [일시적 API 오류 — Fail-Fast 중단, 체크포인트 보존]: {exc}", file=sys.stderr)
            return EXIT_TRANSIENT

    if manifest_records:
        _save_visual_consult_manifest(context.output_dir, context.relative_pdf_path, manifest_records)

    total_processed = passed_count + quarantined_count
    print(
        f"\n[+] 2단 VLM 전사·구조화 완료: 합격 {passed_count}/{total_processed}p · "
        f"격리(Quarantine) {quarantined_count}/{total_processed}p ({context.layout.rel(context.output_dir)}/)"
    )
    return EXIT_GATE_FAIL if quarantined_count > 0 else EXIT_OK
