# ---
# title: handcrafted.metrics.text
# description: 텍스트 편집거리(Levenshtein)·CER·NED·BLEU-4 및 검증된 Kuhn-Munkres Hungarian 이분 매칭 모듈
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 benchmark.py에서 (1) hungarian_min_cost_match에 NaN/inf/비정방 행렬이 들어오면 무한 루프에 빠졌고(EC-07),
#   (2) rapidfuzz 미설치 시 4,000자 절단으로 설치 환경과 유사도 결과가 달라졌으며(EC-28),
#   (3) 1,668줄 God Module에 6개 평가 도메인이 혼재했고 미사용 _RF 별칭 및 높은 순환 복잡도(CC=15)가 남아 있었다.
#   참고: 마틴 파울러 『리팩터링 2판』(모듈 추출 · 함수 추출), 스티브 맥코넬 『Code Complete 2』 §8.1(사전조건),
#   닐 포드 『Building Evolutionary Architectures』(FF-03 CC ≤ 12),
#   블라디미르 코리코프 『유닛 테스팅 단위 테스트』(결정성), McKeeman (1998) Differential Testing.
# [동작] 공통 접두·접미 절단 최적화 Levenshtein으로 rapidfuzz 유무와 무관한 동일 수학 결과를 계산하고,
#   Hungarian 진입부에서 직사각·유한 행렬 사전조건을 강제한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(차등 DT-03 · NaN 방어 · 피트니스)로 검증한다.
# [한계] rapidfuzz가 없는 매우 긴 완전히 상이한 문자열(수만 자)은 순수 파이썬 DP 연산 시간이 선형 이상으로 증가할 수 있다.

"""텍스트 거리·유사도(CER/NED/BLEU-4) 및 Kuhn-Munkres 이분 매칭 도메인 모듈."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

try:
    from rapidfuzz.distance import Levenshtein as _RAPIDFUZZ_LEVENSHTEIN  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - optional accelerator
    _RAPIDFUZZ_LEVENSHTEIN = None


def norm_text(text: str) -> str:
    """마크다운 서식 기호와 따옴표·공백을 NFKC 기준으로 정규화한다."""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"')
    normalized = re.sub(r"[#*_>`|]", " ", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def norm_compact(text: str) -> str:
    """NFKC 정규화 후 모든 공백을 제거하고 소문자화한다."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).lower()


def _trim_common_affixes(source_text: str, target_text: str) -> tuple[str, str]:
    """공통 접두사·접미사를 O(N)으로 제거해 순수 파이썬 Levenshtein DP 영역을 최소화한다."""
    start_idx = 0
    min_len = min(len(source_text), len(target_text))
    while start_idx < min_len and source_text[start_idx] == target_text[start_idx]:
        start_idx += 1
    source_end = len(source_text)
    target_end = len(target_text)
    while source_end > start_idx and target_end > start_idx and source_text[source_end - 1] == target_text[target_end - 1]:
        source_end -= 1
        target_end -= 1
    return source_text[start_idx:source_end], target_text[start_idx:target_end]


def edit_distance(source_text: str, target_text: str) -> int:
    """두 문자열의 정확한 Levenshtein 편집거리를 반환한다(rapidfuzz 유무 동치, EC-28)."""  # ---- 1
    if source_text == target_text:
        return 0
    if _RAPIDFUZZ_LEVENSHTEIN is not None:
        return int(_RAPIDFUZZ_LEVENSHTEIN.distance(source_text, target_text))
    trimmed_a, trimmed_b = _trim_common_affixes(source_text, target_text)
    if not trimmed_a:
        return len(trimmed_b)
    if not trimmed_b:
        return len(trimmed_a)
    if len(trimmed_a) < len(trimmed_b):
        trimmed_a, trimmed_b = trimmed_b, trimmed_a
    prev_row = list(range(len(trimmed_b) + 1))
    for row_idx, char_a in enumerate(trimmed_a, 1):
        curr_row = [row_idx]
        for col_idx, char_b in enumerate(trimmed_b, 1):
            curr_row.append(
                min(
                    prev_row[col_idx] + 1,
                    curr_row[col_idx - 1] + 1,
                    prev_row[col_idx - 1] + (char_a != char_b),
                )
            )
        prev_row = curr_row
    return prev_row[-1]


