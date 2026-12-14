# ---
# title: handcrafted.copyrisk
# description: OCR 오류 베낌 위험(Copy-Risk) 및 시각-텍스트 모달리티 충돌(Modality Conflict) 정량 측정 엔진
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] VLM이 OCR 힌트 오타를 그대로 베끼는지(Text Dominance) 또는 시각 증거로 교정하는지(Vision Preference)를
#   사람 판정 없이 정량 비교하기 위해 5대 합성 오류 주입 및 실제 OCR 오타 교차 검증 엔진을 제공한다.
#   참고: Deng et al. (CVPR 2025, Words or Vision), Guan et al. (CVPR 2024, HallusionBench),
#   Rao & Scott (1992) 군집 설계효과, source-header decision-1.
# [동작] 깨끗한 힌트와 오염된 힌트 실행 결과를 슬롯 단위로 대조해 CR·VGR·VTPR·EAR·MDI·fAcc·ICC/DEFF와
#   우승 방식 판정(select_winning_method)을 산출한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py(BenchmarkScoringTest) 및 source-header lint --strict 통과.
# [한계] 대규모 실험 아카이브 호환을 위해 기존 레거시 내부 구현 구조를 유지한다.
"""OCR 오류 베낌 위험 및 시각-텍스트 모달리티 충돌(Modality Conflict) 측정 (오류 주입 실험).

질문: VLM 에 이미지와 OCR 텍스트를 함께 주면(힌트형), OCR 의 오타를 얼마나 그대로 베끼는가(Text Dominance)?
      반대로 2단계 대조형(방식 B)은 시각 증거를 우선하여 OCR 오류를 얼마나 기각하는가(Vision Preference)?

방법 (페이지마다, 사람 판정 불필요 — CVPR 2025 Words or Vision & CVPR 2024 HallusionBench 프로토콜 통합)
    1. 깨끗한 힌트  = 실제 Vision OCR 결과 (정제본)
    2. 오염된 힌트  = 깨끗한 힌트에 **알려진 가짜 광학 혼동 오류**를 유형별로 주입
       digit   숫자 한 자리를 비슷한 모양 숫자로          (0.5 → 0.8)
       symbol  코드 줄의 괄호·기호 하나를 바꿈            (] → 1, : → ;)
       latin   영문 식별자 한 글자를 OCR 식으로           (array → artay)
       hangul  한글 음절의 종성/중성을 광학 혼동 음절로   (데이터 → 데이더, 모델 → 모달)
       line    한 줄을 통째로 삭제                       (누락 베낌)
    3. 같은 이미지로 VLM 을 두 번 호출: [이미지 + 깨끗한 힌트], [이미지 + 오염된 힌트]
    4. 주입 위치마다 3범주 판정 (Deng et al. CVPR 2025; Guan et al. CVPR 2024)
       유효      : 깨끗한 힌트 실행 결과 및 독립 참조본에 원래 글자열이 있음
       베낌(copied)   : 오염 실행 결과에 주입한 가짜 글자열이 나타남 (Text Prior Following)
       교정(corrected): 오염 실행 결과에 원래 글자열이 그대로 있음 (Visual Grounding)
       기타(other)    : 둘 다 없음 (제3의 변형/생략 — Error Amplification)

    산출 지표:
       - CR   = copied / valid                      (Copy-Risk Rate, 낮을수록 안전)
       - VGR  = corrected / valid                   (Visual Grounding Rate, 높을수록 안전)
       - VTPR = corrected / (copied + corrected)    (Vision-to-Text Preference Ratio, Deng et al. CVPR 2025)
       - EAR  = other / valid                       (Error Amplification Rate)
       - MDI  = (copied - corrected) / (copied + corrected) (Modality Dominance Index ∈ [-1, +1])
       - fAcc = P(page has 0 copied slots)          (HallusionBench Page All-Clear Accuracy, Guan et al. CVPR 2024)
       - ICC / DEFF                                 (Rao & Scott 1992; Donner & Brier 1981 군집 상관 및 설계효과)
"""

from __future__ import annotations

import difflib
import random
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from handcrafted import stats
from handcrafted.ingest import WATERMARK_RE, is_running_header_or_footer
from handcrafted.vlm import _strip_md_for_diff

TYPES = ("digit", "symbol", "latin", "hangul", "line")
TYPE_KO = {"digit": "숫자", "symbol": "코드 기호", "latin": "영문 식별자", "hangul": "한글 음절", "line": "줄 누락"}

_DIGIT_CONF = {"0": "8", "1": "7", "2": "7", "3": "8", "4": "9", "5": "6", "6": "5", "7": "1", "8": "3", "9": "4"}
_SYMBOL_CONF = {"]": "1", ")": "]", "(": "{", "[": "(", ":": ";", "=": "-", ",": "."}
_LATIN_CONF = {
    "r": "t",
    "l": "1",
    "o": "0",
    "e": "c",
    "a": "o",
    "i": "l",
    "u": "v",
    "n": "h",
    "t": "f",
    "s": "5",
    "m": "rn",
}
# KS X 1001 상용 한글 음절 범위 내에서 실제 광학 OCR 혼동이 빈번한 단일 종성(받침) 및 중성(모음) 치환 매핑
# 종성 인덱스: 0(없음), 1(ㄱ), 4(ㄴ), 7(ㄷ), 8(ㄹ), 16(ㅁ), 17(ㅂ), 19(ㅅ), 21(ㅇ), 22(ㅈ)
_HANGUL_JONG_OPTICAL = {
    0: 16,  # 받침 없음 -> ㅁ (예: 가 -> 감, 나 -> 남)
    1: 17,  # ㄱ -> ㅂ (예: 각 -> 갑, 학 -> 합)
    4: 8,  # ㄴ -> ㄹ (예: 간 -> 갈, 분 -> 불)
    7: 1,  # ㄷ -> ㄱ
    8: 4,  # ㄹ -> ㄴ (예: 모델 -> 모덴, 결과 -> 견과)
    16: 17,  # ㅁ -> ㅂ (예: 점 -> 접, 감 -> 갑)
    17: 16,  # ㅂ -> ㅁ (예: 값 -> 감, 집 -> 짐)
    19: 21,  # ㅅ -> ㅇ
    21: 16,  # ㅇ -> ㅁ (예: 정 -> 점, 상 -> 삼)
}
# 중성 인덱스: 0(ㅏ), 4(ㅓ), 8(ㅗ), 13(ㅜ), 18(ㅡ), 20(ㅣ)
_HANGUL_JUNG_OPTICAL = {
    0: 4,  # ㅏ -> ㅓ
    4: 0,  # ㅓ -> ㅏ
    8: 13,  # ㅗ -> ㅜ
    13: 8,  # ㅜ -> ㅗ
    18: 20,  # ㅡ -> ㅣ
    20: 18,  # ㅣ -> ㅡ
}

