# ---
# title: handcrafted.statistics.exact_tests
# description: 표준정규·카이제곱·Student-t 분위수, 정확 이항·McNemar·Fisher·Clopper-Pearson·Holm 다중검정 모듈
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 stats.py에서 _student_t_quantile(0.0, 2.0)이 ZeroDivisionError를 내고(EC-23),
#   clopper_pearson(-1, 10)이 음수 카운트를 무검증 허용했으며(EC-33), NaN/inf 확률·p-value 및
#   binom_sf/binom_cdf/mcnemar_exact의 비정수·NaN 인자 통과로 침묵 오염·TypeError 크래시가 발생했다.
#   참고: 마틴 파울러 『리팩터링 2판』(모듈 추출), 스티브 맥코넬 『Code Complete 2』 §8.1·§11,
#   톰 롱 『굳코드 배드코드』 §6, OWASP ASVS v5.0, IEEE 754 NaN 전파 규약,
#   Clopper & Pearson (1934), McNemar (1947), Fisher (1922), Holm (1979).
# [동작] statistics.distributions 공용 수학 원시 함수를 기반으로 이항·초기하 로그 공간 정확 검정·부호검정(NaN 차단)·다중비교 보정을 제공한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(변이 MUT-04 · 변형 MT-02 · 차등 DT-04)로 검증한다.
# [한계] Student-t 분위수는 df >= 3에서 4차 Cornish-Fisher 근사(Peizer & Pratt 1968)를 사용한다.

"""정확 분포·분위수·단일/대응 정확 검정 및 Holm 다중비교 도메인 모듈."""

from __future__ import annotations

import math

from handcrafted.statistics.distributions import (  # ---- 1
    STANDARD_NORMAL,
    binom_log_pmf,
    bisect_monotone,
    chi2_sf,
    hypergeom_log_pmf,
    normal_quantile,
    student_t_quantile,
)
from handcrafted.statistics.guards import (
    DEFAULT_ALPHA,
    validate_alpha,
    validate_binomial_counts,
    validate_closed_probability,
    validate_finite_sequence,
    validate_non_negative_int,
)

_STANDARD_NORMAL = STANDARD_NORMAL
_ND = STANDARD_NORMAL
_chi2_sf = chi2_sf
_student_t_quantile = student_t_quantile
_log_pmf = binom_log_pmf
_hypergeom_log_pmf = hypergeom_log_pmf
_bisect = bisect_monotone


def __getattr__(name: str) -> object:
    """하위 호환 레거시 별칭 `z`를 PEP 562 지연 조회로 제공한다(전역 1글자 식별자 제거)."""  # ---- 2
    if name == "z":
        return normal_quantile
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _validate_binom_tail_args(successes: int, trials: int, probability: float) -> tuple[int, int, float]:
    validated_prob = validate_closed_probability(probability, name="probability")
    if isinstance(successes, bool) or not isinstance(successes, int):
        raise ValueError(f"성공 횟수 successes는 정수여야 합니다: {successes!r}")
    validated_trials = validate_non_negative_int(trials, name="trials")
    return successes, validated_trials, validated_prob


def binom_sf(successes: int, trials: int, probability: float) -> float:
    """P(X ≥ successes), X ~ Bin(trials, probability)."""
    valid_successes, valid_trials, valid_prob = _validate_binom_tail_args(successes, trials, probability)
    if valid_successes <= 0:
        return 1.0
    if valid_successes > valid_trials:
        return 0.0
    return min(
        1.0,
        sum(math.exp(binom_log_pmf(num_successes, valid_trials, valid_prob)) for num_successes in range(valid_successes, valid_trials + 1)),
    )


def binom_cdf(successes: int, trials: int, probability: float) -> float:
    """P(X ≤ successes), X ~ Bin(trials, probability)."""
    valid_successes, valid_trials, valid_prob = _validate_binom_tail_args(successes, trials, probability)
    if valid_successes < 0:
        return 0.0
    if valid_successes >= valid_trials:
        return 1.0
    return min(
        1.0,
        sum(math.exp(binom_log_pmf(num_successes, valid_trials, valid_prob)) for num_successes in range(0, valid_successes + 1)),
    )


def clopper_pearson(successes: int, trials: int, alpha: float = DEFAULT_ALPHA) -> tuple[float, float]:
    """정확(Clopper-Pearson, Biometrika 1934) 양측 100(1-α)% 신뢰구간 (EC-33 가드 포함)."""
    valid_successes, valid_trials = validate_binomial_counts(successes, trials)
    validated_alpha = validate_alpha(alpha)
    if valid_trials == 0:
        return 0.0, 1.0
    lower_bound = (
        0.0
        if valid_successes == 0
        else bisect_monotone(
            lambda candidate_p: binom_sf(valid_successes, valid_trials, candidate_p) >= validated_alpha / 2, 0.0, 1.0
        )
    )
    upper_bound = (
        1.0
        if valid_successes == valid_trials
        else bisect_monotone(
            lambda candidate_p: binom_cdf(valid_successes, valid_trials, candidate_p) <= validated_alpha / 2, 0.0, 1.0
        )
    )
    return lower_bound, upper_bound


def binom_test_greater(successes: int, trials: int, p0: float) -> float:
    """단측 정확 이항검정 p-value: H0 p ≤ p0, H1 p > p0."""
    valid_successes, valid_trials = validate_binomial_counts(successes, trials)
    return binom_sf(valid_successes, valid_trials, p0)


def mcnemar_exact(only_new_passed: int, only_old_passed: int) -> float:
    """단측 정확 McNemar (Psychometrika 1947) p-value (only_new_passed=신규만 통과, only_old_passed=기존만 통과)."""
    valid_new = validate_non_negative_int(only_new_passed, name="only_new_passed")
    valid_old = validate_non_negative_int(only_old_passed, name="only_old_passed")
    discordant_pairs = valid_new + valid_old
    if discordant_pairs == 0:
        return 1.0
    return binom_sf(valid_new, discordant_pairs, 0.5)


