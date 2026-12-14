# ---
# title: handcrafted.statistics.survey_calibration
# description: 복합표본(Korn-Graubard·Cochran·Horvitz-Thompson·Woodruff·Rao-Wu·Neyman), PPI++, Dawid-Skene EM, CVaR 및 계층적 게이트키핑 모듈
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 stats.py의 ppi_rectified_ci는 gold_y가 int일 때 TypeError 크래시, alpha=1.0일 때 ZeroDivisionError가 발생했고(EC-23),
#   NaN·inf(neyman stratum_std / dawid_skene_em tol)·비정수 max_iters·음수 가중치·불일치 군집 카운트 무검증,
#   Cochran 잔차분산 중복, 임의 alpha에서 'ci95' 하드코딩, 형제 비공개 임포트 및 높은 순환 복잡도(CC=13~17)가 남아 있었다.
#   참고: 마틴 파울러 『리팩터링 2판』(Extract Function · Remove Duplicate Code), 스티브 맥코넬 『Code Complete 2』 §8,
#   톰 롱 『굳코드 배드코드』 §6, OWASP ASVS v5.0,
#   닐 포드 『Building Evolutionary Architectures』(FF-03 CC ≤ 12), IEEE 754 NaN 전파 규약,
#   Angelopoulos et al. (2023/2024 PPI++), Korn & Graubard (1998), Dawid & Skene (1979), Rockafellar & Uryasev (2000).
# [동작] 모든 복합표본(stratified_cluster_ratio_ci·rao_wu_rescaled_bootstrap 포함)·보정·CVaR·게이트 함수에서 유한 확률·군집 카운트·양의 층별 모집단·비음수 가중치 사전조건을 강제하고,
#   공용 Cochran 추정기 및 CC ≤ 12 분해 헬퍼로 신뢰구간·PPI++·EM·CVaR·게이트키핑을 계산한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(EC-23 회귀·변형 MT-02·피트니스)로 검증한다.
# [한계] 호환을 위해 rao_wu_rescaled_bootstrap의 키워드 인자 B를 유지한다.

"""복합표본 추론·PPI++·Dawid-Skene EM·Group DRO CVaR 및 계층적 게이트키핑 도메인 모듈."""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from typing import Any

from handcrafted.statistics.distributions import STANDARD_NORMAL, normal_quantile, student_t_quantile
from handcrafted.statistics.exact_tests import binom_sf, clopper_pearson, holm_stepdown
from handcrafted.statistics.guards import (
    DEFAULT_ALPHA,
    validate_alpha,
    validate_closed_probability,
    validate_cluster_counts,
    validate_finite_sequence,
    validate_non_negative_float,
    validate_non_negative_int,
    validate_positive_int,
    validate_unit_interval_open_left,
)


def korn_graubard_beta_ci(
    r_hat: float,
    se: float,
    n_clusters: int,
    df: int | None = None,
    alpha: float = DEFAULT_ALPHA,
) -> tuple[float, float]:
    """Korn & Graubard (1998) 복합표본 소표본 비율 신뢰구간(NaN·정의역 가드 포함)."""
    validated_alpha = validate_alpha(alpha)
    validated_r = validate_closed_probability(r_hat, name="r_hat")
    validated_se = validate_non_negative_float(se, name="se")
    if isinstance(n_clusters, bool) or not isinstance(n_clusters, int):
        raise ValueError(f"n_clusters는 정수여야 합니다: {n_clusters!r}")
    if n_clusters <= 0:
        return 0.0, 1.0
    if df is not None and (isinstance(df, bool) or not isinstance(df, int) or df < 1):
        raise ValueError(f"df는 1 이상의 정수여야 합니다: {df!r}")
    degrees_of_freedom = max(1, df if df is not None else (n_clusters - 1))
    if validated_se <= 1e-15 or validated_r <= 0.0 or validated_r >= 1.0:
        return clopper_pearson(round(validated_r * n_clusters), n_clusters, validated_alpha)
    norm_q = normal_quantile(1.0 - validated_alpha / 2.0)
    t_q = student_t_quantile(1.0 - validated_alpha / 2.0, degrees_of_freedom)
    unadj_eff_n = validated_r * (1.0 - validated_r) / (validated_se * validated_se)
    eff_n = max(1, min(n_clusters * 50, round(unadj_eff_n * ((norm_q / t_q) ** 2))))
    eff_k = max(0, min(eff_n, round(validated_r * eff_n)))
    return clopper_pearson(eff_k, eff_n, validated_alpha)


