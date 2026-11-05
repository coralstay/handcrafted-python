"""OCR/VLM 검증용 표본 크기 계산·집단순차 검정·마팅게일 신뢰수열·PPI++·복합표본 추론 (표준 라이브러리만 사용).

모든 검정은 유의수준 alpha(기본 0.0005)를 기준으로 하며 scipy 없이 동작한다.

표본 크기 및 SOTA 통계 추론 체계:
    1. 추정(신뢰구간 폭)       n0 = z_{1-α/2}^2 · p(1-p) / E^2,  n = n0 / (1 + (n0-1)/N)   (유한모집단 보정)
    2. 무결점 실증(zero-failure) n = ⌈ln α / ln(1 - p_max)⌉
    3. 단일 비율 정확 이항검정   H0: p ≤ p0 vs H1: p = p1 — P(X ≥ k | p0) ≤ α 이면서 P(X ≥ k | p1) ≥ 1-β 인 최소 n
    4. 대응 비교(McNemar/Bowker/Stuart-Maxwell/Obuchowski/Wilcoxon/Permutation)
    5. 집단순차 검정(Lan-DeMets 1983 Markov DP, Jennison & Turnbull 2000 Stagewise CI)
    6. 상시 타당 비복원 베팅 마팅게일 e-과정 및 신뢰수열 (Waudby-Smith & Ramdas JRSS-B 2024; Howard et al. AoS 2021)
    7. Power-Tuned PPI++ (Angelopoulos et al. Science 2023 / 2024) 및 3-View Dawid-Skene (1979) / Hui-Walter (1980) EM
    8. 복합표본 Horvitz-Thompson (1952), Woodruff (1971) Taylor 선형화, Korn-Graubard (1998) Beta CI, Rao-Wu (1988) 재척도 부트스트랩
    9. 3단계 계층적 게이트키핑 FWER (Dmitrienko & Tamhane 2010; Berger 1982 IUT) 및 Group DRO / CVaR_0.25 (Rockafellar & Uryasev 2000; Sagawa et al. ICLR 2020)
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from statistics import NormalDist

DEFAULT_ALPHA = 0.0005
_ND = NormalDist()


def z(q: float) -> float:
    """표준정규분포 분위수 z_q."""
    clamped_quantile = max(1e-15, min(1.0 - 1e-15, q))
    return _ND.inv_cdf(clamped_quantile)


def _chi2_sf(x: float, df: int) -> float:
    """자유도 df 인 카이제곱분포 상위 꼬리확률 P(χ²_df ≥ x) (df=1,2 정확 공식 및 Wilson-Hilferty 1931 근사)."""
    if x <= 0.0 or df <= 0:
        return 1.0
    if df == 1:
        return 2.0 * (1.0 - _ND.cdf(math.sqrt(x)))
    if df == 2:
        return math.exp(-0.5 * x)
    # Wilson & Hilferty (1931) cube-root normal transformation
    wilson_hilferty_variance = 2.0 / (9.0 * df)
    wilson_hilferty_z = ((x / df) ** (1.0 / 3.0) - (1.0 - wilson_hilferty_variance)) / math.sqrt(
        wilson_hilferty_variance
    )
    return max(0.0, min(1.0, 1.0 - _ND.cdf(wilson_hilferty_z)))


def _student_t_quantile(q: float, df: float) -> float:
    """자유도 df 인 Student-t 분포 분위수 t_{q, df} (Cornish-Fisher 4차 전개, Peizer & Pratt 1968)."""
    normal_quantile = z(q)
    if df <= 0 or math.isinf(df):
        return normal_quantile
    degrees_of_freedom = max(1.0, float(df))
    if degrees_of_freedom == 1.0:
        return math.tan(math.pi * (q - 0.5))
    if degrees_of_freedom == 2.0:
        return (2.0 * q - 1.0) / math.sqrt(2.0 * q * (1.0 - q))
    cf_term1 = (normal_quantile**3 + normal_quantile) / 4.0
    cf_term2 = (5.0 * normal_quantile**5 + 16.0 * normal_quantile**3 + 3.0 * normal_quantile) / 96.0
    cf_term3 = (
        3.0 * normal_quantile**7 + 19.0 * normal_quantile**5 + 17.0 * normal_quantile**3 - 15.0 * normal_quantile
    ) / 384.0
    return (
        normal_quantile
        + cf_term1 / degrees_of_freedom
        + cf_term2 / (degrees_of_freedom**2)
        + cf_term3 / (degrees_of_freedom**3)
    )


# ---------------------------------------------------------------------------
# 이항분포 및 기본 정확 검정 (로그 공간에서 계산해 n이 수천이어도 안정적)
# ---------------------------------------------------------------------------


def _log_pmf(k: int, n: int, p: float) -> float:
    if p <= 0.0:
        return 0.0 if k == 0 else -math.inf
    if p >= 1.0:
        return 0.0 if k == n else -math.inf
    return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1) + k * math.log(p) + (n - k) * math.log1p(-p)


def binom_sf(k: int, n: int, p: float) -> float:
    """P(X ≥ k), X ~ Bin(n, p)."""
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    return min(1.0, sum(math.exp(_log_pmf(num_successes, n, p)) for num_successes in range(k, n + 1)))


def binom_cdf(k: int, n: int, p: float) -> float:
    """P(X ≤ k), X ~ Bin(n, p)."""
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    return min(1.0, sum(math.exp(_log_pmf(num_successes, n, p)) for num_successes in range(0, k + 1)))


def _bisect(f, lo: float, hi: float, iters: int = 80) -> float:
    lower_bound = lo
    upper_bound = hi
    for _ in range(iters):
        midpoint = (lower_bound + upper_bound) / 2
        if f(midpoint):
            upper_bound = midpoint
        else:
            lower_bound = midpoint
    return (lower_bound + upper_bound) / 2


def clopper_pearson(k: int, n: int, alpha: float = DEFAULT_ALPHA) -> tuple[float, float]:
    """정확(Clopper-Pearson, Biometrika 1934) 양측 100(1-α)% 신뢰구간."""
    if n == 0:
        return 0.0, 1.0
    lower_bound = 0.0 if k == 0 else _bisect(lambda candidate_p: binom_sf(k, n, candidate_p) >= alpha / 2, 0.0, 1.0)
    upper_bound = 1.0 if k == n else _bisect(lambda candidate_p: binom_cdf(k, n, candidate_p) <= alpha / 2, 0.0, 1.0)
    return lower_bound, upper_bound


def binom_test_greater(k: int, n: int, p0: float) -> float:
    """단측 정확 이항검정 p-value: H0 p ≤ p0, H1 p > p0."""
    return binom_sf(k, n, p0)


def mcnemar_exact(b: int, c: int) -> float:
    """단측 정확 McNemar (Psychometrika 1947) p-value.

    b = 신규 엔진만 통과(기존 실패), c = 기존 엔진만 통과(신규 실패).
    H0: 두 엔진 동일, H1: 신규 엔진이 더 우수.
    """
    discordant_pairs = b + c
    if discordant_pairs == 0:
        return 1.0
    return binom_sf(b, discordant_pairs, 0.5)


def sign_test_less(diffs: list[float]) -> float:
    """대응 부호검정 단측 p-value: H1 신규 엔진 CER이 더 작다 (diff = new - old < 0)."""
    negative_count = sum(1 for diff in diffs if diff < 0)
    positive_count = sum(1 for diff in diffs if diff > 0)
    nonzero_count = negative_count + positive_count
    return binom_sf(negative_count, nonzero_count, 0.5) if nonzero_count else 1.0


# ---------------------------------------------------------------------------
# SOTA 대응 비모수·다범주·군집 검정 (Wilcoxon / Permutation / Bowker / Stuart-Maxwell / Obuchowski / Fisher)
# ---------------------------------------------------------------------------


def wilcoxon_signed_rank(diffs: list[float], *, alternative: str = "less") -> dict[str, float]:
    """Wilcoxon (Biometrics Bulletin 1945) 부호순위 검정 (m ≤ 60 정확 동적계획법 + 동점 분산 보정 정규근사).

    alternative:
        - "less"     : H1 diff < 0 (신규 엔진 오류율 감소)
        - "greater"  : H1 diff > 0 (신규 엔진 점수 증가)
        - "two-sided": 양측 검정
    """
    nonzero_diffs = [float(diff) for diff in diffs if abs(diff) > 1e-12]
    num_nonzero = len(nonzero_diffs)
    if num_nonzero == 0:
        return {"w_plus": 0.0, "w_minus": 0.0, "n_nonzero": 0.0, "p_value": 1.0}

    sorted_abs_diffs = sorted((abs(diff), idx) for idx, diff in enumerate(nonzero_diffs))
    ranks = [0.0] * num_nonzero
    tie_group_sizes: list[int] = []
    group_start = 0
    while group_start < num_nonzero:
        group_end = group_start
        while (
            group_end < num_nonzero and abs(sorted_abs_diffs[group_end][0] - sorted_abs_diffs[group_start][0]) <= 1e-12
        ):
            group_end += 1
        average_rank = (group_start + 1 + group_end) / 2.0
        for tie_idx in range(group_start, group_end):
            ranks[sorted_abs_diffs[tie_idx][1]] = average_rank
        if group_end - group_start > 1:
            tie_group_sizes.append(group_end - group_start)
        group_start = group_end

    w_plus = sum(rank for diff, rank in zip(nonzero_diffs, ranks, strict=True) if diff > 0)
    w_minus = sum(rank for diff, rank in zip(nonzero_diffs, ranks, strict=True) if diff < 0)

    # 동점이 없고 m <= 50 이면 부분합 동적계획법으로 정확 꼬리확률 산출
    if not tie_group_sizes and num_nonzero <= 50:
        max_rank_sum = num_nonzero * (num_nonzero + 1) // 2
        subset_sum_counts = [0] * (max_rank_sum + 1)
        subset_sum_counts[0] = 1
        for rank_int in range(1, num_nonzero + 1):
            for rank_sum in range(max_rank_sum, rank_int - 1, -1):
                subset_sum_counts[rank_sum] += subset_sum_counts[rank_sum - rank_int]
        total_sign_assignments = 1 << num_nonzero
        w_plus_int = round(w_plus)
        if alternative == "less":
            p_value = sum(subset_sum_counts[: w_plus_int + 1]) / total_sign_assignments
        elif alternative == "greater":
            p_value = sum(subset_sum_counts[w_plus_int:]) / total_sign_assignments
        else:
            min_tail_prob = (
                min(sum(subset_sum_counts[: w_plus_int + 1]), sum(subset_sum_counts[w_plus_int:]))
                / total_sign_assignments
            )
            p_value = min(1.0, 2.0 * min_tail_prob)
        return {
            "w_plus": round(w_plus, 4),
            "w_minus": round(w_minus, 4),
            "n_nonzero": float(num_nonzero),
            "p_value": round(p_value, 6),
        }

    expected_w = num_nonzero * (num_nonzero + 1.0) / 4.0
    tie_variance_correction = sum(tie_size * (tie_size * tie_size - 1.0) for tie_size in tie_group_sizes) / 48.0
    variance_w = max(
        1e-12, num_nonzero * (num_nonzero + 1.0) * (2.0 * num_nonzero + 1.0) / 24.0 - tie_variance_correction
    )
    std_error_w = math.sqrt(variance_w)
    if alternative == "less":
        z_stat = (w_plus + 0.5 - expected_w) / std_error_w
        p_value = _ND.cdf(z_stat)
    elif alternative == "greater":
        z_stat = (w_plus - 0.5 - expected_w) / std_error_w
        p_value = 1.0 - _ND.cdf(z_stat)
    else:
        z_stat = (abs(w_plus - expected_w) - 0.5) / std_error_w
        p_value = 2.0 * (1.0 - _ND.cdf(max(0.0, z_stat)))
    return {
        "w_plus": round(w_plus, 4),
        "w_minus": round(w_minus, 4),
        "n_nonzero": float(num_nonzero),
        "p_value": round(p_value, 6),
    }


def paired_permutation_test(
    diffs: list[float],
    *,
    alternative: str = "less",
    n_perms: int = 10000,
    seed: int = 0,
) -> dict[str, float]:
    """Fisher (1935) / Pitman (1937) 대응 부호 반전 순열 검정(Paired Sign-Flip Permutation Test).

    m ≤ 16 이면 2^m 전수 열거로 정확 p-value를 계산하고, m > 16 이면 Phipson & Smyth (2010) 보정 몬테카를로 순열 검정을 수행한다.
    """
    nonzero_diffs = [float(diff) for diff in diffs if abs(diff) > 1e-12]
    num_nonzero = len(nonzero_diffs)
    if num_nonzero == 0:
        return {"obs_mean_diff": 0.0, "p_value": 1.0, "exact": 1.0}
    observed_diff_sum = sum(nonzero_diffs)
    abs_diffs = [abs(diff) for diff in nonzero_diffs]

    def is_extreme(permuted_sum: float) -> bool:
        if alternative == "less":
            return permuted_sum <= observed_diff_sum + 1e-12
        if alternative == "greater":
            return permuted_sum >= observed_diff_sum - 1e-12
        return abs(permuted_sum) >= abs(observed_diff_sum) - 1e-12

    if num_nonzero <= 16:
        total_permutations = 1 << num_nonzero
        extreme_count = 0
        for sign_bitmask in range(total_permutations):
            permuted_sum = sum(
                abs_diffs[idx] if ((sign_bitmask >> idx) & 1) else -abs_diffs[idx] for idx in range(num_nonzero)
            )
            if is_extreme(permuted_sum):
                extreme_count += 1
        return {
            "obs_mean_diff": round(observed_diff_sum / len(diffs), 6),
            "p_value": round(extreme_count / total_permutations, 6),
            "exact": 1.0,
        }

    rng = random.Random(seed)
    extreme_count = 1
    for _ in range(n_perms):
        permuted_sum = sum(abs_diff if rng.getrandbits(1) else -abs_diff for abs_diff in abs_diffs)
        if is_extreme(permuted_sum):
            extreme_count += 1
    return {
        "obs_mean_diff": round(observed_diff_sum / len(diffs), 6),
        "p_value": round(extreme_count / (n_perms + 1), 6),
        "exact": 0.0,
    }


def bowker_symmetry_test(table_kxk: list[list[int]]) -> dict[str, float]:
    """Bowker (JASA 1948) K×K 분할표 대칭성 검정: Q_Bowker = ∑_{i<j} (n_ij - n_ji)² / (n_ij + n_ji) ~ χ²_{K(K-1)/2}."""
    num_categories = len(table_kxk)
    q_stat = 0.0
    active_pairs = 0
    for row_idx in range(num_categories):
        for col_idx in range(row_idx + 1, num_categories):
            cell_ij = table_kxk[row_idx][col_idx]
            cell_ji = table_kxk[col_idx][row_idx]
            if cell_ij + cell_ji > 0:
                q_stat += ((cell_ij - cell_ji) ** 2) / (cell_ij + cell_ji)
                active_pairs += 1
    degrees_of_freedom = max(1, num_categories * (num_categories - 1) // 2)
    p_value = 1.0 if active_pairs == 0 else _chi2_sf(q_stat, degrees_of_freedom)
    return {"q_stat": round(q_stat, 4), "df": float(degrees_of_freedom), "p_value": round(p_value, 6)}


def stuart_maxwell_test(table_3x3: list[list[int]]) -> dict[str, float]:
    """Stuart (Biometrika 1955) / Maxwell (1970) 3×3 주변 동질성 검정: Q_SM = d^T S^{-1} d ~ χ²_2."""
    if len(table_3x3) != 3 or any(len(row) != 3 for row in table_3x3):
        raise ValueError("stuart_maxwell_test 는 3x3 표만 지원합니다.")
    row_sums = [sum(table_3x3[row_idx]) for row_idx in range(3)]
    col_sums = [sum(table_3x3[row_idx][col_idx] for row_idx in range(3)) for col_idx in range(3)]
    marginal_diff_0 = float(row_sums[0] - col_sums[0])
    marginal_diff_1 = float(row_sums[1] - col_sums[1])
    if abs(marginal_diff_0) <= 1e-12 and abs(marginal_diff_1) <= 1e-12:
        return {"q_stat": 0.0, "df": 2.0, "p_value": 1.0}
    cov_00 = float(row_sums[0] + col_sums[0] - 2 * table_3x3[0][0])
    cov_11 = float(row_sums[1] + col_sums[1] - 2 * table_3x3[1][1])
    cov_01 = -float(table_3x3[0][1] + table_3x3[1][0])
    cov_determinant = cov_00 * cov_11 - cov_01 * cov_01
    if cov_determinant <= 1e-12:
        # 특이 공분산 행렬인 경우 1차원 McNemar 형태로 축소
        fallback_denominator = max(1.0, cov_00 + cov_11)
        q_stat = (marginal_diff_0 * marginal_diff_0 + marginal_diff_1 * marginal_diff_1) / fallback_denominator
        return {"q_stat": round(q_stat, 4), "df": 1.0, "p_value": round(_chi2_sf(q_stat, 1), 6)}
    q_stat = (
        cov_11 * marginal_diff_0 * marginal_diff_0
        - 2.0 * cov_01 * marginal_diff_0 * marginal_diff_1
        + cov_00 * marginal_diff_1 * marginal_diff_1
    ) / cov_determinant
    return {"q_stat": round(q_stat, 4), "df": 2.0, "p_value": round(_chi2_sf(q_stat, 2), 6)}


def obuchowski_cluster_mcnemar(page_b_c_pairs: list[tuple[int, int]]) -> dict[str, float]:
    """Obuchowski (Biometrics 1998) 페이지 군집 상관 보정 대응 이항(Clustered McNemar) 검정."""
    active_clusters = [(b_count, c_count) for b_count, c_count in page_b_c_pairs if (b_count + c_count) > 0]
    num_clusters = len(active_clusters)
    total_b_only = sum(b_count for b_count, _ in active_clusters)
    total_c_only = sum(c_count for _, c_count in active_clusters)
    if num_clusters == 0 or (total_b_only + total_c_only) == 0:
        return {"z_stat": 0.0, "p_value_one_sided": 1.0, "deff": 1.0, "active_clusters": 0.0}
    cluster_diffs = [b_count - c_count for b_count, c_count in active_clusters]
    clustered_variance = float(sum(cluster_diff * cluster_diff for cluster_diff in cluster_diffs))
    if num_clusters >= 2:
        mean_cluster_diff = sum(cluster_diffs) / num_clusters
        clustered_variance = max(
            clustered_variance,
            num_clusters
            * sum((cluster_diff - mean_cluster_diff) ** 2 for cluster_diff in cluster_diffs)
            / (num_clusters - 1),
        )
    independent_variance = float(total_b_only + total_c_only)
    design_effect = clustered_variance / max(1.0, independent_variance)
    z_stat = (total_b_only - total_c_only) / math.sqrt(max(1e-12, clustered_variance))
    p_value_one_sided = 1.0 - _ND.cdf(z_stat)
    return {
        "z_stat": round(z_stat, 4),
        "p_value_one_sided": round(p_value_one_sided, 6),
        "deff": round(design_effect, 4),
        "active_clusters": float(num_clusters),
    }


def two_proportion_exact_fisher(
    k1: int, n1: int, k2: int, n2: int, *, alpha: float = 0.05
) -> dict[str, float | tuple[float, float]]:
    """Fisher (JRSS 1922) 2×2 정확 검정(Two-Sided Hypergeometric Exact Test) 및 비율 차이 신뢰구간."""
    if n1 <= 0 or n2 <= 0:
        return {"p1": 0.0, "p2": 0.0, "diff": 0.0, "diff_ci": (0.0, 0.0), "p_value": 1.0}
    prop_1, prop_2 = k1 / n1, k2 / n2
    prop_diff = prop_1 - prop_2
    total_n = n1 + n2
    total_successes = k1 + k2
    observed_log_prob = _hypergeom_log_pmf(k1, n1, total_successes, total_n)
    min_k1 = max(0, n1 - (total_n - total_successes))
    max_k1 = min(n1, total_successes)
    p_value = 0.0
    for candidate_k1 in range(min_k1, max_k1 + 1):
        candidate_log_prob = _hypergeom_log_pmf(candidate_k1, n1, total_successes, total_n)
        if candidate_log_prob <= observed_log_prob + 1e-12:
            p_value += math.exp(candidate_log_prob)
    standard_error = math.sqrt(max(1e-12, prop_1 * (1.0 - prop_1) / n1 + prop_2 * (1.0 - prop_2) / n2))
    half_width = z(1.0 - alpha / 2.0) * standard_error
    return {
        "p1": round(prop_1, 4),
        "p2": round(prop_2, 4),
        "diff": round(prop_diff, 4),
        "diff_ci": (round(max(-1.0, prop_diff - half_width), 4), round(min(1.0, prop_diff + half_width), 4)),
        "p_value": round(min(1.0, p_value), 6),
    }


def holm(pvalues: dict[str, float], alpha: float = DEFAULT_ALPHA) -> dict[str, bool]:
    """Holm-Bonferroni (Holm, Scand. J. Stat. 1979) 다중비교 보정. 가족오류율(FWER)을 alpha로 통제한다."""
    sorted_pvalues = sorted(pvalues.items(), key=lambda item: item[1])
    num_hypotheses = len(sorted_pvalues)
    result: dict[str, bool] = {}
    keep_rejecting = True
    for rank_idx, (hypothesis_name, raw_pvalue) in enumerate(sorted_pvalues):
        keep_rejecting = keep_rejecting and raw_pvalue <= alpha / (num_hypotheses - rank_idx)
        result[hypothesis_name] = keep_rejecting
    return result


def holm_stepdown(pvalues: dict[str, float], alpha: float = DEFAULT_ALPHA) -> dict[str, dict[str, float | bool]]:
    """Holm (1979) Step-Down 다중검정: 보정 p-value (p_adj_i = max_{j≤i} min(1, (m-j+1)·p_(j))) 및 기각 여부를 함께 반환한다."""
    sorted_pvalues = sorted(pvalues.items(), key=lambda item: item[1])
    num_hypotheses = len(sorted_pvalues)
    stepdown_results: dict[str, dict[str, float | bool]] = {}
    running_max_adj_p = 0.0
    keep_rejecting = True
    for rank_idx, (hypothesis_name, raw_pvalue) in enumerate(sorted_pvalues):
        adjusted_pvalue = min(1.0, (num_hypotheses - rank_idx) * max(0.0, float(raw_pvalue)))
        running_max_adj_p = max(running_max_adj_p, adjusted_pvalue)
        keep_rejecting = keep_rejecting and (running_max_adj_p <= alpha)
        stepdown_results[hypothesis_name] = {
            "raw_p": round(float(raw_pvalue), 6),
            "adj_p": round(running_max_adj_p, 6),
            "rejected": keep_rejecting,
        }
    return stepdown_results


# ---------------------------------------------------------------------------
# 표본 크기
# ---------------------------------------------------------------------------


def fpc(n0: float, population: int | None) -> float:
    """유한모집단 보정."""
    if not population:
        return n0
    return n0 / (1 + (n0 - 1) / population)


def n_estimate(margin: float, alpha: float = DEFAULT_ALPHA, p: float = 0.5, population: int | None = None) -> int:
    """비율을 ±margin 이내로 추정(양측 신뢰수준 1-α)하는 데 필요한 n."""
    unadjusted_n = z(1 - alpha / 2) ** 2 * p * (1 - p) / margin**2
    return math.ceil(fpc(unadjusted_n, population))


def n_zero_failure(p_max: float, alpha: float = DEFAULT_ALPHA) -> int:
    """n개 표본 모두 통과할 때 '실패율 < p_max'를 유의수준 α로 주장할 수 있는 최소 n."""
    return math.ceil(math.log(alpha) / math.log(1 - p_max))


def n_binomial_exact(
    p0: float, p1: float, alpha: float = DEFAULT_ALPHA, power: float = 0.95, n_max: int = 20000
) -> tuple[int, int]:
    """정확 이항검정(H0 p≤p0, H1 p=p1) 최소 표본 크기와 그때의 기각 임계값 k."""
    for sample_size in range(1, n_max + 1):
        # α 이하가 되는 최소 k
        lower_k, upper_k = 0, sample_size + 1
        while lower_k < upper_k:
            midpoint_k = (lower_k + upper_k) // 2
            if binom_sf(midpoint_k, sample_size, p0) <= alpha:
                upper_k = midpoint_k
            else:
                lower_k = midpoint_k + 1
        critical_k = lower_k
        if critical_k <= sample_size and binom_sf(critical_k, sample_size, p1) >= power:
            return sample_size, critical_k
    raise ValueError("n_max 안에서 조건을 만족하는 표본 크기를 찾지 못했습니다.")


def n_mcnemar(p10: float, p01: float, alpha: float = DEFAULT_ALPHA, power: float = 0.95) -> int:
    """대응 비교(McNemar, 단측) 표본 크기 (Connor, Biometrics 1987 정규근사)."""
    discordant_prop = p10 + p01
    net_diff_prop = p10 - p01
    numerator_root = z(1 - alpha) * math.sqrt(discordant_prop) + z(power) * math.sqrt(
        discordant_prop - net_diff_prop**2
    )
    return math.ceil(numerator_root**2 / net_diff_prop**2)


@dataclass
class SizePlan:
    population: int
    alpha: float
    estimate_n: int
    estimate_margin: float
    zero_failure_n: int
    zero_failure_pmax: float
    exact_n: int
    exact_k: int
    exact_p0: float
    exact_p1: float
    mcnemar_n: int
    mcnemar_p10: float
    mcnemar_p01: float
    power: float
    element_n: int
    element_classes: int
    element_pmax: float

    @property
    def hypothesis_n(self) -> int:
        """가설검정(우월성·합격선) 목적에 필요한 n."""
        return max(self.zero_failure_n, self.exact_n, self.mcnemar_n)


def plan(
    population: int,
    *,
    alpha: float = DEFAULT_ALPHA,
    margin: float = 0.05,
    p_max: float = 0.05,
    p0: float = 0.90,
    p1: float = 0.97,
    p10: float = 0.27,
    p01: float = 0.02,
    power: float = 0.95,
    element_classes: int = 8,
    element_pmax: float = 0.10,
) -> SizePlan:
    exact_n, exact_k = n_binomial_exact(p0, p1, alpha, power)
    return SizePlan(
        population=population,
        alpha=alpha,
        estimate_n=n_estimate(margin, alpha, population=population),
        estimate_margin=margin,
        zero_failure_n=n_zero_failure(p_max, alpha),
        zero_failure_pmax=p_max,
        exact_n=exact_n,
        exact_k=exact_k,
        exact_p0=p0,
        exact_p1=p1,
        mcnemar_n=n_mcnemar(p10, p01, alpha, power),
        mcnemar_p10=p10,
        mcnemar_p01=p01,
        power=power,
        # 요소(그림/표/차트/...)별 무결점 실증, Bonferroni로 α를 클래스 수만큼 나눔
        element_n=n_zero_failure(element_pmax, alpha / element_classes),
        element_classes=element_classes,
        element_pmax=element_pmax,
    )


# ---------------------------------------------------------------------------
# 순차 반복 샘플링 (Group Sequential Design — Lan-DeMets 1983 Markov DP & Jennison-Turnbull 2000)
# ---------------------------------------------------------------------------


@dataclass
class SequentialPlan:
    rounds: int
    per_round: int
    p0: float
    p1: float
    alpha: float
    alpha_per_look: float
    type1_exact: float
    power_exact: float
    expected_n_h1: float
    ns: list[int]
    ks: list[int | None]
    futility_max_failures: int
    expected_n_h0: float = 0.0
    population: int = 7344
    fpc_type1_exact: float = 0.0
    spending: str = "pocock"


def _remaining_max_failures(ns: list[int], ks: list[int | None]) -> list[int | None]:
    """각 라운드 시점에서 이후(현재 포함) 성공 종료가 가능한 최대 허용 누적 실패 수."""
    max_allowed_failures_by_round: list[int | None] = [None] * len(ns)
    running_max_failures: int | None = None
    for round_idx in range(len(ns) - 1, -1, -1):
        rejection_k = ks[round_idx]
        if rejection_k is not None:
            allowed_failures_at_round = ns[round_idx] - rejection_k
            running_max_failures = (
                allowed_failures_at_round
                if running_max_failures is None
                else max(running_max_failures, allowed_failures_at_round)
            )
        max_allowed_failures_by_round[round_idx] = running_max_failures
    return max_allowed_failures_by_round


def _hypergeom_log_pmf(x: int, step: int, K_rem: int, N_rem: int) -> float:
    """유한모집단 비복원 추출 Hypergeometric(N_rem, K_rem, step) 로그 확률질량함수."""
    if x < max(0, step - (N_rem - K_rem)) or x > min(step, K_rem):
        return -math.inf
    return (
        math.lgamma(K_rem + 1)
        - math.lgamma(x + 1)
        - math.lgamma(K_rem - x + 1)
        + math.lgamma(N_rem - K_rem + 1)
        - math.lgamma(step - x + 1)
        - math.lgamma(N_rem - K_rem - (step - x) + 1)
        - (math.lgamma(N_rem + 1) - math.lgamma(step + 1) - math.lgamma(N_rem - step + 1))
    )


def lan_demets_alpha_star(
    t: float, alpha: float = DEFAULT_ALPHA, spending: str = "obrien_fleming", gamma: float = -4.0
) -> float:
    """Lan & DeMets (Biometrika 1983) 및 Hwang-Shih-DeCani (Stat. Med. 1990) 누적 α-소비 함수 α*(t)."""
    info_fraction = max(0.0, min(1.0, float(t)))
    if info_fraction <= 0.0:
        return 0.0
    if info_fraction >= 1.0:
        return alpha
    if spending in ("obrien_fleming", "lan_demets_obf"):
        obf_z_threshold = z(1.0 - alpha / 2.0) / math.sqrt(info_fraction)
        return min(alpha, 2.0 * (1.0 - _ND.cdf(obf_z_threshold)))
    if spending == "hwang_shih_decani":
        if abs(gamma) < 1e-9:
            return alpha * info_fraction
        return alpha * (1.0 - math.exp(-gamma * info_fraction)) / (1.0 - math.exp(-gamma))
    # Pocock-type log-spending α*(t) = α · ln(1 + (e - 1)·t)
    return alpha * math.log(1.0 + (math.e - 1.0) * info_fraction)


def lan_demets_boundaries(
    ns: list[int],
    p0: float,
    alpha: float = DEFAULT_ALPHA,
    *,
    spending: str = "obrien_fleming",
    population: int | None = None,
) -> list[int | None]:
    """Markov 연속 분포 상에서 증분 α-예산 Δα_r = α*(t_r) - ∑_{j<r} spent_j 를 정확히 통제하는 이산 경계 ks 를 산출한다 (Jennison & Turnbull 2000)."""
    max_sample_size = ns[-1]
    continuation_prob_by_successes: dict[int, float] = {0: 1.0}
    prev_sample_size = 0
    cumulative_alpha_spent = 0.0
    rejection_boundaries: list[int | None] = []
    population_total_successes = round(population * p0) if population else 0

    for current_sample_size in ns:
        step_sample_size = current_sample_size - prev_sample_size
        info_fraction = current_sample_size / max_sample_size
        target_cumulative_alpha = lan_demets_alpha_star(info_fraction, alpha, spending=spending)
        incremental_alpha_budget = max(0.0, target_cumulative_alpha - cumulative_alpha_spent)

        next_stage_prob_by_successes: dict[int, float] = {}
        if population and population >= max_sample_size:
            remaining_population = population - prev_sample_size
            for prev_successes, prev_prob in continuation_prob_by_successes.items():
                remaining_population_successes = population_total_successes - prev_successes
                for step_successes in range(step_sample_size + 1):
                    step_log_prob = _hypergeom_log_pmf(
                        step_successes, step_sample_size, remaining_population_successes, remaining_population
                    )
                    if step_log_prob == -math.inf:
                        continue
                    new_successes = prev_successes + step_successes
                    next_stage_prob_by_successes[new_successes] = next_stage_prob_by_successes.get(
                        new_successes, 0.0
                    ) + prev_prob * math.exp(step_log_prob)
        else:
            step_binom_probs = [
                math.exp(_log_pmf(step_k, step_sample_size, p0)) for step_k in range(step_sample_size + 1)
            ]
            for prev_successes, prev_prob in continuation_prob_by_successes.items():
                for step_successes, step_prob in enumerate(step_binom_probs):
                    new_successes = prev_successes + step_successes
                    next_stage_prob_by_successes[new_successes] = (
                        next_stage_prob_by_successes.get(new_successes, 0.0) + prev_prob * step_prob
                    )

        # 상위 꼬리 확률 P(S_r >= k, continue to r) <= budget 인 최소 k 탐색
        upper_tail_prob = 0.0
        rejection_threshold_k: int | None = None
        for candidate_k in range(current_sample_size, -1, -1):
            prob_at_candidate_k = next_stage_prob_by_successes.get(candidate_k, 0.0)
            if upper_tail_prob + prob_at_candidate_k <= incremental_alpha_budget + 1e-15:
                upper_tail_prob += prob_at_candidate_k
                rejection_threshold_k = candidate_k
            else:
                break

        rejection_boundaries.append(rejection_threshold_k)
        cumulative_alpha_spent += upper_tail_prob
        if rejection_threshold_k is not None:
            continuation_prob_by_successes = {
                num_successes: prob
                for num_successes, prob in next_stage_prob_by_successes.items()
                if num_successes < rejection_threshold_k
            }
        else:
            continuation_prob_by_successes = next_stage_prob_by_successes
        prev_sample_size = current_sample_size
    return rejection_boundaries


def sequential_type1_and_power(
    ns: list[int],
    ks: list[int | None],
    p: float,
    *,
    stop_on_futility: bool = True,
    population: int | None = None,
) -> tuple[float, float]:
    """누적합이 라운드별 임계값 ks 를 처음 넘는 정확 확률과 기대 표본 크기.

    population 이 지정되면 유한모집단 비복원 추출(초기하분포 전이)을 사용하고,
    None 이면 독립 Bernoulli(p) 이항분포 전이를 사용한다.
    """
    max_allowed_failures_by_round = _remaining_max_failures(ns, ks) if stop_on_futility else [None] * len(ns)
    continuation_prob_by_successes: dict[int, float] = {0: 1.0}
    prev_sample_size = 0
    total_rejection_prob = 0.0
    expected_sample_size = 0.0
    population_total_successes = round(population * p) if population else 0
    for current_sample_size, rejection_k, max_allowed_failures in zip(
        ns, ks, max_allowed_failures_by_round, strict=True
    ):
        step_sample_size = current_sample_size - prev_sample_size
        next_continuation_dist: dict[int, float] = {}
        stage_rejection_prob = 0.0
        stage_futility_prob = 0.0
        if population and population >= ns[-1]:
            remaining_population = population - prev_sample_size
            for prev_successes, prev_prob in continuation_prob_by_successes.items():
                remaining_population_successes = population_total_successes - prev_successes
                for step_successes in range(step_sample_size + 1):
                    step_log_prob = _hypergeom_log_pmf(
                        step_successes, step_sample_size, remaining_population_successes, remaining_population
                    )
                    if step_log_prob == -math.inf:
                        continue
                    new_successes = prev_successes + step_successes
                    transition_prob = prev_prob * math.exp(step_log_prob)
                    if rejection_k is not None and new_successes >= rejection_k:
                        stage_rejection_prob += transition_prob
                    elif (
                        max_allowed_failures is not None
                        and (current_sample_size - new_successes) > max_allowed_failures
                    ):
                        stage_futility_prob += transition_prob
                    else:
                        next_continuation_dist[new_successes] = (
                            next_continuation_dist.get(new_successes, 0.0) + transition_prob
                        )
        else:
            step_binom_probs = [
                math.exp(_log_pmf(step_k, step_sample_size, p)) for step_k in range(step_sample_size + 1)
            ]
            for prev_successes, prev_prob in continuation_prob_by_successes.items():
                for step_successes, step_prob in enumerate(step_binom_probs):
                    new_successes = prev_successes + step_successes
                    transition_prob = prev_prob * step_prob
                    if rejection_k is not None and new_successes >= rejection_k:
                        stage_rejection_prob += transition_prob
                    elif (
                        max_allowed_failures is not None
                        and (current_sample_size - new_successes) > max_allowed_failures
                    ):
                        stage_futility_prob += transition_prob
                    else:
                        next_continuation_dist[new_successes] = (
                            next_continuation_dist.get(new_successes, 0.0) + transition_prob
                        )
        total_rejection_prob += stage_rejection_prob
        expected_sample_size += current_sample_size * (stage_rejection_prob + stage_futility_prob)
        continuation_prob_by_successes = next_continuation_dist
        prev_sample_size = current_sample_size
    expected_sample_size += ns[-1] * sum(continuation_prob_by_successes.values())
    return min(1.0, total_rejection_prob), expected_sample_size


def sequential_plan(
    rounds: int = 30,
    per_round: int = 50,
    *,
    p0: float = 0.98,
    p1: float = 0.995,
    alpha: float = DEFAULT_ALPHA,
    population: int = 7344,
    spending: str = "pocock",
) -> SequentialPlan:
    """전체 누적 제1종 오류율 ≤ alpha 를 보장하는 가장 높은 검정력의 라운드별 임계값 ks 를 구한다.

    spending:
        - "pocock": 모든 라운드에 동일한 조건부 꼬리확률 상한(a_look)을 배분하는 이산 균등 경계 (기본값)
        - "obrien_fleming": Lan-DeMets O'Brien-Fleming α-소비 함수 2*(1 - Φ(z_{1-α/2}/√t)) 비례 경계
        - "lan_demets_obf" / "hwang_shih_decani": Markov 연속 분포 증분 α-소비 경계
    """
    round_sample_sizes = [per_round * round_idx for round_idx in range(1, rounds + 1)]
    max_sample_size = round_sample_sizes[-1]

    if spending in ("lan_demets_obf", "hwang_shih_decani"):
        best_boundaries = lan_demets_boundaries(round_sample_sizes, p0, alpha, spending=spending)
        best_alpha_scale = alpha / rounds
    else:

        def look_alpha(alpha_scale: float, current_sample_size: int) -> float:
            if spending == "obrien_fleming":
                info_fraction = current_sample_size / max_sample_size
                obf_z_threshold = z(1.0 - alpha / 2.0) / math.sqrt(info_fraction)
                obf_cumulative_spend = 2.0 * (1.0 - _ND.cdf(obf_z_threshold))
                return max(1e-12, alpha_scale * (obf_cumulative_spend / alpha))
            return alpha_scale

        def make_ks(alpha_scale: float) -> list[int | None]:
            boundaries: list[int | None] = []
            for current_sample_size in round_sample_sizes:
                round_alpha = look_alpha(alpha_scale, current_sample_size)
                lower_k, upper_k = 0, current_sample_size + 1
                while lower_k < upper_k:
                    midpoint_k = (lower_k + upper_k) // 2
                    if binom_sf(midpoint_k, current_sample_size, p0) <= round_alpha:
                        upper_k = midpoint_k
                    else:
                        lower_k = midpoint_k + 1
                boundaries.append(lower_k if lower_k <= current_sample_size else None)
            return boundaries

        # 이분 탐색으로 정확 전체 Type I error <= alpha 인 최대 a_scale 탐색
        lower_alpha_scale = alpha / rounds
        upper_alpha_scale = alpha * (3.0 if spending == "obrien_fleming" else 1.0)
        best_alpha_scale = lower_alpha_scale
        best_boundaries = make_ks(lower_alpha_scale)
        upper_boundaries = make_ks(upper_alpha_scale)
        if sequential_type1_and_power(round_sample_sizes, upper_boundaries, p0)[0] <= alpha:
            best_alpha_scale = upper_alpha_scale
            best_boundaries = upper_boundaries
        else:
            for _ in range(25):
                midpoint_alpha_scale = (lower_alpha_scale + upper_alpha_scale) / 2
                candidate_boundaries = make_ks(midpoint_alpha_scale)
                type1_error, _ = sequential_type1_and_power(round_sample_sizes, candidate_boundaries, p0)
                if type1_error <= alpha:
                    best_alpha_scale = midpoint_alpha_scale
                    best_boundaries = candidate_boundaries
                    lower_alpha_scale = midpoint_alpha_scale
                else:
                    upper_alpha_scale = midpoint_alpha_scale

    type1_error, expected_n_under_h0 = sequential_type1_and_power(round_sample_sizes, best_boundaries, p0)
    fpc_type1_error, _ = sequential_type1_and_power(round_sample_sizes, best_boundaries, p0, population=population)
    statistical_power, expected_n_under_h1 = sequential_type1_and_power(round_sample_sizes, best_boundaries, p1)
    remaining_max_failures = _remaining_max_failures(round_sample_sizes, best_boundaries)
    futility_max_failures = (
        (remaining_max_failures[0] + 1) if remaining_max_failures and remaining_max_failures[0] is not None else 0
    )
    return SequentialPlan(
        rounds=rounds,
        per_round=per_round,
        p0=p0,
        p1=p1,
        alpha=alpha,
        alpha_per_look=round(best_alpha_scale, 8),
        type1_exact=round(type1_error, 6),
        power_exact=round(statistical_power, 4),
        expected_n_h1=round(expected_n_under_h1, 1),
        ns=round_sample_sizes,
        ks=best_boundaries,
        futility_max_failures=futility_max_failures,
        expected_n_h0=round(expected_n_under_h0, 1),
        population=population,
        fpc_type1_exact=round(fpc_type1_error, 6),
        spending=spending,
    )


def sequential_p_and_ci(
    ns: list[int],
    ks: list[int | None],
    stop_round: int,
    k_obs: int,
    p0: float = 0.98,
    alpha: float = DEFAULT_ALPHA,
    *,
    stop_on_futility: bool = True,
) -> tuple[float, tuple[float, float]]:
    """순차 실험이 stop_round(1-based)에서 누적 합격 k_obs로 종료됐을 때 Stagewise 정확 p-value와 양측 1-α 신뢰구간 (Jennison & Turnbull 2000)."""
    if stop_round < 1 or stop_round > len(ns):
        raise ValueError("stop_round 범위 오류")
    truncated_ns = ns[:stop_round]
    stopped_sample_size = ns[stop_round - 1]
    planned_boundary_k = ks[stop_round - 1]
    # 비경계 중단(무익 중단 또는 최종 라운드 미달: k_obs < k_planned) 시에는
    # 실제로 발동하지 않은 이전 조기 성공 경계가 하한 역산 시 가짜 기각 확률을 부풀리지 않도록 보정
    if planned_boundary_k is not None and k_obs < planned_boundary_k:
        effective_lower_boundaries: list[int | None] = [None] * (stop_round - 1) + [k_obs]
    else:
        effective_lower_boundaries = list(ks[: stop_round - 1]) + [k_obs]

    def stagewise_tail(candidate_p: float) -> float:
        return sequential_type1_and_power(
            truncated_ns, effective_lower_boundaries, candidate_p, stop_on_futility=stop_on_futility
        )[0]

    stagewise_p_value = stagewise_tail(p0)
    clopper_pearson_lower, clopper_pearson_upper = clopper_pearson(k_obs, stopped_sample_size, alpha)
    ci_lower = 0.0 if k_obs <= 0 else _bisect(lambda candidate_p: stagewise_tail(candidate_p) >= alpha / 2, 0.0, 1.0)
    if k_obs >= stopped_sample_size:
        ci_upper = 1.0
    else:
        effective_upper_boundaries = list(effective_lower_boundaries[: stop_round - 1]) + [k_obs + 1]
        stagewise_upper = _bisect(
            lambda candidate_p: (
                sequential_type1_and_power(
                    truncated_ns, effective_upper_boundaries, candidate_p, stop_on_futility=stop_on_futility
                )[0]
                >= 1.0 - alpha / 2
            ),
            0.0,
            1.0,
        )
        ci_lower = min(ci_lower, clopper_pearson_lower) if ci_lower > k_obs / stopped_sample_size else ci_lower
        ci_upper = max(stagewise_upper, clopper_pearson_upper)
    return stagewise_p_value, (ci_lower, ci_upper)


# ---------------------------------------------------------------------------
# SOTA Anytime-Valid 비복원 베팅 마팅게일 e-과정 및 신뢰수열 (Waudby-Smith & Ramdas JRSS-B 2024)
# ---------------------------------------------------------------------------


@dataclass
class BettingProcessResult:
    """유한모집단(N) 비복원 추출 기반 Anytime-Valid 베팅 마팅게일 e-값 및 신뢰수열 결과."""

    n: int
    population: int
    mean_obs: float
    e_value_at_p0: float
    always_valid_p_value: float
    cs_lower: float
    cs_upper: float


def e_value_without_replacement(outcomes: list[int | bool], p0: float, *, population: int = 7344) -> float:
    """유한모집단(N) 비복원 추출 하에서 H0: μ ≤ p0 에 대한 GRAPA/Krichevsky-Trofimov 베팅 마팅게일 자본 K_t (Waudby-Smith & Ramdas JRSS-B 2024, arXiv:2010.09686).

    각 시점 t 에서 조건부 모집단 평균 μ_t(p0) = (N·p0 - ∑_{i<t} X_i) / (N - t + 1) 에 대해
    단측 베팅 비율 λ_t ∈ [0, 0.5 / μ_t] 로 마팅게일 자본 K_t = ∏_{i=1}^t (1 + λ_i (X_i - μ_i)) 를 갱신한다.
    Ville (1939) 부등식에 의해 모든 정지시간 τ 에서 P_{p0}(sup_t K_t ≥ 1/α) ≤ α 가 보장된다.
    """
    if not outcomes:
        return 1.0
    if p0 >= 1.0:
        return 0.0
    if p0 <= 0.0:
        return math.inf if any(outcomes) else 1.0

    log_wealth = 0.0
    cumulative_successes = 0.0
    cumulative_residual = 0.0
    cumulative_squared_residual = 1e-4
    effective_population = max(population, len(outcomes) + 1)

    for step_idx, raw_outcome in enumerate(outcomes):
        outcome_val = 1.0 if raw_outcome else 0.0
        remaining_population = effective_population - step_idx
        conditional_null_mean = max(
            0.0, min(1.0, (effective_population * p0 - cumulative_successes) / remaining_population)
        )
        if conditional_null_mean >= 1.0:
            if outcome_val < 1.0:
                return 0.0
            cumulative_successes += outcome_val
            continue
        if conditional_null_mean <= 0.0:
            if outcome_val > 0.0:
                return math.inf
            continue
        # 예측적 empirical Bernstein / GRAPA 베팅 비율 (음수 자본 방지를 위해 [0, 0.75 / (1 - mu_t)] 및 [0, 0.75 / mu_t] 클리핑)
        raw_betting_fraction = (
            max(0.0, cumulative_residual / (cumulative_squared_residual + 1.0)) if step_idx > 0 else 0.25
        )
        max_safe_betting_fraction = 0.85 / conditional_null_mean
        betting_fraction = min(raw_betting_fraction, max_safe_betting_fraction)
        wealth_multiplier = 1.0 + betting_fraction * (outcome_val - conditional_null_mean)
        if wealth_multiplier <= 1e-15:
            return 0.0
        log_wealth += math.log(wealth_multiplier)
        prediction_residual = outcome_val - conditional_null_mean
        cumulative_residual += prediction_residual
        cumulative_squared_residual += prediction_residual * prediction_residual
        cumulative_successes += outcome_val
    return math.exp(min(700.0, log_wealth))


def _e_value_two_sided_wo_replacement(outcomes: list[int | bool], m: float, *, population: int = 7344) -> float:
    """양측 신뢰수열 구성을 위한 대칭 혼합 베팅 마팅게일 M_t(m) = 0.5 * (K_t^+(m) + K_t^-(m))."""
    e_upper = e_value_without_replacement(outcomes, m, population=population)
    inverted_outcomes = [0 if outcome else 1 for outcome in outcomes]
    e_lower = e_value_without_replacement(inverted_outcomes, 1.0 - m, population=population)
    return 0.5 * (e_upper + e_lower)


def betting_cs_without_replacement(
    outcomes: list[int | bool],
    *,
    p0: float = 0.98,
    population: int = 7344,
    alpha: float = DEFAULT_ALPHA,
) -> BettingProcessResult:
    """Waudby-Smith & Ramdas (NeurIPS 2020 / JRSS-B 2024) 비복원 추출 상시 타당 신뢰수열(Confidence Sequence) 및 e-값을 산출한다."""
    num_samples = len(outcomes)
    if num_samples == 0:
        return BettingProcessResult(0, population, 0.0, 1.0, 1.0, 0.0, 1.0)
    num_passed = sum(1 for outcome in outcomes if outcome)
    mean_obs = num_passed / num_samples
    e_value_at_null = e_value_without_replacement(outcomes, p0, population=population)
    always_valid_p_value = min(1.0, 1.0 / max(1e-15, e_value_at_null))
    martingale_rejection_threshold = 1.0 / alpha

    # 단조 그리드/이분 탐색으로 {m : M_t(m) < 1/α} 신뢰수열 구간 산출
    cs_lower_bound = (
        0.0
        if num_passed == 0
        else _bisect(
            lambda candidate_mean: (
                _e_value_two_sided_wo_replacement(outcomes, candidate_mean, population=population)
                < martingale_rejection_threshold
            ),
            0.0,
            mean_obs,
            iters=45,
        )
    )
    cs_upper_bound = (
        1.0
        if num_passed == num_samples
        else _bisect(
            lambda candidate_mean: (
                _e_value_two_sided_wo_replacement(outcomes, candidate_mean, population=population)
                >= martingale_rejection_threshold
            ),
            mean_obs,
            1.0,
            iters=45,
        )
    )
    return BettingProcessResult(
        n=num_samples,
        population=population,
        mean_obs=round(mean_obs, 4),
        e_value_at_p0=round(e_value_at_null, 4),
        always_valid_p_value=round(always_valid_p_value, 6),
        cs_lower=round(cs_lower_bound, 4),
        cs_upper=round(cs_upper_bound, 4),
    )


# ---------------------------------------------------------------------------
# SOTA 복합표본 추론: Cochran 군집비, Korn-Graubard Beta CI, Horvitz-Thompson, Woodruff, Rao-Wu Bootstrap, Neyman 배분
# ---------------------------------------------------------------------------


def korn_graubard_beta_ci(
    r_hat: float,
    se: float,
    n_clusters: int,
    df: int | None = None,
    alpha: float = DEFAULT_ALPHA,
) -> tuple[float, float]:
    """Korn & Graubard (Survey Methodology / Amer. Stat. 1998) 복합표본 소표본 비율 신뢰구간.

    Student-t 분위수 보정 유효 표본 크기 n_eff* = [p(1-p)/se²] · (z_{1-α/2} / t_{df, 1-α/2})² 를 산출하여
    정확 Clopper-Pearson(불완전 베타 분포 역함수)에 대입한다.
    """
    if n_clusters <= 0:
        return 0.0, 1.0
    degrees_of_freedom = max(1, df if df is not None else (n_clusters - 1))
    if se <= 1e-15 or r_hat <= 0.0 or r_hat >= 1.0:
        return clopper_pearson(round(r_hat * n_clusters), n_clusters, alpha)
    normal_quantile = z(1.0 - alpha / 2.0)
    t_quantile = _student_t_quantile(1.0 - alpha / 2.0, degrees_of_freedom)
    unadjusted_effective_n = r_hat * (1.0 - r_hat) / (se * se)
    t_adjusted_effective_n = max(
        1, min(n_clusters * 50, round(unadjusted_effective_n * ((normal_quantile / t_quantile) ** 2)))
    )
    effective_successes = max(0, min(t_adjusted_effective_n, round(r_hat * t_adjusted_effective_n)))
    return clopper_pearson(effective_successes, t_adjusted_effective_n, alpha)


def cluster_ratio_ci(
    passed_per_page: list[int], total_per_page: list[int], alpha: float = DEFAULT_ALPHA
) -> tuple[float, tuple[float, float]]:
    """페이지 군집 단위 유닛 테스트 통과율(지표 1: ∑U_i / ∑M_i)과 Cochran 군집 보정 양측 1-α 신뢰구간.

    모든 페이지가 100%(또는 0%) 통과하여 표본 군집 잔차 분산 s^2 = 0 이 되는 경계 조건에서는
    Korn & Graubard (1998) 권고에 따라 유효 군집 표본 크기(n 페이지) 기준 정확 Clopper-Pearson 구간으로 폴백한다.
    """
    num_pages = len(passed_per_page)
    total_passed_units = sum(passed_per_page)
    total_units = sum(total_per_page)
    if num_pages == 0 or total_units == 0:
        return 0.0, (0.0, 1.0)
    estimated_ratio = total_passed_units / total_units
    if num_pages < 2:
        return estimated_ratio, clopper_pearson(total_passed_units, total_units, alpha)
    mean_units_per_page = total_units / num_pages
    cluster_residual_variance = sum(
        (page_passed_units - estimated_ratio * page_total_units) ** 2
        for page_passed_units, page_total_units in zip(passed_per_page, total_per_page, strict=True)
    ) / (num_pages - 1)
    zero_var_cp_lower, _ = clopper_pearson(num_pages, num_pages, alpha)
    _, zero_var_cp_upper = clopper_pearson(0, num_pages, alpha)
    if cluster_residual_variance <= 1e-15:
        fallback_cp_lower, fallback_cp_upper = clopper_pearson(round(estimated_ratio * num_pages), num_pages, alpha)
        return estimated_ratio, (fallback_cp_lower, fallback_cp_upper)
    standard_error = math.sqrt(cluster_residual_variance) / (mean_units_per_page * math.sqrt(num_pages))
    half_width = z(1 - alpha / 2) * standard_error
    wald_lower = max(0.0, estimated_ratio - half_width)
    wald_upper = min(1.0, estimated_ratio + half_width)
    # Korn & Graubard (1998) 단조성 보장: 1건 이상 실패 시 하한이 무결점(s^2=0) Clopper-Pearson 하한을 초과하지 않도록 캡핑
    if estimated_ratio >= 0.5:
        wald_lower = min(wald_lower, max(0.0, zero_var_cp_lower - (1.0 - estimated_ratio)))
    else:
        wald_upper = max(wald_upper, min(1.0, zero_var_cp_upper + estimated_ratio))
    return estimated_ratio, (wald_lower, wald_upper)


def cluster_ratio_test(
    passed_per_page: list[int],
    total_per_page: list[int],
    *,
    r0: float = 0.98,
    alpha: float = DEFAULT_ALPHA,
) -> dict[str, float | bool]:
    """지표 1(군집 비율 R = ∑U_i / ∑M_i)에 대한 단측 귀무가설 H0: R ≤ r0 검정 p-value를 산출한다."""
    num_pages = len(passed_per_page)
    total_passed_units = sum(passed_per_page)
    total_units = sum(total_per_page)
    if num_pages == 0 or total_units == 0:
        return {"r_hat": 0.0, "p_value": 1.0, "rejected": False}
    estimated_ratio = total_passed_units / total_units
    if num_pages < 2:
        p_value = binom_sf(total_passed_units, total_units, r0)
        return {"r_hat": round(estimated_ratio, 4), "p_value": round(p_value, 6), "rejected": p_value <= alpha}
    mean_units_per_page = total_units / num_pages
    cluster_residual_variance = sum(
        (page_passed_units - estimated_ratio * page_total_units) ** 2
        for page_passed_units, page_total_units in zip(passed_per_page, total_per_page, strict=True)
    ) / (num_pages - 1)
    if cluster_residual_variance <= 1e-15:
        p_value = binom_sf(round(estimated_ratio * num_pages), num_pages, r0)
        return {"r_hat": round(estimated_ratio, 4), "p_value": round(p_value, 6), "rejected": p_value <= alpha}
    standard_error = math.sqrt(cluster_residual_variance) / (mean_units_per_page * math.sqrt(num_pages))
    z_stat = (estimated_ratio - r0) / standard_error
    p_value = 1.0 - _ND.cdf(z_stat)
    return {"r_hat": round(estimated_ratio, 4), "p_value": round(p_value, 6), "rejected": p_value <= alpha}


def horvitz_thompson_stratified_ci(
    stratum_totals: dict[str, int],
    stratum_outcomes: dict[str, list[bool]],
    *,
    alpha: float = DEFAULT_ALPHA,
) -> dict[str, float | tuple[float, float]]:
    """Horvitz & Thompson (JASA 1952) 및 Cochran (1977) 층화 유한모집단 비복원 가중 추정량 p_HT = ∑ W_h p_hat_h."""
    non_empty_strata = [stratum_id for stratum_id, outcomes in stratum_outcomes.items() if outcomes]
    if not non_empty_strata:
        return {"p_ht": 0.0, "se_ht": 0.0, "ci_ht": (0.0, 1.0), "df_satterthwaite": 0.0}
    total_population_size = sum(
        stratum_totals.get(stratum_id, len(stratum_outcomes[stratum_id])) for stratum_id in non_empty_strata
    )
    ht_proportion = 0.0
    ht_variance = 0.0
    satterthwaite_numerator = 0.0
    satterthwaite_denominator = 0.0
    total_sample_size = 0
    total_passed = 0
    for stratum_id in non_empty_strata:
        stratum_outcomes_list = stratum_outcomes[stratum_id]
        stratum_sample_size = len(stratum_outcomes_list)
        stratum_passed = sum(1 for outcome in stratum_outcomes_list if outcome)
        total_sample_size += stratum_sample_size
        total_passed += stratum_passed
        stratum_population_size = max(stratum_sample_size, stratum_totals.get(stratum_id, stratum_sample_size))
        stratum_weight = stratum_population_size / max(1, total_population_size)
        stratum_proportion = stratum_passed / stratum_sample_size
        ht_proportion += stratum_weight * stratum_proportion
        if stratum_sample_size >= 2:
            sampling_fraction = stratum_sample_size / stratum_population_size
            stratum_sample_variance = (
                stratum_sample_size * stratum_proportion * (1.0 - stratum_proportion) / (stratum_sample_size - 1)
            )
            stratum_variance_contribution = (
                (stratum_weight * stratum_weight)
                * (1.0 - sampling_fraction)
                * stratum_sample_variance
                / stratum_sample_size
            )
            ht_variance += stratum_variance_contribution
            satterthwaite_numerator += stratum_variance_contribution
            satterthwaite_denominator += (stratum_variance_contribution * stratum_variance_contribution) / (
                stratum_sample_size - 1
            )
    ht_standard_error = math.sqrt(max(0.0, ht_variance))
    satterthwaite_df = (
        (satterthwaite_numerator * satterthwaite_numerator / satterthwaite_denominator)
        if satterthwaite_denominator > 1e-20
        else max(1.0, float(total_sample_size - len(non_empty_strata)))
    )
    if ht_standard_error <= 1e-15:
        ht_confidence_interval = clopper_pearson(total_passed, total_sample_size, alpha)
    else:
        ht_confidence_interval = korn_graubard_beta_ci(
            ht_proportion, ht_standard_error, total_sample_size, df=max(1, round(satterthwaite_df)), alpha=alpha
        )
    return {
        "p_ht": round(ht_proportion, 4),
        "se_ht": round(ht_standard_error, 6),
        "ci_ht": (round(ht_confidence_interval[0], 4), round(ht_confidence_interval[1], 4)),
        "df_satterthwaite": round(satterthwaite_df, 2),
    }


def stratified_cluster_ratio_ci(
    strata_clusters: dict[str, list[tuple[int, int]]],
    stratum_totals: dict[str, int] | None = None,
    *,
    alpha: float = DEFAULT_ALPHA,
) -> dict[str, float | tuple[float, float]]:
    """Woodruff (JASA 1971) Taylor 선형화 및 유한모집단 보정을 결합한 층화 군집 비율(Stratified Combined Cluster Ratio) 신뢰구간."""
    non_empty_strata = {
        stratum_id: cluster_pairs for stratum_id, cluster_pairs in strata_clusters.items() if cluster_pairs
    }
    if not non_empty_strata:
        return {"r_strat": 0.0, "se_strat": 0.0, "ci_strat": (0.0, 1.0)}
    population_totals_by_stratum = stratum_totals or {}
    estimated_total_passed = 0.0
    estimated_total_units = 0.0
    total_pages = 0
    for stratum_id, cluster_pairs in non_empty_strata.items():
        stratum_sample_size = len(cluster_pairs)
        total_pages += stratum_sample_size
        stratum_population_size = max(
            stratum_sample_size, population_totals_by_stratum.get(stratum_id, stratum_sample_size)
        )
        expansion_weight = stratum_population_size / stratum_sample_size
        estimated_total_passed += expansion_weight * sum(page_passed_units for page_passed_units, _ in cluster_pairs)
        estimated_total_units += expansion_weight * sum(page_total_units for _, page_total_units in cluster_pairs)
    if estimated_total_units <= 0:
        return {"r_strat": 0.0, "se_strat": 0.0, "ci_strat": (0.0, 1.0)}
    stratified_ratio = estimated_total_passed / estimated_total_units
    taylor_linearized_variance_num = 0.0
    for stratum_id, cluster_pairs in non_empty_strata.items():
        stratum_sample_size = len(cluster_pairs)
        if stratum_sample_size < 2:
            continue
        stratum_population_size = max(
            stratum_sample_size, population_totals_by_stratum.get(stratum_id, stratum_sample_size)
        )
        sampling_fraction = stratum_sample_size / stratum_population_size
        linearized_residuals = [
            page_passed_units - stratified_ratio * page_total_units
            for page_passed_units, page_total_units in cluster_pairs
        ]
        mean_residual = sum(linearized_residuals) / stratum_sample_size
        stratum_residual_variance = sum((residual - mean_residual) ** 2 for residual in linearized_residuals) / (
            stratum_sample_size - 1
        )
        taylor_linearized_variance_num += (
            (stratum_population_size * stratum_population_size)
            * (1.0 - sampling_fraction)
            * stratum_residual_variance
            / stratum_sample_size
        )
    stratified_standard_error = math.sqrt(max(0.0, taylor_linearized_variance_num)) / estimated_total_units
    if stratified_standard_error <= 1e-15:
        confidence_interval = clopper_pearson(round(stratified_ratio * total_pages), total_pages, alpha)
    else:
        confidence_interval = korn_graubard_beta_ci(
            stratified_ratio,
            stratified_standard_error,
            total_pages,
            df=max(1, total_pages - len(non_empty_strata)),
            alpha=alpha,
        )
    return {
        "r_strat": round(stratified_ratio, 4),
        "se_strat": round(stratified_standard_error, 6),
        "ci_strat": (round(confidence_interval[0], 4), round(confidence_interval[1], 4)),
    }


def rao_wu_rescaled_bootstrap(
    strata_clusters: dict[str, list[tuple[int, int]]],
    stratum_totals: dict[str, int] | None = None,
    *,
    alpha: float = 0.05,
    B: int = 1000,
    seed: int = 0,
) -> tuple[float, float]:
    """Rao & Wu (JASA 1988) / Rao, Wu & Yue (Survey Methodology 1992) 층화 군집 재척도 부트스트랩(m_h = n_h - 1) 신뢰구간."""
    non_empty_strata = {
        stratum_id: cluster_pairs for stratum_id, cluster_pairs in strata_clusters.items() if cluster_pairs
    }
    if not non_empty_strata:
        return 0.0, 1.0
    population_totals_by_stratum = stratum_totals or {}
    rng = random.Random(seed)
    replicates: list[float] = []
    for _ in range(B):
        boot_weighted_passed = 0.0
        boot_weighted_total = 0.0
        for stratum_id, cluster_pairs in non_empty_strata.items():
            stratum_sample_size = len(cluster_pairs)
            stratum_population_size = max(
                stratum_sample_size, population_totals_by_stratum.get(stratum_id, stratum_sample_size)
            )
            sampling_fraction = stratum_sample_size / stratum_population_size
            base_expansion_weight = stratum_population_size / stratum_sample_size
            if stratum_sample_size == 1:
                boot_weighted_passed += base_expansion_weight * cluster_pairs[0][0]
                boot_weighted_total += base_expansion_weight * cluster_pairs[0][1]
                continue
            bootstrap_subsample_size = stratum_sample_size - 1
            resample_hit_counts = [0] * stratum_sample_size
            for _ in range(bootstrap_subsample_size):
                resample_hit_counts[rng.randrange(stratum_sample_size)] += 1
            rao_wu_rescale_factor = math.sqrt(
                (1.0 - sampling_fraction) * bootstrap_subsample_size / (stratum_sample_size - 1)
            )
            for cluster_idx, (cluster_passed, cluster_total) in enumerate(cluster_pairs):
                weight_multiplier = (
                    1.0
                    - rao_wu_rescale_factor
                    + rao_wu_rescale_factor
                    * (stratum_sample_size / bootstrap_subsample_size)
                    * resample_hit_counts[cluster_idx]
                )
                rescaled_weight = base_expansion_weight * weight_multiplier
                boot_weighted_passed += rescaled_weight * cluster_passed
                boot_weighted_total += rescaled_weight * cluster_total
        if boot_weighted_total > 0:
            replicates.append(max(0.0, min(1.0, boot_weighted_passed / boot_weighted_total)))
    if not replicates:
        return 0.0, 1.0
    replicates.sort()
    lower_quantile_idx = max(0, min(len(replicates) - 1, int(len(replicates) * (alpha / 2.0))))
    upper_quantile_idx = max(0, min(len(replicates) - 1, int(len(replicates) * (1.0 - alpha / 2.0)) - 1))
    return round(replicates[lower_quantile_idx], 4), round(replicates[upper_quantile_idx], 4)


def neyman_optimal_allocation_diagnostics(
    stratum_totals: dict[str, int],
    stratum_samples: dict[str, int],
    stratum_std: dict[str, float] | None = None,
) -> dict[str, object]:
    """Neyman (JRSS 1934) / Tschuprow (1923) 최적 배분 및 Kish (1965) 가중치 설계효과(DEFF_w) 진단."""
    sorted_strata = sorted(stratum_totals.keys())
    total_population_size = sum(stratum_totals[stratum_id] for stratum_id in sorted_strata)
    total_sample_size = sum(stratum_samples.get(stratum_id, 0) for stratum_id in sorted_strata)
    if total_population_size <= 0 or total_sample_size <= 0:
        return {"kish_deff_w": 1.0, "optimal_shares": {}}
    stratum_std_devs = stratum_std or {stratum_id: 0.15 for stratum_id in sorted_strata}
    neyman_normalizer = sum(
        stratum_totals[stratum_id] * max(0.01, stratum_std_devs.get(stratum_id, 0.15)) for stratum_id in sorted_strata
    )
    optimal_allocation_shares = {
        stratum_id: round(
            (stratum_totals[stratum_id] * max(0.01, stratum_std_devs.get(stratum_id, 0.15)))
            / max(1e-9, neyman_normalizer),
            4,
        )
        for stratum_id in sorted_strata
    }
    sampling_weights: list[float] = []
    for stratum_id in sorted_strata:
        stratum_sample_size = stratum_samples.get(stratum_id, 0)
        if stratum_sample_size > 0:
            sampling_weight = stratum_totals[stratum_id] / stratum_sample_size
            sampling_weights.extend([sampling_weight] * stratum_sample_size)
    if sampling_weights:
        weight_sum = sum(sampling_weights)
        squared_weight_sum = sum(weight * weight for weight in sampling_weights)
        kish_design_effect = len(sampling_weights) * squared_weight_sum / max(1e-12, weight_sum * weight_sum)
    else:
        kish_design_effect = 1.0
    return {"kish_deff_w": round(kish_design_effect, 4), "optimal_shares": optimal_allocation_shares}


# ---------------------------------------------------------------------------
# SOTA Power-Tuned PPI++ (Angelopoulos et al. Science 2023 / 2024) & Dawid-Skene (1979) 3-View EM
# ---------------------------------------------------------------------------


def ppi_rectified_ci(
    p_surrogate: float,
    ci_surrogate: tuple[float, float],
    *,
    gold_y: list[int] | None = None,
    gold_f: list[int] | None = None,
    assumed_max_false_pass: float = 0.01,
    alpha: float = DEFAULT_ALPHA,
    power_tuning: bool = False,
) -> dict[str, float | tuple[float, float] | str]:
    """Prediction-Powered Inference (Angelopoulos et al., Science 2023 / PPI++ 2024) 및 Rogan-Gladen (1978) 편향 보정.

    - 골드 보정 표본(gold_y, gold_f)이 주어지면 렉티파이어 Δ_hat = mean(λ·f - Y)를 추정하여 차감한다.
      power_tuning=True 이면 분산을 최소화하는 최적 가중치 λ* = Cov(Y, f) / Var(f) ∈ [0, 1] (PPI++, arXiv:2311.01453)를 적용한다.
    - 골드 보정 표본이 없을 때(n_gold = 0)는 무인 규칙 미탐률 상한(assumed_max_false_pass, 기본 1.0%)을 반영한
      보수적 민감도 보정 하한(Sensitivity-Adjusted Lower Bound)을 함께 산출한다.
    """
    if (
        gold_y
        and gold_f
        and len(gold_y) == len(gold_f)
        and len(gold_y >= 2 if isinstance(gold_y, int) else gold_y) >= 2
    ):
        num_gold = len(gold_y)
        mean_gold_y = sum(gold_y) / num_gold
        mean_gold_f = sum(gold_f) / num_gold
        tuning_lambda = 1.0
        if power_tuning and num_gold >= 3:
            cov_y_f = sum(
                (gold_y_i - mean_gold_y) * (gold_f_i - mean_gold_f)
                for gold_y_i, gold_f_i in zip(gold_y, gold_f, strict=True)
            ) / (num_gold - 1)
            variance_f = sum((gold_f_i - mean_gold_f) ** 2 for gold_f_i in gold_f) / (num_gold - 1)
            tuning_lambda = max(0.0, min(1.0, cov_y_f / variance_f)) if variance_f > 1e-12 else 1.0
        rectifier_residuals = [
            tuning_lambda * gold_f_i - gold_y_i for gold_y_i, gold_f_i in zip(gold_y, gold_f, strict=True)
        ]
        estimated_rectifier_bias = sum(rectifier_residuals) / num_gold
        rectifier_variance = sum((residual - estimated_rectifier_bias) ** 2 for residual in rectifier_residuals) / (
            num_gold - 1
        )
        rectifier_standard_error = math.sqrt(rectifier_variance / num_gold)
        normal_critical_value = z(1.0 - alpha / 2.0)
        surrogate_se_lower = tuning_lambda * max(0.0, p_surrogate - ci_surrogate[0]) / normal_critical_value
        surrogate_se_upper = tuning_lambda * max(0.0, ci_surrogate[1] - p_surrogate) / normal_critical_value
        combined_half_width_lower = normal_critical_value * math.sqrt(
            surrogate_se_lower**2 + rectifier_standard_error**2
        )
        combined_half_width_upper = normal_critical_value * math.sqrt(
            surrogate_se_upper**2 + rectifier_standard_error**2
        )
        rectified_proportion = max(0.0, min(1.0, tuning_lambda * p_surrogate - estimated_rectifier_bias))
        return {
            "mode": "gold_calibrated_ppi_plusplus" if power_tuning else "gold_calibrated_ppi",
            "gold_n": num_gold,
            "lambda_opt": round(tuning_lambda, 4),
            "rectifier_delta": round(float(mean_gold_f - mean_gold_y), 4),
            "p_ppi": round(rectified_proportion, 4),
            "ci_ppi": (
                round(max(0.0, rectified_proportion - combined_half_width_lower), 4),
                round(min(1.0, rectified_proportion + combined_half_width_upper), 4),
            ),
        }
    sensitivity_adjusted_prop = max(0.0, p_surrogate - assumed_max_false_pass)
    sensitivity_adjusted_lower = max(0.0, ci_surrogate[0] - assumed_max_false_pass)
    return {
        "mode": "sensitivity_bound_uncalibrated",
        "gold_n": 0,
        "lambda_opt": 1.0,
        "rectifier_delta": round(assumed_max_false_pass, 4),
        "p_ppi": round(sensitivity_adjusted_prop, 4),
        "ci_ppi": (round(sensitivity_adjusted_lower, 4), round(ci_surrogate[1], 4)),
    }


def dawid_skene_em(
    three_views: list[tuple[int | bool, int | bool, int | bool]],
    *,
    max_iters: int = 100,
    tol: float = 1e-7,
) -> dict[str, object]:
    """Dawid & Skene (JRSS-C 1979) 및 Hui & Walter (Biometrics 1980) 3-View 잠재계층(Latent Class) MAP-EM 추정기.

    각 페이지 i 에 대한 3개 조건부 독립 관측 뷰 (예: VLM 1차 통과, OCR 앵커 통과, 9대 규칙 통과) 로부터
    사람의 수동 라벨 없이도 잠재 진실 합격률 π = P(Y=1) 과 각 뷰 k 의 민감도(Se_k)·특이도(Sp_k)를 추정한다.
    """
    num_items = len(three_views)
    if num_items == 0:
        return {"prevalence": 1.0, "sensitivities": [1.0, 1.0, 1.0], "specificities": [1.0, 1.0, 1.0], "iterations": 0}
    binary_observations = [
        (1 if view1 else 0, 1 if view2 else 0, 1 if view3 else 0) for view1, view2, view3 in three_views
    ]
    majority_votes = [1.0 if (view1 + view2 + view3) >= 2 else 0.0 for view1, view2, view3 in binary_observations]
    prevalence_est = max(0.05, min(0.995, sum(majority_votes) / num_items))
    sensitivities_est = [0.98, 0.96, 0.99]
    specificities_est = [0.90, 0.85, 0.95]

    # Beta(2, 1) 약한 정보 사전분포(Weakly-informative MAP prior)로 레이블 스위칭 방지 및 경계 안정화
    iters_done = 0
    for iteration_idx in range(1, max_iters + 1):
        iters_done = iteration_idx
        posterior_true_probs: list[float] = []
        for view1, view2, view3 in binary_observations:
            view_tuple = (view1, view2, view3)
            likelihood_given_true = prevalence_est
            likelihood_given_false = 1.0 - prevalence_est
            for view_idx in range(3):
                likelihood_given_true *= (
                    sensitivities_est[view_idx] if view_tuple[view_idx] == 1 else (1.0 - sensitivities_est[view_idx])
                )
                likelihood_given_false *= (
                    (1.0 - specificities_est[view_idx]) if view_tuple[view_idx] == 1 else specificities_est[view_idx]
                )
            marginal_likelihood = likelihood_given_true + likelihood_given_false
            posterior_true_probs.append(
                likelihood_given_true / marginal_likelihood if marginal_likelihood > 1e-15 else prevalence_est
            )

        updated_prevalence = (sum(posterior_true_probs) + 1.0) / (num_items + 1.5)
        updated_sensitivities = [0.0, 0.0, 0.0]
        updated_specificities = [0.0, 0.0, 0.0]
        expected_positive_count = sum(posterior_true_probs)
        expected_negative_count = num_items - expected_positive_count
        for view_idx in range(3):
            sensitivity_numerator = (
                sum(
                    posterior_prob * obs_tuple[view_idx]
                    for posterior_prob, obs_tuple in zip(posterior_true_probs, binary_observations, strict=True)
                )
                + 1.9
            )
            updated_sensitivities[view_idx] = max(
                0.55, min(0.999, sensitivity_numerator / (expected_positive_count + 2.0))
            )
            specificity_numerator = (
                sum(
                    (1.0 - posterior_prob) * (1 - obs_tuple[view_idx])
                    for posterior_prob, obs_tuple in zip(posterior_true_probs, binary_observations, strict=True)
                )
                + 1.8
            )
            updated_specificities[view_idx] = max(
                0.55, min(0.999, specificity_numerator / (expected_negative_count + 2.0))
            )

        total_param_delta = abs(updated_prevalence - prevalence_est) + sum(
            abs(updated_sensitivities[view_idx] - sensitivities_est[view_idx])
            + abs(updated_specificities[view_idx] - specificities_est[view_idx])
            for view_idx in range(3)
        )
        prevalence_est, sensitivities_est, specificities_est = (
            updated_prevalence,
            updated_sensitivities,
            updated_specificities,
        )
        if total_param_delta < tol:
            break

    return {
        "prevalence": round(prevalence_est, 4),
        "sensitivities": [round(val, 4) for val in sensitivities_est],
        "specificities": [round(val, 4) for val in specificities_est],
        "iterations": iters_done,
    }


# ---------------------------------------------------------------------------
# SOTA Group DRO / CVaR_0.25 도서 게이트 & 3단계 계층적 게이트키핑 FWER (Rockafellar-Uryasev 2000; Dmitrienko-Tamhane 2010)
# ---------------------------------------------------------------------------


def stratum_cvar(rates: list[float], weights: list[float] | None = None, *, beta: float = 0.25) -> float:
    """Rockafellar & Uryasev (J. Risk 2000) / Sagawa et al. (ICLR 2020 Group DRO) 하위 β-분위수 조건부 기대 합격률 CVaR_β."""
    if not rates:
        return 1.0
    num_strata = len(rates)
    raw_weights = list(weights) if weights and len(weights) == num_strata else [1.0 / num_strata] * num_strata
    total_weight = sum(raw_weights)
    if total_weight <= 0:
        return 1.0
    normalized_weights = [weight / total_weight for weight in raw_weights]
    sorted_rate_weight_pairs = sorted(zip(rates, normalized_weights, strict=True), key=lambda pair: pair[0])
    remaining_tail_mass = max(1e-9, min(1.0, beta))
    accumulated_tail_expectation = 0.0
    for stratum_rate, stratum_weight in sorted_rate_weight_pairs:
        allocated_mass = min(remaining_tail_mass, stratum_weight)
        accumulated_tail_expectation += allocated_mass * stratum_rate
        remaining_tail_mass -= allocated_mass
        if remaining_tail_mass <= 1e-12:
            break
    return round(accumulated_tail_expectation / max(1e-9, min(1.0, beta)), 4)


def check_stratum_gate(
    book_outcomes: dict[str, list[bool]],
    *,
    min_pass_rate: float = 0.80,
    min_pages_for_gate: int = 3,
    alpha: float = 0.05,
) -> dict[str, object]:
    """도서(층)별 합격률, Clopper-Pearson 신뢰구간, Worst-Group Minimax 및 하위 25% CVaR_0.25 를 집계하여 소규모 도서 품질 불량 은폐를 방어한다."""
    strata: dict[str, dict] = {}
    violated_books: list[str] = []
    eligible_rates: list[float] = []
    eligible_weights: list[float] = []
    worst_book = ""
    worst_rate = 1.0

    for book, page_outcomes in sorted(book_outcomes.items()):
        num_pages = len(page_outcomes)
        num_passed = sum(1 for passed in page_outcomes if passed)
        pass_rate = num_passed / num_pages if num_pages else 1.0
        ci_lower, ci_upper = clopper_pearson(num_passed, num_pages, alpha) if num_pages else (0.0, 1.0)
        failed_gate = num_pages >= min_pages_for_gate and pass_rate < min_pass_rate
        if failed_gate:
            violated_books.append(book)
        if num_pages >= min_pages_for_gate:
            eligible_rates.append(pass_rate)
            eligible_weights.append(float(num_pages))
            if pass_rate <= worst_rate:
                worst_rate = pass_rate
                worst_book = book
        strata[book] = {
            "pages": num_pages,
            "passed": num_passed,
            "rate": round(pass_rate, 4),
            "ci95": (round(ci_lower, 4), round(ci_upper, 4)),
            "gate_ok": not failed_gate,
        }
    cvar_25 = stratum_cvar(eligible_rates, eligible_weights, beta=0.25) if eligible_rates else 1.0
    return {
        "passed": len(violated_books) == 0,
        "min_pass_rate": min_pass_rate,
        "min_pages_for_gate": min_pages_for_gate,
        "violated_books": violated_books,
        "worst_group_book": worst_book,
        "worst_group_rate": round(worst_rate, 4),
        "cvar_25": cvar_25,
        "strata": strata,
    }


def hierarchical_gatekeeping(
    *,
    seq_p: float,
    unit_p: float,
    stratum_gate_passed: bool,
    rule_pvalues: dict[str, float] | None = None,
    elem_pvalues: dict[str, float] | None = None,
    alpha: float = DEFAULT_ALPHA,
) -> dict[str, object]:
    """Dmitrienko & Tamhane (Stat. Med. 2010) 3단계 직렬-병렬 계층적 게이트키핑(Hierarchical Gatekeeping) 다중검정.

    - Family F1 (Primary Co-Primary Intersection-Union Test, Berger 1982):
      지표 2(페이지 합격률 순차 검정 p <= α) AND 지표 1(군집 비율 검정 p <= α) AND 도서별 최소 품질 게이트 통과.
      IUT 원리에 따라 교집합 가설은 α 분할 없이 최대 p-value max(seq_p, unit_p) <= α 로 FWER ≤ α 를 통제한다.
    - Family F2 (Secondary 9대 규칙별 검정): F1 기각 성공 시에만 전체 유의수준 α 가 이월되어 Holm (1979) Step-Down 적용.
    - Family F3 (Tertiary 8대 문서 요소별 검정): F1 및 F2 모두 통과 시에만 α 가 이월되어 Holm (1979) Step-Down 적용.
    """
    f1_max_p = max(float(seq_p), float(unit_p))
    f1_passed = (f1_max_p <= alpha) and bool(stratum_gate_passed)

    rule_pvalue_map = rule_pvalues or {}
    element_pvalue_map = elem_pvalues or {}

    if f1_passed and rule_pvalue_map:
        f2_holm = holm_stepdown(rule_pvalue_map, alpha=alpha)
        f2_passed = all(bool(holm_entry["rejected"]) for holm_entry in f2_holm.values())
    else:
        f2_holm = {
            hypothesis_name: {"raw_p": round(float(raw_pvalue), 6), "adj_p": 1.0, "rejected": False}
            for hypothesis_name, raw_pvalue in rule_pvalue_map.items()
        }
        f2_passed = False

    if f1_passed and f2_passed and element_pvalue_map:
        f3_holm = holm_stepdown(element_pvalue_map, alpha=alpha)
        f3_passed = all(bool(holm_entry["rejected"]) for holm_entry in f3_holm.values())
    else:
        f3_holm = {
            hypothesis_name: {"raw_p": round(float(raw_pvalue), 6), "adj_p": 1.0, "rejected": False}
            for hypothesis_name, raw_pvalue in element_pvalue_map.items()
        }
        f3_passed = False

    return {
        "alpha": alpha,
        "f1_co_primary_iut_p": round(f1_max_p, 6),
        "f1_passed": f1_passed,
        "f2_rules_passed": f2_passed,
        "f2_rules_holm": f2_holm,
        "f3_elements_passed": f3_passed,
        "f3_elements_holm": f3_holm,
    }
