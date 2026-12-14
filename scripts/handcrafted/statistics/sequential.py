# ---
# title: handcrafted.statistics.sequential
# description: 집단순차 검정(Lan-DeMets Markov DP · Jennison-Turnbull Stagewise CI) 모듈
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 stats.py는 lan_demets_boundaries([], 0.98)에서 IndexError가 발생했고(EC-33),
#   sequential_plan/sequential_type1_and_power가 90줄·중첩 5단으로 비대했다.
#   참고: 마틴 파울러 『리팩터링 2판』(함수 추출 · 매개변수 객체 만들기),
#   스티브 맥코넬 『Code Complete 2』 §8, Lan & DeMets (1983), Jennison & Turnbull (2000).
# [동작] 단조 증가 표본크기·유의수준 사전조건을 검증하고 Markov 분포 전이 헬퍼로 순차 경계·검정력·신뢰구간을 계산한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(경계·피트니스)로 검증한다.
# [한계] 유한모집단 보정은 population >= max(ns)일 때 초기하 전이로 자동 전환된다.

"""집단순차 검정(Group Sequential Design) 도메인 모듈."""

from __future__ import annotations

import math
from dataclasses import dataclass, fields
from typing import Any

from handcrafted.statistics.distributions import (
    STANDARD_NORMAL,
    binom_log_pmf,
    bisect_monotone,
    hypergeom_log_pmf,
    normal_quantile,
)
from handcrafted.statistics.exact_tests import binom_sf, clopper_pearson
from handcrafted.statistics.guards import (
    DEFAULT_ALPHA,
    validate_alpha,
    validate_closed_probability,
    validate_finite_float,
    validate_increasing_sample_sizes,
    validate_population,
)

_ALPHA_SPENDING_METHODS = frozenset({"obrien_fleming", "lan_demets_obf", "hwang_shih_decani", "pocock"})
_DISCRETE_SPENDING_METHODS = frozenset({"obrien_fleming", "pocock"})


@dataclass(frozen=True)
class SequentialDesignOptions:
    """집단순차 설계 Parameter Object."""

    p0: float = 0.98
    p1: float = 0.995
    alpha: float = DEFAULT_ALPHA
    population: int = 7344
    spending: str = "pocock"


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


def _remaining_max_failures(round_sample_sizes: list[int], rejection_thresholds: list[int | None]) -> list[int | None]:
    max_failures: list[int | None] = [None] * len(round_sample_sizes)
    running_max: int | None = None
    for round_index in range(len(round_sample_sizes) - 1, -1, -1):
        rejection_k = rejection_thresholds[round_index]
        if rejection_k is not None:
            allowed = round_sample_sizes[round_index] - rejection_k
            running_max = allowed if running_max is None else max(running_max, allowed)
        max_failures[round_index] = running_max
    return max_failures


def lan_demets_alpha_star(
    info_fraction: float, alpha: float = DEFAULT_ALPHA, spending: str = "obrien_fleming", gamma: float = -4.0
) -> float:
    """Lan & DeMets (1983) / Hwang-Shih-DeCani (1990) 누적 α-소비 함수 α*(t)."""
    validated_alpha = validate_alpha(alpha)
    validated_fraction = validate_finite_float(info_fraction, name="info_fraction")
    validated_gamma = validate_finite_float(gamma, name="gamma")
    if spending not in _ALPHA_SPENDING_METHODS:
        raise ValueError(f"지원하지 않는 α-소비 함수(spending)입니다: {spending!r}")
    clamped_fraction = max(0.0, min(1.0, validated_fraction))
    if clamped_fraction <= 0.0:
        return 0.0
    if clamped_fraction >= 1.0:
        return validated_alpha
    if spending in ("obrien_fleming", "lan_demets_obf"):
        obf_z = normal_quantile(1.0 - validated_alpha / 2.0) / math.sqrt(clamped_fraction)
        return min(validated_alpha, 2.0 * (1.0 - STANDARD_NORMAL.cdf(obf_z)))
    if spending == "hwang_shih_decani":
        if abs(validated_gamma) < 1e-9:
            return validated_alpha * clamped_fraction
        return validated_alpha * (1.0 - math.exp(-validated_gamma * clamped_fraction)) / (1.0 - math.exp(-validated_gamma))
    return validated_alpha * math.log(1.0 + (math.e - 1.0) * clamped_fraction)


