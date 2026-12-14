# ---
# title: handcrafted.statistics.distributions
# description: 통계 추론 서브패키지 공용 수학 원시 함수(표준정규·카이제곱·Student-t 분위수, 이항/초기하 로그 PMF, 단조 이분 탐색)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 exact_tests.py의 비공개 수학 원시 함수(_STANDARD_NORMAL, _bisect, _chi2_sf, _student_t_quantile,
#   _log_pmf, _hypergeom_log_pmf)를 형제 모듈 4곳이 직접 교차 임포트해 캡슐화를 위반하고 응집도를 떨어뜨렸다.
#   참고: 조영호 『오브젝트』(캡슐화 · 정보은닉), 마틴 파울러 『리팩터링 2판』(Extract Module),
#   스티브 맥코넬 『Code Complete 2』 §8, ISO/IEC 25010:2023 Modularity, ISO/IEC/IEEE 42010:2022.
# [동작] 표준정규분포 인스턴스, 분위수(normal_quantile, student_t_quantile), 카이제곱 꼬리확률(chi2_sf),
#   이항/초기하 로그 PMF(binom_log_pmf, hypergeom_log_pmf) 및 단조 이분 탐색(bisect_monotone)을 공개 패키지 내부 API로 제공한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(경계·피트니스·비공개 교차 임포트 0건)로 검증한다.
# [한계] Student-t 분위수는 df >= 3에서 4차 Cornish-Fisher 근사(Peizer & Pratt 1968)를 사용한다.

"""통계 추론 공용 분포·분위수·이분탐색 수학 원시 함수 모듈."""

from __future__ import annotations

import math
from collections.abc import Callable
from statistics import NormalDist

from handcrafted.statistics.guards import validate_closed_probability, validate_finite_float

STANDARD_NORMAL = NormalDist()


def normal_quantile(probability: float) -> float:
    """표준정규분포 분위수 z_q (NaN/inf 및 [0, 1] 범위 외 입력 거부)."""
    validated_prob = validate_closed_probability(probability, name="probability")
    clamped_quantile = max(1e-15, min(1.0 - 1e-15, validated_prob))
    return STANDARD_NORMAL.inv_cdf(clamped_quantile)


def chi2_sf(chi2_stat: float, degrees_of_freedom: int) -> float:
    """자유도 df 카이제곱분포 상위 꼬리확률 P(χ²_df ≥ x) (df=1,2 정확 공식 + Wilson-Hilferty 1931)."""
    validated_stat = validate_finite_float(chi2_stat, name="chi2_stat")
    if isinstance(degrees_of_freedom, bool) or not isinstance(degrees_of_freedom, int):
        raise ValueError(f"자유도 degrees_of_freedom은 정수여야 합니다: {degrees_of_freedom!r}")
    if validated_stat <= 0.0 or degrees_of_freedom <= 0:
        return 1.0
    if degrees_of_freedom == 1:
        return 2.0 * (1.0 - STANDARD_NORMAL.cdf(math.sqrt(validated_stat)))
    if degrees_of_freedom == 2:
        return math.exp(-0.5 * validated_stat)
    wh_variance = 2.0 / (9.0 * degrees_of_freedom)
    wh_z = ((validated_stat / degrees_of_freedom) ** (1.0 / 3.0) - (1.0 - wh_variance)) / math.sqrt(wh_variance)
    return max(0.0, min(1.0, 1.0 - STANDARD_NORMAL.cdf(wh_z)))