def sign_test_less(diffs: list[float]) -> float:
    """대응 부호검정 단측 p-value: H1 diff < 0 (비유한 NaN/inf 거부)."""
    validated_diffs = validate_finite_sequence(diffs, name="diffs")
    negative_count = sum(1 for diff in validated_diffs if diff < 0)
    positive_count = sum(1 for diff in validated_diffs if diff > 0)
    nonzero_count = negative_count + positive_count
    return binom_sf(negative_count, nonzero_count, 0.5) if nonzero_count else 1.0


def two_proportion_exact_fisher(
    k1: int, n1: int, k2: int, n2: int, *, alpha: float = 0.05
) -> dict[str, float | tuple[float, float]]:
    """Fisher (JRSS 1922) 2×2 양측 초기하 정확 검정 및 비율 차이 신뢰구간."""
    validated_alpha = validate_alpha(alpha)
    validate_binomial_counts(k1, n1)
    validate_binomial_counts(k2, n2)
    if n1 == 0 or n2 == 0:
        return {"p1": 0.0, "p2": 0.0, "diff": 0.0, "diff_ci": (0.0, 0.0), "p_value": 1.0}
    prop_1, prop_2 = k1 / n1, k2 / n2
    prop_diff = prop_1 - prop_2
    total_n = n1 + n2
    total_successes = k1 + k2
    observed_log_prob = hypergeom_log_pmf(k1, n1, total_successes, total_n)
    min_k1 = max(0, n1 - (total_n - total_successes))
    max_k1 = min(n1, total_successes)
    p_value = 0.0
    for candidate_k1 in range(min_k1, max_k1 + 1):
        candidate_log_prob = hypergeom_log_pmf(candidate_k1, n1, total_successes, total_n)
        if candidate_log_prob <= observed_log_prob + 1e-12:
            p_value += math.exp(candidate_log_prob)
    standard_error = math.sqrt(max(1e-12, prop_1 * (1.0 - prop_1) / n1 + prop_2 * (1.0 - prop_2) / n2))
    half_width = normal_quantile(1.0 - validated_alpha / 2.0) * standard_error
    return {
        "p1": round(prop_1, 4),
        "p2": round(prop_2, 4),
        "diff": round(prop_diff, 4),
        "diff_ci": (round(max(-1.0, prop_diff - half_width), 4), round(min(1.0, prop_diff + half_width), 4)),
        "p_value": round(min(1.0, p_value), 6),
    }


def _validate_pvalue_map(pvalues: dict[str, float]) -> list[tuple[str, float]]:
    validated = [
        (hypothesis_name, validate_closed_probability(raw_pvalue, name=f"pvalues[{hypothesis_name!r}]"))
        for hypothesis_name, raw_pvalue in pvalues.items()
    ]
    return sorted(validated, key=lambda item: item[1])


def holm(pvalues: dict[str, float], alpha: float = DEFAULT_ALPHA) -> dict[str, bool]:
    """Holm-Bonferroni (1979) 다중비교 보정."""
    validated_alpha = validate_alpha(alpha)
    sorted_pvalues = _validate_pvalue_map(pvalues)
    num_hypotheses = len(sorted_pvalues)
    result: dict[str, bool] = {}
    keep_rejecting = True
    for rank_index, (hypothesis_name, raw_pvalue) in enumerate(sorted_pvalues):
        keep_rejecting = keep_rejecting and raw_pvalue <= validated_alpha / (num_hypotheses - rank_index)
        result[hypothesis_name] = keep_rejecting
    return result


def holm_stepdown(pvalues: dict[str, float], alpha: float = DEFAULT_ALPHA) -> dict[str, dict[str, float | bool]]:
    """Holm (1979) Step-Down 다중검정 보정 p-value 및 기각 여부."""
    validated_alpha = validate_alpha(alpha)
    sorted_pvalues = _validate_pvalue_map(pvalues)
    num_hypotheses = len(sorted_pvalues)
    stepdown_results: dict[str, dict[str, float | bool]] = {}
    running_max_adj_p = 0.0
    keep_rejecting = True
    for rank_index, (hypothesis_name, raw_pvalue) in enumerate(sorted_pvalues):
        adjusted_pvalue = min(1.0, (num_hypotheses - rank_index) * raw_pvalue)
        running_max_adj_p = max(running_max_adj_p, adjusted_pvalue)
        keep_rejecting = keep_rejecting and (running_max_adj_p <= validated_alpha)
        stepdown_results[hypothesis_name] = {
            "raw_p": round(raw_pvalue, 6),
            "adj_p": round(running_max_adj_p, 6),
            "rejected": keep_rejecting,
        }
    return stepdown_results


# ======== 노트 ========
# 1 분포 원시 함수 분리
#   설명: 표준정규·카이제곱·Student-t·이항/초기하 로그 PMF·이분탐색은 statistics.distributions로 추출해 형제 모듈의 비공개 교차 임포트를 제거했다.
#   관련: 『오브젝트』 Ch.4 캡슐화, 『리팩터링 2판』 Ch.6 Extract Module
#   개념: 정보 은닉 및 모듈 응집도
# 2 PEP 562 레거시 1글자 별칭 `z` 격리
#   설명: 모듈 전역 1글자 변수 `z`를 제거해 FF-05 명명 규칙을 준수하면서도 기존 `stats.z(...)` 호출 계약을 유지한다.
#   관련: https://peps.python.org/pep-0562/, 『Building Evolutionary Architectures』 (FF-05)
#   개념: Backward-Compatible PEP 562 Shim