def _advance_hypergeom_step(
    continuation_dist: dict[int, float],
    step_sample_size: int,
    rem_pop: int,
    pop_successes: int,
) -> dict[int, float]:
    next_dist: dict[int, float] = {}
    for prev_k, prev_prob in continuation_dist.items():
        rem_k = pop_successes - prev_k
        for step_k in range(step_sample_size + 1):
            log_p = hypergeom_log_pmf(step_k, step_sample_size, rem_k, rem_pop)
            if log_p == -math.inf:
                continue
            next_dist[prev_k + step_k] = next_dist.get(prev_k + step_k, 0.0) + prev_prob * math.exp(log_p)
    return next_dist


def _advance_distribution(
    continuation_dist: dict[int, float],
    step_sample_size: int,
    prev_sample_size: int,
    success_prob: float,
    *,
    population: int | None,
    max_sample_size: int,
    pop_successes: int,
) -> dict[int, float]:
    """단일 라운드 스텝의 이항/초기하 Markov 상태 전이 분포를 계산한다."""
    if population is not None and population >= max_sample_size:
        return _advance_hypergeom_step(continuation_dist, step_sample_size, population - prev_sample_size, pop_successes)

    next_dist: dict[int, float] = {}
    step_probs = [math.exp(binom_log_pmf(step_k, step_sample_size, success_prob)) for step_k in range(step_sample_size + 1)]
    for prev_k, prev_prob in continuation_dist.items():
        for step_k, step_prob in enumerate(step_probs):
            next_dist[prev_k + step_k] = next_dist.get(prev_k + step_k, 0.0) + prev_prob * step_prob
    return next_dist


def lan_demets_boundaries(
    ns: list[int],
    p0: float,
    alpha: float = DEFAULT_ALPHA,
    *,
    spending: str = "obrien_fleming",
    population: int | None = None,
) -> list[int | None]:
    """Markov 연속 분포 상에서 증분 α-예산을 정확히 통제하는 이산 경계 ks를 산출한다 (EC-33 가드 포함)."""
    validated_ns = validate_increasing_sample_sizes(ns)
    validated_p0 = validate_closed_probability(p0, name="p0")
    validated_alpha = validate_alpha(alpha)
    if spending not in _ALPHA_SPENDING_METHODS:
        raise ValueError(f"지원하지 않는 α-소비 함수(spending)입니다: {spending!r}")
    max_sample_size = validated_ns[-1]
    validated_pop = validate_population(population, min_required=max_sample_size)

    continuation_dist: dict[int, float] = {0: 1.0}
    prev_n = 0
    cumulative_spent = 0.0
    boundaries: list[int | None] = []
    pop_successes = round(validated_pop * validated_p0) if validated_pop is not None else 0

    for current_n in validated_ns:
        target_cum = lan_demets_alpha_star(current_n / max_sample_size, validated_alpha, spending=spending)
        budget = max(0.0, target_cum - cumulative_spent)
        next_dist = _advance_distribution(
            continuation_dist,
            current_n - prev_n,
            prev_n,
            validated_p0,
            population=validated_pop,
            max_sample_size=max_sample_size,
            pop_successes=pop_successes,
        )
        upper_tail = 0.0
        threshold_k: int | None = None
        for cand_k in range(current_n, -1, -1):
            prob_k = next_dist.get(cand_k, 0.0)
            if upper_tail + prob_k <= budget + 1e-15:
                upper_tail += prob_k
                threshold_k = cand_k
            else:
                break
        boundaries.append(threshold_k)
        cumulative_spent += upper_tail
        continuation_dist = (
            {k_val: prob for k_val, prob in next_dist.items() if k_val < threshold_k}
            if threshold_k is not None
            else next_dist
        )
        prev_n = current_n
    return boundaries


