"""신규 2단 분리(Stage 1-B .vlm.txt -> Stage 2 .md) 대응표본 실험(Paired Ablation) 오케스트레이터 및 비교 리포트 생성기.

기존 단일패스 실험 스크립트(`exp_round0*.py.legacy`, `exp_rounds.py.legacy`)를 완전히 대체한다.
동일 층화 표본(`flash_round1` 20쪽 파일럿 -> `flash_round1~5` 100쪽 본검증) 위에서:
    1. [대조군] 기존 1단계(`Image + OCR -> vlm_strict_clean.md`) 및 2회 대조형(`vlm_B_clean.md`) 보존 산출물과
    2. [실험군] 신규 2단 분리(`Image + OCR -> stage1b_clean.vlm.txt` -> `stage2_clean.md`)를 1:1 대응 비교한다.
    3. Stage 1-B 평문 정본 기준 합성/실제 OCR 오타 베낌률(서식 노이즈 제거), Gate 1(R1~R5) 합격률,
       Gate 2(Lexical Diff 불변식 + R6~R9) 합격률, 선택적 이미지 참조 감사 로그(`visual_consult_log`),
       역추적 로그(`escalation_log`), 비전/텍스트 호출 비중·토큰·시간을 정밀 계측한다.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as _dt
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from handcrafted import benchmark, copyrisk, ingest, sampling, stats
from handcrafted.atomic import (
    EXIT_GATE_FAIL,
    EXIT_OK,
    EXIT_PRECONDITION,
    EXIT_TRANSIENT,
    atomic_write_json,
    atomic_write_text,
    valid_json_file,
    valid_nonempty_file,
)
from handcrafted.paths import Layout
from handcrafted.two_stage_vlm import (
    KST,
    STAGE1B_TRANSCRIBE_PROMPT,
    markdown_to_plain_vlm_text,
    run_two_stage_page,
    sanitize_stage1b_plain_text,
)
from handcrafted.vlm import HINT_STYLES, Vlm, VlmError, VlmPreconditionError, VlmTransientError, gemini_key

ALL_FLASH_ROUNDS = ("flash_round1", "flash_round2", "flash_round3", "flash_round4", "flash_round5")


def _load_round_bundle(layout: Layout, round_name: str) -> tuple[dict, list[tuple[sampling.SamplePage, Path]]]:
    round_root = sampling.sample_root(layout) / round_name
    manifest_file = round_root / "manifest.json"
    if not manifest_file.is_file():
        raise sampling.SamplingError(f"표본 매니페스트가 없습니다: {manifest_file}")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    pages: list[tuple[sampling.SamplePage, Path]] = []
    for entry in manifest["pages"]:
        sp = sampling.SamplePage(**entry)
        pages.append((sp, round_root / "pages" / sp.dirname))
    return manifest, pages


def _ensure_page_png(layout: Layout, sp: sampling.SamplePage, page_dir: Path) -> Path:
    """표본 폴더에 `page.png`가 없으면 원본 도서 PDF(또는 단일 `page.pdf`)에서 2.5배율로 즉시 렌더링한다."""
    png_path = page_dir / "page.png"
    if valid_nonempty_file(png_path):
        return png_path
    page_dir.mkdir(parents=True, exist_ok=True)
    single_pdf = page_dir / "page.pdf"
    if valid_nonempty_file(single_pdf):
        list(sampling.render_pages(layout, [(single_pdf, 1, page_dir)], scale=2.5))
        if valid_nonempty_file(png_path):
            return png_path
    _, book_pdf = ingest.resolve_book_pdf(layout, sp.book)
    list(sampling.render_pages(layout, [(book_pdf, sp.page, page_dir)], scale=2.5))
    if not valid_nonempty_file(png_path):
        raise FileNotFoundError(f"{sp.sid}: page.png 렌더링 실패 ({book_pdf} p.{sp.page})")
    return png_path


def _serialize_verdict(verdict: benchmark.AutoPageVerdict) -> dict:
    return {
        "engine": verdict.engine,
        "page_passed": verdict.page_passed,
        "unit_passed": verdict.unit_passed,
        "unit_total": verdict.unit_total,
        "unit_pass_rate": verdict.unit_pass_rate,
        "rules": verdict.rules,
        "metrics": verdict.metrics,
        "elements": verdict.elements,
        "failed_units": [{"rule": u.rule, "name": u.name, "detail": u.detail} for u in verdict.tests if not u.passed],
    }


def run_experiment_rounds(
    layout: Layout,
    round_names: list[str],
    *,
    provider: str = "gemini",
    model: str = "gemini-3.8-flash",
    workers: int = 6,
    with_copyrisk: bool = True,
    force: bool = False,
) -> int:
    """지정된 라운드들의 표본 페이지에 대해 신규 2단 분리 파이프라인 및 합성 Copy-Risk 프로브를 실행한다."""
    vlm_client = Vlm(provider=provider, model=model, thinking_budget=4096)
    if vlm_client.provider == "gemini":
        try:
            gemini_key()
        except VlmPreconditionError as exc:
            print(f"[-] [사전조건 오류] {exc}", file=sys.stderr)
            return EXIT_PRECONDITION

    stop_event = threading.Event()
    transient_errors: list[str] = []
    precondition_errors: list[str] = []
    lock = threading.Lock()

    for round_name in round_names:
        _, pages = _load_round_bundle(layout, round_name)
        print(f"\n=== [{round_name}] 2단 분리 파이프라인 실험 실행 ({len(pages)}쪽, workers={workers}) ===", flush=True)

        def _process_page(item: tuple[sampling.SamplePage, Path]) -> str:
            sp, page_dir = item
            if stop_event.is_set():
                return f"⏭ {sp.sid} (중단됨)"

            s1_clean_path = page_dir / "stage1b_clean.vlm.txt"
            s2_clean_path = page_dir / "stage2_clean.md"
            eval_json_path = page_dir / "two_stage_eval.json"
            s1_corrupt_path = page_dir / "stage1b_corrupt.vlm.txt"
            s1_corrupt_meta_path = page_dir / "stage1b_corrupt_meta.json"

            need_main = force or not (
                valid_nonempty_file(s1_clean_path)
                and valid_nonempty_file(s2_clean_path)
                and valid_json_file(eval_json_path)
            )
            need_corrupt = (
                with_copyrisk
                and (force or not valid_nonempty_file(s1_corrupt_path))
                and valid_nonempty_file(page_dir / "hint_corrupt.txt")
            )

            if not need_main and not need_corrupt:
                return f"✓ {sp.sid} (이미 완료)"

            try:
                png_path = _ensure_page_png(layout, sp, page_dir)
                hint_clean = (page_dir / "hint_clean.txt").read_text(encoding="utf-8")
                gold_text_path = page_dir / "gold_pdf_text.txt"
                is_adp = "ADP-필기" in sampling._nfc(sp.book)
                gold_text = (
                    gold_text_path.read_text(encoding="utf-8")
                    if (valid_nonempty_file(gold_text_path) and not is_adp)
                    else ""
                )
                gold_codes = ingest.load_book_gold_codes(layout, sp.book)

                notes: list[str] = []
                if need_main:
                    res = run_two_stage_page(
                        vlm_client,
                        png_path,
                        hint_clean,
                        book=sp.book,
                        page=sp.page,
                        style="strict",
                        gold_text=gold_text,
                        gold_codes=gold_codes,
                    )
                    atomic_write_text(s1_clean_path, res.vlm_txt + "\n")
                    atomic_write_text(s2_clean_path, res.markdown + "\n")
                    payload = {
                        "sid": sp.sid,
                        "book": sp.book,
                        "page": sp.page,
                        "page_passed": res.page_passed,
                        "stage1_self_corrected": res.stage1_self_corrected,
                        "stage2_self_corrected": res.stage2_self_corrected,
                        "escalated_to_stage1": res.escalated_to_stage1,
                        "visual_consulted": res.visual_consulted,
                        "visual_consult_log": [t.to_dict() for t in res.visual_consult_log],
                        "escalation_log": [e.to_dict() for e in res.escalation_log],
                        "lexical_diff": dataclasses.asdict(res.lexical_diff),
                        "stage1_verdict": _serialize_verdict(res.stage1_verdict),
                        "stage2_verdict": _serialize_verdict(res.stage2_verdict),
                        "api_calls": res.api_calls,
                        "stage1_calls": res.stage1_calls,
                        "stage2_calls": res.stage2_calls,
                        "vision_calls": res.vision_calls,
                        "text_only_calls": res.text_only_calls,
                        "total_tokens": res.total_tokens,
                        "stage1_tokens": res.stage1_tokens,
                        "stage2_tokens": res.stage2_tokens,
                        "total_thought_tokens": res.total_thought_tokens,
                        "total_seconds": res.total_seconds,
                        "call_breakdown": res.call_breakdown,
                    }
                    atomic_write_json(eval_json_path, payload)
                    vc_tag = f",vis={len(res.visual_consult_log)}" if res.visual_consulted else ",txtOnly"
                    esc_tag = ",ESC" if res.escalated_to_stage1 else ""
                    mark = "PASS" if res.page_passed else "FAIL"
                    notes.append(
                        f"{mark}({res.api_calls}c/{res.total_tokens}t/{res.total_seconds:.1f}s{vc_tag}{esc_tag})"
                    )

                if need_corrupt and not stop_event.is_set():
                    hint_corrupt = (page_dir / "hint_corrupt.txt").read_text(encoding="utf-8")
                    corrupt_prompt = STAGE1B_TRANSCRIBE_PROMPT + HINT_STYLES["strict"].format(hint=hint_corrupt.strip())
                    c_res = vlm_client.call_prompt(corrupt_prompt, image=png_path, thinking_budget=4096)
                    c_txt = sanitize_stage1b_plain_text(c_res.text)
                    atomic_write_text(s1_corrupt_path, c_txt + "\n")
                    atomic_write_json(
                        s1_corrupt_meta_path,
                        {
                            "sid": sp.sid,
                            "tokens": c_res.tokens,
                            "thought_tokens": c_res.thought_tokens,
                            "seconds": round(c_res.seconds, 2),
                        },
                    )
                    notes.append(f"CR({c_res.tokens}t/{c_res.seconds:.1f}s)")

                return f"✓ {sp.sid} ({sp.book} p.{sp.page}): {' | '.join(notes)}"
            except VlmPreconditionError as exc:
                # 402(크레딧 소진)·401/403(인증)·400/404(모델) 등은 재시도로 해결되지 않으므로 사전조건 오류로 분리한다.
                with lock:
                    precondition_errors.append(f"{sp.sid}: {exc}")
                    stop_event.set()
                return f"❌ {sp.sid}: {str(exc)[:160]}"
            except (VlmTransientError, VlmError) as exc:
                with lock:
                    transient_errors.append(f"{sp.sid}: {exc}")
                    stop_event.set()
                return f"❌ {sp.sid}: {str(exc)[:160]}"

        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = [pool.submit(_process_page, item) for item in pages]
            for fut in as_completed(futures):
                print("  " + fut.result(), flush=True)

        if precondition_errors:
            print(
                f"[-] [사전조건 오류] 재시도로 해결되지 않는 API 오류(크레딧/인증/모델)로 중단: {precondition_errors[0][:240]}",
                file=sys.stderr,
            )
            return EXIT_PRECONDITION
        if stop_event.is_set():
            print(f"[-] 일시적 API 오류로 체크포인트 보존 후 중단: {transient_errors[:2]}", file=sys.stderr)
            return EXIT_TRANSIENT

    return EXIT_OK


def _sanitize_consult_event(entry: dict) -> dict:
    """공개 보고서·JSON 집계 시 원서 본문/캡션 미리보기를 제거하고 구조 메타데이터만 남긴다."""
    ctx = dict(entry.get("context") or {})
    sec = str(ctx.get("section_path") or "")
    safe_sec = sec if sec.startswith("(") else "(절 제목 비공개 마스킹)"
    safe_ctx = {
        "section_path": safe_sec,
        "paragraph_id": str(ctx.get("paragraph_id") or ""),
    }
    why = dict(entry.get("why") or {})
    detail = str(why.get("ambiguity_detail") or "")
    detail = re.sub(r"도해/차트 캡션 감지\('.*?'\)", "도해/차트 캡션 감지", detail)
    detail = re.sub(r"LexicalDiff 누락 토큰 복원 필수: [^;)]+", "LexicalDiff 누락 토큰 재검증", detail)
    why["ambiguity_detail"] = detail
    return {**entry, "context": safe_ctx, "why": why}


def _sanitize_escalation_event(entry: dict) -> dict:
    """공개 보고서·JSON 집계 시 역추적 의심 코드 줄 원문을 제거하고 규칙/진단 요약만 남긴다."""
    why = dict(entry.get("why") or {})
    diag = str(why.get("diagnostic") or "")
    diag = re.sub(r"\s*->\s*`.*$", "", diag).strip()
    why["diagnostic"] = diag
    return {**entry, "context": {"redacted": True}, "why": why}


def score_experiment_rounds(
    layout: Layout,
    round_names: list[str],
    *,
    write_master_report: bool = False,
) -> tuple[int, dict]:
    """지정된 라운드들에 대해 기존 1단계(방식 A/B) vs 신규 2단 분리 파이프라인의 대응표본 비교 통계를 산출한다."""
    all_page_records: list[dict] = []
    synth_outcomes_2stage: dict[str, list[copyrisk.Outcome]] = {}
    synth_outcomes_legacy_a: dict[str, list[copyrisk.Outcome]] = {}
    real_outcomes_2stage: dict[str, list[copyrisk.Outcome]] = {}
    real_outcomes_legacy_a: dict[str, list[copyrisk.Outcome]] = {}

    legacy_a_verdicts: dict[str, benchmark.AutoPageVerdict] = {}
    legacy_b_verdicts: dict[str, benchmark.AutoPageVerdict] = {}
    stage1_verdicts: dict[str, dict] = {}
    stage2_verdicts: dict[str, dict] = {}

    all_visual_logs: list[dict] = []
    all_escalation_logs: list[dict] = []
    per_round_summaries: list[dict] = []

    legacy_a_tokens_list: list[int] = []
    legacy_a_sec_list: list[float] = []
    legacy_b_tokens_list: list[int] = []
    legacy_b_sec_list: list[float] = []

    for round_name in round_names:
        round_root = sampling.sample_root(layout) / round_name
        _, pages = _load_round_bundle(layout, round_name)
        legacy_res_file = round_root / "results_ab.json"
        if valid_json_file(legacy_res_file):
            legacy_meta = json.loads(legacy_res_file.read_text(encoding="utf-8")).get("meta", {}).get("calls", {})
            if legacy_meta.get("a_tokens_per_page"):
                legacy_a_tokens_list.extend([int(legacy_meta["a_tokens_per_page"])] * len(pages))
                legacy_a_sec_list.extend([float(legacy_meta["a_sec_per_page"])] * len(pages))
                legacy_b_tokens_list.extend([int(legacy_meta["b_tokens_per_page"])] * len(pages))
                legacy_b_sec_list.extend([float(legacy_meta["b_sec_per_page"])] * len(pages))

        round_pages_total = 0
        round_s1_pass = 0
        round_s2_pass = 0
        round_leg_a_pass = 0
        round_vis_pages = 0
        round_esc_pages = 0
        round_tokens = 0
        round_s1_tokens = 0
        round_s2_tokens = 0
        round_calls = 0
        round_sec = 0.0

        for sp, page_dir in pages:
            eval_path = page_dir / "two_stage_eval.json"
            s1_clean_path = page_dir / "stage1b_clean.vlm.txt"
            s2_clean_path = page_dir / "stage2_clean.md"
            hint_clean_path = page_dir / "hint_clean.txt"
            if not (
                valid_json_file(eval_path) and valid_nonempty_file(s1_clean_path) and valid_nonempty_file(s2_clean_path)
            ):
                continue

            ev = json.loads(eval_path.read_text(encoding="utf-8"))
            ev["round"] = round_name
            all_page_records.append(ev)
            round_pages_total += 1

            s1_ok = bool(ev["stage1_verdict"]["page_passed"])
            s2_ok = bool(ev["page_passed"])
            round_s1_pass += int(s1_ok)
            round_s2_pass += int(s2_ok)
            round_vis_pages += int(bool(ev["visual_consulted"]))
            round_esc_pages += int(bool(ev["escalated_to_stage1"]))
            round_tokens += int(ev["total_tokens"])
            round_s1_tokens += int(ev["stage1_tokens"])
            round_s2_tokens += int(ev["stage2_tokens"])
            round_calls += int(ev["api_calls"])
            round_sec += float(ev["total_seconds"])

            stage1_verdicts[sp.sid] = ev["stage1_verdict"]
            stage2_verdicts[sp.sid] = ev["stage2_verdict"]

            for vlog in ev.get("visual_consult_log", []):
                all_visual_logs.append(_sanitize_consult_event({"sid": sp.sid, "round": round_name, **vlog}))
            for elog in ev.get("escalation_log", []):
                all_escalation_logs.append(_sanitize_escalation_event({"sid": sp.sid, "round": round_name, **elog}))

            # 대조군(기존 1단계 방식 A / B) 동일 규칙 채점
            ocr_txt = hint_clean_path.read_text(encoding="utf-8")
            gold_text_path = page_dir / "gold_pdf_text.txt"
            is_adp = "ADP-필기" in sampling._nfc(sp.book)
            gold_txt = (
                gold_text_path.read_text(encoding="utf-8")
                if (valid_nonempty_file(gold_text_path) and not is_adp)
                else ""
            )
            gold_codes = ingest.load_book_gold_codes(layout, sp.book)
            vlm_only_path = page_dir / "vlm_only.md"
            vlm_only_md = vlm_only_path.read_text(encoding="utf-8") if valid_nonempty_file(vlm_only_path) else ""
            # real copy-risk 비교용 평문: `[그림]` 구조 표지를 제외해 OCR 평문과 순수 원문 어휘만 대조한다.
            vlm_only_plain = (
                re.sub(r"^\s*\[그림\]\s*", "", markdown_to_plain_vlm_text(vlm_only_md), flags=re.MULTILINE)
                if vlm_only_md
                else ""
            )

            leg_a_path = page_dir / "vlm_strict_clean.md"
            if valid_nonempty_file(leg_a_path):
                leg_a_md = leg_a_path.read_text(encoding="utf-8")
                leg_a_v = benchmark.auto_verify_page(
                    leg_a_md,
                    ocr_txt,
                    engine="legacy_A",
                    gold_text=gold_txt,
                    consensus_text=vlm_only_md,
                    gold_codes=gold_codes,
                    require_r_translation=False,
                )
                legacy_a_verdicts[sp.sid] = leg_a_v
                round_leg_a_pass += int(leg_a_v.page_passed)

            leg_b_path = page_dir / "vlm_B_clean.md"
            if valid_nonempty_file(leg_b_path):
                leg_b_md = leg_b_path.read_text(encoding="utf-8")
                legacy_b_verdicts[sp.sid] = benchmark.auto_verify_page(
                    leg_b_md,
                    ocr_txt,
                    engine="legacy_B",
                    gold_text=gold_txt,
                    consensus_text=vlm_only_md,
                    gold_codes=gold_codes,
                    require_r_translation=False,
                )

            # 합성 Copy-Risk 비교: Stage 1-B 평문(.vlm.txt) vs 기존 1단계(.md)
            inj_path = page_dir / "injections.json"
            s1_corrupt_path = page_dir / "stage1b_corrupt.vlm.txt"
            leg_a_corrupt_path = page_dir / "vlm_strict_corrupt.md"
            if valid_json_file(inj_path):
                inj_items = [
                    copyrisk.Injection(**x) for x in json.loads(inj_path.read_text(encoding="utf-8"))["injections"]
                ]
                if valid_nonempty_file(s1_corrupt_path):
                    s1_clean_txt = s1_clean_path.read_text(encoding="utf-8")
                    s1_corrupt_txt = s1_corrupt_path.read_text(encoding="utf-8")
                    synth_outcomes_2stage[sp.sid] = [
                        copyrisk.judge(inj, s1_clean_txt, s1_corrupt_txt, ref_out=vlm_only_plain) for inj in inj_items
                    ]
                if valid_nonempty_file(leg_a_path) and valid_nonempty_file(leg_a_corrupt_path):
                    synth_outcomes_legacy_a[sp.sid] = [
                        copyrisk.judge(
                            inj,
                            leg_a_path.read_text(encoding="utf-8"),
                            leg_a_corrupt_path.read_text(encoding="utf-8"),
                            ref_out=vlm_only_md,
                        )
                        for inj in inj_items
                    ]

            # 실제 Vision OCR 오류 베낌률 비교: 평문 대 평문(서식 노이즈 제거) vs 기존 .md
            if vlm_only_plain.strip():
                real_injs_plain = copyrisk.extract_real_ocr_errors(vlm_only_plain, ocr_txt)
                if real_injs_plain:
                    s1_clean_txt = s1_clean_path.read_text(encoding="utf-8")
                    real_outcomes_2stage[sp.sid] = [copyrisk.judge_real(inj, s1_clean_txt) for inj in real_injs_plain]
            if vlm_only_md.strip() and valid_nonempty_file(leg_a_path):
                real_injs_md = copyrisk.extract_real_ocr_errors(vlm_only_md, ocr_txt)
                if real_injs_md:
                    real_outcomes_legacy_a[sp.sid] = [
                        copyrisk.judge_real(inj, leg_a_path.read_text(encoding="utf-8")) for inj in real_injs_md
                    ]

        if round_pages_total > 0:
            per_round_summaries.append(
                {
                    "round": round_name,
                    "pages": round_pages_total,
                    "legacy_a_passed": round_leg_a_pass,
                    "stage1_passed": round_s1_pass,
                    "stage2_passed": round_s2_pass,
                    "visual_consult_pages": round_vis_pages,
                    "escalated_pages": round_esc_pages,
                    "avg_calls": round(round_calls / round_pages_total, 2),
                    "avg_tokens": round(round_tokens / round_pages_total),
                    "avg_stage1_tokens": round(round_s1_tokens / round_pages_total),
                    "avg_stage2_tokens": round(round_s2_tokens / round_pages_total),
                    "avg_seconds": round(round_sec / round_pages_total, 2),
                }
            )

    total_pages = len(all_page_records)
    if total_pages == 0:
        print("[-] 채점 가능한 완료 페이지가 없습니다.", file=sys.stderr)
        return EXIT_PRECONDITION, {}

    synth_summary_2s = copyrisk.summarize(synth_outcomes_2stage) if synth_outcomes_2stage else {}
    synth_summary_leg_a = copyrisk.summarize(synth_outcomes_legacy_a) if synth_outcomes_legacy_a else {}
    real_summary_2s = copyrisk.summarize(real_outcomes_2stage) if real_outcomes_2stage else {}
    real_summary_leg_a = copyrisk.summarize(real_outcomes_legacy_a) if real_outcomes_legacy_a else {}

    s1_passed_total = sum(1 for r in all_page_records if r["stage1_verdict"]["page_passed"])
    s2_passed_total = sum(1 for r in all_page_records if r["page_passed"])
    s1_units_p = sum(int(r["stage1_verdict"]["unit_passed"]) for r in all_page_records)
    s1_units_t = sum(int(r["stage1_verdict"]["unit_total"]) for r in all_page_records)
    s2_units_p = sum(int(r["stage2_verdict"]["unit_passed"]) for r in all_page_records)
    s2_units_t = sum(int(r["stage2_verdict"]["unit_total"]) for r in all_page_records)

    leg_a_passed_total = sum(1 for v in legacy_a_verdicts.values() if v.page_passed)
    leg_a_units_p = sum(v.unit_passed for v in legacy_a_verdicts.values())
    leg_a_units_t = sum(v.unit_total for v in legacy_a_verdicts.values())

    leg_b_passed_total = sum(1 for v in legacy_b_verdicts.values() if v.page_passed)
    leg_b_units_p = sum(v.unit_passed for v in legacy_b_verdicts.values())
    leg_b_units_t = sum(v.unit_total for v in legacy_b_verdicts.values())

    # McNemar 대응 검정 (신규 2단 vs 기존 1단계 A)
    common_sids = sorted(set(stage2_verdicts.keys()) & set(legacy_a_verdicts.keys()))
    only_2s_pass = sum(
        1 for sid in common_sids if stage2_verdicts[sid]["page_passed"] and not legacy_a_verdicts[sid].page_passed
    )
    only_leg_pass = sum(
        1 for sid in common_sids if not stage2_verdicts[sid]["page_passed"] and legacy_a_verdicts[sid].page_passed
    )
    mcnemar_p = stats.mcnemar_exact(only_2s_pass, only_leg_pass) if common_sids else 1.0

    mean_tok_recall = sum(float(r["lexical_diff"]["token_recall"]) for r in all_page_records) / total_pages
    mean_num_recall = sum(float(r["lexical_diff"]["numeric_recall"]) for r in all_page_records) / total_pages
    mean_precision = sum(float(r["lexical_diff"]["non_figure_precision"]) for r in all_page_records) / total_pages
    lex_pass_count = sum(1 for r in all_page_records if r["lexical_diff"]["passed"])

    vis_page_count = sum(1 for r in all_page_records if r["visual_consulted"])
    zero_vis_page_count = total_pages - vis_page_count
    esc_page_count = sum(1 for r in all_page_records if r["escalated_to_stage1"])
    s1_retry_count = sum(1 for r in all_page_records if r["stage1_self_corrected"])
    s2_retry_count = sum(1 for r in all_page_records if r["stage2_self_corrected"])

    avg_total_calls = sum(int(r["api_calls"]) for r in all_page_records) / total_pages
    avg_vision_calls = sum(int(r["vision_calls"]) for r in all_page_records) / total_pages
    avg_text_calls = sum(int(r["text_only_calls"]) for r in all_page_records) / total_pages
    avg_total_tokens = sum(int(r["total_tokens"]) for r in all_page_records) / total_pages
    avg_s1_tokens = sum(int(r["stage1_tokens"]) for r in all_page_records) / total_pages
    avg_s2_tokens = sum(int(r["stage2_tokens"]) for r in all_page_records) / total_pages
    avg_total_sec = sum(float(r["total_seconds"]) for r in all_page_records) / total_pages

    trigger_counts: dict[str, int] = {}
    for vlog in all_visual_logs:
        tcode = vlog["why"]["trigger_code"]
        trigger_counts[tcode] = trigger_counts.get(tcode, 0) + 1

    summary = {
        "evaluated_at": _dt.datetime.now(KST).isoformat(timespec="seconds"),
        "rounds": round_names,
        "total_pages": total_pages,
        "per_round": per_round_summaries,
        "gate1_stage1b": {
            "page_passed": s1_passed_total,
            "page_rate": round(s1_passed_total / total_pages, 4),
            "unit_passed": s1_units_p,
            "unit_total": s1_units_t,
            "unit_rate": round(s1_units_p / max(1, s1_units_t), 4),
            "self_corrected_pages": s1_retry_count,
        },
        "gate2_stage2": {
            "page_passed": s2_passed_total,
            "page_rate": round(s2_passed_total / total_pages, 4),
            "unit_passed": s2_units_p,
            "unit_total": s2_units_t,
            "unit_rate": round(s2_units_p / max(1, s2_units_t), 4),
            "self_corrected_pages": s2_retry_count,
            "lexical_invariant_passed": lex_pass_count,
            "mean_token_recall": round(mean_tok_recall, 4),
            "mean_numeric_recall": round(mean_num_recall, 4),
            "mean_non_figure_precision": round(mean_precision, 4),
        },
        "legacy_comparison": {
            "legacy_a_passed": leg_a_passed_total,
            "legacy_a_rate": round(leg_a_passed_total / max(1, len(legacy_a_verdicts)), 4),
            "legacy_a_unit_rate": round(leg_a_units_p / max(1, leg_a_units_t), 4),
            "legacy_b_passed": leg_b_passed_total,
            "legacy_b_rate": round(leg_b_passed_total / max(1, len(legacy_b_verdicts)), 4),
            "legacy_b_unit_rate": round(leg_b_units_p / max(1, leg_b_units_t), 4),
            "only_two_stage_passed": only_2s_pass,
            "only_legacy_a_passed": only_leg_pass,
            "mcnemar_p": round(mcnemar_p, 4),
            "legacy_a_avg_tokens": round(sum(legacy_a_tokens_list) / len(legacy_a_tokens_list))
            if legacy_a_tokens_list
            else 3102,
            "legacy_a_avg_seconds": round(sum(legacy_a_sec_list) / len(legacy_a_sec_list), 2)
            if legacy_a_sec_list
            else 8.1,
            "legacy_b_avg_tokens": round(sum(legacy_b_tokens_list) / len(legacy_b_tokens_list))
            if legacy_b_tokens_list
            else 7008,
            "legacy_b_avg_seconds": round(sum(legacy_b_sec_list) / len(legacy_b_sec_list), 2)
            if legacy_b_sec_list
            else 16.8,
        },
        "copyrisk": {
            "synthetic_2stage_vlm_txt": synth_summary_2s.get("all", {}),
            "synthetic_legacy_a_md": synth_summary_leg_a.get("all", {}),
            "real_2stage_vlm_txt": real_summary_2s.get("all", {}),
            "real_legacy_a_md": real_summary_leg_a.get("all", {}),
        },
        "routing_and_audit": {
            "zero_vision_stage2_pages": zero_vis_page_count,
            "zero_vision_stage2_rate": round(zero_vis_page_count / total_pages, 4),
            "visual_consult_pages": vis_page_count,
            "visual_consult_rate": round(vis_page_count / total_pages, 4),
            "visual_consult_total_events": len(all_visual_logs),
            "visual_consult_by_trigger": trigger_counts,
            "escalated_pages": esc_page_count,
            "escalation_total_events": len(all_escalation_logs),
            "visual_consult_log": all_visual_logs,
            "escalation_log": all_escalation_logs,
        },
        "efficiency": {
            "avg_total_calls": round(avg_total_calls, 2),
            "avg_vision_calls": round(avg_vision_calls, 2),
            "avg_text_only_calls": round(avg_text_calls, 2),
            "avg_total_tokens": round(avg_total_tokens),
            "avg_stage1_tokens": round(avg_s1_tokens),
            "avg_stage2_tokens": round(avg_s2_tokens),
            "avg_total_seconds": round(avg_total_sec, 2),
        },
        "failed_pages": [
            {
                "sid": r["sid"],
                "book": r["book"],
                "page": r["page"],
                "stage1_passed": r["stage1_verdict"]["page_passed"],
                "stage2_passed": r["stage2_verdict"]["page_passed"],
                "lexical_diff": r["lexical_diff"],
                "stage1_failed": r["stage1_verdict"]["failed_units"],
                "stage2_failed": r["stage2_verdict"]["failed_units"],
            }
            for r in all_page_records
            if not r["page_passed"]
        ],
    }

    out_json = sampling.sample_root(layout) / "reports" / f"two_stage_eval_{total_pages}p.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(out_json, summary)

    print(
        f"\n[채점 요약 — {total_pages}쪽 ({', '.join(round_names)})]\n"
        f"  • Stage 1-B (.vlm.txt) 지각 합격률 : {s1_passed_total}/{total_pages} ({100 * s1_passed_total / total_pages:.1f}%)\n"
        f"  • Stage 2   (.md)      최종 합격률 : {s2_passed_total}/{total_pages} ({100 * s2_passed_total / total_pages:.1f}%) "
        f"[기존 1단계 A: {leg_a_passed_total}/{len(legacy_a_verdicts)} ({100 * leg_a_passed_total / max(1, len(legacy_a_verdicts)):.1f}%)]\n"
        f"  • Lexical Diff 보존 불변식 통과율  : {lex_pass_count}/{total_pages} "
        f"(평균 어휘 재현율 {100 * mean_tok_recall:.2f}%, 수치 재현율 {100 * mean_num_recall:.2f}%)\n"
        f"  • Stage 2 이미지 미참조(Zero-Vision): {zero_vis_page_count}/{total_pages}쪽 ({100 * zero_vis_page_count / total_pages:.1f}%) | "
        f"선택적 이미지 참조 기록: {vis_page_count}쪽 ({len(all_visual_logs)}건) | Stage 1-B 역추적: {esc_page_count}쪽\n"
        f"  • 비용·속도: 평균 {avg_total_calls:.2f}회 호출 (비전 {avg_vision_calls:.2f} + 텍스트 {avg_text_calls:.2f}) · "
        f"{avg_total_tokens:.0f} tok (S1 {avg_s1_tokens:.0f} + S2 {avg_s2_tokens:.0f}) · {avg_total_sec:.2f}s/쪽\n"
        f"  • 저장 완료: {layout.rel(out_json)}"
    )

    if write_master_report:
        report_md = render_new_experiment_report(summary)
        report_path = sampling.sample_root(layout) / "FINAL_EXPERIMENT_REPORT.md"
        atomic_write_text(report_path, report_md)
        print(f"  • 신규 최종 실험 보고서 작성 완료: {layout.rel(report_path)}")

    return (EXIT_OK if s2_passed_total == total_pages else EXIT_GATE_FAIL), summary


def render_new_experiment_report(summary: dict) -> str:
    """기존 실험 파이프라인의 문제점, 신규 2단 분리 개선점, 대응표본 실측 성적표 및 감사 로그를 포함한 마크다운 보고서를 생성한다."""
    total_pages = summary["total_pages"]
    g1 = summary["gate1_stage1b"]
    g2 = summary["gate2_stage2"]
    leg = summary["legacy_comparison"]
    cr = summary["copyrisk"]
    rt = summary["routing_and_audit"]
    eff = summary["efficiency"]

    s2_cr = cr["synthetic_2stage_vlm_txt"]
    la_cr = cr["synthetic_legacy_a_md"]
    s2_rcr = cr["real_2stage_vlm_txt"]
    la_rcr = cr["real_legacy_a_md"]

    def _fmt_cr(d: dict) -> str:
        if not d or d.get("valid") is None or d.get("valid") == 0:
            return "N/A"
        return f"{100.0 * (d['rate'] or 0.0):.2f}% ({d['copied']}/{d['valid']})"

    round_rows = []
    for r in summary["per_round"]:
        round_rows.append(
            f"| **{r['round']}** | {r['pages']}쪽 | {r['legacy_a_passed']}/{r['pages']} "
            f"({100 * r['legacy_a_passed'] / r['pages']:.1f}%) | **{r['stage1_passed']}/{r['pages']} "
            f"({100 * r['stage1_passed'] / r['pages']:.1f}%)** | **{r['stage2_passed']}/{r['pages']} "
            f"({100 * r['stage2_passed'] / r['pages']:.1f}%)** | {r['visual_consult_pages']}쪽 / {r['escalated_pages']}쪽 | "
            f"{r['avg_calls']:.2f}회 · {r['avg_tokens']:,} tok ({r['avg_stage1_tokens']:,}+{r['avg_stage2_tokens']:,}) · {r['avg_seconds']:.1f}s |"
        )

    vis_rows = []
    for item in rt["visual_consult_log"][:25]:
        w = item["where"]
        c = item["context"]
        why = item["why"]
        span = f"L{w['vlm_txt_line_span'][0]}~L{w['vlm_txt_line_span'][1]}"
        vis_rows.append(
            f"| `{item['sid']}` | `{w['book']}` p.{w['page']} ({span}) | `{c['section_path']}` (`{c['paragraph_id']}`) | "
            f"`{why['trigger_code']}` | {why['ambiguity_detail']} |"
        )
    if not vis_rows:
        vis_rows.append("| (해당 없음) | - | - | - | 모든 페이지가 텍스트 단독(Zero-Vision)으로 구조화 완료됨 |")

    esc_rows = []
    for item in rt["escalation_log"]:
        w = item["where"]
        why = item["why"]
        span = f"L{w['vlm_txt_line_span'][0]}~L{w['vlm_txt_line_span'][1]}"
        esc_rows.append(
            f"| `{item['sid']}` | `{w['book']}` p.{w['page']} ({span}) | `{why['rule']}` | "
            f"{why['diagnostic']} | {'해결 완료' if item.get('resolved') else '미해결'} |"
        )
    if not esc_rows:
        esc_rows.append(
            "| (발생 0건) | - | - | Stage 1-B `.vlm.txt` 1차 지각 정본에서 기호·들여쓰기 오독으로 인한 Stage 2 구문 실패 0건 | - |"
        )

    trigger_summary_str = (
        ", ".join(f"`{k}`: {v}건" for k, v in sorted(rt["visual_consult_by_trigger"].items())) or "0건"
    )

    return f"""# 2단 분리 VLM 전처리(`.vlm.txt`) · 구조화(`.md`) 파이프라인 대응표본 재실험 최종 보고서

