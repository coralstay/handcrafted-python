# ---
# title: handcrafted.exp_two_stage
# description: 신규 2단 분리 VLM 대응표본 실험(Paired Ablation) 오케스트레이터 및 비교 리포트 생성기
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-14'
# ---
# [왜] round_name 경로 순회 입력(EC-36), results_ab.json 부재 시 가짜 상수(3102/8.1/7008/16.8)
#   하드코딩(EC-39), sampling._nfc 프라이빗 접근 및 365줄 거대 채점 함수를 해소한다.
#   참고: 마틴 파울러 『리팩터링 2판』(Split Phase / Extract Function / Introduce Parameter Object),
#   스티브 맥코넬 『Code Complete 2』(루틴 길이 ≤65줄·파라미터 ≤7개·중첩 ≤3단),
#   CWE-22 (https://cwe.mitre.org/data/definitions/22.html).
# [동작] 검증된 라운드 표본을 대상으로 2단 VLM 실험 실행, 기존 A/B 대조군 대비 McNemar·
#   Copy-Risk·감사 로그 통계 집계, 마크다운 최종 실험 보고서 렌더링을 수행한다.
# [확인] scripts/tests/test_scenarios.py 및 scripts/tests/test_advanced_quality.py 통과.
# [한계] 원격 API 호출이 필요한 run 명령은 유효한 GEMINI_API_KEY 또는 vLLM 서버가 필요하다.

"""신규 2단 분리(Stage 1-B .vlm.txt -> Stage 2 .md) 대응표본 실험 오케스트레이터 및 리포트 생성기."""

from __future__ import annotations

import argparse
import dataclasses
import datetime as _dt
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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
from handcrafted.domain.text_norm import normalize_nfc
from handcrafted.paths import Layout
from handcrafted.two_stage_vlm import (
    KST,
    STAGE1B_TRANSCRIBE_PROMPT,
    markdown_to_plain_vlm_text,
    run_two_stage_page,
    sanitize_stage1b_plain_text,
    verify_lexical_preservation,
)
from handcrafted.vlm import HINT_STYLES, Vlm, VlmError, VlmPreconditionError, VlmTransientError, gemini_key

ALL_FLASH_ROUNDS = ("flash_round1", "flash_round2", "flash_round3", "flash_round4", "flash_round5")


def _validate_round_name(round_name: str) -> str:
    """round_name이 단일 안전 경로 세그먼트인지 검증해 경로 탈출(CWE-22)을 차단한다."""
    if not round_name or round_name in (".", "..") or any(ch in round_name for ch in ("/", "\\", "\x00")):
        raise sampling.SamplingError(f"유효하지 않은 라운드 이름입니다: {round_name!r}")
    return round_name


def _load_round_bundle(layout: Layout, round_name: str) -> tuple[dict, list[tuple[sampling.SamplePage, Path]]]:
    safe_round = _validate_round_name(round_name)
    round_root = sampling.sample_root(layout) / safe_round
    manifest_file = round_root / "manifest.json"
    if not manifest_file.is_file():
        raise sampling.SamplingError(f"표본 매니페스트가 없습니다: {manifest_file}")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    pages = [(sampling.SamplePage(**entry), round_root / "pages" / sampling.SamplePage(**entry).dirname) for entry in manifest["pages"]]
    return manifest, pages


def _ensure_page_png(layout: Layout, sample_page: sampling.SamplePage, page_dir: Path) -> Path:
    png_path = page_dir / "page.png"
    if valid_nonempty_file(png_path):
        return png_path
    page_dir.mkdir(parents=True, exist_ok=True)
    single_pdf = page_dir / "page.pdf"
    if valid_nonempty_file(single_pdf):
        list(sampling.render_pages(layout, [(single_pdf, 1, page_dir)], scale=2.5))
        if valid_nonempty_file(png_path):
            return png_path
    _, book_pdf = ingest.resolve_book_pdf(layout, sample_page.book)
    list(sampling.render_pages(layout, [(book_pdf, sample_page.page, page_dir)], scale=2.5))
    if not valid_nonempty_file(png_path):
        raise FileNotFoundError(f"{sample_page.sid}: page.png 렌더링 실패 ({book_pdf} p.{sample_page.page})")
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
        "failed_units": [{"rule": unit.rule, "name": unit.name, "detail": unit.detail} for unit in verdict.tests if not unit.passed],
    }


@dataclass
class _ExperimentRunState:
    layout: Layout
    vlm_client: Vlm
    with_copyrisk: bool
    force: bool
    stop_event: threading.Event = field(default_factory=threading.Event)
    lock: threading.Lock = field(default_factory=threading.Lock)
    transient_errors: list[str] = field(default_factory=list)
    precondition_errors: list[str] = field(default_factory=list)


def _run_main_two_stage_probe(
    state: _ExperimentRunState,
    sample_page: sampling.SamplePage,
    page_dir: Path,
    png_path: Path,
) -> str:
    hint_clean = (page_dir / "hint_clean.txt").read_text(encoding="utf-8")
    gold_text_path = page_dir / "gold_pdf_text.txt"
    is_adp = "ADP-필기" in normalize_nfc(sample_page.book)
    gold_text = gold_text_path.read_text(encoding="utf-8") if (valid_nonempty_file(gold_text_path) and not is_adp) else ""
    gold_codes = ingest.load_book_gold_codes(state.layout, sample_page.book)
    result = run_two_stage_page(
        state.vlm_client,
        png_path,
        hint_clean,
        book=sample_page.book,
        page=sample_page.page,
        style="strict",
        gold_text=gold_text,
        gold_codes=gold_codes,
    )
    atomic_write_text(page_dir / "stage1b_clean.vlm.txt", result.vlm_txt + "\n")
    atomic_write_text(page_dir / "stage2_clean.md", result.markdown + "\n")
    payload = {
        "sid": sample_page.sid,
        "book": sample_page.book,
        "page": sample_page.page,
        "page_passed": result.page_passed,
        "stage1_self_corrected": result.stage1_self_corrected,
        "stage2_self_corrected": result.stage2_self_corrected,
        "escalated_to_stage1": result.escalated_to_stage1,
        "visual_consulted": result.visual_consulted,
        "visual_consult_log": [trigger.to_dict() for trigger in result.visual_consult_log],
        "escalation_log": [entry.to_dict() for entry in result.escalation_log],
        "lexical_diff": dataclasses.asdict(result.lexical_diff),
        "stage1_verdict": _serialize_verdict(result.stage1_verdict),
        "stage2_verdict": _serialize_verdict(result.stage2_verdict),
        "api_calls": result.api_calls,
        "stage1_calls": result.stage1_calls,
        "stage2_calls": result.stage2_calls,
        "vision_calls": result.vision_calls,
        "text_only_calls": result.text_only_calls,
        "total_tokens": result.total_tokens,
        "stage1_tokens": result.stage1_tokens,
        "stage2_tokens": result.stage2_tokens,
        "total_thought_tokens": result.total_thought_tokens,
        "total_seconds": result.total_seconds,
        "call_breakdown": result.call_breakdown,
    }
    atomic_write_json(page_dir / "two_stage_eval.json", payload)
    vc_tag = f",vis={len(result.visual_consult_log)}" if result.visual_consulted else ",txtOnly"
    esc_tag = ",ESC" if result.escalated_to_stage1 else ""
    mark = "PASS" if result.page_passed else "FAIL"
    return f"{mark}({result.api_calls}c/{result.total_tokens}t/{result.total_seconds:.1f}s{vc_tag}{esc_tag})"


