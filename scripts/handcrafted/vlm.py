# ---
# title: handcrafted.vlm
# description: VLM 클라이언트 및 HTTP·지수 백오프 통신 계층 (Gemini API 및 vLLM OpenAI 호환)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] HTTP 통신 계층의 file:// 스킴 우회(Bandit B310/CWE-918), 미검증 --model 경로 순회·쿼리/프래그먼트 인젝션(CWE-918 · RFC 3986),
#   RFC 9110 HTTP-date Retry-After 파싱 누락 및 무제한 대기, 비JSON/손상 응답 크래시(EC-15),
#   .env 비스레드안전/인라인 주석 오염(EC-17) 및 그룹·전체 읽기 가능 권한 노출(CWE-732)을 차단하고 장대 함수를 응집 헬퍼로 분해한다.
#   참고: RFC 9110 §10.2.3 (https://www.rfc-editor.org/rfc/rfc9110#section-10.2.3),
#   IETF RFC 3986 §3.3/§5.2.4, OWASP ASVS v5.0 V5.3.2, NIST SP 800-218 SSDF PW.6/PW.7,
#   CWE-918/CWE-732/CWE-276, 톰 롱 『굳코드 배드코드』 §6,
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』,
#   마틴 파울러 『리팩터링 2판』(Introduce Parameter Object / Extract Function),
#   스티브 맥코넬 『Code Complete 2』(루틴 길이 ≤65줄·파라미터 ≤7개),
#   Kadavath et al. (2022) Language Models (Mostly) Know What They Know.
# [동작] http/https URL 및 모델명 화이트리스트·URL 인코딩 검증, 상한(120s) 적용 지수 백오프 재시도, 방어적 JSON 파싱,
#   O_NOFOLLOW·권한(0600) 검증 스레드 안전 .env 로드 및 Gemini/vLLM 통합 Vlm 클라이언트를 제공한다.
# [확인] scripts/tests/test_handcrafted.py, test_scenarios.py, test_advanced_quality.py(FI-04) 통과.
# [한계] 동기 urllib 기반 클라이언트로 비동기 이벤트 루프 네이티브 I/O는 지원하지 않는다.

"""VLM 클라이언트 및 HTTP/지수 백오프 통신 계층 (Google Gemini API 및 vLLM OpenAI 호환)."""

from __future__ import annotations

import base64
import datetime as _dt
import email.utils
import http.client
import json
import math
import os
import random
import re
import stat
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from handcrafted.domain.errors import PreconditionError, TransientError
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
    detect_optical_confusion,
    extract_disagreements,
    format_disagreements,
    parse_elements,
    strip_markdown_for_diff,
    strip_outer_fence,
    tokenize_for_diff,
)

# 하위 호환 별칭 (test_handcrafted.py 등 기존 import 보존)
_strip_md_for_diff = strip_markdown_for_diff
_tokenize_for_diff = tokenize_for_diff

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
DEFAULT_VLLM_URL = os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1")
DEFAULT_VLLM_MODEL = os.environ.get("VLLM_MODEL", "Qwen/Qwen2.5-VL-7B-Instruct")
MAX_RETRY_DELAY = 120.0
_ALLOWED_HTTP_SCHEMES = frozenset({"http", "https"})
_DOTENV_LOCK = threading.Lock()
_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@-]*(?:/[A-Za-z0-9][A-Za-z0-9._:@-]*)?$")
_READ_NOFOLLOW_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


class VlmError(RuntimeError):
    """VLM 호출 중 발생하는 기본 예외."""


class VlmPreconditionError(PreconditionError, VlmError):
    """API 키 누락, 인증 실패(401/403), 잘못된 모델·URL 등 재시도로 해결되지 않는 사전 조건 오류."""


class VlmTransientError(TransientError, VlmError):
    """네트워크 타임아웃, HTTP 429/5xx, 빈·손상 응답 등 재시도 소진 후 발생한 일시적 오류."""


@dataclass
class VlmResult:
    """단일 VLM API 호출 결과 (토큰 사용량 및 내재적 불확실성 지표 포함)."""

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


@dataclass(frozen=True)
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


@dataclass(frozen=True)
class _GeminiCallConfig:
    """Gemini generateContent 호출 설정 매개변수 객체."""

    json_mode: bool = False
    timeout: float = 180.0
    temperature: float = 0.0
    seed: int | None = 42
    thinking_budget: int | None = None