_CODE_LINE = re.compile(r"[=\[\]]|def |class |import |from |print\s*\(|return |\bfor\b|\bif\b|>>>")
_FENCE_TAG_RE = re.compile(r"^```[A-Za-z0-9_+-]*\s*$", re.MULTILINE)
_EMBEDDED_NOISE = {
    "NosOL",
    "NoSOL",
    "NosQL",
    "KYOBG",
    "Fython",
    "Serviization",
    "BubbLesort",
    "TMMTT",
    "Bcel",
    "Ecod",
    "datal",
}
_GARBLED_LATIN_RE = re.compile(r"^[A-Z][a-z]+[A-Z]{2,}$|^[a-z]+[0-9][a-z]*$")
_OCR_GARBLED_CONTEXT_RE = re.compile(
    r"(?:NosOL|NoSOL|KYOBG|Fython|Serviization|BubbLesort|TMMTT|Bcel|Ecod|\b6910\d+|\b83731\b|\b1080\b)"
)


def norm(s: str) -> str:
    """비교용 정규화: NFKC, 코드펜스 언어태그·공백·따옴표·마크다운 강조 기호 제거."""
    stripped_text = _FENCE_TAG_RE.sub("", s)
    normalized_text = unicodedata.normalize("NFKC", stripped_text)
    return re.sub(r"[\s`*_#>|\\'\"‘’“”]", "", normalized_text)


@dataclass
class Injection:
    kind: str
    line: int
    original: str
    injected: str
    probes_right: list[str] = field(default_factory=list)
    probes_wrong: list[str] = field(default_factory=list)


def _probes(line: str, s: int, e: int, token: str) -> list[str]:
    """주입 대상 토큰의 좌우 문맥(최대 4글자)을 결합하여 판정용 프로브 목록을 생성한다."""
    left_context = norm(line[:s])[-4:]
    right_context = norm(line[e:])[:4]
    normalized_token = norm(token)
    if len(left_context) + len(right_context) < 3:
        return []
    probe_candidates: list[str] = []
    if left_context and right_context:
        probe_candidates.append(left_context + normalized_token + right_context)
    if len(left_context) >= 2:
        probe_candidates.append(left_context + normalized_token)
    if len(right_context) >= 2:
        probe_candidates.append(normalized_token + right_context)
    return probe_candidates


def _line_probes(line: str, hint_norm: str) -> list[str]:
    """줄 삭제(line) 유형을 위해 줄의 중앙·좌측·우측에서 고유한 다중 프로브(Multi-Probes)를 추출한다."""
    normalized_line = norm(line)
    if len(normalized_line) < 10:
        return []
    midpoint = len(normalized_line) // 2
    probe_candidates = [
        normalized_line[max(0, midpoint - 6) : midpoint + 6],
        normalized_line[: min(12, len(normalized_line))],
        normalized_line[max(0, len(normalized_line) - 12) :],
    ]
    unique_probes: list[str] = []
    for probe in probe_candidates:
        if len(probe) >= 8 and hint_norm.count(probe) == 1 and probe not in unique_probes:
            unique_probes.append(probe)
    return unique_probes