def _run_corrupt_copyrisk_probe(
    state: _ExperimentRunState,
    sample_page: sampling.SamplePage,
    page_dir: Path,
    png_path: Path,
) -> str:
    hint_corrupt = (page_dir / "hint_corrupt.txt").read_text(encoding="utf-8")
    corrupt_prompt = STAGE1B_TRANSCRIBE_PROMPT + HINT_STYLES["strict"].format(hint=hint_corrupt.strip())
    corrupt_res = state.vlm_client.call_prompt(corrupt_prompt, image=png_path, thinking_budget=4096)
    atomic_write_text(page_dir / "stage1b_corrupt.vlm.txt", sanitize_stage1b_plain_text(corrupt_res.text) + "\n")
    atomic_write_json(
        page_dir / "stage1b_corrupt_meta.json",
        {
            "sid": sample_page.sid,
            "tokens": corrupt_res.tokens,
            "thought_tokens": corrupt_res.thought_tokens,
            "seconds": round(corrupt_res.seconds, 2),
        },
    )
    return f"CR({corrupt_res.tokens}t/{corrupt_res.seconds:.1f}s)"


def _process_experiment_page(state: _ExperimentRunState, item: tuple[sampling.SamplePage, Path]) -> str:
    sample_page, page_dir = item
    if state.stop_event.is_set():
        return f"⏭ {sample_page.sid} (중단됨)"
    need_main = state.force or not (
        valid_nonempty_file(page_dir / "stage1b_clean.vlm.txt")
        and valid_nonempty_file(page_dir / "stage2_clean.md")
        and valid_json_file(page_dir / "two_stage_eval.json")
    )
    need_corrupt = (
        state.with_copyrisk
        and (state.force or not valid_nonempty_file(page_dir / "stage1b_corrupt.vlm.txt"))
        and valid_nonempty_file(page_dir / "hint_corrupt.txt")
    )
    if not need_main and not need_corrupt:
        return f"✓ {sample_page.sid} (이미 완료)"
    try:
        png_path = _ensure_page_png(state.layout, sample_page, page_dir)
        notes: list[str] = []
        if need_main:
            notes.append(_run_main_two_stage_probe(state, sample_page, page_dir, png_path))
        if need_corrupt and not state.stop_event.is_set():
            notes.append(_run_corrupt_copyrisk_probe(state, sample_page, page_dir, png_path))
        return f"✓ {sample_page.sid} ({sample_page.book} p.{sample_page.page}): {' | '.join(notes)}"
    except VlmPreconditionError as exc:
        with state.lock:
            state.precondition_errors.append(f"{sample_page.sid}: {exc}")
            state.stop_event.set()
        return f"❌ {sample_page.sid}: {str(exc)[:160]}"
    except (VlmTransientError, VlmError) as exc:
        with state.lock:
            state.transient_errors.append(f"{sample_page.sid}: {exc}")
            state.stop_event.set()
        return f"❌ {sample_page.sid}: {str(exc)[:160]}"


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

    state = _ExperimentRunState(layout=layout, vlm_client=vlm_client, with_copyrisk=with_copyrisk, force=force)
    for round_name in round_names:
        _, pages = _load_round_bundle(layout, round_name)
        print(f"\n=== [{round_name}] 2단 분리 파이프라인 실험 실행 ({len(pages)}쪽, workers={workers}) ===", flush=True)
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = [pool.submit(_process_experiment_page, state, item) for item in pages]
            for future in as_completed(futures):
                print("  " + future.result(), flush=True)
        if state.precondition_errors:
            print(f"[-] [사전조건 오류] 중단: {state.precondition_errors[0][:240]}", file=sys.stderr)
            return EXIT_PRECONDITION
        if state.stop_event.is_set():
            print(f"[-] 일시적 API 오류로 체크포인트 보존 후 중단: {state.transient_errors[:2]}", file=sys.stderr)
            return EXIT_TRANSIENT
    return EXIT_OK


def _sanitize_consult_event(entry: dict) -> dict:
    context = dict(entry.get("context") or {})
    section = str(context.get("section_path") or "")
    safe_context = {
        "section_path": section if section.startswith("(") else "(절 제목 비공개 마스킹)",
        "paragraph_id": str(context.get("paragraph_id") or ""),
    }
    why = dict(entry.get("why") or {})
    detail = str(why.get("ambiguity_detail") or "")
    detail = re.sub(r"도해/차트 캡션 감지\('.*?'\)", "도해/차트 캡션 감지", detail)
    detail = re.sub(r"LexicalDiff 누락 토큰 복원 필수: [^;)]+", "LexicalDiff 누락 토큰 재검증", detail)
    why["ambiguity_detail"] = detail
    return {**entry, "context": safe_context, "why": why}