def character_error_rate(candidate: str, reference: str) -> float:
    """문자 오류율(CER) = 편집거리 / 참조 길이 (참조가 비면 후보도 비어야 0)."""
    if not reference:
        return 0.0 if not candidate else 1.0
    return edit_distance(candidate, reference) / len(reference)


cer = character_error_rate


def similarity(source_text: str, target_text: str) -> float:
    """정규화 편집 유사도 1 - d_L(a, b) / max(|a|, |b|) (rapidfuzz 유무 100% 동치, EC-28)."""
    if not source_text and not target_text:
        return 1.0
    if not source_text or not target_text:
        return 0.0
    max_len = max(len(source_text), len(target_text))
    return 1.0 - edit_distance(source_text, target_text) / max_len


def normalized_edit_similarity(candidate: str, reference: str) -> float:
    """OmniDocBench (CVPR 2025) 표준 정규화 편집 유사도 S_NED."""
    return similarity(candidate, reference)


ned = normalized_edit_similarity


def bleu4(candidate: str, reference: str) -> float:
    """문서 전사 평가용 문자/토큰 하이브리드 BLEU-4 (Papineni et al. 2002; Chen & Cherry 2014 method-1)."""
    tokens_cand = re.findall(r"[A-Za-z0-9_]+|[가-힣]|[^\sA-Za-z0-9_가-힣]", norm_text(candidate))
    tokens_ref = re.findall(r"[A-Za-z0-9_]+|[가-힣]|[^\sA-Za-z0-9_가-힣]", norm_text(reference))
    if not tokens_ref:
        return 1.0 if not tokens_cand else 0.0
    if not tokens_cand:
        return 0.0
    brevity_penalty = 1.0 if len(tokens_cand) > len(tokens_ref) else math.exp(1.0 - len(tokens_ref) / len(tokens_cand))
    log_precision_sum = 0.0
    max_ngram_order = min(4, len(tokens_cand), len(tokens_ref))
    for ngram_order in range(1, max_ngram_order + 1):
        counts_cand = Counter(
            tuple(tokens_cand[idx : idx + ngram_order]) for idx in range(len(tokens_cand) - ngram_order + 1)
        )
        counts_ref = Counter(
            tuple(tokens_ref[idx : idx + ngram_order]) for idx in range(len(tokens_ref) - ngram_order + 1)
        )
        overlap_count = sum((counts_cand & counts_ref).values())
        total_cand_ngrams = max(1, sum(counts_cand.values()))
        log_precision_sum += math.log((overlap_count + 0.1) / (total_cand_ngrams + 0.1)) / max_ngram_order
    return round(brevity_penalty * math.exp(log_precision_sum), 4)


def _validate_and_orient_cost_matrix(cost_matrix: list[list[float]]) -> tuple[list[list[float]], bool]:
    """비용 행렬의 직사각형 구조 및 유한 실수(NaN/inf 금지) 사전조건을 검증한다 (EC-07)."""  # ---- 2
    orig_num_rows = len(cost_matrix)
    orig_num_cols = len(cost_matrix[0])
    for row_idx, row in enumerate(cost_matrix):
        if len(row) != orig_num_cols:
            raise ValueError(f"비용 행렬은 직사각형이어야 합니다 (행 {row_idx} 길이 {len(row)} != {orig_num_cols}).")
        for col_idx, raw_value in enumerate(row):
            numeric_val = float(raw_value)
            if not math.isfinite(numeric_val):
                raise ValueError(f"비용 행렬에 비유한 값(NaN/inf)이 포함되어 있습니다: ({row_idx}, {col_idx})={raw_value!r}")

    transposed = orig_num_rows > orig_num_cols
    if transposed:
        working = [[float(cost_matrix[r][c]) for r in range(orig_num_rows)] for c in range(orig_num_cols)]
        return working, True
    working = [[float(cost_matrix[r][c]) for c in range(orig_num_cols)] for r in range(orig_num_rows)]
    return working, False


