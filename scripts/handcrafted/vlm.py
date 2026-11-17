"""VLM 클라이언트 및 HTTP/지수 백오프 통신 계층 (Google Gemini API 및 vLLM OpenAI 호환 · 내재적 불확실성 Logprobs/Perplexity 추출).

프롬프트 템플릿 및 1차 전사본 vs OCR 대조(Disagreement) 추출 로직은 `handcrafted.vlm_prompts` 모듈에 분리되어 있으며,
하위 호환을 위해 이 모듈에서도 동일 심볼을 re-export 한다.

주요 제공 인터페이스:
    - Vlm.transcribe(image, hint, style)              : 단독 또는 방식 A(힌트형) 전사
    - Vlm.transcribe_contrastive(image, ocr_text)     : 방식 B(2단계 대조형) 전사
    - Vlm.transcribe_self_correct(image, md, rules)   : 프로덕션(`hc vlm`) 1회 자기교정 전사
    - Vlm.classify(image)                             : 페이지 내 8대 문서 요소 분류
"""

from __future__ import annotations

import base64
import http.client
import json
import math
import os
import random
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from handcrafted.vlm_prompts import (  # noqa: F401
    CLASSIFY_PROMPT,
    ELEMENT_NAMES,
    HINT_STYLES,
    HINT_SUFFIX,
    HINT_SUFFIX_NEUTRAL,
    SELF_CORRECT_PROMPT,
    TRANSCRIBE_PROMPT,
    VERIFY_PROMPT,
    Disagreement,
    _strip_md_for_diff,
    _tokenize_for_diff,
    detect_optical_confusion,
    extract_disagreements,
    format_disagreements,
    parse_elements,
    strip_outer_fence,
)

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
DEFAULT_VLLM_URL = os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1")
DEFAULT_VLLM_MODEL = os.environ.get("VLLM_MODEL", "Qwen/Qwen2.5-VL-7B-Instruct")


# ---------------------------------------------------------------------------
# 오류 계층 및 결과 데이터 구조
# ---------------------------------------------------------------------------


class VlmError(RuntimeError):
    """VLM 호출 중 발생하는 기본 예외."""


class VlmPreconditionError(VlmError):
    """API 키 누락, 인증 실패(401/403), 잘못된 모델/요청(400/404) 등 재시도로 해결되지 않는 사전 조건 오류."""


class VlmTransientError(VlmError):
    """네트워크 타임아웃, HTTP 429/5xx, 빈 응답 등 지수 백오프 재시도 소진 후 발생한 일시적 오류."""


@dataclass
class VlmResult:
    """단일 VLM API 호출 결과 (토큰 사용량 및 내재적 불확실성 avg_logprobs / perplexity / confidence 포함)."""

    text: str
    model: str
    provider: str
    tokens: int = 0
    seconds: float = 0.0
    prompt_tokens: int = 0
    candidate_tokens: int = 0
    thought_tokens: int = 0
    avg_logprobs: float | None = None
    min_logprob: float | None = None
    perplexity: float | None = None
    confidence: float | None = None


@dataclass
class ContrastiveResult:
    """방식 B(2단계 대조형) 전사 결과."""

    draft: VlmResult
    final: VlmResult
    disagreements: list[Disagreement] = field(default_factory=list)
    second_call: bool = False

    @property
    def total_tokens(self) -> int:
        return self.draft.tokens + (self.final.tokens if self.second_call else 0)

    @property
    def total_thought_tokens(self) -> int:
        return self.draft.thought_tokens + (self.final.thought_tokens if self.second_call else 0)

    @property
    def total_seconds(self) -> float:
        return self.draft.seconds + (self.final.seconds if self.second_call else 0.0)


# ---------------------------------------------------------------------------
# HTTP 요청 및 지수 백오프 재시도 (Exponential Backoff: 2s -> 4s -> 8s)
# ---------------------------------------------------------------------------


def _b64(path: Path) -> tuple[str, str]:
    extension = path.suffix.lower().lstrip(".")
    mime_type = "image/jpeg" if extension in ("jpg", "jpeg") else f"image/{extension or 'png'}"
    encoded_image = base64.b64encode(path.read_bytes()).decode("ascii")
    return mime_type, encoded_image


def _parse_retry_delay(exc: urllib.error.HTTPError, body: str, default: float) -> float:
    retry_after_header = exc.headers.get("Retry-After") if exc.headers else None
    if retry_after_header:
        try:
            return max(float(retry_after_header), default)
        except ValueError:
            pass
    delay_match = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body)
    if delay_match:
        return max(float(delay_match.group(1)) + 1.0, default)
    return default