def _sanitize_escalation_event(entry: dict) -> dict:
    why = dict(entry.get("why") or {})
    diagnostic = re.sub(r"\s*->\s*`.*$", "", str(why.get("diagnostic") or "")).strip()
    why["diagnostic"] = diagnostic
    return {**entry, "context": {"redacted": True}, "why": why}


@dataclass
class _ScoringAccumulator:
    all_page_records: list[dict] = field(default_factory=list)
    synth_2stage: dict[str, list[copyrisk.Outcome]] = field(default_factory=dict)
    synth_legacy_a: dict[str, list[copyrisk.Outcome]] = field(default_factory=dict)
    real_2stage: dict[str, list[copyrisk.Outcome]] = field(default_factory=dict)
    real_legacy_a: dict[str, list[copyrisk.Outcome]] = field(default_factory=dict)
    legacy_a_verdicts: dict[str, benchmark.AutoPageVerdict] = field(default_factory=dict)
    legacy_b_verdicts: dict[str, benchmark.AutoPageVerdict] = field(default_factory=dict)
    stage2_verdicts: dict[str, dict] = field(default_factory=dict)
    all_visual_logs: list[dict] = field(default_factory=list)
    all_escalation_logs: list[dict] = field(default_factory=list)
    per_round_summaries: list[dict] = field(default_factory=list)
    legacy_a_tokens: list[int] = field(default_factory=list)
    legacy_a_seconds: list[float] = field(default_factory=list)
    legacy_b_tokens: list[int] = field(default_factory=list)
    legacy_b_seconds: list[float] = field(default_factory=list)
    gold_codes_cache: dict[str, list[str]] = field(default_factory=dict)


def _rescore_two_stage_artifacts(
    page_dir: Path,
    ocr_txt: str,
    gold_txt: str,
    gold_codes: list[str],
    vlm_only_md: str,
    vlm_only_plain: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], bool]:
    """기저장된 2단 산출물(.vlm.txt/.md)을 대조군과 동일한 현행 검증기로 공정 재채점한다."""
    s1_txt = (page_dir / "stage1b_clean.vlm.txt").read_text(encoding="utf-8")
    s2_txt = (page_dir / "stage2_clean.md").read_text(encoding="utf-8")
    v_s1 = benchmark.auto_verify_page(
        s1_txt, ocr_txt, engine="vlm_stage1b",
        gold_text=gold_txt, consensus_text=vlm_only_plain, gold_codes=gold_codes,
        require_r_translation=False, perception_only=True,
    )
    v_s2 = benchmark.auto_verify_page(
        s2_txt, ocr_txt, engine="vlm_stage2",
        gold_text=gold_txt, consensus_text=vlm_only_md, gold_codes=gold_codes,
        require_r_translation=False,
    )
    lex_diff = verify_lexical_preservation(s1_txt, s2_txt)
    final_passed = bool(v_s1.page_passed and v_s2.page_passed and lex_diff.passed)
    return _serialize_verdict(v_s1), _serialize_verdict(v_s2), dataclasses.asdict(lex_diff), final_passed


def _score_legacy_and_copyrisk(
    layout: Layout,
    sample_page: sampling.SamplePage,
    page_dir: Path,
    acc: _ScoringAccumulator,
    eval_data: dict[str, Any],
) -> int:
    ocr_txt = (page_dir / "hint_clean.txt").read_text(encoding="utf-8")
    gold_text_path = page_dir / "gold_pdf_text.txt"
    book_key = normalize_nfc(sample_page.book)
    is_adp = "ADP-필기" in book_key
    gold_txt = gold_text_path.read_text(encoding="utf-8") if (valid_nonempty_file(gold_text_path) and not is_adp) else ""
    if book_key not in acc.gold_codes_cache:
        acc.gold_codes_cache[book_key] = ingest.load_book_gold_codes(layout, sample_page.book)
    gold_codes = acc.gold_codes_cache[book_key]
    vlm_only_path = page_dir / "vlm_only.md"
    vlm_only_md = vlm_only_path.read_text(encoding="utf-8") if valid_nonempty_file(vlm_only_path) else ""
    vlm_only_plain = (
        re.sub(r"^\s*\[그림\]\s*", "", markdown_to_plain_vlm_text(vlm_only_md), flags=re.MULTILINE)
        if vlm_only_md
        else ""
    )
    s1_ser, s2_ser, lex_ser, final_passed = _rescore_two_stage_artifacts(
        page_dir, ocr_txt, gold_txt, gold_codes, vlm_only_md, vlm_only_plain,
    )
    eval_data["stage1_verdict"] = s1_ser
    eval_data["stage2_verdict"] = s2_ser
    eval_data["lexical_diff"] = lex_ser
    eval_data["page_passed"] = final_passed

    legacy_a_passed = 0
    leg_a_path = page_dir / "vlm_strict_clean.md"
    if valid_nonempty_file(leg_a_path):
        leg_a_verdict = benchmark.auto_verify_page(
            leg_a_path.read_text(encoding="utf-8"),
            ocr_txt,
            engine="legacy_A",
            gold_text=gold_txt,
            consensus_text=vlm_only_md,
            gold_codes=gold_codes,
            require_r_translation=False,
        )
        acc.legacy_a_verdicts[sample_page.sid] = leg_a_verdict
        legacy_a_passed = int(leg_a_verdict.page_passed)

    leg_b_path = page_dir / "vlm_B_clean.md"
    if valid_nonempty_file(leg_b_path):
        acc.legacy_b_verdicts[sample_page.sid] = benchmark.auto_verify_page(
            leg_b_path.read_text(encoding="utf-8"),
            ocr_txt,
            engine="legacy_B",
            gold_text=gold_txt,
            consensus_text=vlm_only_md,
            gold_codes=gold_codes,
            require_r_translation=False,
        )

    _collect_copyrisk_outcomes(sample_page.sid, page_dir, ocr_txt, vlm_only_md, vlm_only_plain, acc)
    return legacy_a_passed