def _cochran_cluster_ratio_stats(
    passed_per_page: list[int], total_per_page: list[int]
) -> tuple[int, int, int, float, float | None]:
    """군집 비율 추정치와 Cochran (1977) 표준오차(단일/무분산 군집이면 None)를 공용 산출한다."""
    validated_passed, validated_total = validate_cluster_counts(passed_per_page, total_per_page)
    num_pages = len(validated_passed)
    total_passed = sum(validated_passed)
    total_units = sum(validated_total)
    if num_pages == 0 or total_units == 0:
        return num_pages, total_passed, total_units, 0.0, None
    est_ratio = total_passed / total_units
    if num_pages < 2:
        return num_pages, total_passed, total_units, est_ratio, None
    mean_units = total_units / num_pages
    residual_var = sum((p_i - est_ratio * m_i) ** 2 for p_i, m_i in zip(validated_passed, validated_total)) / (num_pages - 1)
    if residual_var <= 1e-15:
        return num_pages, total_passed, total_units, est_ratio, 0.0
    std_err = math.sqrt(residual_var) / (mean_units * math.sqrt(num_pages))
    return num_pages, total_passed, total_units, est_ratio, std_err


def cluster_ratio_ci(
    passed_per_page: list[int], total_per_page: list[int], alpha: float = DEFAULT_ALPHA
) -> tuple[float, tuple[float, float]]:
    """페이지 군집 단위 유닛 테스트 통과율과 Cochran 군집 보정 양측 1-α 신뢰구간."""
    validated_alpha = validate_alpha(alpha)
    num_pages, total_passed, total_units, est_ratio, std_err = _cochran_cluster_ratio_stats(passed_per_page, total_per_page)
    if num_pages == 0 or total_units == 0:
        return 0.0, (0.0, 1.0)
    if std_err is None:
        return est_ratio, clopper_pearson(total_passed, total_units, validated_alpha)
    if std_err <= 0.0:
        return est_ratio, clopper_pearson(round(est_ratio * num_pages), num_pages, validated_alpha)
    zero_var_lo, _ = clopper_pearson(num_pages, num_pages, validated_alpha)
    _, zero_var_hi = clopper_pearson(0, num_pages, validated_alpha)
    half_width = normal_quantile(1 - validated_alpha / 2) * std_err
    wald_lo = max(0.0, est_ratio - half_width)
    wald_hi = min(1.0, est_ratio + half_width)
    if est_ratio >= 0.5:
        wald_lo = min(wald_lo, max(0.0, zero_var_lo - (1.0 - est_ratio)))
    else:
        wald_hi = max(wald_hi, min(1.0, zero_var_hi + est_ratio))
    return est_ratio, (wald_lo, wald_hi)


def cluster_ratio_test(
    passed_per_page: list[int], total_per_page: list[int], *, r0: float = 0.98, alpha: float = DEFAULT_ALPHA
) -> dict[str, float | bool]:
    """군집 비율 R에 대한 단측 귀무가설 H0: R ≤ r0 검정."""
    validated_alpha = validate_alpha(alpha)
    validated_r0 = validate_closed_probability(r0, name="r0")
    num_pages, total_passed, total_units, est_ratio, std_err = _cochran_cluster_ratio_stats(passed_per_page, total_per_page)
    if num_pages == 0 or total_units == 0:
        return {"r_hat": 0.0, "p_value": 1.0, "rejected": False}
    if std_err is None:
        p_value = binom_sf(total_passed, total_units, validated_r0)
    elif std_err <= 0.0:
        p_value = binom_sf(round(est_ratio * num_pages), num_pages, validated_r0)
    else:
        p_value = 1.0 - STANDARD_NORMAL.cdf((est_ratio - validated_r0) / std_err)
    return {"r_hat": round(est_ratio, 4), "p_value": round(p_value, 6), "rejected": p_value <= validated_alpha}


def _validate_stratum_totals(
    stratum_totals: dict[str, int],
    stratum_outcomes: dict[str, Sequence[Any]] | None = None,
) -> dict[str, int]:
    return {
        sid: validate_positive_int(
            pop_size,
            min_required=max(1, len((stratum_outcomes or {}).get(sid, ()))),
            name=f"stratum_totals[{sid!r}]",
        )
        for sid, pop_size in stratum_totals.items()
    }


