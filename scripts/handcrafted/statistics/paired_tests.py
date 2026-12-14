# ---
# title: handcrafted.statistics.paired_tests
# description: 대응 비모수·다범주·군집 검정(Wilcoxon·Permutation·Bowker·Stuart-Maxwell·Obuchowski) 모듈
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 stats.py에서 bowker_symmetry_test([[1, 2]])가 비정방 행렬에서 IndexError 크래시를 냈고(EC-33),
#   wilcoxon_signed_rank·paired_permutation_test가 비유한(NaN/inf) 차이값을 무검증으로 무시하거나 n_perms<=0에서 ZeroDivisionError를 유발했다.
#   참고: 마틴 파울러 『리팩터링 2판』(모듈·함수 추출), 스티브 맥코넬 『Code Complete 2』 §8.1(사전조건 검증),
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(계약에 의한 설계), IEEE 754,
#   Wilcoxon (1945), Bowker (1948), Stuart (1955), Obuchowski (1998).
# [동작] 정방 분할표 사전조건을 강제하고, 순위 계산·정확 부분합 DP·정규근사를 분리해 대응 검정 p-value를 계산한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(변형 MT-02 · 차등 DT-04 · 피트니스)로 검증한다.
# [한계] Wilcoxon 정확 부분합 DP는 동점이 없고 비영 표본 수 <= 50일 때 적용되며 초과는 동점 보정 정규근사를 사용한다.

"""대응 비모수·다범주 대칭성·군집 검정 도메인 모듈."""

from __future__ import annotations

import math
import random

from handcrafted.statistics.distributions import STANDARD_NORMAL, chi2_sf
from handcrafted.statistics.guards import (
    validate_finite_sequence,
    validate_non_negative_int,
    validate_square_matrix,
)


def _assign_average_ranks(nonzero_diffs: list[float]) -> tuple[list[float], list[int]]:
    num_nonzero = len(nonzero_diffs)
    sorted_abs = sorted((abs(diff), idx) for idx, diff in enumerate(nonzero_diffs))
    ranks = [0.0] * num_nonzero
    tie_group_sizes: list[int] = []
    group_start = 0
    while group_start < num_nonzero:
        group_end = group_start
        while group_end < num_nonzero and abs(sorted_abs[group_end][0] - sorted_abs[group_start][0]) <= 1e-12:
            group_end += 1
        average_rank = (group_start + 1 + group_end) / 2.0
        for tie_index in range(group_start, group_end):
            ranks[sorted_abs[tie_index][1]] = average_rank
        if group_end - group_start > 1:
            tie_group_sizes.append(group_end - group_start)
        group_start = group_end
    return ranks, tie_group_sizes


def _exact_wilcoxon_pvalue(num_nonzero: int, w_plus: float, alternative: str) -> float:
    max_rank_sum = num_nonzero * (num_nonzero + 1) // 2
    subset_counts = [0] * (max_rank_sum + 1)
    subset_counts[0] = 1
    for rank_int in range(1, num_nonzero + 1):
        for rank_sum in range(max_rank_sum, rank_int - 1, -1):
            subset_counts[rank_sum] += subset_counts[rank_sum - rank_int]
    total_assignments = 1 << num_nonzero
    w_plus_int = round(w_plus)
    if alternative == "less":
        return sum(subset_counts[: w_plus_int + 1]) / total_assignments
    if alternative == "greater":
        return sum(subset_counts[w_plus_int:]) / total_assignments
    min_tail = min(sum(subset_counts[: w_plus_int + 1]), sum(subset_counts[w_plus_int:])) / total_assignments
    return min(1.0, 2.0 * min_tail)


def _normal_wilcoxon_pvalue(num_nonzero: int, w_plus: float, tie_group_sizes: list[int], alternative: str) -> float:
    expected_w = num_nonzero * (num_nonzero + 1.0) / 4.0
    tie_correction = sum(size * (size * size - 1.0) for size in tie_group_sizes) / 48.0
    variance_w = max(1e-12, num_nonzero * (num_nonzero + 1.0) * (2.0 * num_nonzero + 1.0) / 24.0 - tie_correction)
    std_error = math.sqrt(variance_w)
    if alternative == "less":
        return STANDARD_NORMAL.cdf((w_plus + 0.5 - expected_w) / std_error)
    if alternative == "greater":
        return 1.0 - STANDARD_NORMAL.cdf((w_plus - 0.5 - expected_w) / std_error)
    return 2.0 * (1.0 - STANDARD_NORMAL.cdf(max(0.0, (abs(w_plus - expected_w) - 0.5) / std_error)))