def sequential_type1_and_power(
    ns: list[int],
    ks: list[int | None],
    probability: float,
    *,
    stop_on_futility: bool = True,
    population: int | None = None,
) -> tuple[float, float]:
    """누적합이 라운드별 임계값 ks를 처음 넘는 정확 확률과 기대 표본 크기."""
    validated_ns = validate_increasing_sample_sizes(ns)
    if len(ks) != len(validated_ns):
        raise ValueError("ns와 ks의 길이가 일치해야 합니다.")
    validated_prob = validate_closed_probability(probability, name="probability")
    validated_pop = validate_population(population, min_required=validated_ns[-1])

    max_failures = _remaining_max_failures(validated_ns, ks) if stop_on_futility else [None] * len(validated_ns)
    continuation_dist: dict[int, float] = {0: 1.0}
    prev_n = 0
    total_rejection = 0.0
    expected_n = 0.0
    pop_successes = round(validated_pop * validated_prob) if validated_pop is not None else 0

    for current_n, rejection_k, max_fail in zip(validated_ns, ks, max_failures):
        next_raw = _advance_distribution(
            continuation_dist,
            current_n - prev_n,
            prev_n,
            validated_prob,
            population=validated_pop,
            max_sample_size=validated_ns[-1],
            pop_successes=pop_successes,
        )
        next_cont: dict[int, float] = {}
        stage_rej = 0.0
        stage_fut = 0.0
        for new_k, trans_prob in next_raw.items():
            if rejection_k is not None and new_k >= rejection_k:
                stage_rej += trans_prob
            elif max_fail is not None and (current_n - new_k) > max_fail:
                stage_fut += trans_prob
            else:
                next_cont[new_k] = trans_prob
        total_rejection += stage_rej
        expected_n += current_n * (stage_rej + stage_fut)
        continuation_dist = next_cont
        prev_n = current_n

    expected_n += validated_ns[-1] * sum(continuation_dist.values())
    return min(1.0, total_rejection), expected_n


def _search_discrete_boundaries(
    round_sample_sizes: list[int],
    p0: float,
    alpha: float,
    spending: str,
) -> tuple[list[int | None], float]:
    if spending not in _DISCRETE_SPENDING_METHODS:
        raise ValueError(f"지원하지 않는 이산 순차 경계 spending입니다: {spending!r}")
    max_n = round_sample_sizes[-1]
    rounds = len(round_sample_sizes)

    def make_ks(alpha_scale: float) -> list[int | None]:
        boundaries: list[int | None] = []
        for current_n in round_sample_sizes:
            if spending == "obrien_fleming":
                obf_z = normal_quantile(1.0 - alpha / 2.0) / math.sqrt(current_n / max_n)
                round_alpha = max(1e-12, alpha_scale * (2.0 * (1.0 - STANDARD_NORMAL.cdf(obf_z)) / alpha))
            else:
                round_alpha = alpha_scale
            lower_k, upper_k = 0, current_n + 1
            while lower_k < upper_k:
                mid_k = (lower_k + upper_k) // 2
                if binom_sf(mid_k, current_n, p0) <= round_alpha:
                    upper_k = mid_k
                else:
                    lower_k = mid_k + 1
            boundaries.append(lower_k if lower_k <= current_n else None)
        return boundaries

    low_scale = alpha / rounds
    high_scale = alpha * (3.0 if spending == "obrien_fleming" else 1.0)
    best_scale, best_ks = low_scale, make_ks(low_scale)
    high_ks = make_ks(high_scale)
    if sequential_type1_and_power(round_sample_sizes, high_ks, p0)[0] <= alpha:
        return high_ks, high_scale
    for _ in range(25):
        mid_scale = (low_scale + high_scale) / 2
        cand_ks = make_ks(mid_scale)
        if sequential_type1_and_power(round_sample_sizes, cand_ks, p0)[0] <= alpha:
            best_scale, best_ks, low_scale = mid_scale, cand_ks, mid_scale
        else:
            high_scale = mid_scale
    return best_ks, best_scale