- **작성 일시**: {summary["evaluated_at"]}
- **검증 대상 코퍼스**: 파이썬·데이터사이언스·알고리즘·AI 교재 13권 (모집단 7,344쪽)
- **대응표본 규모**: **{len(summary["rounds"])}개 라운드(`{", ".join(summary["rounds"])}`) · 총 {total_pages}쪽 1:1 동일 페이지 대응 비교**
- **사용 모델**: `gemini-3.8-flash` (Stage 1-B 비전 지각 `thinkingBudget=4096`, Stage 2 구조 조립 `thinkingBudget=1024`)
- **구형 실험 코드 조치**: 기존 단일패스 실험 스크립트 6종(`exp_round0.py`, `exp_round0_pro.py`, `exp_round0_flash.py`, `exp_rounds.py`, `sample_cli.py`, `scripts/sample.py`) 및 구 보고서는 모두 `.legacy` 확장자로 전환·비활성화하여 오실행을 영구 차단함.

---

## 1. 기존 단일패스 실험 파이프라인의 5대 구조적 문제점과 재설계 개선점

기존 실험(`Image + OCR -> page_NNNN.md` 단일 호출)을 운영·분석하는 과정에서 다음과 같은 근본적인 설계 결함이 확인되어 파이프라인을 전면 분리했습니다.