def _validate_strata_clusters(
    strata_clusters: dict[str, list[tuple[int, int]]],
) -> dict[str, list[tuple[int, int]]]:
    """층별 군집 (passed, total) 쌍의 비음수·상한 불변식(0 <= passed <= total)을 검증한다."""
    validated: dict[str, list[tuple[int, int]]] = {}
    for sid, pairs in strata_clusters.items():
        if not pairs:
            continue
        passed_list, total_list = validate_cluster_counts(
            [passed for passed, _ in pairs],
            [total for _, total in pairs],
        )
        validated[sid] = list(zip(passed_list, total_list))
    return validated


def horvitz_thompson_stratified_ci(
    stratum_totals: dict[str, int],
    stratum_outcomes: dict[str, list[bool]],
    *,
    alpha: float = DEFAULT_ALPHA,
) -> dict[str, float | tuple[float, float]]:
    """Horvitz & Thompson (1952) / Cochran (1977) 층화 유한모집단 비복원 가중 추정량."""
    validated_alpha = validate_alpha(alpha)
    checked_totals = _validate_stratum_totals(stratum_totals, stratum_outcomes)
    non_empty = [sid for sid, outcomes in stratum_outcomes.items() if outcomes]
    if not non_empty:
        return {"p_ht": 0.0, "se_ht": 0.0, "ci_ht": (0.0, 1.0), "df_satterthwaite": 0.0}
    total_pop = sum(checked_totals.get(sid, len(stratum_outcomes[sid])) for sid in non_empty)
    ht_prop = ht_var = satt_num = satt_den = 0.0
    total_n = total_pass = 0
    for sid in non_empty:
        outcomes = stratum_outcomes[sid]
        stratum_n = len(outcomes)
        stratum_pass = sum(1 for item in outcomes if item)
        total_n += stratum_n
        total_pass += stratum_pass
        stratum_pop = checked_totals.get(sid, stratum_n)
        weight = stratum_pop / total_pop
        prop = stratum_pass / stratum_n
        ht_prop += weight * prop
        if stratum_n >= 2:
            f_h = stratum_n / stratum_pop
            var_h = (weight * weight) * (1.0 - f_h) * (stratum_n * prop * (1.0 - prop) / (stratum_n - 1)) / stratum_n
            ht_var += var_h
            satt_num += var_h
            satt_den += (var_h * var_h) / (stratum_n - 1)
    ht_se = math.sqrt(max(0.0, ht_var))
    satt_df = (satt_num * satt_num / satt_den) if satt_den > 1e-20 else max(1.0, float(total_n - len(non_empty)))
    ci_ht = (
        clopper_pearson(total_pass, total_n, validated_alpha)
        if ht_se <= 1e-15
        else korn_graubard_beta_ci(ht_prop, ht_se, total_n, df=max(1, round(satt_df)), alpha=validated_alpha)
    )
    return {
        "p_ht": round(ht_prop, 4),
        "se_ht": round(ht_se, 6),
        "ci_ht": (round(ci_ht[0], 4), round(ci_ht[1], 4)),
        "df_satterthwaite": round(satt_df, 2),
    }


def _compute_stratified_cluster_totals(
    non_empty: dict[str, list[tuple[int, int]]], pop_map: dict[str, int]
) -> tuple[float, float, int]:
    est_passed = est_units = 0.0
    total_pages = 0
    for sid, pairs in non_empty.items():
        stratum_n = len(pairs)
        total_pages += stratum_n
        weight = pop_map.get(sid, stratum_n) / stratum_n
        est_passed += weight * sum(p for p, _ in pairs)
        est_units += weight * sum(m for _, m in pairs)
    return est_passed, est_units, total_pages


def _compute_stratified_variance_numerator(
    non_empty: dict[str, list[tuple[int, int]]], pop_map: dict[str, int], strat_ratio: float
) -> float:
    var_num = 0.0
    for sid, pairs in non_empty.items():
        stratum_n = len(pairs)
        if stratum_n < 2:
            continue
        stratum_pop = pop_map.get(sid, stratum_n)
        residuals = [p - strat_ratio * m for p, m in pairs]
        mean_residual = sum(residuals) / stratum_n
        residual_variance = sum((item - mean_residual) ** 2 for item in residuals) / (stratum_n - 1)
        var_num += (stratum_pop * stratum_pop) * (1.0 - stratum_n / stratum_pop) * residual_variance / stratum_n
    return var_num


