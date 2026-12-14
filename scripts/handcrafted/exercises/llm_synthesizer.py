# ---
# title: handcrafted.exercises.llm_synthesizer
# description: Stage 3 Large Language Model 기반 원서 코드 우선 업그레이드·합성기 및 비용 추적 오케스트레이터
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-15'
# updated_date: '2026-12-15'
# ---
# [왜] 규칙 폴백 및 저품질 구 스텁(content_data_pending/) 중 실제 원서 코드 발췌 항목을 최우선 선별해
#   경량 Gemini 모델로 실행 가능한 고유 실습·경계값 pytest로 업그레이드하고, 4계층 검증 게이트와
#   입력·출력 토큰별 비용 추정으로 품질과 API 비용을 동시에 통제한다.
#   참고: 마틴 파울러 『리팩터링 2판』, 톰 롱 『굳코드 배드코드』 §4(Fail-Fast),
#   Python concurrent.futures 문서 (https://docs.python.org/3/library/concurrent.futures.html).
# [동작] 보류 항목에서 원서 코드 보유 항목을 장별로 우선 선별해 JSON 구조화 프롬프트로 업그레이드·합성하고,
#   synth_gate 3계층 검증과 스키마 검증을 통과한 항목만 content_data/<도서>/로 원자 승격한다.
# [확인] scripts/tests/test_curate_llm.py 모킹 단위 테스트, arch-fitness 및 실제 Gemini 소표본 실측 통과.
# [한계] 원격 Gemini API 호출 시 네트워크와 GEMINI_API_KEY가 필요하며, 2회 게이트 탈락 항목은 보류 상태로 남긴다.