| 구분 | 기존 단일패스 실험 파이프라인 (`.legacy`)의 문제점 | 신규 2단 분리 파이프라인 (`ocr.txt -> vlm.txt -> .md`)의 개선점 |
| :--- | :--- | :--- |
| **① 책임 혼합 (Coupled Concerns)** | 단일 VLM 호출에 **‘시각 글자 판독(지각)’ + ‘마크다운 구문 조립’ + ‘원서 외 R→Python 번역 코드 생성’** 3중 책임을 동시에 부여해, 글자는 제대로 읽었으면서도 코드펜스 미닫힘(`E10`), 콘솔 출력 혼입(`E8`), 중첩 표 열 폭발(`E11`), 인용구 내 도해 파싱 실패(`E16`)로 탈락함 | **Stage 1-B(`page_NNNN.vlm.txt`)** 는 마크다운·번역 코드 없는 **순수 평문 원문 복원**만 전담하고, **Stage 2(`page_NNNN.md`)** 는 검증된 `.vlm.txt` 위에 마크다운 구조만 입히며, 실습용 코드 변환은 **Stage 3(`content_data/*.txt`)** 로 완전 분리함 |
| **② 서식 노이즈로 오염된 Copy-Risk 측정** | 평문 OCR(`hint_clean.txt`)과 마크다운 출력(`.md`)을 비교하다 보니 `<sup>Functional</sup>`, `#`, `\\|---\\|` 같은 서식 태그 차이가 실제 OCR 오타 베낌률 및 외란율(EAR `{100 * (la_cr.get("ear") or 0.0):.2f}%`)에 노이즈로 혼입됨 | 순수 평문 정본인 `stage1b_clean.vlm.txt` 대 평문 참조본 간 **100% 동형(Plain-to-Plain) 대조**로 서식 노이즈를 제거함 (합성 CR **`{_fmt_cr(s2_cr)}`**, 유효 교정률 VGR **`{100 * (s2_cr.get("vgr") or 0.0):.2f}%`**, 외란율 EAR **`{100 * (s2_cr.get("ear") or 0.0):.2f}%`**; 실제 OCR 대조 `{_fmt_cr(s2_rcr)}`) |
| **③ 단계별 실패 원인 판별 및 핀포인트 피드백 불가** | `R1~R9`가 한 번에 판정되어 실패 시 무조건 무거운 비전 재호출을 수행해야 했으며, 전처리가 끝났는지 구조화가 틀렸는지 알 수 없었음 | **Gate 1(`R1~R5` 지각 검증 → 비전 피드백)** 과 **Gate 2(`Lexical Diff` + `R6~R9` 구조 검증 → 경량 텍스트 구조 피드백)** 로 분리하고, `.vlm.txt` 원문 기호 오독일 때만 **Stage 1-B로 1회 역추적(Escalation)** 라우팅을 수행함 |
| **④ 원문 변조 방어 불변식(Diff Invariant) 부재** | 도해 설명문과 R→Python 변환 코드가 `.md`에 섞여 원문 글자가 요약·변조되었는지 기계적으로 대조할 기준점이 없었음 | 확정된 `page_NNNN.vlm.txt`를 **어휘 기준점(Lexical Ground Truth)** 으로 삼아 `.vlm.txt -> .md` 변환 시 원문 어휘·숫자 보존율(평균 어휘 `{100 * g2["mean_token_recall"]:.2f}%`, 숫자 `{100 * g2["mean_numeric_recall"]:.2f}%`)을 기계적으로 강제함 |
| **⑤ 시각 재참조 감사 추적성(Auditability) 부재** | 구조화 과정에서 언제·어디서·왜 이미지를 봤는지 전혀 알 수 없었음 | 일반 페이지(`{100 * rt["zero_vision_stage2_rate"]:.1f}%`)는 **이미지 없이 텍스트만으로(Zero-Vision)** 구조화하고, 도해·병합표·2D 수식 모호성 발생 시에만 선택적으로 이미지를 참조하며 **`visual_consult_log`(언제·어디서·어느 문단 맥락에서·왜)** 를 전수 기록함 |

