# ---
# title: handcrafted.exercises.llm_synthesizer
# description: Stage 3 Large Language Model 기반 페이지 맞춤형 실습 합성기 및 4계층 승격 오케스트레이터
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-15'
# updated_date: '2026-12-15'
# ---
# [왜] 규칙 폴백 템플릿으로 대체된 보류 항목(content_data_pending/)을 Gemini/vLLM으로 페이지 원문 맥락에
#   맞는 고유 Python 실습 코드·테스트로 재생성하되, 정적·중복·실실행·1회 재시도 4계층 게이트로
#   환각·비결정성·보일러플레이트 재유입을 원천 차단한다.
#   참고: 마틴 파울러 『리팩터링 2판』, 톰 롱 『굳코드 배드코드』 §4(Fail-Fast),
#   Python concurrent.futures 문서 (https://docs.python.org/3/library/concurrent.futures.html).
# [동작] 보류 항목 중 비코딩 노이즈를 제외한 후보를 선별해 JSON 구조화 프롬프트로 합성하고,
#   synth_gate 3계층 검증과 스키마 검증을 통과한 항목만 content_data/<도서>/로 원자 승격한다.
# [확인] scripts/tests/test_curate_llm.py 모킹 단위 테스트, arch-fitness 및 실제 Gemini 소표본 실측 통과.
# [한계] 원격 Gemini API 호출 시 네트워크와 GEMINI_API_KEY가 필요하며, 2회 게이트 탈락 항목은 보류 상태로 남긴다.

