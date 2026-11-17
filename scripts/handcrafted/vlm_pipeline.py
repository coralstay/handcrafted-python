"""프로덕션 2단 분리 VLM 전처리(.vlm.txt) · 구조화(.md) · 게이트 격리(Quarantine) · 감사 매니페스트 파이프라인.

단계별 실행 흐름 (`hc vlm <도서>` / `hc structure <도서>`):
    1. Stage 1-A 입력 : `ingest.resolve_ocr_text_path()` (`page_NNNN.ocr.txt` 우선 -> `.txt` 폴백)
    2. Stage 1-B 정본 : `page_NNNN.vlm.txt` (Gate 1: `R1~R5` + 평문 순수성, 실패 시 1회 비전 자기교정)
                        Gate 1 최종 불합격 시 `page_NNNN.vlm.failed.txt` + `page_NNNN.vlm.eval.json` 격리
    3. Stage 2 구조화 : `page_NNNN.md` (`Lexical Diff` + Gate 2 `R6~R9`; 기본 Zero-Vision + 모호성 시 선택적 이미지)
                        - 원문 기호/들여쓰기 오독 판명 시 Stage 1-B로 1회 비전 역추적(`escalation_log`)
                        - 구문·표·도해 오류 시 Stage 2 자기교정
                        - 최종 불합격 시 `page_NNNN.failed.md` + `page_NNNN.md.eval.json` 격리
    4. 감사 추적 저장 : 도서별 `contents/<도서>/.ocr/<PDF>/_visual_consult_manifest.json`
"""

from __future__ import annotations

import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path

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
)
from handcrafted.paths import Layout
from handcrafted.vlm import Vlm, VlmError, VlmPreconditionError, gemini_key

MANIFEST_NAME = "_visual_consult_manifest.json"


def _is_valid_self_correction(
    *,
    initial_markdown: str,
    corrected_markdown: str,
    initial_verdict: benchmark.PageVerdict,
    corrected_verdict: benchmark.PageVerdict,
) -> bool:
    """Goodhart's Law 방어: 블록 삭제 및 기통과 규칙 후퇴 없이 품질이 개선되었는지 검증한다."""
    initial_parts = benchmark.split_parts(initial_markdown, structured=True)
    corrected_parts = benchmark.split_parts(corrected_markdown, structured=True)
    had_repetition_loop = not initial_verdict.rules.get("R5_no_watermark_or_loop", True)
    min_length_ratio = 0.30 if had_repetition_loop else 0.80

    no_block_deletion = (
        len(corrected_parts.code) >= len(initial_parts.code)
        and len(corrected_parts.tables) >= len(initial_parts.tables)
        and len(corrected_parts.formulas) >= len(initial_parts.formulas)
        and len(corrected_parts.figures) >= len(initial_parts.figures)
        and len(benchmark.norm_compact(corrected_markdown))
        >= int(min_length_ratio * len(benchmark.norm_compact(initial_markdown)))
    )
    no_rule_regression = all(
        corrected_verdict.rules.get(rule_name, True)
        for rule_name, initially_passed in initial_verdict.rules.items()
        if initially_passed
    )
    quality_improved = corrected_verdict.page_passed or corrected_verdict.unit_passed > initial_verdict.unit_passed
    return no_block_deletion and no_rule_regression and quality_improved


def _serialize_verdict_eval(verdict: benchmark.AutoPageVerdict, *, extra: dict[str, object]) -> dict[str, object]:
    return {
        **extra,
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
    }