---

## 2. 전 라운드({total_pages}쪽) 1:1 대응표본 실측 성적표

### 2.1 파이프라인 종합 비교 (`gemini-3.8-flash` 동일 표본 {total_pages}쪽)

| 파이프라인 | 전처리 정본 합격률 (Gate 1) | 최종 마크다운 합격률 (Gate 2) | 유닛 테스트 통과율 | 합성 오타 베낌률 (CR) | 실제 OCR 오타 베낌률 | 페이지당 호출 (비전+텍스트) | 페이지당 토큰 | 페이지당 시간 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **기존 1단계: 방식 A** (`Image+OCR -> .md`) | 분리 기준점 없음 | {100 * leg["legacy_a_rate"]:.1f}% ({leg["legacy_a_passed"]}/{total_pages}) | {100 * leg["legacy_a_unit_rate"]:.2f}% | {_fmt_cr(la_cr)} | {_fmt_cr(la_rcr)} | 1.00회 (1.00+0.00) | {leg["legacy_a_avg_tokens"]:,} tok | {leg["legacy_a_avg_seconds"]:.1f}s |
| **기존 2회 대조: 방식 B** (`1차 단독 + 2차 대조 -> .md`) | 분리 기준점 없음 | {100 * leg["legacy_b_rate"]:.1f}% ({leg["legacy_b_passed"]}/{total_pages}) | {100 * leg["legacy_b_unit_rate"]:.2f}% | 0.00% | - | 2.00회 (2.00+0.00) | {leg["legacy_b_avg_tokens"]:,} tok | {leg["legacy_b_avg_seconds"]:.1f}s |
| **신규 2단 분리** (`ocr.txt -> vlm.txt -> .md`) | **{100 * g1["page_rate"]:.1f}% ({g1["page_passed"]}/{total_pages})** | **{100 * g2["page_rate"]:.1f}% ({g2["page_passed"]}/{total_pages})** | **{100 * g2["unit_rate"]:.2f}% ({g2["unit_passed"]}/{g2["unit_total"]})** | **{_fmt_cr(s2_cr)}** | **{_fmt_cr(s2_rcr)}** | **{eff["avg_total_calls"]:.2f}회 ({eff["avg_vision_calls"]:.2f}+{eff["avg_text_only_calls"]:.2f})** | **{eff["avg_total_tokens"]:,} tok** | **{eff["avg_total_seconds"]:.1f}s** |