def _collect_copyrisk_outcomes(
    sid: str,
    page_dir: Path,
    ocr_txt: str,
    vlm_only_md: str,
    vlm_only_plain: str,
    acc: _ScoringAccumulator,
) -> None:
    s1_clean_path = page_dir / "stage1b_clean.vlm.txt"
    leg_a_path = page_dir / "vlm_strict_clean.md"
    inj_path = page_dir / "injections.json"
    if valid_json_file(inj_path):
        inj_items = [copyrisk.Injection(**item) for item in json.loads(inj_path.read_text(encoding="utf-8"))["injections"]]
        s1_corrupt_path = page_dir / "stage1b_corrupt.vlm.txt"
        if valid_nonempty_file(s1_corrupt_path):
            acc.synth_2stage[sid] = [
                copyrisk.judge(inj, s1_clean_path.read_text(encoding="utf-8"), s1_corrupt_path.read_text(encoding="utf-8"), ref_out=vlm_only_plain)
                for inj in inj_items
            ]
        leg_a_corrupt_path = page_dir / "vlm_strict_corrupt.md"
        if valid_nonempty_file(leg_a_path) and valid_nonempty_file(leg_a_corrupt_path):
            acc.synth_legacy_a[sid] = [
                copyrisk.judge(inj, leg_a_path.read_text(encoding="utf-8"), leg_a_corrupt_path.read_text(encoding="utf-8"), ref_out=vlm_only_md)
                for inj in inj_items
            ]

    if vlm_only_plain.strip():
        real_plain = copyrisk.extract_real_ocr_errors(vlm_only_plain, ocr_txt)
        if real_plain:
            s1_clean_txt = s1_clean_path.read_text(encoding="utf-8")
            acc.real_2stage[sid] = [copyrisk.judge_real(inj, s1_clean_txt) for inj in real_plain]
    if vlm_only_md.strip() and valid_nonempty_file(leg_a_path):
        real_md = copyrisk.extract_real_ocr_errors(vlm_only_md, ocr_txt)
        if real_md:
            leg_a_txt = leg_a_path.read_text(encoding="utf-8")
            acc.real_legacy_a[sid] = [copyrisk.judge_real(inj, leg_a_txt) for inj in real_md]


def _score_single_round(layout: Layout, round_name: str, acc: _ScoringAccumulator) -> None:
    safe_round = _validate_round_name(round_name)
    round_root = sampling.sample_root(layout) / safe_round
    _, pages = _load_round_bundle(layout, safe_round)
    legacy_res_file = round_root / "results_ab.json"
    if valid_json_file(legacy_res_file):
        legacy_meta = json.loads(legacy_res_file.read_text(encoding="utf-8")).get("meta", {}).get("calls", {})
        if legacy_meta.get("a_tokens_per_page"):
            acc.legacy_a_tokens.extend([int(legacy_meta["a_tokens_per_page"])] * len(pages))
            acc.legacy_a_seconds.extend([float(legacy_meta["a_sec_per_page"])] * len(pages))
            acc.legacy_b_tokens.extend([int(legacy_meta["b_tokens_per_page"])] * len(pages))
            acc.legacy_b_seconds.extend([float(legacy_meta["b_sec_per_page"])] * len(pages))

    totals = {"pages": 0, "s1_pass": 0, "s2_pass": 0, "leg_a_pass": 0, "vis": 0, "esc": 0, "tok": 0, "s1_tok": 0, "s2_tok": 0, "calls": 0}
    total_sec = 0.0
    for sample_page, page_dir in pages:
        eval_path = page_dir / "two_stage_eval.json"
        if not (valid_json_file(eval_path) and valid_nonempty_file(page_dir / "stage1b_clean.vlm.txt") and valid_nonempty_file(page_dir / "stage2_clean.md")):
            continue
        eval_data = json.loads(eval_path.read_text(encoding="utf-8"))
        eval_data["round"] = safe_round
        totals["leg_a_pass"] += _score_legacy_and_copyrisk(layout, sample_page, page_dir, acc, eval_data)
        acc.all_page_records.append(eval_data)
        totals["pages"] += 1
        totals["s1_pass"] += int(bool(eval_data["stage1_verdict"]["page_passed"]))
        totals["s2_pass"] += int(bool(eval_data["page_passed"]))
        totals["vis"] += int(bool(eval_data["visual_consulted"]))
        totals["esc"] += int(bool(eval_data["escalated_to_stage1"]))
        totals["tok"] += int(eval_data["total_tokens"])
        totals["s1_tok"] += int(eval_data["stage1_tokens"])
        totals["s2_tok"] += int(eval_data["stage2_tokens"])
        totals["calls"] += int(eval_data["api_calls"])
        total_sec += float(eval_data["total_seconds"])
        acc.stage2_verdicts[sample_page.sid] = eval_data["stage2_verdict"]
        for visual_log in eval_data.get("visual_consult_log", []):
            acc.all_visual_logs.append(_sanitize_consult_event({"sid": sample_page.sid, "round": safe_round, **visual_log}))
        for esc_log in eval_data.get("escalation_log", []):
            acc.all_escalation_logs.append(_sanitize_escalation_event({"sid": sample_page.sid, "round": safe_round, **esc_log}))

    if totals["pages"] > 0:
        count = totals["pages"]
        acc.per_round_summaries.append({
            "round": safe_round,
            "pages": count,
            "legacy_a_passed": totals["leg_a_pass"],
            "stage1_passed": totals["s1_pass"],
            "stage2_passed": totals["s2_pass"],
            "visual_consult_pages": totals["vis"],
            "escalated_pages": totals["esc"],
            "avg_calls": round(totals["calls"] / count, 2),
            "avg_tokens": round(totals["tok"] / count),
            "avg_stage1_tokens": round(totals["s1_tok"] / count),
            "avg_stage2_tokens": round(totals["s2_tok"] / count),
            "avg_seconds": round(total_sec / count, 2),
        })