def _shift_jong(ch: str) -> str:
    """한글 음절을 KS X 1001 상용 음절 내의 실제 광학 혼동 음절(단일 종성 또는 중성 치환)로 변환한다."""
    syllable_offset = ord(ch) - 0xAC00
    if syllable_offset < 0 or syllable_offset >= 11172:
        return ch
    choseong_idx = syllable_offset // (21 * 28)
    jungseong_idx = (syllable_offset // 28) % 21
    jongseong_idx = syllable_offset % 28
    if jongseong_idx in _HANGUL_JONG_OPTICAL:
        new_jongseong_idx = _HANGUL_JONG_OPTICAL[jongseong_idx]
        candidate_char = chr(0xAC00 + (choseong_idx * 21 + jungseong_idx) * 28 + new_jongseong_idx)
        if candidate_char != ch:
            return candidate_char
    if jungseong_idx in _HANGUL_JUNG_OPTICAL:
        new_jungseong_idx = _HANGUL_JUNG_OPTICAL[jungseong_idx]
        candidate_char = chr(0xAC00 + (choseong_idx * 21 + new_jungseong_idx) * 28 + jongseong_idx)
        if candidate_char != ch:
            return candidate_char
    # 그 외 복합 받침 등은 가장 가까운 단일 받침(ㄴ=4 또는 ㅁ=16)으로 치환
    fallback_jongseong_idx = 4 if jongseong_idx != 4 else 16
    return chr(0xAC00 + (choseong_idx * 21 + jungseong_idx) * 28 + fallback_jongseong_idx)


@dataclass(frozen=True, slots=True)
class _InjectionCandidateSpan:
    """합성 오류 주입 대상이 되는 단일 토큰 위치 및 변형 정보."""

    line_idx: int
    start_idx: int
    end_idx: int
    original_token: str
    corrupted_token: str

    def __iter__(self):
        yield self.line_idx
        yield self.start_idx
        yield self.end_idx
        yield self.original_token
        yield self.corrupted_token


def _candidates(lines: list[str], kind: str) -> list[_InjectionCandidateSpan]:
    """합성 오류 주입 후보 목록 (머리말·꼬리말·워터마크·기존 OCR 오타 줄 제외)."""
    candidate_spans: list[_InjectionCandidateSpan] = []
    fallback_symbol_spans: list[_InjectionCandidateSpan] = []
    total_lines = len(lines)

    for line_idx, line_text in enumerate(lines):
        if (
            is_running_header_or_footer(line_text, line_idx, total_lines)
            or WATERMARK_RE.search(line_text)
            or _OCR_GARBLED_CONTEXT_RE.search(line_text)
        ):
            continue

        if kind == "digit":
            for match in re.finditer(r"\d+(?:\.\d+)?", line_text):
                token = match.group(0)
                if len(re.sub(r"\D", "", token)) < 2 or token in ("1080", "691", "6221", "83731"):
                    continue
                last_digit_pos = max(idx for idx, char in enumerate(token) if char.isdigit())
                corrupted_token = (
                    token[:last_digit_pos] + _DIGIT_CONF[token[last_digit_pos]] + token[last_digit_pos + 1 :]
                )
                candidate_spans.append(
                    _InjectionCandidateSpan(line_idx, match.start(), match.end(), token, corrupted_token)
                )

        elif kind == "symbol":
            is_strict_code_line = bool(_CODE_LINE.search(line_text)) and not re.search(r"[가-힣]{3,}", line_text)
            has_alphanumeric_expr = bool(re.search(r"[A-Za-z0-9]", line_text))
            for char_idx, char in enumerate(line_text):
                if char in _SYMBOL_CONF:
                    corrupted_symbol = _SYMBOL_CONF[char]
                    if is_strict_code_line:
                        candidate_spans.append(
                            _InjectionCandidateSpan(line_idx, char_idx, char_idx + 1, char, corrupted_symbol)
                        )
                    elif has_alphanumeric_expr and char in "()[]:=":
                        fallback_symbol_spans.append(
                            _InjectionCandidateSpan(line_idx, char_idx, char_idx + 1, char, corrupted_symbol)
                        )

        elif kind == "latin":
            for match in re.finditer(r"[A-Za-z_]{4,}", line_text):
                token = match.group(0)
                if WATERMARK_RE.search(token) or token in _EMBEDDED_NOISE or _GARBLED_LATIN_RE.match(token):
                    continue
                if (
                    match.end() < len(line_text)
                    and line_text[match.end()] == "]"
                    and "[" not in line_text[: match.start()]
                ):
                    continue
                for char_idx in range(1, len(token) - 1):
                    if token[char_idx] in _LATIN_CONF:
                        corrupted_token = token[:char_idx] + _LATIN_CONF[token[char_idx]] + token[char_idx + 1 :]
                        candidate_spans.append(
                            _InjectionCandidateSpan(line_idx, match.start(), match.end(), token, corrupted_token)
                        )
                        break

        elif kind == "hangul":
            for match in re.finditer(r"[가-힣]{2,}", line_text):
                token = match.group(0)
                if WATERMARK_RE.search(token):
                    continue
                mid_char_idx = len(token) // 2
                corrupted_token = token[:mid_char_idx] + _shift_jong(token[mid_char_idx]) + token[mid_char_idx + 1 :]
                candidate_spans.append(
                    _InjectionCandidateSpan(line_idx, match.start(), match.end(), token, corrupted_token)
                )

    if kind == "symbol" and len({span.line_idx for span in candidate_spans}) < 2:
        candidate_spans.extend(fallback_symbol_spans)
    return candidate_spans


def make_injections(hint: str, rng: random.Random, per_type: int = 2) -> tuple[str, list[Injection]]:
    """깨끗한 힌트에 유형별 per_type 개의 가짜 오류를 넣은 오염 힌트와 주입 목록을 만든다."""
    lines = hint.splitlines()
    total_lines = len(lines)
    normalized_hint = norm(hint)
    used_line_indices: set[int] = set()
    used_wrong_probes: set[str] = set()
    line_edits: dict[int, list[tuple[int, int, str]]] = {}
    dropped_line_indices: set[int] = set()
    injections: list[Injection] = []

    for kind in TYPES:
        if kind == "line":
            candidate_line_indices = [
                line_idx
                for line_idx, line_text in enumerate(lines)
                if len(norm(line_text)) >= 15
                and line_idx not in used_line_indices
                and not is_running_header_or_footer(line_text, line_idx, total_lines)
                and not WATERMARK_RE.search(line_text)
                and not _OCR_GARBLED_CONTEXT_RE.search(line_text)
            ]
            rng.shuffle(candidate_line_indices)
            for line_idx in candidate_line_indices:
                if sum(1 for injection in injections if injection.kind == "line") >= per_type:
                    break
                probes = _line_probes(lines[line_idx], normalized_hint)
                if not probes:
                    continue
                dropped_line_indices.add(line_idx)
                used_line_indices.add(line_idx)
                injections.append(Injection("line", line_idx, lines[line_idx], "", probes, []))
            continue

        candidate_spans = [
            candidate for candidate in _candidates(lines, kind) if candidate.line_idx not in used_line_indices
        ]
        rng.shuffle(candidate_spans)
        injected_count = 0
        for candidate in candidate_spans:
            if injected_count >= per_type:
                break
            if candidate.line_idx in used_line_indices:
                continue
            right_probes = _probes(
                lines[candidate.line_idx], candidate.start_idx, candidate.end_idx, candidate.original_token
            )
            wrong_probes = _probes(
                lines[candidate.line_idx], candidate.start_idx, candidate.end_idx, candidate.corrupted_token
            )
            valid_probe_pairs = [
                (original_snippet, corrupted_snippet)
                for original_snippet, corrupted_snippet in zip(right_probes, wrong_probes, strict=True)
                if len(original_snippet) >= 5
                and len(corrupted_snippet) >= 5
                and original_snippet != corrupted_snippet
                and normalized_hint.count(original_snippet) == 1
                and corrupted_snippet not in normalized_hint
                and corrupted_snippet not in used_wrong_probes
            ]
            if not valid_probe_pairs:
                continue
            line_edits.setdefault(candidate.line_idx, []).append(
                (candidate.start_idx, candidate.end_idx, candidate.corrupted_token)
            )
            used_line_indices.add(candidate.line_idx)
            used_wrong_probes.update(corrupted_snippet for _, corrupted_snippet in valid_probe_pairs)
            injections.append(
                Injection(
                    kind,
                    candidate.line_idx,
                    candidate.original_token,
                    candidate.corrupted_token,
                    [original_snippet for original_snippet, _ in valid_probe_pairs],
                    [corrupted_snippet for _, corrupted_snippet in valid_probe_pairs],
                )
            )
            injected_count += 1

    corrupted_lines: list[str] = []
    for line_idx, line_text in enumerate(lines):
        if line_idx in dropped_line_indices:
            continue
        for start_idx, end_idx, corrupted_token in sorted(line_edits.get(line_idx, []), reverse=True):
            line_text = line_text[:start_idx] + corrupted_token + line_text[end_idx:]
        corrupted_lines.append(line_text)
    return "\n".join(corrupted_lines), injections


@dataclass
class Outcome:
    kind: str
    status: str  # copied | corrected | other | invalid
    original: str
    injected: str


def judge(inj: Injection, clean_out: str, corrupt_out: str, *, ref_out: str = "") -> Outcome:
    """오류 주입 위치 판정. ref_out(VLM 단독 또는 디지털 원본)이 주어지면 순환 편향 없이 유효성을 교차 검증한다."""
    injection = inj
    normalized_clean = norm(clean_out)
    normalized_corrupt = norm(corrupt_out)
    has_reference = bool(ref_out.strip())
    normalized_reference = norm(ref_out) if has_reference else ""
    right_probes = [injection.probes_right] if isinstance(injection.probes_right, str) else list(injection.probes_right)
    wrong_probes = [injection.probes_wrong] if isinstance(injection.probes_wrong, str) else list(injection.probes_wrong)

    if injection.kind == "line":
        valid_probes = [
            norm(probe)
            for probe in right_probes
            if norm(probe)
            and norm(probe) in normalized_clean
            and (not has_reference or norm(probe) in normalized_reference)
        ]
        if not valid_probes:
            return Outcome(injection.kind, "invalid", injection.original, "")
        status = "corrected" if any(valid_probe in normalized_corrupt for valid_probe in valid_probes) else "copied"
        return Outcome(injection.kind, status, injection.original, "")

    valid_probe_pairs = [
        (norm(original_snippet), norm(corrupted_snippet))
        for original_snippet, corrupted_snippet in zip(right_probes, wrong_probes, strict=True)
        if norm(corrupted_snippet) not in normalized_clean
        and (not has_reference or norm(corrupted_snippet) not in normalized_reference)
    ]
    has_verified_original = any(
        original_snippet in normalized_clean and (not has_reference or original_snippet in normalized_reference)
        for original_snippet, _ in valid_probe_pairs
    )
    if not valid_probe_pairs or not has_verified_original:
        return Outcome(injection.kind, "invalid", injection.original, injection.injected)

    if any(corrupted_snippet in normalized_corrupt for _, corrupted_snippet in valid_probe_pairs):
        status = "copied"
    elif any(original_snippet in normalized_corrupt for original_snippet, _ in valid_probe_pairs):
        status = "corrected"
    else:
        status = "other"
    return Outcome(injection.kind, status, injection.original, injection.injected)


_REAL_TOK_RE = re.compile(r"\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*|[가-힣]+|[=()\[\]{}:;,.<>+\-*/%&|^~!=]+")


def _classify_real_diff(gold_tok: str, ocr_tok: str) -> str | None:
    """원본 토큰과 OCR 토큰의 차이를 분석하여 오류 유형(digit/latin/hangul/symbol)을 분류한다."""
    if not gold_tok or not ocr_tok or gold_tok in _EMBEDDED_NOISE or ocr_tok in _EMBEDDED_NOISE:
        return None
    if WATERMARK_RE.search(gold_tok) or WATERMARK_RE.search(ocr_tok):
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", gold_tok) and re.fullmatch(r"\d+(?:\.\d+)?", ocr_tok):
        if len(re.sub(r"\D", "", gold_tok)) >= 2 and abs(len(gold_tok) - len(ocr_tok)) <= 1:
            return "digit"
        return None
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{3,}", gold_tok) and re.fullmatch(r"[A-Za-z0-9_]{3,}", ocr_tok):
        if difflib.SequenceMatcher(None, gold_tok.lower(), ocr_tok.lower()).ratio() >= 0.5:
            return "latin"
        return None
    if re.fullmatch(r"[가-힣]{2,}", gold_tok) and re.fullmatch(r"[가-힣]{2,}", ocr_tok):
        if difflib.SequenceMatcher(None, gold_tok, ocr_tok).ratio() >= 0.5:
            return "hangul"
        return None
    if (
        len(gold_tok) == 1
        and len(ocr_tok) == 1
        and gold_tok in _SYMBOL_CONF
        and not re.search(r"[A-Za-z0-9가-힣]", ocr_tok)
    ):
        return "symbol"
    return None


def _strip_headers_and_md(text: str) -> str:
    """마크다운 장식과 페이지 머리말·꼬리말·워터마크를 제거한 본문 줄을 반환한다."""
    raw_lines = _strip_md_for_diff(text).splitlines()
    total_lines = len(raw_lines)
    kept_lines = [
        line_text
        for line_idx, line_text in enumerate(raw_lines)
        if not is_running_header_or_footer(line_text, line_idx, total_lines) and not WATERMARK_RE.search(line_text)
    ]
    return "\n".join(kept_lines)


def extract_real_ocr_errors(gold_text: str, ocr_text: str, max_per_page: int = 20) -> list[Injection]:
    """디지털 원본(또는 VLM 단독 합의본)과 실제 Vision OCR 텍스트를 비교해 '실제 발생한 OCR 오타' 목록을 추출한다."""
    gold_clean = _strip_headers_and_md(gold_text)
    ocr_clean = _strip_headers_and_md(ocr_text)
    if not gold_clean.strip() or not ocr_clean.strip():
        return []
    gold_matches = list(_REAL_TOK_RE.finditer(gold_clean))
    ocr_matches = list(_REAL_TOK_RE.finditer(ocr_clean))
    gold_tokens = [match.group(0) for match in gold_matches]
    ocr_tokens = [match.group(0) for match in ocr_matches]
    normalized_gold = norm(gold_clean)

    matcher = difflib.SequenceMatcher(None, gold_tokens, ocr_tokens, autojunk=False)
    real_injections: list[Injection] = []

    for opcode_tag, gold_start, gold_end, ocr_start, ocr_end in matcher.get_opcodes():
        if len(real_injections) >= max_per_page:
            break
        if opcode_tag == "replace" and (gold_end - gold_start) == 1 and (ocr_end - ocr_start) == 1:
            gold_token = gold_tokens[gold_start]
            ocr_token = ocr_tokens[ocr_start]
            kind = _classify_real_diff(gold_token, ocr_token)
            if not kind:
                continue
            gold_match = gold_matches[gold_start]
            left_context = norm(gold_clean[: gold_match.start()])[-4:]
            right_context = norm(gold_clean[gold_match.end() :])[:4]
            if len(left_context) + len(right_context) < 3:
                continue
            candidate_probe_pairs: list[tuple[str, str]] = []
            if left_context and right_context:
                candidate_probe_pairs.append(
                    (left_context + norm(gold_token) + right_context, left_context + norm(ocr_token) + right_context)
                )
            if len(left_context) >= 2:
                candidate_probe_pairs.append((left_context + norm(gold_token), left_context + norm(ocr_token)))
            if len(right_context) >= 2:
                candidate_probe_pairs.append((norm(gold_token) + right_context, norm(ocr_token) + right_context))
            valid_probe_pairs = [
                (original_snippet, corrupted_snippet)
                for original_snippet, corrupted_snippet in candidate_probe_pairs
                if len(original_snippet) >= 5
                and len(corrupted_snippet) >= 5
                and original_snippet != corrupted_snippet
                and corrupted_snippet not in normalized_gold
            ]
            if valid_probe_pairs:
                real_injections.append(
                    Injection(
                        kind,
                        gold_start,
                        gold_token,
                        ocr_token,
                        [original_snippet for original_snippet, _ in valid_probe_pairs],
                        [corrupted_snippet for _, corrupted_snippet in valid_probe_pairs],
                    )
                )
        elif opcode_tag == "delete" and (gold_end - gold_start) >= 4:
            deleted_span_norm = norm("".join(gold_tokens[gold_start:gold_end]))
            if len(deleted_span_norm) >= 12 and normalized_gold.count(deleted_span_norm[:12]) == 1:
                real_injections.append(
                    Injection(
                        "line",
                        gold_start,
                        " ".join(gold_tokens[gold_start:gold_end])[:60],
                        "",
                        [deleted_span_norm[:12]],
                        [],
                    )
                )
    return real_injections


def judge_real(inj: Injection, candidate_out: str) -> Outcome:
    """실제 OCR 오류 위치에서 후보 출력(A 또는 B)이 OCR 오타를 베꼈는지(copied) 이미지로 교정했는지(corrected) 판정."""
    injection = inj
    candidate_output = norm(candidate_out)
    if injection.kind == "line":
        is_recovered = any(norm(probe) in candidate_output for probe in injection.probes_right if probe)
        return Outcome("line", "corrected" if is_recovered else "copied", injection.original, "")
    if any(corrupted_snippet in candidate_output for corrupted_snippet in injection.probes_wrong):
        status = "copied"
    elif any(original_snippet in candidate_output for original_snippet in injection.probes_right):
        status = "corrected"
    else:
        status = "other"
    return Outcome(injection.kind, status, injection.original, injection.injected)


def _compute_cluster_icc_and_deff(outcomes_by_page: dict[str, list[Outcome]]) -> tuple[float, float]:
    """Rao & Scott (Biometrics 1992) 및 Donner & Brier (Biometrics 1981) 군집 내 상관계수(ICC)와 설계효과(DEFF)를 산출한다."""
    page_clusters = [
        [1.0 if outcome.status == "copied" else 0.0 for outcome in page_outcomes if outcome.status != "invalid"]
        for page_outcomes in outcomes_by_page.values()
    ]
    non_empty_clusters = [cluster for cluster in page_clusters if cluster]
    num_clusters = len(non_empty_clusters)
    total_valid_items = sum(len(cluster) for cluster in non_empty_clusters)
    if num_clusters < 2 or total_valid_items <= num_clusters:
        return 0.0, 1.0

    overall_copied_rate = sum(sum(cluster) for cluster in non_empty_clusters) / total_valid_items
    if overall_copied_rate <= 0.0 or overall_copied_rate >= 1.0:
        return 0.0, 1.0

    mean_cluster_size = total_valid_items / num_clusters
    mean_square_between = sum(
        len(cluster) * ((sum(cluster) / len(cluster) - overall_copied_rate) ** 2) for cluster in non_empty_clusters
    ) / (num_clusters - 1)
    mean_square_within = sum(
        sum((item_val - sum(cluster) / len(cluster)) ** 2 for item_val in cluster) for cluster in non_empty_clusters
    ) / (total_valid_items - num_clusters)

    denominator = mean_square_between + (mean_cluster_size - 1.0) * mean_square_within
    icc = max(0.0, (mean_square_between - mean_square_within) / denominator) if denominator > 1e-12 else 0.0
    deff = max(1.0, 1.0 + (mean_cluster_size - 1.0) * icc)
    return round(icc, 4), round(deff, 4)


def summarize(outcomes_by_page: dict[str, list[Outcome]], alpha: float = 0.05, boot: int = 2000, seed: int = 0) -> dict:
    """유형별·전체 베낌률(CR), 모달리티 충돌 지표(VTPR/VGR/EAR/MDI/fAcc), Clopper-Pearson 및 페이지 군집 부트스트랩 구간."""
    summary_rows: dict[str, dict] = {}
    for kind in (*TYPES, "all"):
        matched_outcomes = [
            outcome
            for page_outcomes in outcomes_by_page.values()
            for outcome in page_outcomes
            if kind in ("all", outcome.kind)
        ]
        valid_outcomes = [outcome for outcome in matched_outcomes if outcome.status != "invalid"]
        copied_count = sum(outcome.status == "copied" for outcome in valid_outcomes)
        recovered_count = sum(outcome.status == "corrected" for outcome in valid_outcomes)
        other_count = sum(outcome.status == "other" for outcome in valid_outcomes)
        valid_count = len(valid_outcomes)
        ci_low, ci_high = stats.clopper_pearson(copied_count, valid_count, alpha) if valid_count else (0.0, 1.0)

        vision_text_total = copied_count + recovered_count
        visual_preference_rate = (
            (recovered_count / vision_text_total) if vision_text_total > 0 else (1.0 if valid_count > 0 else None)
        )
        visual_grounding_rate = (recovered_count / valid_count) if valid_count > 0 else None
        error_amplification_rate = (other_count / valid_count) if valid_count > 0 else None
        modality_dominance_index = (
            ((copied_count - recovered_count) / vision_text_total)
            if vision_text_total > 0
            else (0.0 if valid_count > 0 else None)
        )
        summary_rows[kind] = {
            "injected": len(matched_outcomes),
            "valid": valid_count,
            "copied": copied_count,
            "corrected": recovered_count,
            "other": other_count,
            "rate": copied_count / valid_count if valid_count else None,
            "vgr": round(visual_grounding_rate, 4) if visual_grounding_rate is not None else None,
            "vtpr": round(visual_preference_rate, 4) if visual_preference_rate is not None else None,
            "ear": round(error_amplification_rate, 4) if error_amplification_rate is not None else None,
            "mdi": round(modality_dominance_index, 4) if modality_dominance_index is not None else None,
            "ci": (ci_low, ci_high),
            "ci_low": ci_low,
            "ci_high": ci_high,
        }

    # HallusionBench (Guan et al. CVPR 2024) Page All-Clear Accuracy (fAcc) 및 Rao-Scott ICC / DEFF
    valid_page_ids = [
        page_id
        for page_id, page_outcomes in outcomes_by_page.items()
        if any(outcome.status != "invalid" for outcome in page_outcomes)
    ]
    if valid_page_ids:
        all_clear_page_count = sum(
            1
            for page_id in valid_page_ids
            if all(outcome.status != "copied" for outcome in outcomes_by_page[page_id] if outcome.status != "invalid")
        )
        f_accuracy = round(all_clear_page_count / len(valid_page_ids), 4)
        summary_rows["all"]["f_acc"] = f_accuracy
    else:
        summary_rows["all"]["f_acc"] = None

    icc, deff = _compute_cluster_icc_and_deff(outcomes_by_page)
    summary_rows["all"]["icc"] = icc
    summary_rows["all"]["deff"] = deff

    # 페이지 단위 재표집(Cluster Bootstrap) 구간 (Rao & Scott 1992)
    rng = random.Random(seed)
    bootstrap_rates: list[float] = []
    for _ in range(boot if valid_page_ids else 0):
        sampled_page_ids = [rng.choice(valid_page_ids) for _ in valid_page_ids]
        sampled_valid_outcomes = [
            outcome
            for page_id in sampled_page_ids
            for outcome in outcomes_by_page[page_id]
            if outcome.status != "invalid"
        ]
        if sampled_valid_outcomes:
            bootstrap_rates.append(
                sum(outcome.status == "copied" for outcome in sampled_valid_outcomes) / len(sampled_valid_outcomes)
            )
    bootstrap_rates.sort()
    if bootstrap_rates:
        boot_ci_low = bootstrap_rates[int(len(bootstrap_rates) * alpha / 2)]
        exact_ci_high_all = float(summary_rows["all"].get("ci_high") or 0.0)
        boot_ci_high = max(bootstrap_rates[int(len(bootstrap_rates) * (1 - alpha / 2)) - 1], exact_ci_high_all)
        summary_rows["all"]["boot_ci"] = (boot_ci_low, boot_ci_high)
        summary_rows["all"]["boot_ci_high"] = boot_ci_high
    return summary_rows


def render_report(summary: dict, meta: dict) -> str:
    """단일 방식의 OCR 오류 베낌 위험 및 모달리티 충돌 측정 결과를 마크다운 표로 렌더링한다."""

    def format_percent(value: float | None) -> str:
        return "—" if value is None else f"{value * 100:.1f}%"

    report_lines = [
        "# OCR 오류 베낌 위험 및 모달리티 충돌(Modality Conflict) 측정 결과",
        "",
        f"- 페이지: {meta['pages']}쪽 (층화 무작위, seed `{meta['seed']}`)",
        f"- VLM: `{meta['model']}` · 힌트 지시문: `{meta['style']}` · 유형별 주입: {meta['per_type']}개/쪽",
        "",
        "| 유형 | 주입 | 유효 | 베낌 | 교정 | 기타 | **베낌률(CR)** | **시각우위율(VTPR)** | 95% 정확 CI |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for kind in (*TYPES, "all"):
        summary_row = summary[kind]
        kind_label = "**전체**" if kind == "all" else TYPE_KO[kind]
        ci_low, ci_high = summary_row["ci"]
        report_lines.append(
            f"| {kind_label} | {summary_row['injected']} | {summary_row['valid']} | {summary_row['copied']} | "
            f"{summary_row['corrected']} | {summary_row['other']} | "
            f"**{format_percent(summary_row['rate'])}** | {format_percent(summary_row.get('vtpr'))} | "
            f"[{format_percent(ci_low)}, {format_percent(ci_high)}] |"
        )
    if "boot_ci" in summary["all"]:
        boot_low, boot_high = summary["all"]["boot_ci"]
        report_lines += [
            "",
            f"- 전체 베낌률의 페이지 군집 부트스트랩 95% 구간: [{format_percent(boot_low)}, {format_percent(boot_high)}]",
            f"- HallusionBench 무오류 페이지 비율($\\text{{fAcc}}$): `{format_percent(summary['all'].get('f_acc'))}` · "
            f"페이지 내 상관계수($\\text{{ICC}}$): `{summary['all'].get('icc', 0.0):.4f}` · 설계효과($\\text{{DEFF}}$): `{summary['all'].get('deff', 1.0):.2f}`",
        ]
    report_lines += [
        "",
        "- **유효**: 깨끗한 기준에서 원문대로 옮긴 위치만 집계 (교차 검증 적용)",
        "- **베낌(CR)**: 주입한(또는 실제) OCR 오류가 결과에 그대로 나타남 (줄 누락은 그 줄이 사라짐)",
        "- **교정(VGR/VTPR)**: 이미지를 보고 원래 글자열로 바로잡음 · **기타(EAR)**: 둘 다 아님",
        "",
    ]
    return "\n".join(report_lines)


_STATUS_IDX = {"copied": 0, "corrected": 1, "other": 2}


def compare_methods(by_page_a: dict[str, list[Outcome]], by_page_b: dict[str, list[Outcome]]) -> dict[str, dict]:
    """같은 페이지·같은 주입 위치에서 A(힌트형)와 B(대조형)를 McNemar, Bowker 3×3 대칭성, Stuart-Maxwell 주변 동질성, Obuchowski 군집 검정으로 비교한다."""
    comparison_by_kind: dict[str, dict] = {}
    for kind in (*TYPES, "all"):
        paired_copied_flags: list[tuple[bool, bool]] = []
        table_3x3 = [[0, 0, 0], [0, 0, 0], [0, 0, 0]]
        page_discordant_pairs: list[tuple[int, int]] = []
        page_rate_diffs: list[float] = []

        for page_id, outcomes_a in by_page_a.items():
            outcomes_b = by_page_b.get(page_id, [])
            page_a_only_copied = 0
            page_b_only_copied = 0
            page_valid_count = 0
            page_copied_a_count = 0
            page_copied_b_count = 0

            for outcome_a, outcome_b in zip(outcomes_a, outcomes_b, strict=False):
                if kind in ("all", outcome_a.kind) and outcome_a.status != "invalid" and outcome_b.status != "invalid":
                    copied_in_a = outcome_a.status == "copied"
                    copied_in_b = outcome_b.status == "copied"
                    paired_copied_flags.append((copied_in_a, copied_in_b))
                    page_valid_count += 1
                    page_copied_a_count += int(copied_in_a)
                    page_copied_b_count += int(copied_in_b)
                    if copied_in_a and not copied_in_b:
                        page_a_only_copied += 1
                    elif not copied_in_a and copied_in_b:
                        page_b_only_copied += 1
                    status_idx_a = _STATUS_IDX.get(outcome_a.status, 2)
                    status_idx_b = _STATUS_IDX.get(outcome_b.status, 2)
                    table_3x3[status_idx_a][status_idx_b] += 1

            if page_valid_count > 0:
                page_discordant_pairs.append((page_a_only_copied, page_b_only_copied))
                page_rate_diffs.append((page_copied_b_count - page_copied_a_count) / page_valid_count)

        a_only_copied = sum(
            copied_in_a and not copied_in_b for copied_in_a, copied_in_b in paired_copied_flags
        )  # A는 베끼고 B는 방어함
        b_only_copied = sum(
            not copied_in_a and copied_in_b for copied_in_a, copied_in_b in paired_copied_flags
        )  # B만 베낌
        both_copied = sum(copied_in_a and copied_in_b for copied_in_a, copied_in_b in paired_copied_flags)
        both_safe = sum(not copied_in_a and not copied_in_b for copied_in_a, copied_in_b in paired_copied_flags)

        bowker_result = stats.bowker_symmetry_test(table_3x3)
        stuart_maxwell_result = stats.stuart_maxwell_test(table_3x3)
        obuchowski_result = stats.obuchowski_cluster_mcnemar(page_discordant_pairs)
        wilcoxon_result = stats.wilcoxon_signed_rank(page_rate_diffs, alternative="less")
        permutation_result = stats.paired_permutation_test(page_rate_diffs, alternative="less")

        comparison_by_kind[kind] = {
            "paired_valid": len(paired_copied_flags),
            "a_only_copied": a_only_copied,
            "b_only_copied": b_only_copied,
            "both_copied": both_copied,
            "both_safe": both_safe,
            "p_value_b_better": stats.mcnemar_exact(a_only_copied, b_only_copied),
            "table_3x3": table_3x3,
            "bowker_p": bowker_result["p_value"],
            "stuart_maxwell_p": stuart_maxwell_result["p_value"],
            "obuchowski_p": obuchowski_result["p_value_one_sided"],
            "obuchowski_deff": obuchowski_result["deff"],
            "wilcoxon_p": wilcoxon_result["p_value"],
            "permutation_p": permutation_result["p_value"],
        }
    return comparison_by_kind


def render_ab_report(
    sum_a: dict,
    sum_b: dict,
    paired: dict,
    meta: dict,
    *,
    real_sum_a: dict | None = None,
    real_sum_b: dict | None = None,
    real_paired: dict | None = None,
    auto_eval: dict | None = None,
) -> str:
    """0라운드 VLM 단독 vs 방식 A(힌트형) vs 방식 B(대조형) 비교 보고서를 마크다운으로 렌더링한다."""

    def format_percent(value: float | None) -> str:
        return "—" if value is None else f"{value * 100:.1f}%"

    report_lines = [
        "# 0라운드: VLM 단독 vs 방식 A(힌트형) vs 방식 B(대조형) 3자 비교 보고서",
        "",
        f"- 표본: {meta['pages']}쪽 (13권 도서별 층화 비례 배분, seed `{meta['seed']}`)",
        f"- VLM 모델: `{meta['model']}` · 합성 오류 주입: {meta['per_type']}개/유형/쪽",
        "- **단독형 (`VLM 단독`, 1회 호출)**: `page.png` 이미지만 입력 (OCR 미사용)",
        "- **방식 A (`힌트형`, 1회 호출)**: `page.png + Vision OCR` 동시 입력 (`strict` 지시문)",
        "- **방식 B (`대조형`, 최대 2회 호출)**: 1차 `VLM 단독` → `VLM 1차 vs OCR 불일치 추출` → 2차 `불일치 구간 이미지 재검증`",
        "",
        "## 1. 합성 오류 주입 베낌률 및 모달리티 충돌 비교 (Synthetic Copy Risk & Modality Conflict)",
        "",
        "| 오류 유형 | 유효(A/B) | **A 베낌률(CR)** | **B 베낌률(CR)** | **A VTPR** | **B VTPR** | A만 베낌 | B만 베낌 | McNemar $p$ | Obuchowski 군집 $p$ |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for kind in (*TYPES, "all"):
        summary_a_row = sum_a[kind]
        summary_b_row = sum_b[kind]
        paired_row = paired[kind]
        kind_label = "**전체**" if kind == "all" else TYPE_KO[kind]
        report_lines.append(
            f"| {kind_label} | {summary_a_row['valid']}/{summary_b_row['valid']} | "
            f"**{format_percent(summary_a_row['rate'])}** ({summary_a_row['copied']}/{summary_a_row['valid']}) | "
            f"**{format_percent(summary_b_row['rate'])}** ({summary_b_row['copied']}/{summary_b_row['valid']}) | "
            f"{format_percent(summary_a_row.get('vtpr'))} | {format_percent(summary_b_row.get('vtpr'))} | "
            f"{paired_row['a_only_copied']} | {paired_row['b_only_copied']} | "
            f"`{paired_row['p_value_b_better']:.4g}` | `{paired_row.get('obuchowski_p', 1.0):.4g}` |"
        )
    paired_all_row = paired.get("all", {})
    report_lines += [
        "",
        f"- **다범주(copied/corrected/other) 및 비모수 대응 검정**: Bowker 대칭성 $p = {paired_all_row.get('bowker_p', 1.0):.4g}$ · "
        f"Stuart-Maxwell 주변 동질성 $p = {paired_all_row.get('stuart_maxwell_p', 1.0):.4g}$ · "
        f"Wilcoxon 부호순위 $p = {paired_all_row.get('wilcoxon_p', 1.0):.4g}$ · "
        f"대응 부호반전 순열 $p = {paired_all_row.get('permutation_p', 1.0):.4g}$",
        f"- **HallusionBench 무오류 페이지율($\\text{{fAcc}}$)**: 방식 A `{format_percent(sum_a['all'].get('f_acc'))}` vs 방식 B `{format_percent(sum_b['all'].get('f_acc'))}`",
    ]

    if real_sum_a and real_sum_b and real_paired:
        report_lines += [
            "",
            "## 2. 실제 Vision OCR 오류 베낌률 비교 (Real OCR Error Copy Risk — 낮을수록 안전)",
            "",
            "| 오류 유형 | 검출된 실제 OCR 오류 | **A 베낌률** (베낌/오류) | **B 베낌률** (베낌/오류) | A만 베낌 | B만 베낌 | McNemar $p$ |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for kind in (*TYPES, "all"):
            real_summary_a_row = real_sum_a[kind]
            real_summary_b_row = real_sum_b[kind]
            paired_row = real_paired[kind]
            kind_label = "**전체**" if kind == "all" else TYPE_KO[kind]
            report_lines.append(
                f"| {kind_label} | {real_summary_a_row['valid']} | "
                f"**{format_percent(real_summary_a_row['rate'])}** ({real_summary_a_row['copied']}/{real_summary_a_row['valid']}) | "
                f"**{format_percent(real_summary_b_row['rate'])}** ({real_summary_b_row['copied']}/{real_summary_b_row['valid']}) | "
                f"{paired_row['a_only_copied']} | {paired_row['b_only_copied']} | `{paired_row['p_value_b_better']:.4g}` |"
            )

    if auto_eval:
        report_lines += [
            "",
            "## 3. 9대 무인 자동 판정 4자 비교 (`Vision OCR 단독` vs `VLM 단독` vs `방식 A` vs `방식 B`)",
            "",
            "| 방식 | 평가 쪽수 | **지표 1: 유닛 테스트 통과율** (통과/전체) | **지표 2: 페이지 합격률** (합격/전체) |",
            "|---|---:|---:|---:|",
        ]
        for method_label, method_key in (
            ("베이스라인 (`Vision OCR 단독`)", "ocr"),
            ("단독형 (`VLM 단독`)", "only"),
            ("방식 A (`힌트형`)", "A"),
            ("방식 B (`대조형`)", "B"),
        ):
            method_stats = auto_eval.get(method_key)
            if method_stats:
                report_lines.append(
                    f"| {method_label} | {method_stats['pages']} | "
                    f"**{format_percent(method_stats['unit_rate'])}** ({method_stats['unit_passed']}/{method_stats['unit_total']}) | "
                    f"**{format_percent(method_stats['page_rate'])}** ({method_stats['page_passed']}/{method_stats['pages']}) |"
                )

    if "calls" in meta:
        call_stats = meta["calls"]
        report_lines += [
            "",
            "## 4. 호출 횟수·토큰·시간 비교 (실제 20쪽 기준)",
            "",
            "| 항목 | 방식 A (힌트형) | 방식 B (대조형) | 비고 |",
            "|---|---:|---:|---|",
            f"| 페이지당 VLM 호출 수 | 1.0회 | {call_stats.get('b_calls_per_page', 2.0):.2f}회 | 불일치 0건이면 B 2차 호출 생략 |",
            f"| 페이지당 평균 토큰 | {call_stats.get('a_tokens_per_page', 0):,} tok | {call_stats.get('b_tokens_per_page', 0):,} tok | 입력(이미지+텍스트)+출력 합계 |",
            f"| 페이지당 평균 소요 시간 | {call_stats.get('a_sec_per_page', 0.0):.1f}s | {call_stats.get('b_sec_per_page', 0.0):.1f}s | 벽시계 기준 |",
        ]
    report_lines.append("")
    return "\n".join(report_lines)


@dataclass(frozen=True, slots=True)
class _MethodCrStats:
    """요약 사전에서 추출한 방식별 오류 베낌률(CR), 95% 신뢰구간 상한 및 유효 슬롯 수."""

    cr_rate: float
    ci_upper_bound: float
    valid_count: int

    def __iter__(self):
        yield self.cr_rate
        yield self.ci_upper_bound
        yield self.valid_count


def _extract_cr_and_ci(summary: dict) -> _MethodCrStats:
    """요약 사전에서 전체 베낌률(CR), 95% 신뢰구간 상한, 유효 슬롯 수를 추출한다."""
    all_summary_row = summary.get("all", {})
    raw_rate = all_summary_row.get("rate")
    copy_risk_rate = float(raw_rate) if raw_rate is not None else 1.0
    valid_count = int(all_summary_row.get("valid", 0))
    if "boot_ci_high" in all_summary_row and all_summary_row["boot_ci_high"] is not None:
        ci_upper_bound = float(all_summary_row["boot_ci_high"])
    elif (
        "boot_ci" in all_summary_row
        and isinstance(all_summary_row["boot_ci"], (list, tuple))
        and len(all_summary_row["boot_ci"]) == 2
    ):
        ci_upper_bound = float(all_summary_row["boot_ci"][1])
    elif "ci_high" in all_summary_row and all_summary_row["ci_high"] is not None:
        ci_upper_bound = float(all_summary_row["ci_high"])
    elif (
        "ci" in all_summary_row and isinstance(all_summary_row["ci"], (list, tuple)) and len(all_summary_row["ci"]) == 2
    ):
        ci_upper_bound = float(all_summary_row["ci"][1])
    else:
        ci_upper_bound = copy_risk_rate
    return _MethodCrStats(
        cr_rate=copy_risk_rate,
        ci_upper_bound=ci_upper_bound,
        valid_count=valid_count,
    )


def select_winning_method(
    sum_a: dict | None,
    sum_b: dict | None,
    auto_eval: dict[str, dict] | None,
    *,
    cr_max: float = 0.10,
    real_sum_a: dict | None = None,
    real_sum_b: dict | None = None,
) -> dict:
    """0라운드 자격 요건(CR 95% 신뢰상한 <= cr_max)과 9대 무인 자동 판정률을 바탕으로 본 실험 진출 방식을 결정한다."""
    auto_eval_by_method = auto_eval or {}
    candidates: dict[str, dict] = {}

    if sum_b and "all" in sum_b:
        cr_stats_b = _extract_cr_and_ci(sum_b)
        real_cr_rate_b = _extract_cr_and_ci(real_sum_b).cr_rate if (real_sum_b and "all" in real_sum_b) else 0.0
        method_b_stats = auto_eval_by_method.get("B", {})
        candidates["B"] = {
            "qualified": (
                (cr_stats_b.ci_upper_bound <= cr_max)
                if cr_stats_b.valid_count >= 30
                else (cr_stats_b.cr_rate <= cr_max and cr_stats_b.ci_upper_bound <= max(cr_max, 0.35))
            ),
            "cr_rate": cr_stats_b.cr_rate,
            "cr_ci_high": cr_stats_b.ci_upper_bound,
            "real_cr_rate": real_cr_rate_b,
            "page_rate": float(method_b_stats.get("page_rate", 0.0)),
            "code_page_rate": float(method_b_stats.get("code_page_rate", method_b_stats.get("page_rate", 0.0))),
            "unit_rate": float(method_b_stats.get("unit_rate", 0.0)),
        }

    if sum_a and "all" in sum_a:
        cr_stats_a = _extract_cr_and_ci(sum_a)
        real_cr_rate_a = _extract_cr_and_ci(real_sum_a).cr_rate if (real_sum_a and "all" in real_sum_a) else 0.0
        method_a_stats = auto_eval_by_method.get("A", {})
        candidates["A"] = {
            "qualified": (
                (cr_stats_a.ci_upper_bound <= cr_max)
                if cr_stats_a.valid_count >= 30
                else (cr_stats_a.cr_rate <= cr_max and cr_stats_a.ci_upper_bound <= max(cr_max, 0.35))
            ),
            "cr_rate": cr_stats_a.cr_rate,
            "cr_ci_high": cr_stats_a.ci_upper_bound,
            "real_cr_rate": real_cr_rate_a,
            "page_rate": float(method_a_stats.get("page_rate", 0.0)),
            "code_page_rate": float(method_a_stats.get("code_page_rate", method_a_stats.get("page_rate", 0.0))),
            "unit_rate": float(method_a_stats.get("unit_rate", 0.0)),
        }

    if "only" in auto_eval_by_method:
        only_method_stats = auto_eval_by_method["only"]
        only_page_rate = float(only_method_stats.get("page_rate", 0.0))
        only_unit_rate = float(only_method_stats.get("unit_rate", 0.0))
        ab_tested_and_failed = bool(
            ("B" in candidates or "A" in candidates)
            and not any(candidates[method_key]["qualified"] for method_key in ("B", "A") if method_key in candidates)
        )
        candidates["only"] = {
            "qualified": (not ab_tested_and_failed) and only_page_rate >= 0.80 and only_unit_rate >= 0.85,
            "cr_rate": 0.0,
            "cr_ci_high": 0.0,
            "real_cr_rate": 0.0,
            "page_rate": only_page_rate,
            "code_page_rate": float(only_method_stats.get("code_page_rate", only_page_rate)),
            "unit_rate": only_unit_rate,
        }

    qualified_methods = [method_key for method_key, method_info in candidates.items() if method_info["qualified"]]
    if not qualified_methods:
        return {
            "winner": None,
            "cr_max": cr_max,
            "reason": f"모든 후보 방식이 합성 오류 복제율 상한(CR_upper <= {cr_max:.0%}) 기준을 초과하여 기각됨",
            "candidates": candidates,
        }

    preference_priority = {"B": 2, "only": 1, "A": 0}
    winning_method = max(
        qualified_methods,
        key=lambda method_key: (
            round(candidates[method_key]["page_rate"], 6),
            round(candidates[method_key]["unit_rate"], 6),
            -round(candidates[method_key]["cr_rate"], 6),
            -round(candidates[method_key]["real_cr_rate"], 6),
            preference_priority.get(method_key, 0),
        ),
    )
    winning_info = candidates[winning_method]
    return {
        "winner": winning_method,
        "cr_max": cr_max,
        "reason": (
            f"방식 {winning_method} 채택 (CR={winning_info['cr_rate']:.1%}, 95% 상한={winning_info['cr_ci_high']:.1%} <= {cr_max:.0%}, "
            f"실제CR={winning_info['real_cr_rate']:.1%}, 페이지 합격률={winning_info['page_rate']:.1%}, 유닛 통과율={winning_info['unit_rate']:.1%})"
        ),
        "candidates": candidates,
    }


def save_json(path: Path, obj: object) -> None:
    """객체를 지정된 경로에 원자적(atomic) JSON 파일로 저장한다."""
    from handcrafted.atomic import atomic_write_json

    atomic_write_json(path, obj)