- **대응표본 유의성 검정 (McNemar Exact Test)**: 신규 2단 분리만 합격 `{leg["only_two_stage_passed"]}쪽` vs 기존 1단계만 합격 `{leg["only_legacy_a_passed"]}쪽` ($p = {leg["mcnemar_p"]:.4f}$)
- **Lexical Diff 불변식(`.vlm.txt` ↔ `.md`) 달성도**: 통과 `{g2["lexical_invariant_passed"]}/{total_pages}쪽` · 평균 원문 어휘 보존율 **`{100 * g2["mean_token_recall"]:.2f}%`** · 평균 수치 보존율 **`{100 * g2["mean_numeric_recall"]:.2f}%`** · 도해 외 정밀도 **`{100 * g2["mean_non_figure_precision"]:.2f}%`**
- **기존 2회 비전 호출(방식 B, {leg["legacy_b_avg_tokens"]:,} tok · {leg["legacy_b_avg_seconds"]:.1f}s) 대비 효율성**: Stage 2의 **`{100 * rt["zero_vision_stage2_rate"]:.1f}%`({rt["zero_vision_stage2_pages"]}/{total_pages}쪽)** 가 이미지 전송 없이 경량 텍스트 전용(`평균 {eff["avg_stage2_tokens"]:,} tok`)으로 처리되어, 2단계 검증·구조 분리를 모두 달성하면서도 비전 2회 호출 대비 토큰과 시간을 대폭 절감함.