def sequential_plan(
    rounds: int = 30,
    per_round: int = 50,
    *,
    options: SequentialDesignOptions | None = None,
    **overrides: Any,
) -> SequentialPlan:
    """전체 누적 제1종 오류율 ≤ alpha를 보장하는 라운드별 순차 임계값 ks를 설계한다."""
    if rounds < 1 or per_round < 1:
        raise ValueError(f"rounds와 per_round는 1 이상이어야 합니다: rounds={rounds}, per_round={per_round}")
    valid_keys = {field_info.name for field_info in fields(SequentialDesignOptions)}
    unknown = set(overrides) - valid_keys
    if unknown:
        raise TypeError(f"sequential_plan()에 알 수 없는 인자입니다: {', '.join(sorted(unknown))}")
    base = options or SequentialDesignOptions()
    design = SequentialDesignOptions(**({name: getattr(base, name) for name in valid_keys} | overrides))
    validate_alpha(design.alpha)
    validate_closed_probability(design.p0, name="p0")
    validate_closed_probability(design.p1, name="p1")
    if design.spending not in _ALPHA_SPENDING_METHODS:
        raise ValueError(f"지원하지 않는 α-소비 함수(spending)입니다: {design.spending!r}")

    round_sample_sizes = [per_round * idx for idx in range(1, rounds + 1)]
    validate_population(design.population, min_required=round_sample_sizes[-1])
    if design.spending in ("lan_demets_obf", "hwang_shih_decani"):
        best_ks = lan_demets_boundaries(round_sample_sizes, design.p0, design.alpha, spending=design.spending)
        best_scale = design.alpha / rounds
    else:
        best_ks, best_scale = _search_discrete_boundaries(round_sample_sizes, design.p0, design.alpha, design.spending)

    type1_err, exp_n_h0 = sequential_type1_and_power(round_sample_sizes, best_ks, design.p0)
    fpc_type1, _ = sequential_type1_and_power(round_sample_sizes, best_ks, design.p0, population=design.population)
    power_value, exp_n_h1 = sequential_type1_and_power(round_sample_sizes, best_ks, design.p1)
    rem_failures = _remaining_max_failures(round_sample_sizes, best_ks)
    futility_max = (rem_failures[0] + 1) if rem_failures and rem_failures[0] is not None else 0
    return SequentialPlan(
        rounds=rounds,
        per_round=per_round,
        p0=design.p0,
        p1=design.p1,
        alpha=design.alpha,
        alpha_per_look=round(best_scale, 8),
        type1_exact=round(type1_err, 6),
        power_exact=round(power_value, 4),
        expected_n_h1=round(exp_n_h1, 1),
        ns=round_sample_sizes,
        ks=best_ks,
        futility_max_failures=futility_max,
        expected_n_h0=round(exp_n_h0, 1),
        population=design.population,
        fpc_type1_exact=round(fpc_type1, 6),
        spending=design.spending,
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
    """Stagewise 정확 p-value와 양측 1-α 신뢰구간 (Jennison & Turnbull 2000)."""
    validated_ns = validate_increasing_sample_sizes(ns)
    if len(ks) != len(validated_ns):
        raise ValueError("ns와 ks의 길이가 일치해야 합니다.")
    validated_alpha = validate_alpha(alpha)
    validated_p0 = validate_closed_probability(p0, name="p0")
    if stop_round < 1 or stop_round > len(validated_ns):
        raise ValueError("stop_round 범위 오류")
    truncated_ns = validated_ns[:stop_round]
    stopped_n = validated_ns[stop_round - 1]
    planned_k = ks[stop_round - 1]
    eff_lower_ks = (
        [None] * (stop_round - 1) + [k_obs]
        if (planned_k is not None and k_obs < planned_k)
        else list(ks[: stop_round - 1]) + [k_obs]
    )

    def stagewise_tail(cand_p: float) -> float:
        return sequential_type1_and_power(truncated_ns, eff_lower_ks, cand_p, stop_on_futility=stop_on_futility)[0]

    stagewise_p = stagewise_tail(validated_p0)
    cp_lo, cp_hi = clopper_pearson(k_obs, stopped_n, validated_alpha)
    ci_lo = 0.0 if k_obs <= 0 else bisect_monotone(lambda cand_p: stagewise_tail(cand_p) >= validated_alpha / 2, 0.0, 1.0)
    if k_obs >= stopped_n:
        return stagewise_p, (ci_lo, 1.0)
    eff_upper_ks = list(eff_lower_ks[: stop_round - 1]) + [k_obs + 1]
    stagewise_hi = bisect_monotone(
        lambda cand_p: (
            sequential_type1_and_power(truncated_ns, eff_upper_ks, cand_p, stop_on_futility=stop_on_futility)[0]
            >= 1.0 - validated_alpha / 2
        ),
        0.0,
        1.0,
    )
    ci_lo = min(ci_lo, cp_lo) if ci_lo > k_obs / stopped_n else ci_lo
    return stagewise_p, (ci_lo, max(stagewise_hi, cp_hi))
