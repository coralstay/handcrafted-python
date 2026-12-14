# ---
# title: handcrafted.statistics
# description: 순수 표준 라이브러리 통계 추론 서브패키지(guards·exact_tests·paired_tests·sample_size·sequential·martingale·survey_calibration)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 1,674줄 God Module stats.py를 7개 응집 통계 도메인 모듈로 분리해 테스트 격리와 가독성을 높였다.
#   참고: 마틴 파울러 『리팩터링 2판』(모듈 추출), 닐 포드 『소프트웨어 아키텍처 The Hard Parts』.
# [동작] 7개 하위 통계 모듈의 모든 공개 심볼을 재노출한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(변이·변형·차등·피트니스)로 검증한다.
# [한계] 모든 통계 추론은 SciPy 없이 Python 표준 라이브러리만으로 수행된다.

"""순수 표준 라이브러리 통계 추론 서브패키지 (Layer 3)."""

from __future__ import annotations

from handcrafted.statistics.exact_tests import (
    binom_cdf,
    binom_sf,
    binom_test_greater,
    clopper_pearson,
    holm,
    holm_stepdown,
    mcnemar_exact,
    normal_quantile,
    sign_test_less,
    two_proportion_exact_fisher,
)
from handcrafted.statistics.guards import DEFAULT_ALPHA
from handcrafted.statistics.martingale import (
    BettingProcessResult,
    betting_cs_without_replacement,
    e_value_without_replacement,
)
from handcrafted.statistics.paired_tests import (
    bowker_symmetry_test,
    obuchowski_cluster_mcnemar,
    paired_permutation_test,
    stuart_maxwell_test,
    wilcoxon_signed_rank,
)
from handcrafted.statistics.sample_size import (
    SizePlan,
    SizePlanConfig,
    finite_population_correction,
    fpc,
    n_binomial_exact,
    n_estimate,
    n_mcnemar,
    n_zero_failure,
    plan,
)
from handcrafted.statistics.sequential import (
    SequentialDesignOptions,
    SequentialPlan,
    lan_demets_alpha_star,
    lan_demets_boundaries,
    sequential_p_and_ci,
    sequential_plan,
    sequential_type1_and_power,
)
from handcrafted.statistics.survey_calibration import (
    check_stratum_gate,
    cluster_ratio_ci,
    cluster_ratio_test,
    dawid_skene_em,
    hierarchical_gatekeeping,
    horvitz_thompson_stratified_ci,
    korn_graubard_beta_ci,
    neyman_optimal_allocation_diagnostics,
    ppi_rectified_ci,
    rao_wu_rescaled_bootstrap,
    stratified_cluster_ratio_ci,
    stratum_cvar,
)

__all__ = [
    "DEFAULT_ALPHA",
    "BettingProcessResult",
    "SequentialDesignOptions",
    "SequentialPlan",
    "SizePlan",
    "SizePlanConfig",
    "betting_cs_without_replacement",
    "binom_cdf",
    "binom_sf",
    "binom_test_greater",
    "bowker_symmetry_test",
    "check_stratum_gate",
    "clopper_pearson",
    "cluster_ratio_ci",
    "cluster_ratio_test",
    "dawid_skene_em",
    "e_value_without_replacement",
    "finite_population_correction",
    "fpc",
    "hierarchical_gatekeeping",
    "holm",
    "holm_stepdown",
    "horvitz_thompson_stratified_ci",
    "korn_graubard_beta_ci",
    "lan_demets_alpha_star",
    "lan_demets_boundaries",
    "mcnemar_exact",
    "n_binomial_exact",
    "n_estimate",
    "n_mcnemar",
    "n_zero_failure",
    "neyman_optimal_allocation_diagnostics",
    "normal_quantile",
    "obuchowski_cluster_mcnemar",
    "paired_permutation_test",
    "plan",
    "ppi_rectified_ci",
    "rao_wu_rescaled_bootstrap",
    "sequential_p_and_ci",
    "sequential_plan",
    "sequential_type1_and_power",
    "sign_test_less",
    "stratified_cluster_ratio_ci",
    "stratum_cvar",
    "stuart_maxwell_test",
    "two_proportion_exact_fisher",
    "wilcoxon_signed_rank",
    "z",
]


def __getattr__(name: str) -> object:
    """하위 호환 레거시 별칭 `z`를 PEP 562 지연 조회로 제공한다."""
    if name == "z":
        return normal_quantile
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