def stratified_cluster_ratio_ci(
    strata_clusters: dict[str, list[tuple[int, int]]],
    stratum_totals: dict[str, int] | None = None,
    *,
    alpha: float = DEFAULT_ALPHA,
) -> dict[str, float | tuple[float, float]]:
    """Woodruff (1971) Taylor 선형화 기반 층화 군집 비율 신뢰구간."""
    validated_alpha = validate_alpha(alpha)
    non_empty = _validate_strata_clusters(strata_clusters)
    pop_map = _validate_stratum_totals(stratum_totals or {}, non_empty)
    if not non_empty:
        return {"r_strat": 0.0, "se_strat": 0.0, "ci_strat": (0.0, 1.0)}
    est_passed, est_units, total_pages = _compute_stratified_cluster_totals(non_empty, pop_map)
    if est_units <= 0:
        return {"r_strat": 0.0, "se_strat": 0.0, "ci_strat": (0.0, 1.0)}
    strat_ratio = est_passed / est_units
    var_num = _compute_stratified_variance_numerator(non_empty, pop_map, strat_ratio)
    strat_se = math.sqrt(max(0.0, var_num)) / est_units
    ci_strat = (
        clopper_pearson(round(strat_ratio * total_pages), total_pages, validated_alpha)
        if strat_se <= 1e-15
        else korn_graubard_beta_ci(strat_ratio, strat_se, total_pages, df=max(1, total_pages - len(non_empty)), alpha=validated_alpha)
    )
    return {"r_strat": round(strat_ratio, 4), "se_strat": round(strat_se, 6), "ci_strat": (round(ci_strat[0], 4), round(ci_strat[1], 4))}


def _bootstrap_one_replicate(
    non_empty: dict[str, list[tuple[int, int]]], pop_map: dict[str, int], rng: random.Random
) -> float | None:
    weighted_passed = weighted_total = 0.0
    for sid, pairs in non_empty.items():
        stratum_n = len(pairs)
        stratum_pop = pop_map.get(sid, stratum_n)
        base_weight = stratum_pop / stratum_n
        if stratum_n == 1:
            weighted_passed += base_weight * pairs[0][0]
            weighted_total += base_weight * pairs[0][1]
            continue
        subsample_size = stratum_n - 1
        hits = [0] * stratum_n
        for _ in range(subsample_size):
            hits[rng.randrange(stratum_n)] += 1
        rescale = math.sqrt((1.0 - stratum_n / stratum_pop) * subsample_size / (stratum_n - 1))
        for cluster_index, (c_pass, c_tot) in enumerate(pairs):
            w_mult = 1.0 - rescale + rescale * (stratum_n / subsample_size) * hits[cluster_index]
            weighted_passed += base_weight * w_mult * c_pass
            weighted_total += base_weight * w_mult * c_tot
    return max(0.0, min(1.0, weighted_passed / weighted_total)) if weighted_total > 0 else None


def rao_wu_rescaled_bootstrap(
    strata_clusters: dict[str, list[tuple[int, int]]],
    stratum_totals: dict[str, int] | None = None,
    *,
    alpha: float = 0.05,
    num_replicates: int = 1000,
    seed: int = 0,
    **legacy_kwargs: int,
) -> tuple[float, float]:
    """Rao & Wu (1988) / Rao, Wu & Yue (1992) 층화 군집 재척도 부트스트랩 신뢰구간."""
    validated_alpha = validate_alpha(alpha)
    if legacy_kwargs:
        unknown = set(legacy_kwargs) - {"B"}
        if unknown:
            raise TypeError(f"rao_wu_rescaled_bootstrap() got unexpected keyword arguments: {sorted(unknown)}")
        num_replicates = legacy_kwargs["B"]
    replicates_count = validate_positive_int(num_replicates, min_required=1, name="num_replicates")
    non_empty = _validate_strata_clusters(strata_clusters)
    pop_map = _validate_stratum_totals(stratum_totals or {}, non_empty)
    if not non_empty:
        return 0.0, 1.0
    rng = random.Random(seed)
    replicates = [val for _ in range(replicates_count) if (val := _bootstrap_one_replicate(non_empty, pop_map, rng)) is not None]
    if not replicates:
        return 0.0, 1.0
    replicates.sort()
    lower_index = max(0, min(len(replicates) - 1, int(len(replicates) * (validated_alpha / 2.0))))
    upper_index = max(0, min(len(replicates) - 1, int(len(replicates) * (1.0 - validated_alpha / 2.0)) - 1))
    return round(replicates[lower_index], 4), round(replicates[upper_index], 4)