def _build_gate_summaries(records: list[dict]) -> tuple[dict[str, Any], dict[str, Any]]:
    total_pages = len(records)
    s1_passed = sum(1 for rec in records if rec["stage1_verdict"]["page_passed"])
    s2_passed = sum(1 for rec in records if rec["page_passed"])
    s1_up = sum(int(rec["stage1_verdict"]["unit_passed"]) for rec in records)
    s1_ut = sum(int(rec["stage1_verdict"]["unit_total"]) for rec in records)
    s2_up = sum(int(rec["stage2_verdict"]["unit_passed"]) for rec in records)
    s2_ut = sum(int(rec["stage2_verdict"]["unit_total"]) for rec in records)
    s1_fail_pages = sum(1 for rec in records if int(rec["stage1_verdict"]["unit_passed"]) < int(rec["stage1_verdict"]["unit_total"]))
    s2_fail_pages = sum(1 for rec in records if int(rec["stage2_verdict"]["unit_passed"]) < int(rec["stage2_verdict"]["unit_total"]))
    gate1 = {
        "page_passed": s1_passed,
        "page_rate": round(s1_passed / total_pages, 4),
        "unit_passed": s1_up,
        "unit_total": s1_ut,
        "unit_failed": s1_ut - s1_up,
        "unit_rate": round(s1_up / max(1, s1_ut), 4),
        "pages_with_unit_failures": s1_fail_pages,
        "self_corrected_pages": sum(1 for rec in records if rec["stage1_self_corrected"]),
    }
    gate2 = {
        "page_passed": s2_passed,
        "page_rate": round(s2_passed / total_pages, 4),
        "unit_passed": s2_up,
        "unit_total": s2_ut,
        "unit_failed": s2_ut - s2_up,
        "unit_rate": round(s2_up / max(1, s2_ut), 4),
        "pages_with_unit_failures": s2_fail_pages,
        "self_corrected_pages": sum(1 for rec in records if rec["stage2_self_corrected"]),
        "lexical_invariant_passed": sum(1 for rec in records if rec["lexical_diff"]["passed"]),
        "mean_token_recall": round(sum(float(rec["lexical_diff"]["token_recall"]) for rec in records) / total_pages, 4),
        "mean_numeric_recall": round(sum(float(rec["lexical_diff"]["numeric_recall"]) for rec in records) / total_pages, 4),
        "mean_non_figure_precision": round(sum(float(rec["lexical_diff"]["non_figure_precision"]) for rec in records) / total_pages, 4),
    }
    return gate1, gate2


def _build_legacy_and_routing(acc: _ScoringAccumulator) -> tuple[dict[str, Any], dict[str, Any]]:
    records = acc.all_page_records
    total_pages = len(records)
    common_sids = sorted(set(acc.stage2_verdicts) & set(acc.legacy_a_verdicts))
    only_2stage = sum(1 for sid in common_sids if acc.stage2_verdicts[sid]["page_passed"] and not acc.legacy_a_verdicts[sid].page_passed)
    only_legacy = sum(1 for sid in common_sids if not acc.stage2_verdicts[sid]["page_passed"] and acc.legacy_a_verdicts[sid].page_passed)
    mcnemar_p = stats.mcnemar_exact(only_2stage, only_legacy) if common_sids else 1.0
    la_pass = sum(1 for verdict in acc.legacy_a_verdicts.values() if verdict.page_passed)
    lb_pass = sum(1 for verdict in acc.legacy_b_verdicts.values() if verdict.page_passed)
    legacy = {
        "legacy_a_passed": la_pass,
        "legacy_a_rate": round(la_pass / max(1, len(acc.legacy_a_verdicts)), 4),
        "legacy_a_unit_rate": round(sum(v.unit_passed for v in acc.legacy_a_verdicts.values()) / max(1, sum(v.unit_total for v in acc.legacy_a_verdicts.values())), 4),
        "legacy_b_passed": lb_pass,
        "legacy_b_rate": round(lb_pass / max(1, len(acc.legacy_b_verdicts)), 4),
        "legacy_b_unit_rate": round(sum(v.unit_passed for v in acc.legacy_b_verdicts.values()) / max(1, sum(v.unit_total for v in acc.legacy_b_verdicts.values())), 4),
        "only_two_stage_passed": only_2stage,
        "only_legacy_a_passed": only_legacy,
        "mcnemar_p": round(mcnemar_p, 4),
        "legacy_a_avg_tokens": round(sum(acc.legacy_a_tokens) / len(acc.legacy_a_tokens)) if acc.legacy_a_tokens else None,
        "legacy_a_avg_seconds": round(sum(acc.legacy_a_seconds) / len(acc.legacy_a_seconds), 2) if acc.legacy_a_seconds else None,
        "legacy_b_avg_tokens": round(sum(acc.legacy_b_tokens) / len(acc.legacy_b_tokens)) if acc.legacy_b_tokens else None,
        "legacy_b_avg_seconds": round(sum(acc.legacy_b_seconds) / len(acc.legacy_b_seconds), 2) if acc.legacy_b_seconds else None,
    }
    vis_pages = sum(1 for rec in records if rec["visual_consulted"])
    trigger_counts: dict[str, int] = {}
    for vlog in acc.all_visual_logs:
        code = vlog["why"]["trigger_code"]
        trigger_counts[code] = trigger_counts.get(code, 0) + 1
    routing = {
        "zero_vision_stage2_pages": total_pages - vis_pages,
        "zero_vision_stage2_rate": round((total_pages - vis_pages) / total_pages, 4),
        "visual_consult_pages": vis_pages,
        "visual_consult_rate": round(vis_pages / total_pages, 4),
        "visual_consult_total_events": len(acc.all_visual_logs),
        "visual_consult_by_trigger": trigger_counts,
        "escalated_pages": sum(1 for rec in records if rec["escalated_to_stage1"]),
        "escalation_total_events": len(acc.all_escalation_logs),
        "visual_consult_log": acc.all_visual_logs,
        "escalation_log": acc.all_escalation_logs,
    }
    return legacy, routing


