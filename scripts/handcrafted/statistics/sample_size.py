# ---
# title: handcrafted.statistics.sample_size
# description: 유한모집단 보정(FPC) 및 추정·무결점·정확이항·McNemar 표본 크기 설계 모듈(사전조건 가드 + Parameter Object)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 stats.py는 n_estimate(margin=0), n_zero_failure(p_max=0), n_mcnemar(0.1, 0.1)에서
#   ZeroDivisionError/math domain error가 발생했고(EC-33), plan()은 파라미터 11개를 나열했다.
#   참고: 마틴 파울러 『리팩터링 2판』(매개변수 객체 만들기 Introduce Parameter Object),
#   스티브 맥코넬 『Code Complete 2』 §8.1(사전조건 검증).
# [동작] 모든 표본 크기 공식에 수학적 정의역 가드를 강제하고 SizePlanConfig Parameter Object로 설계 옵션을 캡슐화한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(경계 가드 · 피트니스)로 검증한다.
# [한계] 하위 호환을 위해 fpc 별칭과 plan()의 레거시 키워드 인자를 그대로 지원한다.

"""표본 크기 설계 및 유한모집단 보정(FPC) 도메인 모듈."""

from __future__ import annotations

import math
from dataclasses import dataclass, fields
from typing import Any

from handcrafted.statistics.exact_tests import binom_sf, normal_quantile
from handcrafted.statistics.guards import (
    DEFAULT_ALPHA,
    validate_alpha,
    validate_closed_probability,
    validate_open_probability,
    validate_positive,
)


def finite_population_correction(unadjusted_n: float, population: int | None) -> float:
    """유한모집단 보정(FPC, unadjusted_n > 0 및 population > 0 검증)."""
    validated_n = validate_positive(unadjusted_n, name="unadjusted_n")
    if population is None:
        return validated_n
    if isinstance(population, bool) or not isinstance(population, int) or population <= 0:
        raise ValueError(f"population은 양수여야 합니다: {population}")
    return validated_n / (1 + (validated_n - 1) / population)


fpc = finite_population_correction


def n_estimate(margin: float, alpha: float = DEFAULT_ALPHA, probability: float = 0.5, population: int | None = None) -> int:
    """비율을 ±margin 이내로 추정하는 데 필요한 표본 크기 n (EC-33 가드 포함)."""
    validated_margin = validate_positive(margin, name="margin")
    validated_alpha = validate_alpha(alpha)
    validated_prob = validate_open_probability(probability, name="probability")
    unadjusted_n = normal_quantile(1 - validated_alpha / 2) ** 2 * validated_prob * (1 - validated_prob) / validated_margin**2
    return math.ceil(finite_population_correction(unadjusted_n, population))


def n_zero_failure(p_max: float, alpha: float = DEFAULT_ALPHA) -> int:
    """무결점 실증(실패율 < p_max)에 필요한 최소 표본 크기 n (EC-33 가드 포함)."""
    validated_pmax = validate_open_probability(p_max, name="p_max")
    validated_alpha = validate_alpha(alpha)
    return math.ceil(math.log(validated_alpha) / math.log(1 - validated_pmax))


def n_binomial_exact(
    p0: float, p1: float, alpha: float = DEFAULT_ALPHA, power: float = 0.95, n_max: int = 20000
) -> tuple[int, int]:
    """정확 이항검정(H0 p≤p0, H1 p=p1) 최소 표본 크기와 기각 임계값 k."""
    validated_p0 = validate_open_probability(p0, name="p0")
    validated_p1 = validate_open_probability(p1, name="p1")
    if validated_p1 <= validated_p0:
        raise ValueError(f"p1은 p0보다 커야 합니다: p0={p0}, p1={p1}")
    validated_alpha = validate_alpha(alpha)
    validated_power = validate_open_probability(power, name="power")

    for sample_size in range(1, n_max + 1):
        lower_k, upper_k = 0, sample_size + 1
        while lower_k < upper_k:
            midpoint_k = (lower_k + upper_k) // 2
            if binom_sf(midpoint_k, sample_size, validated_p0) <= validated_alpha:
                upper_k = midpoint_k
            else:
                lower_k = midpoint_k + 1
        if lower_k <= sample_size and binom_sf(lower_k, sample_size, validated_p1) >= validated_power:
            return sample_size, lower_k
    raise ValueError("n_max 안에서 조건을 만족하는 표본 크기를 찾지 못했습니다.")