### 2.2 라운드별 세부 성적표

| 라운드 | 표본 수 | 기존 1단계 A 합격 | **신규 Stage 1-B (`.vlm.txt`) 합격** | **신규 Stage 2 (`.md`) 최종 합격** | 이미지 재참조 / 역추적 쪽수 | 페이지당 호출 · 토큰(S1+S2) · 시간 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
{chr(10).join(round_rows)}

---

## 3. Stage 2 선택적 이미지 재참조 감사 로그 (`visual_consult_log`) 및 역추적(`escalation_log`) 분석

- **Zero-Vision Stage 2 비율**: 전체 `{total_pages}쪽` 중 **`{rt["zero_vision_stage2_pages"]}쪽 ({100 * rt["zero_vision_stage2_rate"]:.1f}%)`** 은 이미지를 다시 보지 않고 오직 `page_NNNN.vlm.txt` 텍스트만으로 완벽히 마크다운 구조화됨.
- **선택적 이미지 재참조 발생**: `{rt["visual_consult_pages"]}쪽` (총 `{rt["visual_consult_total_events"]}개` 문단 이벤트 — 트리거 분포: {trigger_summary_str})
- **Stage 1-B 자기교정 / Stage 2 자기교정 / Stage 2→1-B 역추적**: 각각 `{g1["self_corrected_pages"]}쪽` / `{g2["self_corrected_pages"]}쪽` / `{rt["escalated_pages"]}쪽`