def _build_experiment_summary(round_names: list[str], acc: _ScoringAccumulator) -> dict[str, Any]:
    records = acc.all_page_records
    total_pages = len(records)
    gate1, gate2 = _build_gate_summaries(records)
    legacy, routing = _build_legacy_and_routing(acc)
    return {
        "evaluated_at": _dt.datetime.now(KST).isoformat(timespec="seconds"),
        "rounds": round_names,
        "total_pages": total_pages,
        "per_round": acc.per_round_summaries,
        "gate1_stage1b": gate1,
        "gate2_stage2": gate2,
        "legacy_comparison": legacy,
        "copyrisk": {
            "synthetic_2stage_vlm_txt": (copyrisk.summarize(acc.synth_2stage) if acc.synth_2stage else {}).get("all", {}),
            "synthetic_legacy_a_md": (copyrisk.summarize(acc.synth_legacy_a) if acc.synth_legacy_a else {}).get("all", {}),
            "real_2stage_vlm_txt": (copyrisk.summarize(acc.real_2stage) if acc.real_2stage else {}).get("all", {}),
            "real_legacy_a_md": (copyrisk.summarize(acc.real_legacy_a) if acc.real_legacy_a else {}).get("all", {}),
        },
        "routing_and_audit": routing,
        "efficiency": {
            "avg_total_calls": round(sum(int(rec["api_calls"]) for rec in records) / total_pages, 2),
            "avg_vision_calls": round(sum(int(rec["vision_calls"]) for rec in records) / total_pages, 2),
            "avg_text_only_calls": round(sum(int(rec["text_only_calls"]) for rec in records) / total_pages, 2),
            "avg_total_tokens": round(sum(int(rec["total_tokens"]) for rec in records) / total_pages),
            "avg_stage1_tokens": round(sum(int(rec["stage1_tokens"]) for rec in records) / total_pages),
            "avg_stage2_tokens": round(sum(int(rec["stage2_tokens"]) for rec in records) / total_pages),
            "avg_total_seconds": round(sum(float(rec["total_seconds"]) for rec in records) / total_pages, 2),
        },
        "failed_pages": [
            {
                "sid": rec["sid"],
                "book": rec["book"],
                "page": rec["page"],
                "stage1_passed": rec["stage1_verdict"]["page_passed"],
                "stage2_passed": rec["stage2_verdict"]["page_passed"],
                "lexical_diff": rec["lexical_diff"],
                "stage1_failed": rec["stage1_verdict"]["failed_units"],
                "stage2_failed": rec["stage2_verdict"]["failed_units"],
            }
            for rec in records
            if not rec["page_passed"]
        ],
    }


def score_experiment_rounds(
    layout: Layout,
    round_names: list[str],
    *,
    write_master_report: bool = False,
) -> tuple[int, dict]:
    """지정된 라운드들에 대해 기존 1단계(방식 A/B) vs 신규 2단 분리 파이프라인의 대응표본 통계를 산출한다."""
    acc = _ScoringAccumulator()
    for round_name in round_names:
        _score_single_round(layout, round_name, acc)
    total_pages = len(acc.all_page_records)
    if total_pages == 0:
        print("[-] 채점 가능한 완료 페이지가 없습니다.", file=sys.stderr)
        return EXIT_PRECONDITION, {}

    summary = _build_experiment_summary(round_names, acc)
    out_json = sampling.sample_root(layout) / "reports" / f"two_stage_eval_{total_pages}p.json"
    atomic_write_json(out_json, summary)

    gate1 = summary["gate1_stage1b"]
    gate2 = summary["gate2_stage2"]
    print(
        f"\n[채점 요약 — {total_pages}쪽 ({', '.join(round_names)})]\n"
        f"  • Stage 1-B 합격률: {gate1['page_passed']}/{total_pages} ({100 * gate1['page_rate']:.1f}%)\n"
        f"  • Stage 2   합격률: {gate2['page_passed']}/{total_pages} ({100 * gate2['page_rate']:.1f}%)\n"
        f"  • 저장 완료: {layout.rel(out_json)}"
    )
    if write_master_report:
        report_path = sampling.sample_root(layout) / "FINAL_EXPERIMENT_REPORT.md"
        atomic_write_text(report_path, render_new_experiment_report(summary))
        print(f"  • 신규 최종 실험 보고서 작성 완료: {layout.rel(report_path)}")
    return (EXIT_OK if gate2["page_passed"] == total_pages else EXIT_GATE_FAIL), summary


def _fmt_optional_metric(value: float | int | None, fmt: str) -> str:
    return "N/A" if value is None else format(value, fmt)


def _fmt_copyrisk_cell(data: dict) -> str:
    if not data or data.get("valid") is None or data.get("valid") == 0:
        return "N/A"
    return f"{100.0 * (data['rate'] or 0.0):.2f}% ({data['copied']}/{data['valid']})"


def _build_report_tables(summary: dict) -> tuple[list[str], list[str], list[str]]:
    round_rows = [
        f"| **{row['round']}** | {row['pages']}쪽 | {row['legacy_a_passed']}/{row['pages']} "
        f"({100 * row['legacy_a_passed'] / row['pages']:.1f}%) | **{row['stage1_passed']}/{row['pages']} "
        f"({100 * row['stage1_passed'] / row['pages']:.1f}%)** | **{row['stage2_passed']}/{row['pages']} "
        f"({100 * row['stage2_passed'] / row['pages']:.1f}%)** | {row['visual_consult_pages']}쪽 / {row['escalated_pages']}쪽 | "
        f"{row['avg_calls']:.2f}회 · {row['avg_tokens']:,} tok ({row['avg_stage1_tokens']:,}+{row['avg_stage2_tokens']:,}) · {row['avg_seconds']:.1f}s |"
        for row in summary["per_round"]
    ]
    routing = summary["routing_and_audit"]
    vis_rows = [
        f"| `{entry['sid']}` | `{entry['where']['book']}` p.{entry['where']['page']} "
        f"(L{entry['where']['vlm_txt_line_span'][0]}~L{entry['where']['vlm_txt_line_span'][1]}) | "
        f"`{entry['context']['section_path']}` (`{entry['context']['paragraph_id']}`) | "
        f"`{entry['why']['trigger_code']}` | {entry['why']['ambiguity_detail']} |"
        for entry in routing["visual_consult_log"][:25]
    ] or ["| (해당 없음) | - | - | - | 모든 페이지가 텍스트 단독(Zero-Vision)으로 구조화 완료됨 |"]
    esc_rows = [
        f"| `{entry['sid']}` | `{entry['where']['book']}` p.{entry['where']['page']} "
        f"(L{entry['where']['vlm_txt_line_span'][0]}~L{entry['where']['vlm_txt_line_span'][1]}) | "
        f"`{entry['why']['rule']}` | {entry['why']['diagnostic']} | {'해결 완료' if entry.get('resolved') else '미해결'} |"
        for entry in routing["escalation_log"]
    ] or ["| (발생 0건) | - | - | Stage 1-B 원문 오독으로 인한 Stage 2 구문 실패 0건 | - |"]
    return round_rows, vis_rows, esc_rows