def wilcoxon_signed_rank(diffs: list[float], *, alternative: str = "less") -> dict[str, float]:
    """Wilcoxon (1945) 부호순위 검정 (m ≤ 50 무동점 정확 DP + 동점 보정 정규근사)."""
    if alternative not in ("less", "greater", "two-sided"):
        raise ValueError(f"지원하지 않는 alternative입니다: {alternative!r}")
    validated_diffs = validate_finite_sequence(diffs, name="diffs")
    nonzero_diffs = [diff for diff in validated_diffs if abs(diff) > 1e-12]
    num_nonzero = len(nonzero_diffs)
    if num_nonzero == 0:
        return {"w_plus": 0.0, "w_minus": 0.0, "n_nonzero": 0.0, "p_value": 1.0}
    ranks, tie_group_sizes = _assign_average_ranks(nonzero_diffs)
    w_plus = sum(rank for diff, rank in zip(nonzero_diffs, ranks) if diff > 0)
    w_minus = sum(rank for diff, rank in zip(nonzero_diffs, ranks) if diff < 0)
    p_value = (
        _exact_wilcoxon_pvalue(num_nonzero, w_plus, alternative)
        if (not tie_group_sizes and num_nonzero <= 50)
        else _normal_wilcoxon_pvalue(num_nonzero, w_plus, tie_group_sizes, alternative)
    )
    return {"w_plus": round(w_plus, 4), "w_minus": round(w_minus, 4), "n_nonzero": float(num_nonzero), "p_value": round(p_value, 6)}


def _is_extreme_permutation(permuted_sum: float, observed_sum: float, alternative: str) -> bool:
    if alternative == "less":
        return permuted_sum <= observed_sum + 1e-12
    if alternative == "greater":
        return permuted_sum >= observed_sum - 1e-12
    return abs(permuted_sum) >= abs(observed_sum) - 1e-12


def _exact_sign_flip_pvalue(abs_diffs: list[float], observed_sum: float, alternative: str) -> float:
    num_nonzero = len(abs_diffs)
    total_perms = 1 << num_nonzero
    extreme_count = 0
    for mask in range(total_perms):
        permuted_sum = sum(abs_diffs[i] if ((mask >> i) & 1) else -abs_diffs[i] for i in range(num_nonzero))
        if _is_extreme_permutation(permuted_sum, observed_sum, alternative):
            extreme_count += 1
    return extreme_count / total_perms


def _monte_carlo_sign_flip_pvalue(
    abs_diffs: list[float],
    observed_sum: float,
    alternative: str,
    *,
    n_perms: int,
    seed: int,
) -> float:
    rng = random.Random(seed)
    extreme_count = 1
    for _ in range(n_perms):
        permuted_sum = sum(val if rng.getrandbits(1) else -val for val in abs_diffs)
        if _is_extreme_permutation(permuted_sum, observed_sum, alternative):
            extreme_count += 1
    return extreme_count / (n_perms + 1)


def paired_permutation_test(
    diffs: list[float],
    *,
    alternative: str = "less",
    n_perms: int = 10000,
    seed: int = 0,
) -> dict[str, float]:
    """Fisher (1935) / Pitman (1937) 대응 부호 반전 순열 검정."""
    if alternative not in ("less", "greater", "two-sided"):
        raise ValueError(f"지원하지 않는 alternative입니다: {alternative!r}")
    if isinstance(n_perms, bool) or not isinstance(n_perms, int) or n_perms < 1:
        raise ValueError(f"n_perms는 1 이상의 정수여야 합니다: {n_perms!r}")
    validated_diffs = validate_finite_sequence(diffs, name="diffs")
    nonzero_diffs = [diff for diff in validated_diffs if abs(diff) > 1e-12]
    if not nonzero_diffs:
        return {"obs_mean_diff": 0.0, "p_value": 1.0, "exact": 1.0}
    observed_sum = sum(nonzero_diffs)
    abs_diffs = [abs(diff) for diff in nonzero_diffs]
    is_exact = len(nonzero_diffs) <= 16
    p_value = (
        _exact_sign_flip_pvalue(abs_diffs, observed_sum, alternative)
        if is_exact
        else _monte_carlo_sign_flip_pvalue(abs_diffs, observed_sum, alternative, n_perms=n_perms, seed=seed)
    )
    return {
        "obs_mean_diff": round(observed_sum / len(validated_diffs), 6),
        "p_value": round(p_value, 6),
        "exact": 1.0 if is_exact else 0.0,
    }


