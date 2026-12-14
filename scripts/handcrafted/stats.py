# ---
# title: handcrafted.stats
# description: handcrafted.statistics 100% 하위 호환 파사드
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-05'
# updated_date: '2026-12-12'
# ---
# [왜] 1,674줄 모놀리스 stats.py를 handcrafted.statistics/* 7개 모듈로 분해하면서 기존 import 경로를 무중단 보존한다.
#   참고: 마틴 파울러 『리팩터링 2판』(파사드 추출), 마이클 페더스 『레거시코드활용전략』(Seams).
# [동작] handcrafted.statistics의 모든 공개 및 내부 테스트 호환 심볼을 명시적 __all__과 PEP 562 __dir__로 재노출한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py로 검증한다.
# [한계] 신규 코드는 도메인별 하위 모듈 handcrafted.statistics.*를 직접 임포트하는 것을 권장한다.

"""통계 추론 하위 호환 파사드 (구현: `handcrafted.statistics.*`)."""

from __future__ import annotations

from handcrafted.statistics.exact_tests import (  # noqa: F401
    _ND,
    _STANDARD_NORMAL,
    _bisect,
    _chi2_sf,
    _hypergeom_log_pmf,
    _log_pmf,
    _student_t_quantile,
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
from handcrafted.statistics.guards import DEFAULT_ALPHA  # noqa: F401
from handcrafted.statistics.martingale import (  # noqa: F401
    BettingProcessResult,
    _e_value_two_sided_wo_replacement,
    betting_cs_without_replacement,
    e_value_without_replacement,
)
from handcrafted.statistics.paired_tests import (  # noqa: F401
    bowker_symmetry_test,
    obuchowski_cluster_mcnemar,
    paired_permutation_test,
    stuart_maxwell_test,
    wilcoxon_signed_rank,
)
from handcrafted.statistics.sample_size import (  # noqa: F401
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
from handcrafted.statistics.sequential import (  # noqa: F401
    SequentialDesignOptions,
    SequentialPlan,
    _remaining_max_failures,
    lan_demets_alpha_star,
    lan_demets_boundaries,
    sequential_p_and_ci,
    sequential_plan,
    sequential_type1_and_power,
)
from handcrafted.statistics.survey_calibration import (  # noqa: F401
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
    "z",  # noqa: F822 - PEP 562 __getattr__ legacy alias
]


def __getattr__(name: str) -> object:
    """하위 호환 레거시 별칭 `z`를 PEP 562 지연 조회로 제공한다."""
    if name == "z":
        return normal_quantile
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    """PEP 562에 따라 공개 통계 심볼 목록만 정렬해 반환한다(annotations 비노출)."""
    return sorted(__all__)