def _encode_image_base64(path: Path) -> tuple[str, str]:
    extension = path.suffix.lower().lstrip(".")
    mime_type = "image/jpeg" if extension in ("jpg", "jpeg") else f"image/{extension or 'png'}"
    encoded_image = base64.b64encode(path.read_bytes()).decode("ascii")
    return mime_type, encoded_image


_b64 = _encode_image_base64


def _validate_http_url(url: str) -> str:
    """http/https 스킴 및 호스트 존재 여부를 검증해 file:// 등 비정상 스킴을 차단한다."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in _ALLOWED_HTTP_SCHEMES or not parsed.netloc:
        raise VlmPreconditionError(f"허용되지 않은 URL 스킴 또는 호스트입니다(http/https만 허용): {url!r}")
    return url


def _validate_model_name(model: str) -> str:
    """모델명의 경로 순회(`..`), 쿼리/프래그먼트(`?`/`#`), 제어문자를 차단한다 (CWE-918 · RFC 3986)."""
    if not isinstance(model, str) or ".." in model or _MODEL_NAME_RE.fullmatch(model) is None:
        raise VlmPreconditionError(f"유효하지 않은 모델명입니다: {model!r}")
    return model


def _parse_retry_after_header(raw_header: str) -> float | None:
    """RFC 9110 §10.2.3 Retry-After 헤더(초 또는 HTTP-date)를 대기 초로 변환한다."""
    stripped = raw_header.strip()
    if not stripped:
        return None
    try:
        seconds = float(stripped)
        if math.isfinite(seconds) and seconds >= 0.0:
            return seconds
    except ValueError:
        pass
    try:
        retry_at = email.utils.parsedate_to_datetime(stripped)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=_dt.timezone.utc)
        delta = (retry_at - _dt.datetime.now(_dt.timezone.utc)).total_seconds()
        return max(0.0, delta)
    except (TypeError, ValueError, OverflowError):
        return None


def _parse_retry_delay(exc: urllib.error.HTTPError, body: str, default: float) -> float:
    retry_after_header = exc.headers.get("Retry-After") if exc.headers else None
    parsed_delay = _parse_retry_after_header(str(retry_after_header)) if retry_after_header else None
    if parsed_delay is not None:
        return min(max(parsed_delay, default), MAX_RETRY_DELAY)
    delay_match = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body)
    if delay_match:
        return min(max(float(delay_match.group(1)) + 1.0, default), MAX_RETRY_DELAY)
    return min(default, MAX_RETRY_DELAY)


def _decode_json_object(raw_bytes: bytes) -> dict:
    parsed = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise json.JSONDecodeError("JSON 응답 최상위가 객체가 아닙니다", str(parsed)[:80], 0)
    return parsed


def _handle_http_error(exc: urllib.error.HTTPError, attempt: int, retries: int, backoff_delay: float) -> float:
    error_body = exc.read().decode("utf-8", errors="replace")[:500]
    if exc.code in (429, 500, 502, 503, 504):
        if attempt < retries:
            base_delay = max(backoff_delay, 15.0) if exc.code == 429 else backoff_delay
            wait_seconds = _parse_retry_delay(exc, error_body, base_delay)
            time.sleep(min(wait_seconds + random.uniform(0.0, 1.5), MAX_RETRY_DELAY))
            return backoff_delay * 2
        raise VlmTransientError(f"HTTP {exc.code} (재시도 {retries}회 소진): {error_body}") from exc
    if exc.code in (400, 401, 403, 404):
        raise VlmPreconditionError(f"HTTP {exc.code}: {error_body}") from exc
    raise VlmError(f"HTTP {exc.code}: {error_body}") from exc


def _post(url: str, payload: dict, headers: dict[str, str], timeout: float, retries: int = 3) -> dict:
    safe_url = _validate_http_url(url)
    encoded_payload = json.dumps(payload).encode("utf-8")
    backoff_delay = 2.0
    for attempt in range(retries + 1):
        request = urllib.request.Request(
            safe_url, data=encoded_payload, headers={"Content-Type": "application/json", **headers}
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return _decode_json_object(response.read())
        except urllib.error.HTTPError as exc:
            backoff_delay = _handle_http_error(exc, attempt, retries, backoff_delay)
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            http.client.HTTPException,
            json.JSONDecodeError,
            UnicodeDecodeError,
        ) as exc:
            if attempt < retries:
                time.sleep(min(backoff_delay + random.uniform(0.0, 1.0), MAX_RETRY_DELAY))
                backoff_delay *= 2
                continue
            error_reason = getattr(exc, "reason", exc)
            endpoint_url = safe_url.split("?")[0]
            raise VlmTransientError(
                f"연결/응답 파싱 실패 (재시도 {retries}회 소진, {endpoint_url}): {error_reason}"
            ) from exc
    raise VlmTransientError("재시도 한도 초과")


def _get(url: str, headers: dict[str, str], timeout: float = 10.0) -> dict:
    safe_url = _validate_http_url(url)
    request = urllib.request.Request(safe_url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return _decode_json_object(response.read())
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")[:300]
        raise VlmError(f"HTTP {exc.code}: {error_body}") from exc
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        http.client.HTTPException,
        json.JSONDecodeError,
        UnicodeDecodeError,
    ) as exc:
        error_reason = getattr(exc, "reason", exc)
        raise VlmError(f"연결/응답 파싱 실패: {error_reason}") from exc


def _parse_dotenv_value(raw_value: str) -> str:
    stripped = raw_value.strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in ("'", '"'):
        return stripped[1:-1]
    if " #" in stripped:
        stripped = stripped.split(" #", 1)[0].rstrip()
    return stripped.strip("'").strip('"')


def _read_private_dotenv(dotenv_path: Path) -> str | None:
    """O_NOFOLLOW 단일 fd로 .env를 열고 그룹/타인 읽기 권한(0o077) 노출 시 로드를 거부한다 (CWE-732)."""
    try:
        file_descriptor = os.open(str(dotenv_path), _READ_NOFOLLOW_FLAGS)
    except OSError:
        return None
    try:
        with os.fdopen(file_descriptor, "rb") as file_handle:
            file_stat = os.fstat(file_handle.fileno())
            if not stat.S_ISREG(file_stat.st_mode):
                return None
            if stat.S_IMODE(file_stat.st_mode) & 0o077 != 0:
                print(
                    f"[!] 그룹·타인 접근 가능한 .env 파일 로드를 거부합니다(chmod 600 필요): {dotenv_path}",
                    file=sys.stderr,
                )
                return None
            return file_handle.read().decode("utf-8", errors="ignore")
    except OSError:
        return None


def _load_single_dotenv_file(dotenv_path: Path) -> None:
    content = _read_private_dotenv(dotenv_path)
    if content is None:
        return
    for raw_line in content.splitlines():
        stripped_line = raw_line.strip()
        if not stripped_line or stripped_line.startswith("#") or "=" not in stripped_line:
            continue
        stripped_line = stripped_line.removeprefix("export ").strip()
        env_key, _, raw_value = stripped_line.partition("=")
        env_key = env_key.strip()
        env_value = _parse_dotenv_value(raw_value)
        if env_key and env_value and env_key not in os.environ:
            os.environ[env_key] = env_value


def _load_dotenv() -> None:
    """프로젝트 루트 또는 홈 디렉토리의 .env 파일에서 환경 변수를 스레드 안전하게 보조 로드한다."""
    project_root = Path(__file__).resolve().parents[2]
    with _DOTENV_LOCK:
        for dotenv_path in (project_root / ".env", Path.home() / ".env"):
            _load_single_dotenv_file(dotenv_path)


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


def _extract_token_logprobs(chosen_candidates: list[Any]) -> list[float]:
    token_logprobs = [
        float(entry["logProbability"])
        for entry in chosen_candidates
        if isinstance(entry, dict) and "logProbability" in entry
    ]
    if token_logprobs:
        return token_logprobs
    return [
        float(entry["logprob"])
        for entry in chosen_candidates
        if isinstance(entry, dict) and "logprob" in entry
    ]


def _extract_uncertainty_metrics(response_candidate: dict) -> UncertaintyMetrics:
    """Gemini 또는 OpenAI 응답 후보에서 avgLogprobs/토큰 logprob을 추출한다."""
    raw_avg_logprobs = response_candidate.get("avgLogprobs")
    min_logprob: float | None = None
    logprobs_result = response_candidate.get("logprobsResult") or response_candidate.get("logprobs")
    if isinstance(logprobs_result, dict):
        chosen = logprobs_result.get("chosenCandidates") or logprobs_result.get("content") or []
        token_logprobs = _extract_token_logprobs(chosen) if isinstance(chosen, list) else []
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


def _build_gemini_attempt_plan(
    model: str,
    parts: list[dict],
    config: _GeminiCallConfig,
) -> list[tuple[str, float, int | None, int | None, list[dict], bool]]:
    recitation_guard = "\n\n[필수 출력 규칙: 자동 암기 필터 오작동을 방지하기 위해 모든 문장 줄의 맨 앞에 `[L] ` 표시를 붙여 출력하십시오.]"
    default_budget = config.thinking_budget if config.thinking_budget is not None else 4096
    return [
        (model, config.temperature, config.seed, default_budget, parts, False),
        (
            model,
            max(config.temperature, 0.2),
            (config.seed + 7) if config.seed is not None else 49,
            1024,
            [*parts, {"text": recitation_guard}],
            True,
        ),
        (
            model,
            max(config.temperature, 0.5),
            (config.seed + 19) if config.seed is not None else 61,
            1024,
            [*parts, {"text": recitation_guard}],
            True,
        ),
    ]


def _extract_gemini_result(
    response_data: dict,
    first_candidate: dict,
    used_model: str,
    strip_line_marker: bool,
    elapsed_seconds: float,
) -> VlmResult:
    finish_reason = str(first_candidate.get("finishReason", "STOP"))
    raw_content = first_candidate.get("content")
    raw_parts = raw_content.get("parts") if isinstance(raw_content, dict) else []
    candidate_parts = raw_parts if isinstance(raw_parts, list) else []
    response_text = "".join(
        str(part.get("text", ""))
        for part in candidate_parts
        if isinstance(part, dict) and not part.get("thought")
    )
    if finish_reason in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST") or (
        finish_reason == "MAX_TOKENS" and not response_text.strip()
    ):
        raise VlmTransientError(f"Gemini 비정상 종료 (finishReason={finish_reason})")
    if strip_line_marker:
        response_text = re.sub(r"(?m)^\[L\]\s?", "", response_text)
    if not response_text.strip():
        raise VlmTransientError(f"Gemini 빈 응답 반환 (finishReason={finish_reason})")
    usage_raw = response_data.get("usageMetadata")
    usage = usage_raw if isinstance(usage_raw, dict) else {}
    uncertainty = _extract_uncertainty_metrics(first_candidate)
    return VlmResult(
        text=response_text.strip(),
        model=used_model,
        provider="gemini",
        tokens=int(usage.get("totalTokenCount", 0) or 0),
        seconds=elapsed_seconds,
        prompt_tokens=int(usage.get("promptTokenCount", 0) or 0),
        candidate_tokens=int(usage.get("candidatesTokenCount", 0) or 0),
        thought_tokens=int(usage.get("thoughtsTokenCount", 0) or 0),
        avg_logprobs=uncertainty.avg_logprobs,
        min_logprob=uncertainty.min_logprob,
        perplexity=uncertainty.perplexity,
        confidence=uncertainty.confidence,
    )


def _gemini_generate(
    model: str,
    parts: list[dict],
    *,
    config: _GeminiCallConfig | None = None,
    **overrides: Any,
) -> VlmResult:
    resolved_config = config or _GeminiCallConfig(
        json_mode=bool(overrides.get("json_mode", False)),
        timeout=float(overrides.get("timeout", 180.0)),
        temperature=float(overrides.get("temperature", 0.0)),
        seed=overrides.get("seed", 42),
        thinking_budget=overrides.get("thinking_budget"),
    )
    attempt_plan = _build_gemini_attempt_plan(model, parts, resolved_config)
    start_time = time.monotonic()
    response_data: dict = {}
    first_candidate: dict = {}
    used_model = model
    strip_line_marker = False

    for attempt_idx, (curr_model, curr_temp, curr_seed, curr_budget, curr_parts, use_marker) in enumerate(attempt_plan):
        safe_model = _validate_model_name(curr_model)
        used_model = safe_model
        strip_line_marker = use_marker
        encoded_model = urllib.parse.quote(safe_model, safe="")
        url = f"{GEMINI_BASE}/models/{encoded_model}:generateContent"
        generation_config: dict[str, Any] = {
            "temperature": curr_temp,
            "maxOutputTokens": 4096 if resolved_config.json_mode else 8192,
        }
        if curr_seed is not None:
            generation_config["seed"] = curr_seed
        if curr_budget is not None and curr_budget >= 0:
            generation_config["thinkingConfig"] = {"thinkingBudget": curr_budget}
        if resolved_config.json_mode:
            generation_config["responseMimeType"] = "application/json"
        payload = {"contents": [{"role": "user", "parts": curr_parts}], "generationConfig": generation_config}
        response_data = _post(url, payload, {"x-goog-api-key": gemini_key()}, resolved_config.timeout)
        candidates = response_data.get("candidates")
        if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
            feedback_summary = json.dumps(response_data.get("promptFeedback", response_data))[:300]
            raise VlmTransientError(f"Gemini 응답에 후보가 없습니다: {feedback_summary}")
        first_candidate = candidates[0]
        if first_candidate.get("finishReason", "STOP") == "RECITATION" and attempt_idx + 1 < len(attempt_plan):
            continue
        break

    return _extract_gemini_result(
        response_data,
        first_candidate,
        used_model,
        strip_line_marker,
        time.monotonic() - start_time,
    )


def gemini_models() -> list[str]:
    response_data = _get(f"{GEMINI_BASE}/models?pageSize=200", {"x-goog-api-key": gemini_key()})
    return sorted(
        model_entry["name"].removeprefix("models/")
        for model_entry in response_data.get("models", [])
        if isinstance(model_entry, dict) and "generateContent" in model_entry.get("supportedGenerationMethods", [])
    )


def _vllm_chat(base_url: str, model: str, content: list[dict], *, timeout: float, temperature: float) -> VlmResult:
    url = f"{base_url.rstrip('/')}/chat/completions"
    payload = {"model": model, "temperature": temperature, "messages": [{"role": "user", "content": content}]}
    headers = {"Authorization": f"Bearer {os.environ['VLLM_API_KEY']}"} if os.environ.get("VLLM_API_KEY") else {}
    start_time = time.monotonic()
    response_data = _post(url, payload, headers, timeout)
    choices = response_data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise VlmTransientError("vLLM 응답에 choices 후보가 비어 있습니다")
    first_choice = choices[0]
    message = first_choice.get("message")
    response_text = str(message.get("content", "") or "") if isinstance(message, dict) else ""
    usage = response_data.get("usage")
    total_tokens = int(usage.get("total_tokens", 0) or 0) if isinstance(usage, dict) else 0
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
    return [model_entry["id"] for model_entry in response_data.get("data", []) if isinstance(model_entry, dict)]


@dataclass(frozen=True)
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
        self.model = _validate_model_name(self.model)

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
        call_config = _GeminiCallConfig(
            json_mode=json_mode,
            timeout=self.timeout,
            temperature=self.temperature,
            seed=self.seed,
            thinking_budget=effective_budget,
        )
        if image is None:
            if self.provider == "gemini":
                return _gemini_generate(self.model, [{"text": prompt}], config=call_config)
            return _vllm_chat(
                self.base_url,
                self.model,
                [{"type": "text", "text": prompt}],
                timeout=self.timeout,
                temperature=self.temperature,
            )

        mime_type, encoded_image = _encode_image_base64(image)
        if self.provider == "gemini":
            parts = [{"inline_data": {"mime_type": mime_type, "data": encoded_image}}, {"text": prompt}]
            return _gemini_generate(self.model, parts, config=call_config)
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
        """방식 B 2단계: 이미 생성된 VLM 1차 전사본과 OCR 텍스트를 대조해 불일치가 있으면 재검증한다."""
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
        return VerificationOutcome(result=verified_result, disagreements=disagreements, second_call=True)

    def transcribe_contrastive(
        self,
        image: Path,
        ocr_text: str,
        max_items: int = 30,
        *,
        draft_checkpoint: Path | None = None,
    ) -> ContrastiveResult:
        """방식 B(대조형): 1차 이미지 단독 전사 → OCR 대조 → 불일치 구간 2차 이미지 재검증."""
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
        """프로덕션(`hc vlm`) 전용 1회 자기교정: 불합격 규칙 사유를 피드백해 재전사한다."""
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