def _compute_kish_deff(
    sorted_strata: list[str],
    stratum_totals: dict[str, int],
    stratum_samples: dict[str, int],
) -> float:
    weights: list[float] = []
    for sid in sorted_strata:
        sample_n = stratum_samples.get(sid, 0)
        if sample_n > 0:
            weights.extend([stratum_totals[sid] / sample_n] * sample_n)
    if not weights:
        return 1.0
    return len(weights) * sum(w * w for w in weights) / max(1e-12, sum(weights) ** 2)


def neyman_optimal_allocation_diagnostics(
    stratum_totals: dict[str, int],
    stratum_samples: dict[str, int],
    stratum_std: dict[str, float] | None = None,
) -> dict[str, object]:
    """Neyman (1934) 최적 배분 및 Kish (1965) 가중치 설계효과(DEFF_w) 진단."""
    checked_totals = _validate_stratum_totals(stratum_totals)
    checked_samples = {
        sid: validate_non_negative_int(count, name=f"stratum_samples[{sid!r}]")
        for sid, count in stratum_samples.items()
    }
    checked_std = {
        sid: validate_non_negative_float(std_val, name=f"stratum_std[{sid!r}]")
        for sid, std_val in (stratum_std or {}).items()
    }
    sorted_strata = sorted(checked_totals.keys())
    total_pop = sum(checked_totals[sid] for sid in sorted_strata)
    total_n = sum(checked_samples.get(sid, 0) for sid in sorted_strata)
    if total_pop <= 0 or total_n <= 0:
        return {"kish_deff_w": 1.0, "optimal_shares": {}}
    weighted_sd = {sid: checked_totals[sid] * max(0.01, checked_std.get(sid, 0.15)) for sid in sorted_strata}
    normalizer = max(1e-9, sum(weighted_sd.values()))
    shares = {sid: round(weighted_sd[sid] / normalizer, 4) for sid in sorted_strata}
    deff = _compute_kish_deff(sorted_strata, checked_totals, checked_samples)
    return {"kish_deff_w": round(deff, 4), "optimal_shares": shares}


def _validate_gold_pair(gold_y: Any, gold_f: Any) -> tuple[list[float], list[float]] | None:
    """gold_y/gold_f 시퀀스 타입과 유한 값을 안전하게 검증해 TypeError(len(True))·NaN을 차단한다 (EC-23)."""  # ---- 1
    if gold_y is None and gold_f is None:
        return None
    if not isinstance(gold_y, (list, tuple)) or not isinstance(gold_f, (list, tuple)):
        raise ValueError("gold_y와 gold_f는 list 또는 tuple 시퀀스여야 합니다.")
    if len(gold_y) != len(gold_f):
        raise ValueError(f"gold_y({len(gold_y)})와 gold_f({len(gold_f)})의 길이가 일치해야 합니다.")
    if len(gold_y) < 2:
        return None
    return validate_finite_sequence(gold_y, name="gold_y"), validate_finite_sequence(gold_f, name="gold_f")