"""Stage 3 Large Language Model 원서 코드 우선 실습 합성기 오케스트레이터."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from handcrafted.atomic import atomic_write_text
from handcrafted.exercises.dedup import (
    ast_structural_fingerprint,
    has_extracted_book_code,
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
DEFAULT_THINKING_BUDGET = 256

# 2026-12 공식 유료 단가 기준 ($ / 1M tokens: input, output_including_thinking)
_MODEL_PRICE_PER_MILLION: dict[str, tuple[float, float]] = {
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.8-flash": (0.75, 3.75),
}


@dataclass(frozen=True)
class SynthRunSummary:
    """도서별 Stage 3 LLM 합성 실행 집계 및 토큰·비용 내역."""

    book_name: str
    model: str
    attempted: int
    promoted: int
    skipped_by_model: int
    rejected_by_gate: int
    skipped_noise: int
    total_tokens: int
    prompt_tokens: int = 0
    output_tokens: int = 0
    estimated_usd: float = 0.0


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


def estimate_cost_usd(model: str, prompt_tokens: int, output_tokens: int) -> float:
    """모델 단가표 기준으로 입력·출력(사고 포함) 토큰의 추정 USD 비용을 계산한다."""
    for prefix, (input_rate, output_rate) in _MODEL_PRICE_PER_MILLION.items():
        if model.startswith(prefix):
            return round((prompt_tokens * input_rate + output_tokens * output_rate) / 1_000_000, 5)
    return 0.0


def _strip_legacy_main_echo(code: str) -> str:
    marker = 'if __name__ == "__main__":'
    index = code.find(marker)
    return code[:index].strip() if index > 0 else code.strip()


def _format_optional_sections(item: dict[str, object]) -> str:
    sections: list[str] = []
    if has_extracted_book_code(item):
        book_code = _strip_legacy_main_echo(str(item.get("target_code") or ""))[:1400]
        sections.append(f"\n[원서 발췌 파이썬 코드]\n```python\n{book_code}\n```")
    for label, key in (("[원문 수식]", "formulas"), ("[원문 표]", "tables")):
        raw_entries = item.get(key)
        if isinstance(raw_entries, list) and raw_entries:
            joined = "\n".join(str(entry) for entry in raw_entries)[:500]
            sections.append(f"\n{label}\n{joined}")
    r_code = str(item.get("r_code") or "")[:500]
    if r_code:
        sections.append(f"\n[원서 R 코드]\n{r_code}")
    return "".join(sections) + ("\n" if sections else "")


def _build_synthesis_prompt(book_name: str, item: dict[str, object], retry_diagnostic: str = "") -> str:
    concept = str(item.get("concept") or "")[:1600]
    retry_block = f"\n[이전 시도 오류 — 반드시 해결할 것]\n{retry_diagnostic}\n" if retry_diagnostic else ""
    optional_blocks = _format_optional_sections(item)
    return (
        f"당신은 시니어 파이썬 엔지니어링 교과서 저자입니다. 도서 '{book_name}'의 아래 원문만을 근거로 "
        "학습자가 직접 따라 치며 개념을 체득할 수 있는 **완전히 고유하고 독립 실행 가능한 Python 3 실습 문제 1개**를 JSON으로 설계하세요.\n"
        "규칙:\n"
        "1) 원문이 순수 머리말·목차·인사말·표지 설명처럼 코드 실습으로 만들 가치가 없으면 {\"skip\": true, \"skip_reason\": \"...\"}만 반환.\n"
        "2) [원서 발췌 파이썬 코드]가 있으면 핵심 로직·클래스·함수를 최대한 충실히 계승해 누락된 실행 블록과 경계값 테스트를 완성.\n"
        "3) target_code는 표준 라이브러리(필요 시 numpy/pandas/scipy/torch)만 사용, 10~45줄, def 함수 또는 class 필수, "
        "`if __name__ == \"__main__\":` 블록에서 실제 함수를 호출해 결정론적 계산 결과를 `print(...)` 출력(단순 제목 문자열 출력 금지).\n"
        "4) 금지: input(), open(), 네트워크, 난수 시드 미고정, datetime.now(), 일반 폴백 이름"
        "(Vector2D, retrieve_rag_context, xor_perceptron, forward_and_analytical_grad, bfs_shortest_hops, run_r_equivalent).\n"
        "5) test_code는 반드시 `def test_...():`와 `mod = load_main()`으로 작성하고 실제 경계값 assertion 2개 이상 포함"
        "(test_execution(capsys)·import load_main·함수 밖 최상위 import 금지 — pytest는 이미 주입되며 추가 모듈은 def test_* 내부에서 import).\n"
        '6) 반드시 순수 JSON 객체만 출력: {"skip": false, "skip_reason": "", "title": "한국어 소제목", "problem": "1~2문장 문제 설명", '
        '"target_code": "...", "test_code": "...", "steps": ["Step 1: ...", "Step 2: ..."], "pitfalls": ["실무 함정 1"]}\n'
        f"{retry_block}\n"
        f"[도서 섹션] {item.get('section_title', '')} ({item.get('page', '')})\n"
        f"[원문 제목] {item.get('title', '')}\n"
        f"[원문 개념]\n{concept}\n"
        f"{optional_blocks}"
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
    if has_extracted_book_code(item):
        return "book_code", item
    if len(concept) >= 100 or has_media:
        return "concept", item
    return "short", None


def _sample_even(entries: list[tuple[Path, dict[str, object]]], count: int) -> list[tuple[Path, dict[str, object]]]:
    if count <= 0 or len(entries) <= count:
        return list(entries)
    stride = len(entries) / count
    return [entries[int(index * stride)] for index in range(count)]


def _select_pending_files(pend_dir: Path, limit: int) -> tuple[list[tuple[Path, dict[str, object]]], int]:
    """원서 발췌 코드 보유 항목을 최우선으로 장별 균등 선별하고, 잔여 할당량을 개념 항목으로 채운다."""
    book_code_entries: list[tuple[Path, dict[str, object]]] = []
    concept_entries: list[tuple[Path, dict[str, object]]] = []
    skipped_noise = 0
    for txt_path in sorted(pend_dir.glob("*.txt")):
        status, item = _classify_pending_file(txt_path)
        if status == "noise":
            skipped_noise += 1
        elif status == "book_code" and item is not None:
            book_code_entries.append((txt_path, item))
        elif status == "concept" and item is not None:
            concept_entries.append((txt_path, item))
    if limit <= 0:
        return [*book_code_entries, *concept_entries], skipped_noise
    picked = _sample_even(book_code_entries, limit)
    remaining = limit - len(picked)
    if remaining > 0:
        picked.extend(_sample_even(concept_entries, remaining))
    return picked, skipped_noise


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
) -> tuple[str, tuple[int, int, int], str]:
    prompt = _build_synthesis_prompt(context.book_name, item, retry_diagnostic=diagnostic)
    try:
        response = context.vlm_client.call_prompt(prompt, json_mode=True)
    except VlmError as exc:
        return "fatal", (0, 0, 0), f"API 오류: {exc}"
    output_tokens = response.candidate_tokens + response.thought_tokens
    usage = (response.prompt_tokens, output_tokens, response.tokens)
    candidate = parse_synth_candidate(response.text)
    if candidate is None:
        return "retry", usage, "유효한 JSON 객체를 반환하지 않았습니다."
    if candidate.skip:
        return "skipped", usage, candidate.skip_reason or "모델 판단 비실습 문단"
    with context.guard:
        static_error = verify_candidate_static(candidate, context.seen_fingerprints)
    if static_error is not None:
        return "retry", usage, static_error
    passed, captured_output, runtime_error = verify_candidate_runtime(
        candidate.target_code, candidate.test_code, context.python_executable, context.pytest_executable,
    )
    if not passed:
        return "retry", usage, runtime_error
    promoted = _build_promoted_item(item, candidate, captured_output)
    commit_error = _commit_promoted_item(
        context, txt_path, promoted, ast_structural_fingerprint(candidate.target_code),
    )
    if commit_error is not None:
        return "retry", usage, commit_error
    return "promoted", usage, str(promoted.get("title") or txt_path.stem)


def _process_pending_item(
    context: _SynthContext,
    txt_path: Path,
    item: dict[str, object],
) -> tuple[str, tuple[int, int, int], str]:
    diagnostic = ""
    prompt_total = output_total = grand_total = 0
    for _attempt in range(2):
        outcome, (prompt_used, output_used, total_used), detail = _attempt_synthesis_once(
            context, txt_path, item, diagnostic,
        )
        prompt_total += prompt_used
        output_total += output_used
        grand_total += total_used
        if outcome in {"promoted", "skipped"}:
            return outcome, (prompt_total, output_total, grand_total), detail
        if outcome == "fatal":
            return "rejected", (prompt_total, output_total, grand_total), detail
        diagnostic = detail
    return "rejected", (prompt_total, output_total, grand_total), diagnostic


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
    """보류 폴더(content_data_pending/<도서>/)에서 원서 코드 우선 선별 후 4계층 게이트 통과분만 승격한다."""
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
        vlm_client=vlm_client or Vlm(provider=provider, model=model, thinking_budget=DEFAULT_THINKING_BUDGET),
        python_executable=layout.find_python(book_name),
        pytest_executable=pytest_executable,
        seen_fingerprints=_load_existing_fingerprints(layout.content_data / book_name),
        guard=threading.Lock(),
    )
    counters = {"promoted": 0, "skipped": 0, "rejected": 0}
    prompt_total = output_total = grand_total = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_process_pending_item, context, path, item): path.name for path, item in selected}
        for future in as_completed(futures):
            status, (prompt_used, output_used, tokens), detail = future.result()
            prompt_total += prompt_used
            output_total += output_used
            grand_total += tokens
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
        grand_total,
        prompt_tokens=prompt_total,
        output_tokens=output_total,
        estimated_usd=estimate_cost_usd(model, prompt_total, output_total),
    )


__all__ = [
    "DEFAULT_SYNTH_MODEL",
    "DEFAULT_THINKING_BUDGET",
    "SynthCandidate",
    "SynthRunSummary",
    "estimate_cost_usd",
    "parse_synth_candidate",
    "synthesize_pending_book",
    "verify_candidate_runtime",
    "verify_candidate_static",
]