def n_mcnemar(p10: float, p01: float, alpha: float = DEFAULT_ALPHA, power: float = 0.95) -> int:
    """대응 비교(McNemar, 단측) 표본 크기 (Connor, Biometrics 1987, EC-33 가드 포함)."""
    prob_new_only = validate_closed_probability(p10, name="p10")
    prob_old_only = validate_closed_probability(p01, name="p01")
    if prob_new_only + prob_old_only > 1.0 or abs(prob_new_only - prob_old_only) <= 1e-12:
        raise ValueError(f"유효하지 않은 McNemar 불일치 확률입니다: p10={p10}, p01={p01} (p10 != p01, p10+p01 <= 1)")
    validated_alpha = validate_alpha(alpha)
    validated_power = validate_open_probability(power, name="power")
    discordant_prop = prob_new_only + prob_old_only
    net_diff_prop = prob_new_only - prob_old_only
    numerator_root = normal_quantile(1 - validated_alpha) * math.sqrt(discordant_prop) + normal_quantile(
        validated_power
    ) * math.sqrt(max(0.0, discordant_prop - net_diff_prop**2))
    return math.ceil(numerator_root**2 / net_diff_prop**2)


@dataclass(frozen=True)
class SizePlanConfig:
    """표본 크기 종합 설계 Parameter Object (『리팩터링 2판』 Introduce Parameter Object)."""  # ---- 1

    alpha: float = DEFAULT_ALPHA
    margin: float = 0.05
    p_max: float = 0.05
    p0: float = 0.90
    p1: float = 0.97
    p10: float = 0.27
    p01: float = 0.02
    power: float = 0.95
    element_classes: int = 8
    element_pmax: float = 0.10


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


def plan(population: int, *, config: SizePlanConfig | None = None, **overrides: Any) -> SizePlan:
    """추정·무결점·정확이항·McNemar·요소별 표본 크기 계획을 일괄 산출한다."""
    valid_keys = {field_info.name for field_info in fields(SizePlanConfig)}
    unknown = set(overrides) - valid_keys
    if unknown:
        raise TypeError(f"plan()에 알 수 없는 인자입니다: {', '.join(sorted(unknown))}")
    base = config or SizePlanConfig()
    merged = SizePlanConfig(**({name: getattr(base, name) for name in valid_keys} | overrides))
    if isinstance(merged.element_classes, bool) or not isinstance(merged.element_classes, int) or merged.element_classes < 1:
        raise ValueError(f"element_classes는 1 이상의 정수여야 합니다: {merged.element_classes!r}")
    exact_n, exact_k = n_binomial_exact(merged.p0, merged.p1, merged.alpha, merged.power)
    return SizePlan(
        population=population,
        alpha=merged.alpha,
        estimate_n=n_estimate(merged.margin, merged.alpha, population=population),
        estimate_margin=merged.margin,
        zero_failure_n=n_zero_failure(merged.p_max, merged.alpha),
        zero_failure_pmax=merged.p_max,
        exact_n=exact_n,
        exact_k=exact_k,
        exact_p0=merged.p0,
        exact_p1=merged.p1,
        mcnemar_n=n_mcnemar(merged.p10, merged.p01, merged.alpha, merged.power),
        mcnemar_p10=merged.p10,
        mcnemar_p01=merged.p01,
        power=merged.power,
        element_n=n_zero_failure(merged.element_pmax, merged.alpha / merged.element_classes),
        element_classes=merged.element_classes,
        element_pmax=merged.element_pmax,
    )


# ======== 노트 ========
# 1 Parameter Object로 11개 인자 목록 축소
#   설명: SizePlanConfig 도입으로 plan() 시그니처를 3파라미터 이하로 유지하면서도 기존 키워드 호출 호환성을 100% 보존한다.
#   관련: 『리팩터링 2판』 Ch.6 Introduce Parameter Object, 『Code Complete 2』 §7.5
#   개념: Introduce Parameter Object