def _validate_surrogate_ci(ci_surrogate: tuple[float, float]) -> tuple[float, float]:
    if not isinstance(ci_surrogate, (list, tuple)) or len(ci_surrogate) != 2:
        raise ValueError(f"ci_surrogate는 (lower, upper) 2-튜플이어야 합니다: {ci_surrogate!r}")
    ci_lo = validate_closed_probability(ci_surrogate[0], name="ci_surrogate[0]")
    ci_hi = validate_closed_probability(ci_surrogate[1], name="ci_surrogate[1]")
    if ci_lo > ci_hi:
        raise ValueError(f"ci_surrogate 하한({ci_lo})이 상한({ci_hi})보다 클 수 없습니다.")
    return ci_lo, ci_hi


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
    """Prediction-Powered Inference (PPI / PPI++, Angelopoulos et al. 2023/2024, EC-23 수정)."""
    validated_alpha = validate_alpha(alpha)
    validated_p = validate_closed_probability(p_surrogate, name="p_surrogate")
    surrogate_lo, surrogate_hi = _validate_surrogate_ci(ci_surrogate)
    validated_false_pass = validate_closed_probability(assumed_max_false_pass, name="assumed_max_false_pass")
    validated_gold = _validate_gold_pair(gold_y, gold_f)
    if validated_gold is not None:
        y_vals, f_vals = validated_gold
        num_gold = len(y_vals)
        mean_y, mean_f = sum(y_vals) / num_gold, sum(f_vals) / num_gold
        tuning_lambda = 1.0
        if power_tuning and num_gold >= 3:
            cov_yf = sum((y_i - mean_y) * (f_i - mean_f) for y_i, f_i in zip(y_vals, f_vals)) / (num_gold - 1)
            var_f = sum((f_i - mean_f) ** 2 for f_i in f_vals) / (num_gold - 1)
            tuning_lambda = max(0.0, min(1.0, cov_yf / var_f)) if var_f > 1e-12 else 1.0
        residuals = [tuning_lambda * f_i - y_i for y_i, f_i in zip(y_vals, f_vals)]
        bias = sum(residuals) / num_gold
        rect_se = math.sqrt(sum((res - bias) ** 2 for res in residuals) / ((num_gold - 1) * num_gold))
        crit_z = normal_quantile(1.0 - validated_alpha / 2.0)
        se_lo = tuning_lambda * max(0.0, validated_p - surrogate_lo) / crit_z
        se_hi = tuning_lambda * max(0.0, surrogate_hi - validated_p) / crit_z
        hw_lo = crit_z * math.sqrt(se_lo**2 + rect_se**2)
        hw_hi = crit_z * math.sqrt(se_hi**2 + rect_se**2)
        rect_p = max(0.0, min(1.0, tuning_lambda * validated_p - bias))
        return {
            "mode": "gold_calibrated_ppi_plusplus" if power_tuning else "gold_calibrated_ppi",
            "gold_n": num_gold,
            "lambda_opt": round(tuning_lambda, 4),
            "rectifier_delta": round(float(mean_f - mean_y), 4),
            "p_ppi": round(rect_p, 4),
            "ci_ppi": (round(max(0.0, rect_p - hw_lo), 4), round(min(1.0, rect_p + hw_hi), 4)),
        }
    adj_prop = max(0.0, validated_p - validated_false_pass)
    adj_lo = max(0.0, surrogate_lo - validated_false_pass)
    return {
        "mode": "sensitivity_bound_uncalibrated",
        "gold_n": 0,
        "lambda_opt": 1.0,
        "rectifier_delta": round(validated_false_pass, 4),
        "p_ppi": round(adj_prop, 4),
        "ci_ppi": (round(adj_lo, 4), round(surrogate_hi, 4)),
    }


def _dawid_skene_e_step(
    observations: list[tuple[int, int, int]],
    prevalence: float,
    sensitivities: list[float],
    specificities: list[float],
) -> list[float]:
    posteriors: list[float] = []
    for obs in observations:
        like_true = prevalence
        like_false = 1.0 - prevalence
        for view_index in range(3):
            like_true *= sensitivities[view_index] if obs[view_index] == 1 else (1.0 - sensitivities[view_index])
            like_false *= (1.0 - specificities[view_index]) if obs[view_index] == 1 else specificities[view_index]
        denom = like_true + like_false
        posteriors.append(like_true / denom if denom > 1e-15 else prevalence)
    return posteriors


def _dawid_skene_m_step(
    observations: list[tuple[int, int, int]],
    posteriors: list[float],
) -> tuple[float, list[float], list[float]]:
    num_items = len(observations)
    expected_positive = sum(posteriors)
    expected_negative = num_items - expected_positive
    new_prev = (expected_positive + 1.0) / (num_items + 1.5)
    new_sens: list[float] = []
    new_spec: list[float] = []
    for view_index in range(3):
        tp_sum = sum(p * obs[view_index] for p, obs in zip(posteriors, observations))
        tn_sum = sum((1.0 - p) * (1 - obs[view_index]) for p, obs in zip(posteriors, observations))
        new_sens.append(max(0.55, min(0.999, (tp_sum + 1.9) / (expected_positive + 2.0))))
        new_spec.append(max(0.55, min(0.999, (tn_sum + 1.8) / (expected_negative + 2.0))))
    return new_prev, new_sens, new_spec


def _encode_three_views(
    three_views: list[tuple[int | bool, int | bool, int | bool]],
) -> tuple[list[tuple[int, int, int]], float]:
    observations = [(1 if v1 else 0, 1 if v2 else 0, 1 if v3 else 0) for v1, v2, v3 in three_views]
    majority_sum = sum(1.0 for v1, v2, v3 in observations if (v1 + v2 + v3) >= 2)
    initial_prevalence = max(0.05, min(0.995, majority_sum / len(observations)))
    return observations, initial_prevalence