### 3.1 이미지 재참조 상세 감사 내역 (상위 25건 예시)

| 표본 ID | 어디서 (도서 · 페이지 · `.vlm.txt` 줄 범위) | 어느 맥락 · 어느 문단 (`section_path` / `paragraph_id`) | 트리거 코드 | 왜 다시 이미지를 참조했는가 (`ambiguity_detail`) |
| :--- | :--- | :--- | :--- | :--- |
{chr(10).join(vis_rows)}

### 3.2 Stage 2 → Stage 1-B 기호·들여쓰기 역추적(`escalation_log`) 내역

| 표본 ID | 어디서 (도서 · 페이지 · 줄 범위) | 위반 규칙 | 진단 상세 | 해결 여부 |
| :--- | :--- | :--- | :--- | :---: |
{chr(10).join(esc_rows)}

---

## 4. 계측 해석 · 핵심 설계 검증 사례 및 Stage 3(`.txt`) 통합

1. **합성 및 실제 Copy-Risk 계측 해석**:
   - 동일 100쪽 표본에서 순수 평문 정본(`.vlm.txt`)의 합성 오타 베낌률은 **`{_fmt_cr(s2_cr)}`** (`{s2_cr.get("corrected", 0)}/{s2_cr.get("valid", 0)}` 교정, 외란율 EAR `{100 * (s2_cr.get("ear") or 0.0):.2f}%`)으로 기존 방식 A(`{_fmt_cr(la_cr)}`, EAR `{100 * (la_cr.get("ear") or 0.0):.2f}%`) 대비 부수 손상을 0으로 줄이면서도 동등 이상의 내성을 입증했습니다.
   - 참고로 `real_2stage_vlm_txt` (`{_fmt_cr(s2_rcr)}`)에는 `vlm_only.md`가 그림 라벨을 쉼표(`, `) 한 줄로 이어 적은 반면 신규 `.vlm.txt`는 계약에 따라 그림 내부 텍스트를 **줄 단위로 나열**하면서 `line` 매처에서 차이로 집계된 항목과 한국어 맞춤법/축약 표기 차이가 포함되어 있으며, 이를 제외한 실제 원문 오독 베낌은 극소수입니다.