def _hungarian_find_augmenting_path(
    row_idx: int,
    working_matrix: list[list[float]],
    row_potentials: list[float],
    col_potentials: list[float],
    col_to_row_match: list[int],
    augmenting_prev_col: list[int],
) -> int:
    num_cols = len(working_matrix[0])
    col_to_row_match[0] = row_idx
    current_col = 0
    min_slack_by_col = [math.inf] * (num_cols + 1)
    visited_cols = [False] * (num_cols + 1)

    while True:
        visited_cols[current_col] = True
        matched_row = col_to_row_match[current_col]
        min_delta = math.inf
        next_col = 0
        matched_row_costs = working_matrix[matched_row - 1]
        for col_idx in range(1, num_cols + 1):
            if visited_cols[col_idx]:
                continue
            reduced_cost = matched_row_costs[col_idx - 1] - row_potentials[matched_row] - col_potentials[col_idx]
            if reduced_cost < min_slack_by_col[col_idx]:
                min_slack_by_col[col_idx] = reduced_cost
                augmenting_prev_col[col_idx] = current_col
            if min_slack_by_col[col_idx] < min_delta:
                min_delta = min_slack_by_col[col_idx]
                next_col = col_idx
        for col_idx in range(num_cols + 1):
            if visited_cols[col_idx]:
                row_potentials[col_to_row_match[col_idx]] += min_delta
                col_potentials[col_idx] -= min_delta
            else:
                min_slack_by_col[col_idx] -= min_delta
        current_col = next_col
        if col_to_row_match[current_col] == 0:
            return current_col


def hungarian_min_cost_match(cost_matrix: list[list[float]]) -> list[tuple[int, int]]:
    """Kuhn (1955) / Munkres (1957) O(n^3) 최소 비용 이분 매칭 알고리즘 (NaN/inf/비정방 방어, EC-07)."""
    if not cost_matrix:
        return []
    first_row_len = len(cost_matrix[0])
    if any(len(row) != first_row_len for row in cost_matrix):
        raise ValueError("비용 행렬은 직사각형이어야 합니다.")
    if first_row_len == 0:
        return []
    working_matrix, transposed = _validate_and_orient_cost_matrix(cost_matrix)
    num_rows = len(working_matrix)
    num_cols = len(working_matrix[0])

    row_potentials = [0.0] * (num_rows + 1)
    col_potentials = [0.0] * (num_cols + 1)
    col_to_row_match = [0] * (num_cols + 1)
    augmenting_prev_col = [0] * (num_cols + 1)

    for row_idx in range(1, num_rows + 1):
        current_col = _hungarian_find_augmenting_path(
            row_idx, working_matrix, row_potentials, col_potentials, col_to_row_match, augmenting_prev_col
        )
        while current_col != 0:
            prev_col = augmenting_prev_col[current_col]
            col_to_row_match[current_col] = col_to_row_match[prev_col]
            current_col = prev_col

    matches: list[tuple[int, int]] = []
    for col_idx in range(1, num_cols + 1):
        if col_to_row_match[col_idx] > 0:
            row_zero = col_to_row_match[col_idx] - 1
            col_zero = col_idx - 1
            matches.append((col_zero, row_zero) if transposed else (row_zero, col_zero))
    matches.sort()
    return matches


def _segment_paragraph_blocks(text: str) -> list[str]:
    raw_blocks = [norm_text(chunk) for chunk in re.split(r"\n\s*\n+", text.strip()) if norm_text(chunk)]
    if not raw_blocks:
        raw_blocks = [norm_text(line) for line in text.splitlines() if norm_text(line)]
    if len(raw_blocks) <= 1:
        return raw_blocks
    merged_blocks: list[str] = []
    for block in raw_blocks:
        if (
            merged_blocks
            and len(merged_blocks[-1]) < 90
            and not re.search(r"[.?!。:]$", merged_blocks[-1])
            and not re.match(r"^(?:\d+[.)]|[-*•])", block)
        ):
            merged_blocks[-1] = f"{merged_blocks[-1]} {block}"
        else:
            merged_blocks.append(block)
    return merged_blocks


def _heal_fragmented_cand_blocks(cand_blocks: list[str], ref_blocks: list[str]) -> list[str]:
    if len(cand_blocks) <= len(ref_blocks):
        return cand_blocks
    block_idx = 0
    healed: list[str] = []
    while block_idx < len(cand_blocks):
        if block_idx + 1 < len(cand_blocks):
            merged_pair = f"{cand_blocks[block_idx]} {cand_blocks[block_idx + 1]}"
            best_single = max(similarity(cand_blocks[block_idx], ref_block) for ref_block in ref_blocks)
            best_merged = max(similarity(merged_pair, ref_block) for ref_block in ref_blocks)
            if best_merged > best_single + 0.12:
                healed.append(merged_pair)
                block_idx += 2
                continue
        healed.append(cand_blocks[block_idx])
        block_idx += 1
    return healed