def _save_visual_consult_manifest(
    output_dir: Path,
    relative_pdf_path: Path | object,
    page_records: list[dict[str, object]],
) -> None:
    """도서별 `_visual_consult_manifest.json` 에 이미지 재참조·역추적 기록을 병합해 원자적으로 저장한다."""
    manifest_path = output_dir / MANIFEST_NAME
    existing_by_page: dict[int, dict[str, object]] = {}
    if valid_json_file(manifest_path):
        try:
            old_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            for item in old_data.get("pages", []):
                if isinstance(item, dict) and isinstance(item.get("page"), int):
                    existing_by_page[item["page"]] = item
        except (OSError, json.JSONDecodeError):
            pass

    for rec in page_records:
        existing_by_page[int(rec["page"])] = rec

    ordered = [existing_by_page[pno] for pno in sorted(existing_by_page)]
    visual_events = [ev for rec in ordered for ev in rec.get("visual_consult_log", [])]
    escalation_events = [ev for rec in ordered for ev in rec.get("escalation_log", [])]

    payload = {
        "book": str(relative_pdf_path),
        "total_logged_pages": len(ordered),
        "visual_consult_pages": sum(1 for rec in ordered if rec.get("visual_consulted")),
        "visual_consult_events": len(visual_events),
        "escalated_pages": sum(1 for rec in ordered if rec.get("escalated_to_stage1")),
        "escalation_events": len(escalation_events),
        "visual_consult_log": visual_events,
        "escalation_log": escalation_events,
        "pages": ordered,
    }
    atomic_write_json(manifest_path, payload)


def _process_two_stage_single_page(
    *,
    layout: Layout,
    relative_pdf_path: object,
    book_name: str,
    output_dir: Path,
    vlm_client: Vlm,
    gold_codes: list[str],
    is_adp_book: bool,
    no_self_correct: bool,
    style: str,
    page_number: int,
    batch_temp_dir: Path,
    rendered_by_page: dict[int, dict],
) -> tuple[int, bool, dict[str, object]]:
    """단일 페이지에 대한 Stage 1-B(.vlm.txt) -> Stage 2(.md) 실행 및 파일 저장."""
    vlm_txt_path = output_dir / f"page_{page_number:04d}.vlm.txt"
    vlm_failed_path = output_dir / f"page_{page_number:04d}.vlm.failed.txt"
    vlm_eval_path = output_dir / f"page_{page_number:04d}.vlm.eval.json"

    md_path = output_dir / f"page_{page_number:04d}.md"
    md_failed_path = output_dir / f"page_{page_number:04d}.failed.md"
    md_eval_path = output_dir / f"page_{page_number:04d}.md.eval.json"

    ocr_input_path = ingest.resolve_ocr_text_path(output_dir, page_number)
    ocr_raw = ocr_input_path.read_text(encoding="utf-8", errors="ignore") if ocr_input_path else ""
    ocr_hint_text = ingest.clean_ocr_text(ocr_raw)

    render_info = rendered_by_page.get(page_number, {})
    gold_text = ingest.clean_ocr_text(str(render_info.get("text") or "")) if render_info and not is_adp_book else ""
    page_image_path = batch_temp_dir / f"p_{page_number:04d}" / "page.png"

    res = two_stage_vlm.run_two_stage_page(
        vlm_client,
        page_image_path,
        ocr_hint_text,
        book=book_name,
        page=page_number,
        style=style,
        gold_text=gold_text,
        gold_codes=gold_codes,
        allow_self_correct=not no_self_correct,
        allow_escalation=True,
    )

    s1_eval = _serialize_verdict_eval(
        res.stage1_verdict,
        extra={
            "book": str(relative_pdf_path),
            "page": page_number,
            "stage": "stage1b",
            "model": vlm_client.model,
            "self_corrected": res.stage1_self_corrected,
            "quarantined": not res.stage1_verdict.page_passed,
            "stage1_tokens": res.stage1_tokens,
        },
    )
    atomic_write_json(vlm_eval_path, s1_eval)

    if res.stage1_verdict.page_passed:
        atomic_write_text(vlm_txt_path, (res.vlm_txt.strip() or ocr_hint_text) + "\n")
        vlm_failed_path.unlink(missing_ok=True)
    else:
        atomic_write_text(vlm_failed_path, res.vlm_txt + "\n")
        vlm_txt_path.unlink(missing_ok=True)

    visual_dicts = [t.to_dict() for t in res.visual_consult_log]
    esc_dicts = [e.to_dict() for e in res.escalation_log]
    s2_eval = _serialize_verdict_eval(
        res.stage2_verdict,
        extra={
            "book": str(relative_pdf_path),
            "page": page_number,
            "stage": "stage2",
            "model": vlm_client.model,
            "page_passed": res.page_passed,
            "self_corrected": res.stage1_self_corrected or res.stage2_self_corrected,
            "stage1_self_corrected": res.stage1_self_corrected,
            "stage2_self_corrected": res.stage2_self_corrected,
            "escalated_to_stage1": res.escalated_to_stage1,
            "visual_consulted": res.visual_consulted,
            "visual_consult_log": visual_dicts,
            "escalation_log": esc_dicts,
            "lexical_diff": asdict(res.lexical_diff),
            "quarantined": not res.page_passed,
            "api_calls": res.api_calls,
            "vision_calls": res.vision_calls,
            "text_only_calls": res.text_only_calls,
            "total_tokens": res.total_tokens,
            "total_seconds": res.total_seconds,
        },
    )
    atomic_write_json(md_eval_path, s2_eval)

    if res.page_passed:
        atomic_write_text(md_path, res.markdown.strip() + "\n")
        md_failed_path.unlink(missing_ok=True)
        route_note = f"vis={len(visual_dicts)}" if res.visual_consulted else "Zero-Vision"
        retry_note = " · 1회 자기교정" if (res.stage1_self_corrected or res.stage2_self_corrected) else ""
        esc_note = " · 역추적 해결" if res.escalated_to_stage1 else ""
        print(
            f"✅ {relative_pdf_path} p.{page_number}: Gate1+Gate2 {res.stage2_verdict.unit_passed}/{res.stage2_verdict.unit_total} 통과 "
            f"[{route_note}{retry_note}{esc_note}] -> {layout.rel(md_path)}",
            flush=True,
        )
    else:
        atomic_write_text(md_failed_path, res.markdown + "\n")
        md_path.unlink(missing_ok=True)
        failed_rules = ", ".join(r for r, ok in res.stage2_verdict.rules.items() if not ok)
        print(
            f"🚫 {relative_pdf_path} p.{page_number}: 게이트 불합격({failed_rules}) — 정식 승격 차단 및 격리 -> {layout.rel(md_failed_path)}",
            flush=True,
        )

    manifest_record: dict[str, object] = {
        "page": page_number,
        "page_passed": res.page_passed,
        "visual_consulted": res.visual_consulted,
        "escalated_to_stage1": res.escalated_to_stage1,
        "visual_consult_log": visual_dicts,
        "escalation_log": esc_dicts,
    }
    return page_number, res.page_passed, manifest_record