def student_t_quantile(probability: float, degrees_of_freedom: float) -> float:
    """자유도 df Student-t 분위수(경계 클램핑 적용으로 q=0/1 폭주·ZeroDivisionError·NaN 오염 차단, EC-23)."""  # ---- 1
    validated_prob = validate_closed_probability(probability, name="probability")
    if isinstance(degrees_of_freedom, bool) or not isinstance(degrees_of_freedom, (int, float)) or math.isnan(degrees_of_freedom):
        raise ValueError(f"자유도 degrees_of_freedom은 유효한 숫자여야 합니다: {degrees_of_freedom!r}")
    clamped_q = max(1e-12, min(1.0 - 1e-12, validated_prob))
    norm_q = normal_quantile(clamped_q)
    if degrees_of_freedom <= 0 or math.isinf(degrees_of_freedom):
        return norm_q
    effective_df = max(1.0, float(degrees_of_freedom))
    if effective_df == 1.0:
        return math.tan(math.pi * (clamped_q - 0.5))
    if effective_df == 2.0:
        return (2.0 * clamped_q - 1.0) / math.sqrt(2.0 * clamped_q * (1.0 - clamped_q))
    cf_term1 = (norm_q**3 + norm_q) / 4.0
    cf_term2 = (5.0 * norm_q**5 + 16.0 * norm_q**3 + 3.0 * norm_q) / 96.0
    cf_term3 = (3.0 * norm_q**7 + 19.0 * norm_q**5 + 17.0 * norm_q**3 - 15.0 * norm_q) / 384.0
    return norm_q + cf_term1 / effective_df + cf_term2 / (effective_df**2) + cf_term3 / (effective_df**3)


def binom_log_pmf(successes: int, trials: int, success_prob: float) -> float:
    """이항분포 로그 확률질량함수 log P(X = successes), X ~ Bin(trials, success_prob)."""
    if success_prob <= 0.0:
        return 0.0 if successes == 0 else -math.inf
    if success_prob >= 1.0:
        return 0.0 if successes == trials else -math.inf
    return (
        math.lgamma(trials + 1)
        - math.lgamma(successes + 1)
        - math.lgamma(trials - successes + 1)
        + successes * math.log(success_prob)
        + (trials - successes) * math.log1p(-success_prob)
    )


def hypergeom_log_pmf(drawn_successes: int, step_size: int, remaining_successes: int, remaining_population: int) -> float:
    """유한모집단 비복원 추출 Hypergeometric 로그 확률질량함수."""
    if drawn_successes < max(0, step_size - (remaining_population - remaining_successes)) or drawn_successes > min(
        step_size, remaining_successes
    ):
        return -math.inf
    return (
        math.lgamma(remaining_successes + 1)
        - math.lgamma(drawn_successes + 1)
        - math.lgamma(remaining_successes - drawn_successes + 1)
        + math.lgamma(remaining_population - remaining_successes + 1)
        - math.lgamma(step_size - drawn_successes + 1)
        - math.lgamma(remaining_population - remaining_successes - (step_size - drawn_successes) + 1)
        - (math.lgamma(remaining_population + 1) - math.lgamma(step_size + 1) - math.lgamma(remaining_population - step_size + 1))
    )


def bisect_monotone(predicate: Callable[[float], bool], lower: float, upper: float, iters: int = 80) -> float:
    """단조 술어 predicate(x)의 경계점을 [lower, upper] 구간에서 이분 탐색한다."""
    lower_bound = lower
    upper_bound = upper
    for _ in range(iters):
        midpoint = (lower_bound + upper_bound) / 2
        if predicate(midpoint):
            upper_bound = midpoint
        else:
            lower_bound = midpoint
    return (lower_bound + upper_bound) / 2


__all__ = [
    "STANDARD_NORMAL",
    "binom_log_pmf",
    "bisect_monotone",
    "chi2_sf",
    "hypergeom_log_pmf",
    "normal_quantile",
    "student_t_quantile",
]

# ======== 노트 ========
# 1 Student-t 분위수 경계 클램핑
#   설명: df=1.0(Cauchy)과 df=2.0 공식에서도 클램핑된 확률값을 일관되게 사용해 q=0/1 ZeroDivisionError와 tan 폭주를 차단한다.
#   관련: scripts/tests/test_advanced_quality.py, 『Code Complete 2』 §8.1
#   개념: 수치 경계 안정성