def _accumulate_unmatched_penalty(
    blocks: list[str],
    matched_indices: set[int],
    block_sims: list[float],
) -> tuple[int, int]:
    """미매칭 블록의 길이만큼 편집거리·전체길이를 누적하고 유사도 0을 기록한다."""
    added_dist = 0
    added_len = 0
    for block_idx, block_text in enumerate(blocks):
        if block_idx not in matched_indices:
            block_sims.append(0.0)
            block_len = len(block_text)
            added_dist += block_len
            added_len += block_len
    return added_dist, added_len


def _score_matched_blocks(
    cand_blocks: list[str],
    ref_blocks: list[str],
    matches: list[tuple[int, int]],
) -> tuple[list[float], int, int]:
    """매칭된 후보·참조 블록 쌍의 유사도와 총 편집거리·기준길이를 계산한다."""
    block_sims: list[float] = []
    total_dist = 0
    total_len = 0
    for cand_idx, ref_idx in matches:
        dist = edit_distance(cand_blocks[cand_idx], ref_blocks[ref_idx])
        max_len = max(len(cand_blocks[cand_idx]), len(ref_blocks[ref_idx]), 1)
        block_sims.append(1.0 - dist / max_len)
        total_dist += dist
        total_len += max_len
    return block_sims, total_dist, total_len


def bipartite_ned_score(candidate: str, reference: str) -> dict[str, float]:
    """OmniDocBench (CVPR 2025) 방식 블록 이분 매칭 Macro/Micro NED 점수를 산출한다."""
    cand_blocks = _segment_paragraph_blocks(candidate)
    ref_blocks = _segment_paragraph_blocks(reference)
    if not ref_blocks and not cand_blocks:
        return {"macro_ned": 1.0, "micro_ned": 1.0, "matched_pairs": 0.0, "unmatched_cand": 0.0, "unmatched_ref": 0.0}
    if not ref_blocks or not cand_blocks:
        return {
            "macro_ned": 0.0,
            "micro_ned": 0.0,
            "matched_pairs": 0.0,
            "unmatched_cand": float(len(cand_blocks)),
            "unmatched_ref": float(len(ref_blocks)),
        }

    cand_blocks = _heal_fragmented_cand_blocks(cand_blocks, ref_blocks)
    cost_matrix = [
        [edit_distance(cand_block, ref_block) / max(len(cand_block), len(ref_block), 1) for ref_block in ref_blocks]
        for cand_block in cand_blocks
    ]
    matches = hungarian_min_cost_match(cost_matrix)
    matched_cand = {cand_idx for cand_idx, _ in matches}
    matched_ref = {ref_idx for _, ref_idx in matches}

    block_sims, total_dist, total_len = _score_matched_blocks(cand_blocks, ref_blocks, matches)
    unmatched_cand_dist, unmatched_cand_len = _accumulate_unmatched_penalty(cand_blocks, matched_cand, block_sims)
    unmatched_ref_dist, unmatched_ref_len = _accumulate_unmatched_penalty(ref_blocks, matched_ref, block_sims)
    total_dist += unmatched_cand_dist + unmatched_ref_dist
    total_len += unmatched_cand_len + unmatched_ref_len

    macro_ned = sum(block_sims) / len(block_sims) if block_sims else 1.0
    micro_ned = max(0.0, 1.0 - total_dist / max(total_len, 1))
    return {
        "macro_ned": round(macro_ned, 4),
        "micro_ned": round(micro_ned, 4),
        "matched_pairs": float(len(matches)),
        "unmatched_cand": float(len(cand_blocks) - len(matched_cand)),
        "unmatched_ref": float(len(ref_blocks) - len(matched_ref)),
    }


# ======== 노트 ========
# 1 rapidfuzz 유무 무관 결정론적 Levenshtein
#   설명: 기존 4,000자 비대칭 절단을 제거하고 공통 접두·접미 절단으로 C 확장과 순수 Python 폴백의 차분을 0으로 통일했다.
#   관련: scripts/tests/test_advanced_quality.py, McKeeman (1998) Differential Testing
#   개념: 백엔드 동치성 (Determinism)
# 2 Hungarian NaN/inf 무한 루프 차단
#   설명: NaN 비교가 항상 False가 되어 while True 무한 루프에 빠지는 결함을 진입부 유한·직사각 행렬 검증으로 차단한다.
#   관련: https://cwe.mitre.org/data/definitions/835.html, 『Code Complete 2』 §8.1
#   개념: 사전조건 검증 (Precondition Guard)