def dawid_skene_em(
    three_views: list[tuple[int | bool, int | bool, int | bool]], *, max_iters: int = 100, tol: float = 1e-7
) -> dict[str, object]:
    """Dawid & Skene (1979) / Hui & Walter (1980) 3-View MAP-EM 추정기."""
    validated_max_iters = validate_positive_int(max_iters, min_required=1, name="max_iters")
    validated_tol = validate_non_negative_float(tol, name="tol")
    if not three_views:
        return {"prevalence": 1.0, "sensitivities": [1.0, 1.0, 1.0], "specificities": [1.0, 1.0, 1.0], "iterations": 0}
    observations, prevalence = _encode_three_views(three_views)
    sensitivities = [0.98, 0.96, 0.99]
    specificities = [0.90, 0.85, 0.95]
    iters_done = 0
    for iteration in range(1, validated_max_iters + 1):
        iters_done = iteration
        posteriors = _dawid_skene_e_step(observations, prevalence, sensitivities, specificities)
        new_prev, new_sens, new_spec = _dawid_skene_m_step(observations, posteriors)
        delta = abs(new_prev - prevalence) + sum(
            abs(new_sens[v] - sensitivities[v]) + abs(new_spec[v] - specificities[v]) for v in range(3)
        )
        prevalence, sensitivities, specificities = new_prev, new_sens, new_spec
        if delta < validated_tol:
            break
    return {
        "prevalence": round(prevalence, 4),
        "sensitivities": [round(v, 4) for v in sensitivities],
        "specificities": [round(v, 4) for v in specificities],
        "iterations": iters_done,
    }


def _normalize_cvar_weights(num_strata: int, weights: list[float] | None) -> list[float]:
    if weights is None:
        return [1.0 / num_strata] * num_strata
    if len(weights) != num_strata:
        raise ValueError(f"weights 길이({len(weights)})는 rates 길이({num_strata})와 일치해야 합니다.")
    validated_weights = [validate_non_negative_float(weight, name="weights") for weight in weights]
    total_weight = sum(validated_weights)
    if total_weight <= 0.0:
        raise ValueError("weights의 합은 0보다 커야 합니다.")
    return [weight / total_weight for weight in validated_weights]


def stratum_cvar(rates: list[float], weights: list[float] | None = None, *, beta: float = 0.25) -> float:
    """Rockafellar & Uryasev (2000) / Group DRO 하위 β-분위수 조건부 기대 합격률 CVaR_β."""
    validated_beta = validate_unit_interval_open_left(beta, name="beta")
    validated_rates = validate_finite_sequence(rates, name="rates")
    if not validated_rates:
        return 1.0
    norm_weights = _normalize_cvar_weights(len(validated_rates), weights)
    remaining_mass = validated_beta
    tail_expectation = 0.0
    for rate, weight in sorted(zip(validated_rates, norm_weights), key=lambda pair: pair[0]):
        allocated = min(remaining_mass, weight)
        tail_expectation += allocated * rate
        remaining_mass -= allocated
        if remaining_mass <= 1e-12:
            break
    return round(tail_expectation / validated_beta, 4)


def _summarize_stratum_book(
    outcomes: list[bool],
    *,
    min_pass_rate: float,
    min_pages_for_gate: int,
    alpha: float,
) -> tuple[dict[str, object], float, int, bool]:
    num_pages = len(outcomes)
    num_passed = sum(1 for passed in outcomes if passed)
    pass_rate = num_passed / num_pages if num_pages else 1.0
    ci_lo, ci_hi = clopper_pearson(num_passed, num_pages, alpha) if num_pages else (0.0, 1.0)
    rounded_ci = (round(ci_lo, 4), round(ci_hi, 4))
    failed = num_pages >= min_pages_for_gate and pass_rate < min_pass_rate
    entry: dict[str, object] = {
        "pages": num_pages,
        "passed": num_passed,
        "rate": round(pass_rate, 4),
        "ci": rounded_ci,
        "alpha": alpha,
        "gate_ok": not failed,
    }
    if abs(alpha - 0.05) <= 1e-12:
        entry["ci95"] = rounded_ci
    return entry, pass_rate, num_pages, failed