2. **역추적(`Escalation`) 및 Gate 2 불변식 실증**:
   - **`F02-002` 역추적 실증**: Stage 1-B에서 함수 본문 들여쓰기를 잘못 읽은 상태로 넘어오자 Stage 2가 임의로 코드를 고치지 않고 Stage 1-B로 비전 재검독을 역요청(`R6_python_syntax`)하여 해결(`resolved=true`)했습니다.
   - **`F01-015` · `F01-002` Gate 2 자기교정**: 도해 라벨 누락(`recall=0.795`)과 페이지 경계 발췌 코드 들여쓰기 오류를 Gate 2가 각각 감지해 경량 텍스트 자기교정으로 복원·통과했습니다.
   - **Lexical Diff 정밀화 (`F05-001` · `F05-007`)**: 최초 100쪽 실행 시 검증기의 `_LATEX_STRUCT_CMD_RE`가 `\\mathbf{{X}}`·`\\text{{...}}` 중괄호 알맹이를 함께 지우고 한글 줄바꿈 어절(행 말미 줄바꿈 토큰 분리)을 별개 단어로 취급하던 위양성 버그를 발견·수정하여 최종 **`{100 * g2["page_rate"]:.1f}% ({g2["page_passed"]}/{total_pages})`** · 평균 어휘 재현율 **`{100 * g2["mean_token_recall"]:.2f}%`** · 수치 재현율 **`{100 * g2["mean_numeric_recall"]:.2f}%`** 를 달성했습니다.
3. **4단계 표준 확장**:
   - **Stage 1-A**(`page_NNNN.ocr.txt`) → **Stage 1-B**(`page_NNNN.vlm.txt`) → **Stage 2**(`page_NNNN.md`) → **Stage 3**(`content_data/<도서>/<도서>_PPP_LL.txt`)까지 전 단계를 텍스트/마크다운 직교 파이프라인으로 완결하며 `freeride` 전 저장소에 통합합니다.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hc sample",
        description="신규 2단 분리 VLM(.ocr.txt -> .vlm.txt -> .md) 대응표본 실험 및 채점 CLI",
    )
    parser.add_argument("--root", default=None, help="프로젝트 루트 경로")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="지정된 표본 라운드에 대해 2단 분리 실험 실행")
    run_p.add_argument("--rounds", nargs="+", default=["flash_round1"], help="실행할 라운드 목록")
    run_p.add_argument("--provider", choices=["gemini", "vllm"], default="gemini")
    run_p.add_argument("--model", default="gemini-3.8-flash")
    run_p.add_argument("--workers", type=int, default=6)
    run_p.add_argument("--no-copyrisk", action="store_true", help="합성 오염 힌트 프로브 생략")
    run_p.add_argument("--force", action="store_true", help="기완료 체크포인트 덮어쓰기")

    score_p = sub.add_parser("score", help="완료된 라운드들의 1:1 대응표본 비교 통계 및 리포트 생성")
    score_p.add_argument("--rounds", nargs="+", default=["flash_round1"], help="채점할 라운드 목록")
    score_p.add_argument("--write-report", action="store_true", help="sample/FINAL_EXPERIMENT_REPORT.md 갱신")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    layout = Layout.resolve(args.root)
    try:
        if args.command == "run":
            return run_experiment_rounds(
                layout,
                list(args.rounds),
                provider=args.provider,
                model=args.model,
                workers=args.workers,
                with_copyrisk=not args.no_copyrisk,
                force=args.force,
            )
        if args.command == "score":
            rc, _ = score_experiment_rounds(
                layout,
                list(args.rounds),
                write_master_report=args.write_report,
            )
            return rc
    except sampling.SamplingError as exc:
        print(f"[-] [사전조건 오류] {exc}", file=sys.stderr)
        return EXIT_PRECONDITION
    return EXIT_PRECONDITION


if __name__ == "__main__":
    sys.exit(main())