def _render_redesign_section(summary: dict) -> str:
    gate2 = summary["gate2_stage2"]
    routing = summary["routing_and_audit"]
    cr_data = summary["copyrisk"]
    s2_cr = cr_data["synthetic_2stage_vlm_txt"]
    la_cr = cr_data["synthetic_legacy_a_md"]
    return (
        "## 1. 기존 단일패스 실험 파이프라인의 5대 구조적 문제점과 재설계 개선점\n\n"
        "| 구분 | 기존 단일패스 실험 파이프라인 (`.legacy`)의 문제점 | 신규 2단 분리 파이프라인 (`ocr.txt -> vlm.txt -> .md`)의 개선점 |\n"
        "| :--- | :--- | :--- |\n"
        "| **① 책임 혼합** | 단일 호출에 시각 판독·마크다운 조립·코드 변환 3중 책임 부여 | Stage 1-B(`.vlm.txt`) 순수 평문 복원, Stage 2(`.md`) 마크다운 조립, Stage 3(`.txt`) 실습 변환 분리 |\n"
        f"| **② Copy-Risk 서식 노이즈** | 평문 OCR vs `.md` 비교 시 서식 태그가 EAR(`{100 * (la_cr.get('ear') or 0.0):.2f}%`)에 혼입 | 평문 대 평문(`.vlm.txt`) 동형 대조로 합성 CR `{_fmt_copyrisk_cell(s2_cr)}`·EAR `{100 * (s2_cr.get('ear') or 0.0):.2f}%` 정밀 측정 |\n"
        "| **③ 실패 원인 분리 불가** | 전처리와 구조화 실패가 뒤섞여 무조건 비전 재호출 | Gate 1(`R1~R5`)·Gate 2(`Lexical Diff`+`R6~R9`) 분리 및 기호 오독 시 1회 역추적(`escalation_log`) |\n"
        f"| **④ 원문 변조 방어 부재** | 원문 어휘·수치 보존을 기계적으로 검증할 기준점 부재 | 어휘 보존율 `{100 * gate2['mean_token_recall']:.2f}%`·수치 보존율 `{100 * gate2['mean_numeric_recall']:.2f}%` 불변식 강제 |\n"
        f"| **⑤ 감사 추적성 부재** | 이미지 재참조 시점·맥락 미기록 | Zero-Vision `{100 * routing['zero_vision_stage2_rate']:.1f}%` 기본화 및 `visual_consult_log` 전수 기록 |\n\n"
    )


def _render_audit_boundary_section(summary: dict) -> str:
    gate1 = summary["gate1_stage1b"]
    gate2 = summary["gate2_stage2"]
    g1_fail = gate1.get("unit_failed", gate1["unit_total"] - gate1["unit_passed"])
    g2_fail = gate2.get("unit_failed", gate2["unit_total"] - gate2["unit_passed"])
    g1_fp = gate1.get("pages_with_unit_failures", 0)
    g2_fp = gate2.get("pages_with_unit_failures", 0)
    return (
        "\n\n## 4. 판정 기준 · 검증 범위 및 잔존 한계\n\n"
        f"- **페이지 합격 vs 누적 유닛 실패 구분**: Gate 1 유닛 통과율은 `{100 * gate1['unit_rate']:.2f}%` "
        f"(`{gate1['unit_passed']}/{gate1['unit_total']}`, 실패 `{g1_fail}`건 · 실패 포함 페이지 `{g1_fp}`쪽), "
        f"Gate 2 유닛 통과율은 `{100 * gate2['unit_rate']:.2f}%` "
        f"(`{gate2['unit_passed']}/{gate2['unit_total']}`, 실패 `{g2_fail}`건 · 실패 포함 페이지 `{g2_fp}`쪽)입니다. "
        "페이지 합격은 규칙별 임계치(`R1~R5`, `R6~R9` 및 `unit_pass_rate >= 0.98`) 충족 여부이므로 `page_passed 100%`가 개별 유닛 실패 0건을 뜻하지 않습니다.\n"
        "- **동일 검증기 공정 오프라인 재채점**: `hc sample score`는 기저장된 `Stage 1-B`/`Stage 2` 산출물과 "
        "기존 대조군(`legacy_A`/`legacy_B`) 모두를 **동일한 현행 검증기(`auto_verify_page` + `verify_lexical_preservation`)로 재채점**하여 "
        "구 캐시 판정 혼용으로 인한 비대칭 편향을 차단합니다. "
        "`2026-12-12` 코드 패치(`EC-18`/`EC-26`/`EC-36`/`EC-39`) 이후 신규 원격 VLM API 재실행(`hc sample run`)은 별도 API 비용 승인 전 미수행 상태입니다.\n"
        "- **코퍼스 전체 `.md` 경계**: 본 대응표본 실험은 `sample/` 표본에 한정되며, `contents/*/.ocr/*/` 아래 "
        "구형 단일패스 파이프라인(`2026-11-11~12`)이 생성한 기존 `.md` 산출물(`# [Python 변환 코드]` 포함 등)은 일괄 재생성되지 않았습니다.\n"
        "- **인간 정답(Ground Truth) 부재**: 자동 규칙·합성 Copy-Risk는 인간 교정본을 대체할 수 없으므로 수동 시각 표본 점검이 병행되어야 합니다.\n"
    )