def transcribe_book_pages(
    layout: Layout,
    book: str,
    *,
    start: int | None = None,
    end: int | None = None,
    method: str = "A",
    provider: str = "gemini",
    model: str = "gemini-3.8-flash",
    no_self_correct: bool = False,
    force: bool = False,
    workers: int = 16,
) -> int:
    """지정된 도서 및 페이지 범위에 대해 2단 분리 VLM(.ocr.txt -> .vlm.txt -> .md) 전사·검증·자기교정·격리를 수행한다."""
    try:
        relative_pdf_path, pdf_path = ingest.resolve_book_pdf(layout, book)
    except ingest.OcrError as exc:
        print(f"[-] [사전조건 오류] {exc}", file=sys.stderr)
        return EXIT_PRECONDITION

    vlm_client = Vlm(provider=provider, model=model)
    if vlm_client.provider == "gemini":
        try:
            gemini_key()
        except VlmPreconditionError as exc:
            print(f"[-] [사전조건 오류] {exc}", file=sys.stderr)
            return EXIT_PRECONDITION

    output_dir = ingest.ocr_book(layout, book, start=start, end=end, mode="auto", force=force)
    cleanup_stale_temps(output_dir)
    gold_codes = ingest.load_book_gold_codes(layout, relative_pdf_path.name)
    start_page = start or 1
    end_page = end or sampling._page_counts([pdf_path]).get(str(pdf_path), start_page)

    pending_pages: list[int] = []
    for page_number in range(start_page, end_page + 1):
        md_path = output_dir / f"page_{page_number:04d}.md"
        vlm_txt_path = output_dir / f"page_{page_number:04d}.vlm.txt"
        ocr_input = ingest.resolve_ocr_text_path(output_dir, page_number)
        if valid_nonempty_file(md_path) and valid_nonempty_file(vlm_txt_path) and not force:
            continue
        if ocr_input is None:
            continue
        pending_pages.append(page_number)

    if not pending_pages:
        print(f"[+] {relative_pdf_path}: 전체 {end_page - start_page + 1}페이지 2단 전사(.vlm.txt/.md) 이미 완료됨")
        return EXIT_OK

    passed_count = 0
    quarantined_count = 0
    total_processed = 0
    manifest_records: list[dict[str, object]] = []
    is_adp_book = "ADP-필기" in sampling._nfc(str(relative_pdf_path))
    style = "none" if method == "none" else "strict"
    effective_workers = 1 if len(pending_pages) <= 4 else max(1, workers)

    batch_size = 128
    for batch_start in range(0, len(pending_pages), batch_size):
        batch_pages = pending_pages[batch_start : batch_start + batch_size]
        with tempfile.TemporaryDirectory() as batch_temp_dir_name:
            batch_temp_dir = Path(batch_temp_dir_name)
            render_specs: list[tuple[Path, int, Path]] = []
            for pno in batch_pages:
                page_dir = batch_temp_dir / f"p_{pno:04d}"
                page_dir.mkdir(parents=True, exist_ok=True)
                render_specs.append((pdf_path, pno, page_dir))
            rendered_list = list(sampling.render_pages(layout, render_specs, scale=2.5))
            rendered_by_page = {
                pno: (rendered_list[idx] if idx < len(rendered_list) else {}) for idx, pno in enumerate(batch_pages)
            }

            try:
                with ThreadPoolExecutor(max_workers=effective_workers) as pool:
                    futures = [
                        pool.submit(
                            _process_two_stage_single_page,
                            layout=layout,
                            relative_pdf_path=relative_pdf_path,
                            book_name=relative_pdf_path.name,
                            output_dir=output_dir,
                            vlm_client=vlm_client,
                            gold_codes=gold_codes,
                            is_adp_book=is_adp_book,
                            no_self_correct=no_self_correct,
                            style=style,
                            page_number=pno,
                            batch_temp_dir=batch_temp_dir,
                            rendered_by_page=rendered_by_page,
                        )
                        for pno in batch_pages
                    ]
                    for fut in as_completed(futures):
                        _pno, page_ok, rec = fut.result()
                        manifest_records.append(rec)
                        total_processed += 1
                        if page_ok:
                            passed_count += 1
                        else:
                            quarantined_count += 1
            except VlmPreconditionError as exc:
                if manifest_records:
                    _save_visual_consult_manifest(output_dir, relative_pdf_path, manifest_records)
                print(f"❌ [사전조건 오류]: {exc}", file=sys.stderr)
                return EXIT_PRECONDITION
            except VlmError as exc:
                if manifest_records:
                    _save_visual_consult_manifest(output_dir, relative_pdf_path, manifest_records)
                print(
                    f"❌ [일시적 API 오류 — Fail-Fast 중단, 이전 완료 페이지 체크포인트 보존]: {exc}",
                    file=sys.stderr,
                )
                return EXIT_TRANSIENT

    if manifest_records:
        _save_visual_consult_manifest(output_dir, relative_pdf_path, manifest_records)

    print(
        f"\n[+] 2단 VLM 전사·구조화 완료: 합격 {passed_count}/{total_processed}p · "
        f"격리(Quarantine) {quarantined_count}/{total_processed}p ({layout.rel(output_dir)}/)"
    )
    return EXIT_GATE_FAIL if quarantined_count > 0 else EXIT_OK