"""Stage 3 Large Language Model 페이지 맞춤형 실습 합성기 오케스트레이터."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from handcrafted.atomic import atomic_write_text
from handcrafted.exercises.dedup import (
    ast_structural_fingerprint,
    is_non_coding_noise,
    pending_root,
)
from handcrafted.exercises.synth_gate import (
    SynthCandidate,
    parse_synth_candidate,
    verify_candidate_runtime,
    verify_candidate_static,
)
from handcrafted.loader import format_items_txt, parse_items_txt
from handcrafted.paths import Layout
from handcrafted.schema import ValidationReport, validate_items
from handcrafted.vlm import Vlm, VlmError

DEFAULT_SYNTH_MODEL = "gemini-3.8-flash"


@dataclass(frozen=True)
class SynthRunSummary:
    """도서별 Stage 3 LLM 합성 실행 집계."""

    book_name: str
    model: str
    attempted: int
    promoted: int
    skipped_by_model: int
    rejected_by_gate: int
    skipped_noise: int
    total_tokens: int


@dataclass
class _SynthContext:
    """병렬 합성 워커 공유 상태."""

    layout: Layout
    book_name: str
    vlm_client: Vlm
    python_executable: Path
    pytest_executable: Path
    seen_fingerprints: set[str]
    guard: threading.Lock


def _build_synthesis_prompt(book_name: str, item: dict[str, object], retry_diagnostic: str = "") -> str:
    concept = str(item.get("concept") or "")[:1800]
    formulas = "\n".join(str(formula) for formula in (item.get("formulas") or []))[:600]
    tables = "\n".join(str(table) for table in (item.get("tables") or []))[:600]
    r_code = str(item.get("r_code") or "")[:600]
    retry_block = f"\n[이전 시도 오류 — 반드시 해결할 것]\n{retry_diagnostic}\n" if retry_diagnostic else ""
    return (
        f"당신은 시니어 파이썬 엔지니어링 교과서 저자입니다. 도서 '{book_name}'의 아래 원문 문단만을 근거로 "
        "학습자가 직접 따라 치며 개념을 체득할 수 있는 **완전히 고유하고 독립 실행 가능한 Python 3 실습 문제 1개**를 JSON으로 설계하세요.\n"
        "규칙:\n"
        "1) 원문이 순수 머리말·목차·인사말·표지 설명처럼 코드 실습으로 만들 가치가 없으면 {\"skip\": true, \"skip_reason\": \"...\"}만 반환.\n"
        "2) target_code는 표준 라이브러리(필요 시 numpy/pandas/scipy/torch)만 사용, 10~45줄, def 함수 또는 class 필수, "
        "`if __name__ == \"__main__\":` 블록에서 결정론적 결과를 `print(...)` 출력.\n"
        "3) 금지: input(), open(), 네트워크, 난수 시드 미고정, datetime.now(), 그리고 일반 폴백 이름"
        "(Vector2D, retrieve_rag_context, xor_perceptron, forward_and_analytical_grad, bfs_shortest_hops, run_r_equivalent).\n"
        "4) test_code는 반드시 `def test_...():`와 `mod = load_main()`으로 작성하고 실제 경계값 assertion 2개 이상 포함"
        "(import load_main·함수 밖 최상위 import 금지 — pytest는 이미 주입되며 추가 모듈은 def test_* 내부에서 import).\n"
        '5) 반드시 순수 JSON 객체만 출력: {"skip": false, "skip_reason": "", "title": "한국어 소제목", "problem": "1~2문장 문제 설명", '
        '"target_code": "...", "test_code": "...", "steps": ["Step 1: ...", "Step 2: ..."], "pitfalls": ["실무 함정 1"]}\n'
        f"{retry_block}\n"
        f"[도서 섹션] {item.get('section_title', '')} ({item.get('page', '')})\n"
        f"[원문 제목] {item.get('title', '')}\n"
        f"[원문 개념]\n{concept}\n"
        + (f"\n[원문 수식]\n{formulas}\n" if formulas else "")
        + (f"\n[원문 표]\n{tables}\n" if tables else "")
        + (f"\n[원서 R 코드]\n{r_code}\n" if r_code else "")
    )


def _classify_pending_file(txt_path: Path) -> tuple[str, dict[str, object] | None]:
    try:
        parsed = parse_items_txt(txt_path.read_text(encoding="utf-8", errors="replace"), source_path=txt_path)
    except Exception:
        return "invalid", None
    if len(parsed) != 1:
        return "invalid", None
    item = parsed[0]
    title = str(item.get("title") or "")
    concept = str(item.get("concept") or "")
    has_media = bool(item.get("formulas") or item.get("tables") or item.get("r_code"))
    if is_non_coding_noise(title, concept, has_media=has_media):
        return "noise", None
    if len(concept) >= 100 or has_media:
        return "keep", item
    return "short", None


def _select_pending_files(pend_dir: Path, limit: int) -> tuple[list[tuple[Path, dict[str, object]]], int]:
    candidates: list[tuple[Path, dict[str, object]]] = []
    skipped_noise = 0
    for txt_path in sorted(pend_dir.glob("*.txt")):
        status, item = _classify_pending_file(txt_path)
        if status == "noise":
            skipped_noise += 1
        elif status == "keep" and item is not None:
            candidates.append((txt_path, item))
    if limit <= 0 or len(candidates) <= limit:
        return candidates, skipped_noise
    stride = len(candidates) / limit
    return [candidates[int(index * stride)] for index in range(limit)], skipped_noise


def _load_existing_fingerprints(book_dir: Path) -> set[str]:
    fingerprints: set[str] = set()
    if not book_dir.is_dir():
        return fingerprints
    for txt_path in sorted(book_dir.glob("*.txt")):
        try:
            items = parse_items_txt(txt_path.read_text(encoding="utf-8", errors="replace"), source_path=txt_path)
        except Exception:
            continue
        for item in items:
            fingerprint = ast_structural_fingerprint(str(item.get("target_code") or ""))
            if fingerprint:
                fingerprints.add(fingerprint)
    return fingerprints


def _build_promoted_item(
    original: dict[str, object],
    candidate: SynthCandidate,
    captured_output: str,
) -> dict[str, object]:
    updated = dict(original)
    num_prefix = str(original.get("num") or "001")
    clean_title = candidate.title.lstrip("0123456789. ").strip()
    if clean_title:
        updated["title"] = f"{num_prefix}. {clean_title}"
    updated["problem"] = candidate.problem or str(original.get("problem") or "")
    updated["target_code"] = candidate.target_code
    updated["expected_output"] = captured_output
    updated["test_code"] = candidate.test_code
    if candidate.steps:
        updated["steps"] = list(candidate.steps)
    if candidate.pitfalls:
        updated["pitfalls"] = list(candidate.pitfalls)
    return updated


def _commit_promoted_item(
    context: _SynthContext,
    txt_path: Path,
    promoted: dict[str, object],
    fingerprint: str,
) -> str | None:
    report = ValidationReport()
    validate_items([promoted], txt_path.name, report)
    if report.issues:
        return f"스키마 위반: {report.issues[0]}"
    with context.guard:
        if fingerprint in context.seen_fingerprints:
            return "동시 워커 중복 지문 충돌"
        context.seen_fingerprints.add(fingerprint)
    dest_path = context.layout.content_data / context.book_name / txt_path.name
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    header = f"{context.book_name} · {txt_path.stem}"
    atomic_write_text(dest_path, format_items_txt([promoted], header_comment=header))
    txt_path.unlink(missing_ok=True)
    return None


def _attempt_synthesis_once(
    context: _SynthContext,
    txt_path: Path,
    item: dict[str, object],
    diagnostic: str,
) -> tuple[str, int, str]:
    prompt = _build_synthesis_prompt(context.book_name, item, retry_diagnostic=diagnostic)
    try:
        response = context.vlm_client.call_prompt(prompt, json_mode=True)
    except VlmError as exc:
        return "fatal", 0, f"API 오류: {exc}"
    candidate = parse_synth_candidate(response.text)
    if candidate is None:
        return "retry", response.tokens, "유효한 JSON 객체를 반환하지 않았습니다."
    if candidate.skip:
        return "skipped", response.tokens, candidate.skip_reason or "모델 판단 비실습 문단"
    with context.guard:
        static_error = verify_candidate_static(candidate, context.seen_fingerprints)
    if static_error is not None:
        return "retry", response.tokens, static_error
    passed, captured_output, runtime_error = verify_candidate_runtime(
        candidate.target_code, candidate.test_code, context.python_executable, context.pytest_executable,
    )
    if not passed:
        return "retry", response.tokens, runtime_error
    promoted = _build_promoted_item(item, candidate, captured_output)
    commit_error = _commit_promoted_item(
        context, txt_path, promoted, ast_structural_fingerprint(candidate.target_code),
    )
    if commit_error is not None:
        return "retry", response.tokens, commit_error
    return "promoted", response.tokens, str(promoted.get("title") or txt_path.stem)


def _process_pending_item(context: _SynthContext, txt_path: Path, item: dict[str, object]) -> tuple[str, int, str]:
    diagnostic = ""
    tokens_used = 0
    for _attempt in range(2):
        outcome, tokens, detail = _attempt_synthesis_once(context, txt_path, item, diagnostic)
        tokens_used += tokens
        if outcome in {"promoted", "skipped"}:
            return outcome, tokens_used, detail
        if outcome == "fatal":
            return "rejected", tokens_used, detail
        diagnostic = detail
    return "rejected", tokens_used, diagnostic


def _resolve_pending_book(pend_base: Path, book_query: str) -> str:
    if not pend_base.is_dir():
        raise FileNotFoundError(f"보류 디렉터리가 없습니다: {pend_base} (먼저 `hc curate prune` 실행)")
    needle = book_query.lower()
    matches = [entry.name for entry in sorted(pend_base.iterdir()) if entry.is_dir() and needle in entry.name.lower()]
    if not matches:
        raise FileNotFoundError(f"보류 도서를 찾을 수 없습니다: {book_query}")
    return next((name for name in matches if name.lower() == needle), matches[0])


def synthesize_pending_book(
    layout: Layout,
    book_query: str,
    *,
    limit: int = 15,
    provider: str = "gemini",
    model: str = DEFAULT_SYNTH_MODEL,
    workers: int = 4,
    vlm_client: Vlm | None = None,
) -> SynthRunSummary:
    """보류 폴더(content_data_pending/<도서>/)에서 핵심 항목을 선별해 4계층 게이트 통과분만 승격한다."""
    pend_base = pending_root(layout)
    book_name = _resolve_pending_book(pend_base, book_query)
    selected, skipped_noise = _select_pending_files(pend_base / book_name, limit)
    if not selected:
        return SynthRunSummary(book_name, model, 0, 0, 0, 0, skipped_noise, 0)
    pytest_executable = layout.find_pytest(book_name)
    if pytest_executable is None:
        raise RuntimeError("pytest 실행 파일을 찾을 수 없습니다.")
    context = _SynthContext(
        layout=layout,
        book_name=book_name,
        vlm_client=vlm_client or Vlm(provider=provider, model=model, thinking_budget=512),
        python_executable=layout.find_python(book_name),
        pytest_executable=pytest_executable,
        seen_fingerprints=_load_existing_fingerprints(layout.content_data / book_name),
        guard=threading.Lock(),
    )
    counters = {"promoted": 0, "skipped": 0, "rejected": 0}
    total_tokens = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_process_pending_item, context, path, item): path.name for path, item in selected}
        for future in as_completed(futures):
            status, tokens, detail = future.result()
            total_tokens += tokens
            counters[status] = counters.get(status, 0) + 1
            print(f"  [{status:8}] {futures[future]} ({tokens}t): {detail[:90]}", flush=True)
    return SynthRunSummary(
        book_name,
        model,
        len(selected),
        counters["promoted"],
        counters["skipped"],
        counters["rejected"],
        skipped_noise,
        total_tokens,
    )


__all__ = [
    "DEFAULT_SYNTH_MODEL",
    "SynthCandidate",
    "SynthRunSummary",
    "parse_synth_candidate",
    "synthesize_pending_book",
    "verify_candidate_runtime",
    "verify_candidate_static",
]