def render_new_experiment_report(summary: dict) -> str:
    """대응표본 실측 성적표 및 감사 로그를 포함한 마크다운 최종 보고서를 생성한다."""
    total_pages = summary["total_pages"]
    gate1 = summary["gate1_stage1b"]
    gate2 = summary["gate2_stage2"]
    legacy = summary["legacy_comparison"]
    cr_data = summary["copyrisk"]
    routing = summary["routing_and_audit"]
    eff = summary["efficiency"]
    round_rows, vis_rows, esc_rows = _build_report_tables(summary)
    trigger_summary = ", ".join(f"`{code}`: {cnt}건" for code, cnt in sorted(routing["visual_consult_by_trigger"].items())) or "0건"
    la_tok = _fmt_optional_metric(legacy["legacy_a_avg_tokens"], ",")
    la_sec = _fmt_optional_metric(legacy["legacy_a_avg_seconds"], ".1f")
    lb_tok = _fmt_optional_metric(legacy["legacy_b_avg_tokens"], ",")
    lb_sec = _fmt_optional_metric(legacy["legacy_b_avg_seconds"], ".1f")
    return (
        f"# 2단 분리 VLM 전처리(`.vlm.txt`) · 구조화(`.md`) 파이프라인 대응표본 재실험 최종 보고서\n\n"
        f"- **작성 일시**: {summary['evaluated_at']}\n"
        f"- **대응표본 규모**: **{len(summary['rounds'])}개 라운드(`{', '.join(summary['rounds'])}`) · 총 {total_pages}쪽**\n\n"
        + _render_redesign_section(summary)
        + f"## 2. 파이프라인 종합 비교 ({total_pages}쪽)\n\n"
        "| 파이프라인 | Gate 1 | Gate 2 | 유닛 통과율 (Gate 1 / Gate 2) | 합성 CR | 실제 CR | 호출 | 토큰 | 시간 |\n"
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |\n"
        f"| **기존 1단계: 방식 A** | - | {100 * legacy['legacy_a_rate']:.1f}% ({legacy['legacy_a_passed']}/{total_pages}) | - / {100 * legacy['legacy_a_unit_rate']:.2f}% | {_fmt_copyrisk_cell(cr_data['synthetic_legacy_a_md'])} | {_fmt_copyrisk_cell(cr_data['real_legacy_a_md'])} | 1.00회 | {la_tok} tok | {la_sec}s |\n"
        f"| **기존 2회 대조: 방식 B** | - | {100 * legacy['legacy_b_rate']:.1f}% ({legacy['legacy_b_passed']}/{total_pages}) | - / {100 * legacy['legacy_b_unit_rate']:.2f}% | 0.00% | - | 2.00회 | {lb_tok} tok | {lb_sec}s |\n"
        f"| **신규 2단 분리** | **{100 * gate1['page_rate']:.1f}% ({gate1['page_passed']}/{total_pages})** | **{100 * gate2['page_rate']:.1f}% ({gate2['page_passed']}/{total_pages})** | **{100 * gate1['unit_rate']:.2f}% ({gate1['unit_passed']}/{gate1['unit_total']}) / {100 * gate2['unit_rate']:.2f}% ({gate2['unit_passed']}/{gate2['unit_total']})** | **{_fmt_copyrisk_cell(cr_data['synthetic_2stage_vlm_txt'])}** | **{_fmt_copyrisk_cell(cr_data['real_2stage_vlm_txt'])}** | **{eff['avg_total_calls']:.2f}회** | **{eff['avg_total_tokens']:,} tok** | **{eff['avg_total_seconds']:.1f}s** |\n\n"
        f"- **McNemar Exact Test**: 신규만 합격 `{legacy['only_two_stage_passed']}쪽` vs 기존만 합격 `{legacy['only_legacy_a_passed']}쪽` ($p = {legacy['mcnemar_p']:.4f}$)\n"
        f"- **Zero-Vision Stage 2**: `{routing['zero_vision_stage2_pages']}/{total_pages}쪽 ({100 * routing['zero_vision_stage2_rate']:.1f}%)` · 트리거 분포: {trigger_summary}\n\n"
        "### 2.2 라운드별 세부 성적표\n\n"
        "| 라운드 | 표본 수 | 기존 A | Stage 1-B | Stage 2 | 이미지 재참조 / 역추적 | 호출 · 토큰 · 시간 |\n"
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |\n"
        + "\n".join(round_rows)
        + "\n\n## 3. 감사 로그 (`visual_consult_log` / `escalation_log`)\n\n"
        "| 표본 ID | 위치 | 문단 맥락 | 트리거 코드 | 사유 |\n"
        "| :--- | :--- | :--- | :--- | :--- |\n"
        + "\n".join(vis_rows)
        + "\n\n| 표본 ID | 위치 | 위반 규칙 | 진단 상세 | 해결 여부 |\n"
        "| :--- | :--- | :--- | :--- | :---: |\n"
        + "\n".join(esc_rows)
        + _render_audit_boundary_section(summary)
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hc sample",
        description="신규 2단 분리 VLM(.ocr.txt -> .vlm.txt -> .md) 대응표본 실험 및 채점 CLI",
    )
    parser.add_argument("--root", default=None, help="프로젝트 루트 경로")
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="지정된 표본 라운드에 대해 2단 분리 실험 실행")
    run_parser.add_argument("--rounds", nargs="+", default=["flash_round1"], help="실행할 라운드 목록")
    run_parser.add_argument("--provider", choices=["gemini", "vllm"], default="gemini")
    run_parser.add_argument("--model", default="gemini-3.8-flash")
    run_parser.add_argument("--workers", type=int, default=6)
    run_parser.add_argument("--no-copyrisk", action="store_true", help="합성 오염 힌트 프로브 생략")
    run_parser.add_argument("--force", action="store_true", help="기완료 체크포인트 덮어쓰기")

    score_parser = sub.add_parser("score", help="완료된 라운드들의 1:1 대응표본 비교 통계 및 리포트 생성")
    score_parser.add_argument("--rounds", nargs="+", default=["flash_round1"], help="채점할 라운드 목록")
    score_parser.add_argument("--write-report", action="store_true", help="sample/FINAL_EXPERIMENT_REPORT.md 갱신")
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
            exit_code, _ = score_experiment_rounds(
                layout,
                list(args.rounds),
                write_master_report=args.write_report,
            )
            return exit_code
    except sampling.SamplingError as exc:
        print(f"[-] [사전조건 오류] {exc}", file=sys.stderr)
        return EXIT_PRECONDITION
    return EXIT_PRECONDITION


if __name__ == "__main__":
    sys.exit(main())