def check_stratum_gate(
    book_outcomes: dict[str, list[bool]],
    *,
    min_pass_rate: float = 0.80,
    min_pages_for_gate: int = 3,
    alpha: float = 0.05,
) -> dict[str, object]:
    """도서(층)별 합격률, Clopper-Pearson 신뢰구간, Worst-Group 및 CVaR_0.25 게이트 집계."""
    validated_alpha = validate_alpha(alpha)
    validated_min_rate = validate_closed_probability(min_pass_rate, name="min_pass_rate")
    if isinstance(min_pages_for_gate, bool) or not isinstance(min_pages_for_gate, int) or min_pages_for_gate < 0:
        raise ValueError(f"min_pages_for_gate는 0 이상의 정수여야 합니다: {min_pages_for_gate!r}")
    strata: dict[str, dict[str, object]] = {}
    violated_books: list[str] = []
    eligible_rates: list[float] = []
    eligible_weights: list[float] = []
    worst_book, worst_rate = "", 1.0

    for book, outcomes in sorted(book_outcomes.items()):
        entry, pass_rate, num_pages, failed = _summarize_stratum_book(
            outcomes,
            min_pass_rate=validated_min_rate,
            min_pages_for_gate=min_pages_for_gate,
            alpha=validated_alpha,
        )
        strata[book] = entry
        if failed:
            violated_books.append(book)
        if num_pages >= min_pages_for_gate:
            eligible_rates.append(pass_rate)
            eligible_weights.append(float(num_pages))
            if pass_rate <= worst_rate:
                worst_rate, worst_book = pass_rate, book

    cvar_25 = stratum_cvar(eligible_rates, eligible_weights, beta=0.25) if eligible_rates else 1.0
    return {
        "passed": len(violated_books) == 0,
        "alpha": validated_alpha,
        "min_pass_rate": validated_min_rate,
        "min_pages_for_gate": min_pages_for_gate,
        "violated_books": violated_books,
        "worst_group_book": worst_book,
        "worst_group_rate": round(worst_rate, 4),
        "cvar_25": cvar_25,
        "strata": strata,
    }


def _validate_family_pvalues(raw_map: dict[str, float] | None, *, label: str) -> dict[str, float]:
    return {
        name: validate_closed_probability(val, name=f"{label}[{name!r}]")
        for name, val in (raw_map or {}).items()
    }


def _evaluate_gate_family(
    pvalue_map: dict[str, float],
    *,
    gate_open: bool,
    alpha: float,
) -> tuple[bool, dict[str, dict[str, float | bool]]]:
    if gate_open and pvalue_map:
        holm_result = holm_stepdown(pvalue_map, alpha=alpha)
        return all(bool(entry["rejected"]) for entry in holm_result.values()), holm_result
    blocked = {name: {"raw_p": round(float(val), 6), "adj_p": 1.0, "rejected": False} for name, val in pvalue_map.items()}
    return False, blocked


def hierarchical_gatekeeping(
    *,
    seq_p: float,
    unit_p: float,
    stratum_gate_passed: bool,
    rule_pvalues: dict[str, float] | None = None,
    elem_pvalues: dict[str, float] | None = None,
    alpha: float = DEFAULT_ALPHA,
) -> dict[str, object]:
    """Dmitrienko & Tamhane (2010) 3단계 계층적 게이트키핑 다중검정."""
    validated_alpha = validate_alpha(alpha)
    validated_seq_p = validate_closed_probability(seq_p, name="seq_p")
    validated_unit_p = validate_closed_probability(unit_p, name="unit_p")
    f1_max_p = max(validated_seq_p, validated_unit_p)
    f1_passed = (f1_max_p <= validated_alpha) and bool(stratum_gate_passed)
    rule_map = _validate_family_pvalues(rule_pvalues, label="rule_pvalues")
    elem_map = _validate_family_pvalues(elem_pvalues, label="elem_pvalues")

    f2_passed, f2_holm = _evaluate_gate_family(rule_map, gate_open=f1_passed, alpha=validated_alpha)
    f3_passed, f3_holm = _evaluate_gate_family(elem_map, gate_open=f1_passed and f2_passed, alpha=validated_alpha)
    return {
        "alpha": validated_alpha,
        "f1_co_primary_iut_p": round(f1_max_p, 6),
        "f1_passed": f1_passed,
        "f2_rules_passed": f2_passed,
        "f2_rules_holm": f2_holm,
        "f3_elements_passed": f3_passed,
        "f3_elements_holm": f3_holm,
    }


# ======== 노트 ========
# 1 PPI++ 골드 표본 타입 안전성
#   설명: 기존 `len(gold_y >= 2 if isinstance(gold_y, int) else gold_y)`의 `len(True)` TypeError 결함을 제거하고
#     명시적 list/tuple 시퀀스 및 길이 일치 사전조건으로 대체했다.
#   관련: scripts/tests/test_advanced_quality.py, 『Code Complete 2』 §8.1
#   개념: 방어적 타입 검증
