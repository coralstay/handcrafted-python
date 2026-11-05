"""프로덕션 도서 VLM 정밀 전사 + 9대 무인 규칙 검증 + 1회 국소 자기교정(Reflexion / Self-Refine) + 불합격 격리(Quarantine) 파이프라인.

실험 단계(`sample`)와 달리 프로덕션 추출(`hc vlm <도서>` / `./scripts/ocr.py vlm <도서>`)에서는:
    1. 우승 방식(기본: 방식 B 2단계 대조형)으로 1차 전사를 수행한다.
    2. 9대 무인 자동 판정 규칙(R1~R9)으로 즉시 검증한다.
    3. 불합격 시 위반된 규칙 코드와 정밀 핀포인트 사유(Reflexion Shinn et al. NeurIPS 2023; Self-Refine Madaan et al. NeurIPS 2023)를
       프롬프트에 피드백하여 딱 1회 자기교정(Self-Correction) 재전사를 수행한다.
    4. Goodhart's Law 방어(블록 삭제 금지 + 기통과 규칙 역행 금지)를 통과하면 정식 `page_NNNN.md`로 승격하고,
       불합격이면 `page_NNNN.failed.md` + `page_NNNN.eval.json`(`quarantined: true`)으로 격리하여 하위 실습 생성 오염을 차단한다.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from handcrafted import benchmark, ingest, sampling
from handcrafted.atomic import (
    EXIT_GATE_FAIL,
    EXIT_OK,
    EXIT_PRECONDITION,
    EXIT_TRANSIENT,
    atomic_write_json,
    atomic_write_text,
    cleanup_stale_temps,
    valid_nonempty_file,
)
from handcrafted.paths import Layout
from handcrafted.vlm import Vlm, VlmError, VlmPreconditionError, gemini_key


def _is_valid_self_correction(
    *,
    initial_markdown: str,
    corrected_markdown: str,
    initial_verdict: benchmark.PageVerdict,
    corrected_verdict: benchmark.PageVerdict,
) -> bool:
    """Goodhart's Law 방어: 블록 삭제 및 기통과 규칙 후퇴 없이 품질이 개선되었는지 검증한다.

    (1) 자기교정 과정에서 불합격 블록(코드·표·수식·도해)이나 본문을 통째로 삭제해 합격을 우회하는 현상 차단
    (2) 1차에 이미 통과했던 규칙(initially_passed=True)이 자기교정 후 불합격으로 후퇴(Rule Regression)하는 현상 차단
    """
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
) -> int:
    """지정된 도서 및 페이지 범위에 대해 VLM 정밀 전사·검증·자기교정·격리를 수행한다."""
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

    output_dir = ingest.ocr_book(layout, book, start=start, end=end, mode="ocr", force=force)
    cleanup_stale_temps(output_dir)
    gold_codes = ingest.load_book_gold_codes(layout, relative_pdf_path.name)
    start_page = start or 1
    end_page = end or sampling._page_counts([pdf_path]).get(str(pdf_path), start_page)

    passed_count = 0
    quarantined_count = 0
    total_processed = 0
    for page_number in range(start_page, end_page + 1):
        markdown_output_path = output_dir / f"page_{page_number:04d}.md"
        failed_markdown_path = output_dir / f"page_{page_number:04d}.failed.md"
        evaluation_json_path = output_dir / f"page_{page_number:04d}.eval.json"
        ocr_text_input_path = output_dir / f"page_{page_number:04d}.txt"
        if valid_nonempty_file(markdown_output_path) and not force:
            continue
        if not valid_nonempty_file(ocr_text_input_path):
            continue

        ocr_hint_text = ingest.clean_ocr_text(ocr_text_input_path.read_text(encoding="utf-8"))
        self_corrected = False
        initial_page_passed = False
        initial_unit_passed = 0
        initial_failed_rules: list[str] = []
        with tempfile.TemporaryDirectory() as temp_dir_name:
            temp_dir = Path(temp_dir_name)
            rendered_pages = list(sampling.render_pages(layout, [(pdf_path, page_number, temp_dir)], scale=2.5))
            gold_text = ""
            if rendered_pages and "ADP-필기" not in sampling._nfc(str(relative_pdf_path)):
                gold_text = ingest.clean_ocr_text(str(rendered_pages[0].get("text") or ""))
            page_image_path = temp_dir / "page.png"
            try:
                if method == "B":
                    contrastive_result = vlm_client.transcribe_contrastive(page_image_path, ocr_hint_text)
                    candidate_markdown = contrastive_result.final.text
                    consensus_markdown = contrastive_result.draft.text
                else:
                    transcription_result = vlm_client.transcribe(
                        page_image_path, ocr_hint_text if method == "A" else ""
                    )
                    candidate_markdown = transcription_result.text
                    consensus_markdown = ""

                initial_verdict = benchmark.auto_verify_page(
                    candidate_markdown,
                    ocr_hint_text,
                    consensus_text=consensus_markdown,
                    gold_text=gold_text,
                    gold_codes=gold_codes,
                )
                final_verdict = initial_verdict
                initial_page_passed = initial_verdict.page_passed
                initial_unit_passed = initial_verdict.unit_passed
                initial_failed_rules = [
                    rule_name for rule_name, rule_passed in initial_verdict.rules.items() if not rule_passed
                ]

                if not initial_verdict.page_passed and not no_self_correct:
                    failed_rule_descriptions = [
                        f"{benchmark.RULE_KO.get(rule_name, rule_name)}: {initial_verdict.details.get(rule_name, '불합격')}"
                        for rule_name, rule_passed in initial_verdict.rules.items()
                        if not rule_passed
                    ]
                    self_corrected_result = vlm_client.transcribe_self_correct(
                        page_image_path, candidate_markdown, failed_rule_descriptions
                    )
                    corrected_verdict = benchmark.auto_verify_page(
                        self_corrected_result.text,
                        ocr_hint_text,
                        consensus_text=consensus_markdown,
                        gold_text=gold_text,
                        gold_codes=gold_codes,
                    )
                    if _is_valid_self_correction(
                        initial_markdown=candidate_markdown,
                        corrected_markdown=self_corrected_result.text,
                        initial_verdict=initial_verdict,
                        corrected_verdict=corrected_verdict,
                    ):
                        candidate_markdown = self_corrected_result.text
                        final_verdict = corrected_verdict
                        self_corrected = corrected_verdict.page_passed
            except VlmPreconditionError as exc:
                print(f"❌ p.{page_number} [사전조건 오류]: {exc}", file=sys.stderr)
                return EXIT_PRECONDITION
            except VlmError as exc:
                print(
                    f"❌ p.{page_number} [일시적 API 오류 — Fail-Fast 중단, 이전 완료 페이지 체크포인트 보존]: {exc}",
                    file=sys.stderr,
                )
                return EXIT_TRANSIENT

        total_processed += 1
        eval_payload = {
            "book": str(relative_pdf_path),
            "page": page_number,
            "model": vlm_client.model,
            "method": method,
            "pass1_passed": initial_page_passed,
            "pass1_unit_passed": initial_unit_passed,
            "pass1_failed_rules": initial_failed_rules,
            "page_passed": final_verdict.page_passed,
            "unit_passed": final_verdict.unit_passed,
            "unit_total": final_verdict.unit_total,
            "self_corrected": self_corrected,
            "quarantined": not final_verdict.page_passed,
            "rules": final_verdict.rules,
            "details": final_verdict.details,
        }
        atomic_write_json(evaluation_json_path, eval_payload)

        if final_verdict.page_passed:
            atomic_write_text(markdown_output_path, candidate_markdown + "\n")
            failed_markdown_path.unlink(missing_ok=True)
            passed_count += 1
            self_correction_note = " (1회 자기교정 통과)" if self_corrected else ""
            print(
                f"✅ {relative_pdf_path} p.{page_number}: 9대 규칙 {final_verdict.unit_passed}/{final_verdict.unit_total} 통과{self_correction_note} -> {layout.rel(markdown_output_path)}"
            )
        else:
            atomic_write_text(failed_markdown_path, candidate_markdown + "\n")
            markdown_output_path.unlink(missing_ok=True)
            quarantined_count += 1
            failed_rule_names = ", ".join(
                rule_name for rule_name, rule_passed in final_verdict.rules.items() if not rule_passed
            )
            print(
                f"🚫 {relative_pdf_path} p.{page_number}: 9대 규칙 불합격({failed_rule_names}) — 정식 승격 차단 및 격리 -> {layout.rel(failed_markdown_path)}"
            )

    print(
        f"\n[+] VLM 정밀 전사 완료: 합격 {passed_count}/{total_processed}p · 격리(Quarantine) {quarantined_count}/{total_processed}p ({layout.rel(output_dir)}/)"
    )
    return EXIT_GATE_FAIL if quarantined_count > 0 else EXIT_OK