def bowker_symmetry_test(table_kxk: list[list[int]]) -> dict[str, float]:
    """Bowker (JASA 1948) K×K 분할표 대칭성 검정 (비음수 정방행렬 검증 포함, EC-33)."""
    num_categories = validate_square_matrix(table_kxk, name="table_kxk", min_dim=2)
    q_stat = 0.0
    active_pairs = 0
    for row_index in range(num_categories):
        for col_index in range(row_index + 1, num_categories):
            cell_ij = table_kxk[row_index][col_index]
            cell_ji = table_kxk[col_index][row_index]
            if cell_ij + cell_ji > 0:
                q_stat += ((cell_ij - cell_ji) ** 2) / (cell_ij + cell_ji)
                active_pairs += 1
    degrees_of_freedom = max(1, num_categories * (num_categories - 1) // 2)
    p_value = 1.0 if active_pairs == 0 else chi2_sf(q_stat, degrees_of_freedom)
    return {"q_stat": round(q_stat, 4), "df": float(degrees_of_freedom), "p_value": round(p_value, 6)}


def stuart_maxwell_test(table_3x3: list[list[int]]) -> dict[str, float]:
    """Stuart (1955) / Maxwell (1970) 3×3 주변 동질성 검정(비음수 정수 셀 검증 포함)."""
    dim = validate_square_matrix(table_3x3, name="table_3x3", min_dim=3)
    if dim != 3:
        raise ValueError("stuart_maxwell_test 는 3x3 표만 지원합니다.")
    row_sums = [sum(table_3x3[r]) for r in range(3)]
    col_sums = [sum(table_3x3[r][c] for r in range(3)) for c in range(3)]
    diff_0, diff_1 = float(row_sums[0] - col_sums[0]), float(row_sums[1] - col_sums[1])
    if abs(diff_0) <= 1e-12 and abs(diff_1) <= 1e-12:
        return {"q_stat": 0.0, "df": 2.0, "p_value": 1.0}
    cov_00 = float(row_sums[0] + col_sums[0] - 2 * table_3x3[0][0])
    cov_11 = float(row_sums[1] + col_sums[1] - 2 * table_3x3[1][1])
    cov_01 = -float(table_3x3[0][1] + table_3x3[1][0])
    det = cov_00 * cov_11 - cov_01 * cov_01
    if det <= 1e-12:
        q_stat = (diff_0 * diff_0 + diff_1 * diff_1) / max(1.0, cov_00 + cov_11)
        return {"q_stat": round(q_stat, 4), "df": 1.0, "p_value": round(chi2_sf(q_stat, 1), 6)}
    q_stat = (cov_11 * diff_0 * diff_0 - 2.0 * cov_01 * diff_0 * diff_1 + cov_00 * diff_1 * diff_1) / det
    return {"q_stat": round(q_stat, 4), "df": 2.0, "p_value": round(chi2_sf(q_stat, 2), 6)}


def obuchowski_cluster_mcnemar(page_b_c_pairs: list[tuple[int, int]]) -> dict[str, float]:
    """Obuchowski (Biometrics 1998) 군집 상관 보정 대응 이항 검정."""
    validated_pairs = [
        (
            validate_non_negative_int(b_count, name="b_count"),
            validate_non_negative_int(c_count, name="c_count"),
        )
        for b_count, c_count in page_b_c_pairs
    ]
    active_clusters = [(b_count, c_count) for b_count, c_count in validated_pairs if (b_count + c_count) > 0]
    num_clusters = len(active_clusters)
    total_b_only = sum(b_count for b_count, _ in active_clusters)
    total_c_only = sum(c_count for _, c_count in active_clusters)
    if num_clusters == 0 or (total_b_only + total_c_only) == 0:
        return {"z_stat": 0.0, "p_value_one_sided": 1.0, "deff": 1.0, "active_clusters": 0.0}
    cluster_diffs = [b_count - c_count for b_count, c_count in active_clusters]
    clustered_var = float(sum(d * d for d in cluster_diffs))
    if num_clusters >= 2:
        mean_diff = sum(cluster_diffs) / num_clusters
        clustered_var = max(clustered_var, num_clusters * sum((d - mean_diff) ** 2 for d in cluster_diffs) / (num_clusters - 1))
    deff = clustered_var / max(1.0, float(total_b_only + total_c_only))
    z_stat = (total_b_only - total_c_only) / math.sqrt(max(1e-12, clustered_var))
    return {
        "z_stat": round(z_stat, 4),
        "p_value_one_sided": round(1.0 - STANDARD_NORMAL.cdf(z_stat), 6),
        "deff": round(deff, 4),
        "active_clusters": float(num_clusters),
    }
