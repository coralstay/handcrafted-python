# ---
# title: handcrafted.statistics.martingale
# description: 유한모집단 비복원 베팅 마팅게일 e-과정 및 상시 타당 신뢰수열(Confidence Sequence) 모듈
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 stats.py의 betting_cs_without_replacement([1], alpha=0.0)은 ZeroDivisionError를 유발했고,
#   e_value_without_replacement는 population < len(outcomes)일 때 오류 대신 모집단 크기를 임의 팽창시켰다(EC-33).
#   참고: 스티브 맥코넬 『Code Complete 2』 §8.1(사전조건), Waudby-Smith & Ramdas (JRSS-B 2024).
# [동작] population >= len(outcomes) 및 0 < alpha < 1 불변식을 사전 검증하고 비복원 베팅 마팅게일 e-값과 신뢰수열을 계산한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(경계 가드 · 피트니스)로 검증한다.
# [한계] outcomes는 이진 성공/실패(0/1 또는 bool) 시퀀스를 대상으로 한다.

"""유한모집단 비복원 Anytime-Valid 베팅 마팅게일 e-과정 및 신뢰수열 도메인 모듈."""

from __future__ import annotations

import math
from dataclasses import dataclass

from handcrafted.statistics.distributions import bisect_monotone
from handcrafted.statistics.guards import (
    DEFAULT_ALPHA,
    validate_alpha,
    validate_closed_probability,
    validate_positive_int,
)


@dataclass
class BettingProcessResult:
    """유한모집단(N) 비복원 추출 기반 Anytime-Valid 베팅 마팅게일 e-값 및 신뢰수열 결과."""

    sample_size: int  # ---- 1
    population: int
    mean_obs: float
    e_value_at_p0: float
    always_valid_p_value: float
    cs_lower: float
    cs_upper: float

    def __getattr__(self, name: str) -> int:
        if name == "n":
            return self.sample_size
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")


@dataclass
class _BettingAccumulator:
    log_wealth: float = 0.0
    cumulative_successes: float = 0.0
    cumulative_residual: float = 0.0
    cumulative_sq_residual: float = 1e-4


def _step_betting_wealth(
    state: _BettingAccumulator,
    *,
    step_index: int,
    outcome_value: float,
    cond_mean: float,
) -> float | None:
    if cond_mean >= 1.0:
        if outcome_value < 1.0:
            return 0.0
        state.cumulative_successes += outcome_value
        return None
    if cond_mean <= 0.0:
        return math.inf if outcome_value > 0.0 else None
    raw_bet = max(0.0, state.cumulative_residual / (state.cumulative_sq_residual + 1.0)) if step_index > 0 else 0.25
    betting_fraction = min(raw_bet, 0.85 / cond_mean)
    multiplier = 1.0 + betting_fraction * (outcome_value - cond_mean)
    if multiplier <= 1e-15:
        return 0.0
    state.log_wealth += math.log(multiplier)
    residual = outcome_value - cond_mean
    state.cumulative_residual += residual
    state.cumulative_sq_residual += residual * residual
    state.cumulative_successes += outcome_value
    return None


def e_value_without_replacement(outcomes: list[int | bool], p0: float, *, population: int = 7344) -> float:
    """유한모집단(N) 비복원 추출 베팅 마팅게일 자본 K_t (Waudby-Smith & Ramdas 2024, EC-33 가드 포함)."""
    validated_p0 = validate_closed_probability(p0, name="p0")
    validated_pop = validate_positive_int(population, min_required=max(1, len(outcomes)), name="population")
    if not outcomes:
        return 1.0
    if validated_p0 >= 1.0:
        return 0.0
    if validated_p0 <= 0.0:
        return math.inf if any(outcomes) else 1.0

    state = _BettingAccumulator()
    for step_index, raw_outcome in enumerate(outcomes):
        outcome_value = 1.0 if raw_outcome else 0.0
        remaining_pop = validated_pop - step_index
        cond_mean = max(0.0, min(1.0, (validated_pop * validated_p0 - state.cumulative_successes) / remaining_pop))
        early_return = _step_betting_wealth(
            state, step_index=step_index, outcome_value=outcome_value, cond_mean=cond_mean
        )
        if early_return is not None:
            return early_return
    return math.exp(min(700.0, state.log_wealth))


def _e_value_two_sided_wo_replacement(outcomes: list[int | bool], null_mean: float, *, population: int = 7344) -> float:
    e_upper = e_value_without_replacement(outcomes, null_mean, population=population)
    inverted = [0 if outcome else 1 for outcome in outcomes]
    e_lower = e_value_without_replacement(inverted, 1.0 - null_mean, population=population)
    return 0.5 * (e_upper + e_lower)


def betting_cs_without_replacement(
    outcomes: list[int | bool],
    *,
    p0: float = 0.98,
    population: int = 7344,
    alpha: float = DEFAULT_ALPHA,
) -> BettingProcessResult:
    """비복원 추출 상시 타당 신뢰수열(Confidence Sequence) 및 e-값을 산출한다 (EC-33 가드 포함)."""
    validated_alpha = validate_alpha(alpha)
    validated_p0 = validate_closed_probability(p0, name="p0")
    num_samples = len(outcomes)
    validated_pop = validate_positive_int(population, min_required=max(1, num_samples), name="population")
    if num_samples == 0:
        return BettingProcessResult(0, validated_pop, 0.0, 1.0, 1.0, 0.0, 1.0)

    num_passed = sum(1 for outcome in outcomes if outcome)
    mean_obs = num_passed / num_samples
    e_value = e_value_without_replacement(outcomes, validated_p0, population=population)
    always_valid_p = min(1.0, 1.0 / max(1e-15, e_value))
    threshold = 1.0 / validated_alpha

    cs_lower = (
        0.0
        if num_passed == 0
        else bisect_monotone(
            lambda cand: _e_value_two_sided_wo_replacement(outcomes, cand, population=population) < threshold,
            0.0,
            mean_obs,
            iters=45,
        )
    )
    cs_upper = (
        1.0
        if num_passed == num_samples
        else bisect_monotone(
            lambda cand: _e_value_two_sided_wo_replacement(outcomes, cand, population=population) >= threshold,
            mean_obs,
            1.0,
            iters=45,
        )
    )
    return BettingProcessResult(
        sample_size=num_samples,
        population=population,
        mean_obs=round(mean_obs, 4),
        e_value_at_p0=round(e_value, 4),
        always_valid_p_value=round(always_valid_p, 6),
        cs_lower=round(cs_lower, 4),
        cs_upper=round(cs_upper, 4),
    )


# ======== 노트 ========
# 1 FF-05 명명 규칙 준수 및 레거시 `.n` 호환 별칭
#   설명: 단일 글자 필드명 `n`을 `sample_size`로 개명하고 __getattr__로 기존 `.n` 읽기 접근을 보존한다.
#   관련: https://peps.python.org/pep-0008/, 『Building Evolutionary Architectures』 (FF-05)
#   개념: Backward-Compatible Attribute Alias