def _post(url: str, payload: dict, headers: dict[str, str], timeout: float, retries: int = 3) -> dict:
    encoded_payload = json.dumps(payload).encode("utf-8")
    backoff_delay = 2.0
    for attempt in range(retries + 1):
        request = urllib.request.Request(
            url, data=encoded_payload, headers={"Content-Type": "application/json", **headers}
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code in (429, 500, 502, 503, 504):
                if attempt < retries:
                    base_delay = max(backoff_delay, 15.0) if exc.code == 429 else backoff_delay
                    wait_seconds = _parse_retry_delay(exc, error_body, base_delay)
                    time.sleep(wait_seconds + random.uniform(0.0, 1.5))
                    backoff_delay *= 2
                    continue
                raise VlmTransientError(f"HTTP {exc.code} (재시도 {retries}회 소진): {error_body}") from exc
            if exc.code in (400, 401, 403, 404):
                raise VlmPreconditionError(f"HTTP {exc.code}: {error_body}") from exc
            raise VlmError(f"HTTP {exc.code}: {error_body}") from exc
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            if attempt < retries:
                time.sleep(backoff_delay + random.uniform(0.0, 1.0))
                backoff_delay *= 2
                continue
            error_reason = getattr(exc, "reason", exc)
            endpoint_url = url.split("?")[0]
            raise VlmTransientError(
                f"연결/읽기 실패 (재시도 {retries}회 소진, {endpoint_url}): {error_reason}"
            ) from exc
    raise VlmTransientError("재시도 한도 초과")


def _get(url: str, headers: dict[str, str], timeout: float = 10.0) -> dict:
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")[:300]
        raise VlmError(f"HTTP {exc.code}: {error_body}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
        error_reason = getattr(exc, "reason", exc)
        raise VlmError(f"연결 실패: {error_reason}") from exc


# ---------------------------------------------------------------------------
# 프로바이더 어댑터 (Gemini & vLLM)
# ---------------------------------------------------------------------------


def _load_dotenv() -> None:
    """프로젝트 루트 또는 홈 디렉토리의 .env 파일에서 환경 변수를 보조 로드한다."""
    project_root = Path(__file__).resolve().parents[2]
    for dotenv_path in (project_root / ".env", Path.home() / ".env"):
        if not dotenv_path.is_file():
            continue
        for raw_line in dotenv_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            stripped_line = raw_line.strip()
            if not stripped_line or stripped_line.startswith("#") or "=" not in stripped_line:
                continue
            stripped_line = stripped_line.removeprefix("export ").strip()
            env_key, _, env_value = stripped_line.partition("=")
            env_key = env_key.strip()
            env_value = env_value.strip().strip("'").strip('"')
            if env_key and env_value and env_key not in os.environ:
                os.environ[env_key] = env_value


def gemini_key() -> str:
    """환경 변수 또는 .env에서 Gemini API 키를 로드하며, 누락 시 VlmPreconditionError를 발생시킨다."""
    _load_dotenv()
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise VlmPreconditionError(
            "GEMINI_API_KEY 환경 변수가 없습니다.\n"
            "  1) https://aistudio.google.com/apikey 에서 API 키 발급\n"
            "  2) 프로젝트 루트의 .env 파일에 GEMINI_API_KEY=AIza... 형태로 저장하거나 export GEMINI_API_KEY=... 실행\n"
            "  ※ Google AI Ultra 구독은 Gemini 앱용이며, 스크립트 호출에는 API 키(별도 할당량/과금)가 필요합니다."
        )
    return api_key


@dataclass(frozen=True, slots=True)
class UncertaintyMetrics:
    """VLM 응답의 토큰 로그확률 기반 불확실성(Perplexity·Confidence) 지표."""

    avg_logprobs: float | None = None
    min_logprob: float | None = None
    perplexity: float | None = None
    confidence: float | None = None

    def __iter__(self):
        yield self.avg_logprobs
        yield self.min_logprob
        yield self.perplexity
        yield self.confidence


def _extract_uncertainty_metrics(cand_obj: dict) -> UncertaintyMetrics:
    """Gemini 또는 OpenAI 응답 후보에서 avgLogprobs / 토큰별 logprob을 추출해 UncertaintyMetrics를 계산한다 (Kadavath et al. 2022)."""
    raw_avg_logprobs = cand_obj.get("avgLogprobs")
    min_logprob: float | None = None
    logprobs_result = cand_obj.get("logprobsResult") or cand_obj.get("logprobs")
    if isinstance(logprobs_result, dict):
        chosen_candidates = logprobs_result.get("chosenCandidates") or logprobs_result.get("content") or []
        token_logprobs = [
            float(token_entry["logProbability"])
            for token_entry in chosen_candidates
            if isinstance(token_entry, dict) and "logProbability" in token_entry
        ]
        if not token_logprobs:
            token_logprobs = [
                float(token_entry["logprob"])
                for token_entry in chosen_candidates
                if isinstance(token_entry, dict) and "logprob" in token_entry
            ]
        if token_logprobs:
            if raw_avg_logprobs is None:
                raw_avg_logprobs = sum(token_logprobs) / len(token_logprobs)
            min_logprob = min(token_logprobs)
    if raw_avg_logprobs is None:
        return UncertaintyMetrics()
    avg_logprobs = float(raw_avg_logprobs)
    perplexity = math.exp(min(50.0, max(0.0, -avg_logprobs)))
    confidence = math.exp(max(-50.0, min(0.0, avg_logprobs)))
    return UncertaintyMetrics(
        avg_logprobs=round(avg_logprobs, 6),
        min_logprob=(round(min_logprob, 6) if min_logprob is not None else None),
        perplexity=round(perplexity, 4),
        confidence=round(confidence, 4),
    )


def _gemini_generate(
    model: str,
    parts: list[dict],
    *,
    json_mode: bool,
    timeout: float,
    temperature: float,
    seed: int | None = 42,
    thinking_budget: int | None = None,
) -> VlmResult:
    recitation_guard_note = "\n\n[필수 출력 규칙: 자동 암기 필터 오작동을 방지하기 위해 모든 문장 줄의 맨 앞에 `[L] ` 표시를 붙여 출력하십시오.]"
    default_budget = thinking_budget if thinking_budget is not None else 4096
    attempt_plan = [
        (model, temperature, seed, default_budget, parts, False),
        (
            model,
            max(temperature, 0.2),
            (seed + 7) if seed is not None else 49,
            1024,
            [*parts, {"text": recitation_guard_note}],
            True,
        ),
        (
            model,
            max(temperature, 0.5),
            (seed + 19) if seed is not None else 61,
            1024,
            [*parts, {"text": recitation_guard_note}],
            True,
        ),
    ]
    start_time = time.monotonic()
    response_data: dict = {}
    first_candidate: dict = {}
    finish_reason = "STOP"
    used_model = model
    strip_line_marker = False

    for attempt_idx, (curr_model, curr_temp, curr_seed, curr_budget, curr_parts, use_marker) in enumerate(attempt_plan):
        used_model = curr_model
        strip_line_marker = use_marker
        url = f"{GEMINI_BASE}/models/{curr_model}:generateContent"
        generation_config: dict = {"temperature": curr_temp, "maxOutputTokens": 4096 if json_mode else 8192}
        if curr_seed is not None:
            generation_config["seed"] = curr_seed
        if curr_budget is not None and curr_budget >= 0:
            generation_config["thinkingConfig"] = {"thinkingBudget": curr_budget}
        if json_mode:
            generation_config["responseMimeType"] = "application/json"
        payload = {"contents": [{"role": "user", "parts": curr_parts}], "generationConfig": generation_config}
        response_data = _post(url, payload, {"x-goog-api-key": gemini_key()}, timeout)
        candidates = response_data.get("candidates") or []
        if not candidates:
            feedback_summary = json.dumps(response_data.get("promptFeedback", response_data))[:300]
            raise VlmTransientError(f"Gemini 응답에 후보가 없습니다: {feedback_summary}")
        first_candidate = candidates[0]
        finish_reason = first_candidate.get("finishReason", "STOP")
        if finish_reason == "RECITATION" and attempt_idx + 1 < len(attempt_plan):
            continue
        break

    candidate_parts = first_candidate.get("content", {}).get("parts", [])
    response_text = "".join(part.get("text", "") for part in candidate_parts if not part.get("thought"))
    if finish_reason in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST") or (
        finish_reason == "MAX_TOKENS" and not response_text.strip()
    ):
        raise VlmTransientError(f"Gemini 비정상 종료 (finishReason={finish_reason})")
    if strip_line_marker:
        response_text = re.sub(r"(?m)^\[L\]\s?", "", response_text)
    if not response_text.strip():
        raise VlmTransientError(f"Gemini 빈 응답 반환 (finishReason={finish_reason})")
    usage_metadata = response_data.get("usageMetadata", {})
    total_tokens = int(usage_metadata.get("totalTokenCount", 0))
    prompt_tokens = int(usage_metadata.get("promptTokenCount", 0))
    candidate_tokens = int(usage_metadata.get("candidatesTokenCount", 0))
    thought_tokens = int(usage_metadata.get("thoughtsTokenCount", 0))
    uncertainty = _extract_uncertainty_metrics(first_candidate)
    return VlmResult(
        text=response_text.strip(),
        model=used_model,
        provider="gemini",
        tokens=total_tokens,
        seconds=time.monotonic() - start_time,
        prompt_tokens=prompt_tokens,
        candidate_tokens=candidate_tokens,
        thought_tokens=thought_tokens,
        avg_logprobs=uncertainty.avg_logprobs,
        min_logprob=uncertainty.min_logprob,
        perplexity=uncertainty.perplexity,
        confidence=uncertainty.confidence,
    )


def gemini_models() -> list[str]:
    response_data = _get(f"{GEMINI_BASE}/models?pageSize=200", {"x-goog-api-key": gemini_key()})
    return sorted(
        model_entry["name"].removeprefix("models/")
        for model_entry in response_data.get("models", [])
        if "generateContent" in model_entry.get("supportedGenerationMethods", [])
    )


def _vllm_chat(base_url: str, model: str, content: list[dict], *, timeout: float, temperature: float) -> VlmResult:
    url = f"{base_url.rstrip('/')}/chat/completions"
    payload = {"model": model, "temperature": temperature, "messages": [{"role": "user", "content": content}]}
    headers = {}
    if os.environ.get("VLLM_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['VLLM_API_KEY']}"
    start_time = time.monotonic()
    response_data = _post(url, payload, headers, timeout)
    first_choice = response_data.get("choices", [{}])[0]
    response_text = first_choice.get("message", {}).get("content", "") or ""
    total_tokens = int(response_data.get("usage", {}).get("total_tokens", 0))
    uncertainty = _extract_uncertainty_metrics(first_choice)
    return VlmResult(
        text=response_text.strip(),
        model=model,
        provider="vllm",
        tokens=total_tokens,
        seconds=time.monotonic() - start_time,
        avg_logprobs=uncertainty.avg_logprobs,
        min_logprob=uncertainty.min_logprob,
        perplexity=uncertainty.perplexity,
        confidence=uncertainty.confidence,
    )


def vllm_models(base_url: str = DEFAULT_VLLM_URL) -> list[str]:
    response_data = _get(f"{base_url.rstrip('/')}/models", {})
    return [model_entry["id"] for model_entry in response_data.get("data", [])]


@dataclass(frozen=True, slots=True)
class VerificationOutcome:
    """방식 B 2단계 불일치 재검증 결과 객체 (튜플 언패킹 및 속성 접근 동시 지원)."""

    result: VlmResult
    disagreements: list[Disagreement]
    second_call: bool

    def __iter__(self):
        yield self.result
        yield self.disagreements
        yield self.second_call


@dataclass
class Vlm:
    """Gemini 및 vLLM 프로바이더를 단일 인터페이스로 제어하는 VLM 클라이언트."""

    provider: str = "gemini"
    model: str = ""
    base_url: str = DEFAULT_VLLM_URL
    timeout: float = 180.0
    temperature: float = 0.0
    seed: int | None = 42
    thinking_budget: int | None = None

    def __post_init__(self) -> None:
        if self.provider not in ("gemini", "vllm"):
            raise VlmPreconditionError(f"지원하지 않는 provider: {self.provider}")
        if not self.model:
            self.model = DEFAULT_GEMINI_MODEL if self.provider == "gemini" else DEFAULT_VLLM_MODEL

    def call_prompt(
        self,
        prompt: str,
        *,
        image: Path | None = None,
        json_mode: bool = False,
        thinking_budget: int | None = None,
    ) -> VlmResult:
        """텍스트 단독(image=None) 또는 이미지+텍스트(image=Path) 프롬프트를 실행한다."""
        effective_budget = thinking_budget if thinking_budget is not None else self.thinking_budget
        if image is None:
            if self.provider == "gemini":
                return _gemini_generate(
                    self.model,
                    [{"text": prompt}],
                    json_mode=json_mode,
                    timeout=self.timeout,
                    temperature=self.temperature,
                    seed=self.seed,
                    thinking_budget=effective_budget,
                )
            return _vllm_chat(
                self.base_url,
                self.model,
                [{"type": "text", "text": prompt}],
                timeout=self.timeout,
                temperature=self.temperature,
            )

        mime_type, encoded_image = _b64(image)
        if self.provider == "gemini":
            parts = [{"inline_data": {"mime_type": mime_type, "data": encoded_image}}, {"text": prompt}]
            return _gemini_generate(
                self.model,
                parts,
                json_mode=json_mode,
                timeout=self.timeout,
                temperature=self.temperature,
                seed=self.seed,
                thinking_budget=effective_budget,
            )
        message_content = [
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded_image}"}},
            {"type": "text", "text": prompt},
        ]
        return _vllm_chat(
            self.base_url, self.model, message_content, timeout=self.timeout, temperature=self.temperature
        )

    def _call(self, image: Path, prompt: str, json_mode: bool = False) -> VlmResult:
        return self.call_prompt(prompt, image=image, json_mode=json_mode)

    def transcribe(self, image: Path, hint: str = "", style: str = "strict") -> VlmResult:
        """단독(hint='') 또는 방식 A(단일 패스 힌트 포함) 전사를 수행한다."""
        hint_template = HINT_STYLES[style]
        stripped_hint = hint.strip()
        prompt = TRANSCRIBE_PROMPT + (hint_template.format(hint=stripped_hint) if stripped_hint else "")
        transcription_result = self._call(image, prompt)
        transcription_result.text = strip_outer_fence(transcription_result.text)
        return transcription_result

    def verify(
        self,
        image: Path,
        draft_md: str,
        ocr_text: str,
        *,
        max_items: int = 30,
    ) -> VerificationOutcome:
        """방식 B 2단계: 이미 생성된 VLM 1차 전사본(draft_md)과 OCR 텍스트를 대조해 불일치가 있으면 재검증한다."""
        disagreements = extract_disagreements(draft_md, ocr_text, max_items=max_items)
        if not disagreements:
            return VerificationOutcome(
                result=VlmResult(text=draft_md, model=self.model, provider=self.provider),
                disagreements=[],
                second_call=False,
            )
        prompt = VERIFY_PROMPT.format(
            draft=draft_md.strip(),
            count=len(disagreements),
            disagreements=format_disagreements(disagreements),
        )
        verified_result = self._call(image, prompt)
        verified_result.text = strip_outer_fence(verified_result.text)
        return VerificationOutcome(
            result=verified_result,
            disagreements=disagreements,
            second_call=True,
        )

    def transcribe_contrastive(
        self,
        image: Path,
        ocr_text: str,
        max_items: int = 30,
        *,
        draft_checkpoint: Path | None = None,
    ) -> ContrastiveResult:
        """방식 B(대조형): 1차 이미지 단독 전사 → OCR과 토큰/구간 정렬 → 불일치 구간 2차 이미지 재검증."""
        from handcrafted.atomic import atomic_write_text, valid_nonempty_file

        if draft_checkpoint is not None and valid_nonempty_file(draft_checkpoint):
            draft_result = VlmResult(
                text=draft_checkpoint.read_text(encoding="utf-8").strip(),
                model=self.model,
                provider=self.provider,
            )
        else:
            draft_result = self.transcribe(image, hint="")
            if draft_checkpoint is not None:
                atomic_write_text(draft_checkpoint, draft_result.text + "\n")
        verification_outcome = self.verify(image, draft_result.text, ocr_text, max_items=max_items)
        return ContrastiveResult(
            draft=draft_result,
            final=verification_outcome.result,
            disagreements=verification_outcome.disagreements,
            second_call=verification_outcome.second_call,
        )

    def transcribe_self_correct(self, image: Path, prev_md: str, failed_rules: list[str]) -> VlmResult:
        """프로덕션(`hc vlm`) 전용 1회 자기교정: 9대 무인 규칙 불합격 사유를 피드백해 재전사한다."""
        formatted_failed_rules = "\n".join(f"- {rule}" for rule in failed_rules) or "- 9대 자동 검증 규칙 미통과"
        prompt = SELF_CORRECT_PROMPT.format(failed_rules=formatted_failed_rules, draft=prev_md.strip())
        corrected_result = self._call(image, prompt)
        corrected_result.text = strip_outer_fence(corrected_result.text)
        return corrected_result

    def classify(self, image: Path) -> list[str]:
        """페이지 이미지에 포함된 8대 문서 요소 목록을 분류한다."""
        classification_result = self._call(image, CLASSIFY_PROMPT, json_mode=True)
        return parse_elements(classification_result.text)

    def models(self) -> list[str]:
        """프로바이더에서 사용 가능한 모델 목록을 반환한다."""
        return gemini_models() if self.provider == "gemini" else vllm_models(self.base_url)
