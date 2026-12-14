# ---
# title: tests.test_mut_statistics
# description: handcrafted.statistics 8개 통계 추론 모듈(+__init__) 변이 살상 단위 테스트 스위트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 테스트는 handcrafted.statistics 8개 모듈의 경계값 가드(validate_non_negative_int·df 타입·stratum_totals),
#   정확 분포 꼬리확률(chi2_sf·binom_sf·Holm 단조성), 베팅 마팅게일 유한 e-값·비기각 귀무가설, FPC(n-1),
#   Stuart-Maxwell·Bowker·Obuchowski 공분산·대칭표, Lan-DeMets OBF/Pocock·alpha/2, 복합표본(Rao-Wu·Woodruff·PPI++·Dawid-Skene·게이트)에서
#   약한 단언으로 다수 치명 변이가 생존했다.
#   참고: Papadakis et al. (2019) Mutation Testing Advances (DOI:10.1016/bs.adcom.2018.03.015, arXiv:1808.05969),
#   블라디미르 코리코프 『유닛 테스팅 단위 테스트』 Ch.4, ISO/IEC/IEEE 29119-4:2021, ISTQB CTFL v4.0.1 §4.2-4.3.
# [동작] statistics 서브패키지 8개 모듈 및 __init__의 수학적 정의역 가드·정확 수치 불변식·경계 분기·오류 파티션을
#   Python 3.9+ 표준 라이브러리 unittest만으로 빠르고 결정적으로 검증한다.
# [확인] `mut-audit.py --sandbox metapath --min-score 85 --test-cmd "-B -m unittest tests.test_mut_statistics"` 개별 실측:
#   __init__.py 100.00%(2/2), guards.py 96.58%(113/117), distributions.py 98.02%(99/101), exact_tests.py 90.52%(105/116),
#   martingale.py 88.61%(70/79), sample_size.py 91.89%(68/74), paired_tests.py 87.64%(227/259), sequential.py 87.38%(180/206),
#   survey_calibration.py 91.52%(421/460) 전원 통과; unittest 27/27, ruff check, source-header lint --strict 통과.
# [한계] 변이 살상 속도를 위해 순열·부트스트랩·집단순차 설계 테스트는 소형 결정적 시드·라운드 구성을 사용한다.

"""handcrafted.statistics 8개 통계 추론 모듈 변이 살상 단위 테스트."""

from __future__ import annotations

import inspect
import math
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from handcrafted import statistics  # noqa: E402
from handcrafted.statistics import distributions as dist  # noqa: E402
from handcrafted.statistics import exact_tests as et  # noqa: E402
from handcrafted.statistics import guards  # noqa: E402
from handcrafted.statistics import martingale as mg  # noqa: E402
from handcrafted.statistics import paired_tests as pt  # noqa: E402
from handcrafted.statistics import sample_size as ss  # noqa: E402
from handcrafted.statistics import sequential as sq  # noqa: E402
from handcrafted.statistics import survey_calibration as sc  # noqa: E402


class StatisticsInitMutationTests(unittest.TestCase):
    """handcrafted.statistics.__init__ PEP 562 재노출 변이 살상 테스트."""

    def test_lazy_alias_and_exports(self) -> None:
        self.assertIs(statistics.z, et.normal_quantile)
        self.assertEqual(statistics.DEFAULT_ALPHA, 0.0005)
        self.assertIn("z", statistics.__all__)
        self.assertIn("rao_wu_rescaled_bootstrap", statistics.__all__)
        with self.assertRaises(AttributeError):
            _ = statistics.nonexistent_stat_symbol


class GuardsMutationTests(unittest.TestCase):
    """handcrafted.statistics.guards 모든 정의역 가드 변이 살상 테스트."""

    def test_alpha_and_probability_guards(self) -> None:
        self.assertEqual(guards.DEFAULT_ALPHA, 0.0005)
        self.assertEqual(guards.validate_alpha(0.05), 0.05)
        self.assertIsInstance(guards.validate_alpha(0.5), float)
        for bad in (True, False, "0.05", None, math.nan, math.inf, -math.inf, 0, 0.0, -0.01, 1, 1.0, 1.01):
            with self.assertRaises(ValueError, msg=f"alpha={bad!r}"):
                guards.validate_alpha(bad, name="a")  # type: ignore[arg-type]

        self.assertEqual(guards.validate_open_probability(0.25), 0.25)
        for bad in (0.0, 1.0, True, math.nan, -0.1, 1.1):
            with self.assertRaises(ValueError):
                guards.validate_open_probability(bad)  # type: ignore[arg-type]

        self.assertEqual(guards.validate_closed_probability(0), 0.0)
        self.assertEqual(guards.validate_closed_probability(1), 1.0)
        self.assertIsInstance(guards.validate_closed_probability(0), float)
        self.assertEqual(guards.validate_closed_probability(0.4), 0.4)
        for bad in (True, False, "0.5", None, math.nan, math.inf, -math.inf, -1e-9, 1.0 + 1e-9):
            with self.assertRaises(ValueError, msg=f"closed_p={bad!r}"):
                guards.validate_closed_probability(bad)  # type: ignore[arg-type]

    def test_scalar_and_sequence_float_guards(self) -> None:
        self.assertEqual(guards.validate_positive(1, name="x"), 1.0)
        self.assertEqual(guards.validate_positive(1e-9, name="x"), 1e-9)
        for bad in (True, False, "1", None, math.nan, math.inf, -math.inf, 0, 0.0, -0.5):
            with self.assertRaises(ValueError):
                guards.validate_positive(bad, name="x")  # type: ignore[arg-type]

        self.assertEqual(guards.validate_finite_float(-3, name="f"), -3.0)
        self.assertEqual(guards.validate_finite_float(0, name="f"), 0.0)
        for bad in (True, False, "0", None, math.nan, math.inf, -math.inf):
            with self.assertRaises(ValueError):
                guards.validate_finite_float(bad, name="f")  # type: ignore[arg-type]

        self.assertEqual(guards.validate_non_negative_float(0, name="nn"), 0.0)
        self.assertEqual(guards.validate_non_negative_float(2.5, name="nn"), 2.5)
        for bad in (-1e-9, -2, True, math.nan, math.inf, "0"):
            with self.assertRaises(ValueError):
                guards.validate_non_negative_float(bad, name="nn")  # type: ignore[arg-type]

        self.assertEqual(guards.validate_unit_interval_open_left(1, name="u"), 1.0)
        self.assertEqual(guards.validate_unit_interval_open_left(1e-6, name="u"), 1e-6)
        for bad in (0, 0.0, -0.1, 1.0001, True, math.nan, math.inf):
            with self.assertRaises(ValueError):
                guards.validate_unit_interval_open_left(bad, name="u")  # type: ignore[arg-type]

        self.assertEqual(guards.validate_finite_sequence((0, -1.5, 2), name="s"), [0.0, -1.5, 2.0])
        self.assertEqual(guards.validate_finite_sequence([], name="s"), [])
        for bad_seq in ([math.nan], [math.inf], [True], ["1"]):
            with self.assertRaises(ValueError):
                guards.validate_finite_sequence(bad_seq, name="s")  # type: ignore[arg-type]

    def test_int_binomial_and_cluster_guards(self) -> None:
        self.assertEqual(guards.validate_non_negative_int(0, name="k"), 0)
        self.assertEqual(guards.validate_non_negative_int(9, name="k"), 9)
        for bad in (-1, -100, True, False, 0.0, 1.5, "0", None):
            with self.assertRaises(ValueError, msg=f"nn_int={bad!r}"):
                guards.validate_non_negative_int(bad, name="k")  # type: ignore[arg-type]

        self.assertEqual(guards.validate_binomial_counts(0, 0), (0, 0))
        self.assertEqual(guards.validate_binomial_counts(0, 5), (0, 5))
        self.assertEqual(guards.validate_binomial_counts(5, 5), (5, 5))
        for k_val, n_val in ((True, 1), (0, True), (False, 1), (0, False), (0, -1), (-1, 5), (6, 5)):
            with self.assertRaises(ValueError):
                guards.validate_binomial_counts(k_val, n_val)  # type: ignore[arg-type]

        self.assertEqual(guards.validate_cluster_counts([], []), ([], []))
        self.assertEqual(guards.validate_cluster_counts([0, 3, 2], [0, 3, 5]), ([0, 3, 2], [0, 3, 5]))
        bad_clusters = (
            ([1], [1, 2]),
            ([True], [1]),
            ([0], [True]),
            ([1.0], [2]),
            ([1], [2.0]),
            ([0], [-1]),
            ([-1], [2]),
            ([3], [2]),
        )
        for passed, total in bad_clusters:
            with self.assertRaises(ValueError):
                guards.validate_cluster_counts(passed, total)  # type: ignore[arg-type]

    def test_positive_int_population_matrix_and_ns_guards(self) -> None:
        self.assertEqual(guards.validate_positive_int(1), 1)
        self.assertEqual(guards.validate_positive_int(5, min_required=5), 5)
        for bad in (True, False, 1.0, "1", 0, -2):
            with self.assertRaises(ValueError):
                guards.validate_positive_int(bad)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            guards.validate_positive_int(4, min_required=5)
        with self.assertRaises(ValueError):
            guards.validate_positive_int(0, min_required=0)

        self.assertIsNone(guards.validate_population(None, min_required=5))
        self.assertEqual(guards.validate_population(1), 1)
        self.assertEqual(guards.validate_population(5, min_required=5), 5)
        with self.assertRaises(ValueError):
            guards.validate_population(4, min_required=5)
        with self.assertRaises(ValueError):
            guards.validate_population(0)

        self.assertEqual(guards.validate_square_matrix([[0, 1], [2, 0]]), 2)
        self.assertEqual(guards.validate_square_matrix([[1, 0, 0], [0, 1, 0], [0, 0, 1]], min_dim=3), 3)
        with self.assertRaises(ValueError):
            guards.validate_square_matrix([[1]])
        bad_mats = (
            ([], 2),
            ([[1, 2], [3, 4]], 3),
            ([[1, 2, 3], [4, 5]], 2),
            ([[True, 0], [0, 1]], 2),
            ([[1.0, 0], [0, 1]], 2),
            ([[0, -1], [0, 1]], 2),
        )
        for mat, min_d in bad_mats:
            with self.assertRaises(ValueError):
                guards.validate_square_matrix(mat, min_dim=min_d)  # type: ignore[arg-type]

        self.assertEqual(guards.validate_increasing_sample_sizes([1]), [1])
        self.assertEqual(guards.validate_increasing_sample_sizes([10, 20, 35]), [10, 20, 35])
        for bad_ns in ([], [0, 5], [-1, 5], [5, 5], [10, 5]):
            with self.assertRaises(ValueError):
                guards.validate_increasing_sample_sizes(bad_ns)


class DistributionsMutationTests(unittest.TestCase):
    """handcrafted.statistics.distributions 수학 원시 함수 변이 살상 테스트."""

    def test_normal_quantile_and_chi2_sf(self) -> None:
        self.assertAlmostEqual(dist.normal_quantile(0.5), 0.0, places=12)
        self.assertAlmostEqual(dist.normal_quantile(0.975), 1.959963984540054, places=12)
        self.assertAlmostEqual(dist.normal_quantile(0.025), -1.959963984540054, places=12)
        self.assertAlmostEqual(dist.normal_quantile(0.0), dist.STANDARD_NORMAL.inv_cdf(1e-15), places=10)
        self.assertAlmostEqual(dist.normal_quantile(1.0), dist.STANDARD_NORMAL.inv_cdf(1.0 - 1e-15), places=10)
        for bad_p in (-0.01, 1.01, math.nan, True):
            with self.assertRaises(ValueError):
                dist.normal_quantile(bad_p)  # type: ignore[arg-type]

        for bad_stat in (math.nan, math.inf, True):
            with self.assertRaises(ValueError):
                dist.chi2_sf(bad_stat, 1)  # type: ignore[arg-type]
        for bad_df in (True, False, 1.0, 2.5, "2"):
            with self.assertRaises(ValueError):
                dist.chi2_sf(3.84, bad_df)  # type: ignore[arg-type]

        self.assertEqual(dist.chi2_sf(0.0, 2), 1.0)
        self.assertEqual(dist.chi2_sf(-1.5, 2), 1.0)
        self.assertEqual(dist.chi2_sf(3.84, 0), 1.0)
        self.assertEqual(dist.chi2_sf(3.84, -3), 1.0)

        self.assertAlmostEqual(dist.chi2_sf(1.0, 1), 2.0 * (1.0 - dist.STANDARD_NORMAL.cdf(1.0)), places=12)
        self.assertAlmostEqual(dist.chi2_sf(3.841458820694124, 1), 0.05, places=10)
        self.assertAlmostEqual(dist.chi2_sf(2.0, 2), math.exp(-1.0), places=12)
        self.assertAlmostEqual(dist.chi2_sf(4.0, 2), math.exp(-2.0), places=12)
        self.assertAlmostEqual(dist.chi2_sf(7.8147, 3), 0.04912184874943648, places=10)
        self.assertAlmostEqual(dist.chi2_sf(11.0705, 5), 0.04949185949971313, places=10)
        self.assertAlmostEqual(dist.chi2_sf(0.5, 5), 0.9901206590441844, places=10)
        self.assertEqual(dist.chi2_sf(500.0, 3), 0.0)

    def test_student_t_quantile(self) -> None:
        for bad_q in (-0.1, 1.1, math.nan, True):
            with self.assertRaises(ValueError):
                dist.student_t_quantile(bad_q, 5.0)  # type: ignore[arg-type]
        for bad_df in (True, False, "5", math.nan):
            with self.assertRaises(ValueError):
                dist.student_t_quantile(0.95, bad_df)  # type: ignore[arg-type]

        self.assertAlmostEqual(dist.student_t_quantile(0.975, 0), dist.normal_quantile(0.975), places=12)
        self.assertAlmostEqual(dist.student_t_quantile(0.975, -5.0), dist.normal_quantile(0.975), places=12)
        self.assertAlmostEqual(dist.student_t_quantile(0.975, math.inf), dist.normal_quantile(0.975), places=12)
        self.assertAlmostEqual(dist.student_t_quantile(0.0, math.inf), dist.normal_quantile(1e-12), places=10)
        self.assertAlmostEqual(dist.student_t_quantile(1.0, math.inf), dist.normal_quantile(1.0 - 1e-12), places=10)

        self.assertAlmostEqual(dist.student_t_quantile(0.75, 1.0), 1.0, places=12)
        self.assertAlmostEqual(dist.student_t_quantile(0.75, 0.5), 1.0, places=12)
        self.assertAlmostEqual(dist.student_t_quantile(0.9, 1.0), math.tan(math.pi * 0.4), places=12)
        self.assertTrue(math.isfinite(dist.student_t_quantile(0.0, 1.0)))
        self.assertTrue(math.isfinite(dist.student_t_quantile(1.0, 1.0)))
        self.assertAlmostEqual(dist.student_t_quantile(0.95, 2.0), 0.9 / math.sqrt(0.095), places=12)
        self.assertAlmostEqual(dist.student_t_quantile(0.5, 2.0), 0.0, places=12)
        self.assertTrue(math.isfinite(dist.student_t_quantile(0.0, 2.0)))

        self.assertAlmostEqual(dist.student_t_quantile(0.975, 3.0), 3.1589931178516673, places=10)
        self.assertAlmostEqual(dist.student_t_quantile(0.975, 10.0), 2.2279719434068133, places=10)
        self.assertGreater(dist.student_t_quantile(0.999, 4.0), dist.student_t_quantile(0.999, 10.0))

    def test_log_pmfs_and_bisect_monotone(self) -> None:
        self.assertEqual(dist.binom_log_pmf(0, 5, 0.0), 0.0)
        self.assertEqual(dist.binom_log_pmf(1, 5, 0.0), -math.inf)
        self.assertEqual(dist.binom_log_pmf(5, 5, 1.0), 0.0)
        self.assertEqual(dist.binom_log_pmf(4, 5, 1.0), -math.inf)
        self.assertAlmostEqual(math.exp(dist.binom_log_pmf(2, 5, 0.3)), 0.3087, places=12)

        self.assertEqual(dist.hypergeom_log_pmf(2, 4, 4, 5), -math.inf)
        self.assertEqual(dist.hypergeom_log_pmf(-1, 2, 2, 5), -math.inf)
        self.assertEqual(dist.hypergeom_log_pmf(3, 2, 4, 6), -math.inf)
        self.assertEqual(dist.hypergeom_log_pmf(3, 4, 2, 6), -math.inf)
        self.assertAlmostEqual(math.exp(dist.hypergeom_log_pmf(2, 3, 4, 10)), 0.3, places=12)

        self.assertAlmostEqual(dist.bisect_monotone(lambda x: x >= 0.3, 0.0, 1.0), 0.3, places=12)
        self.assertEqual(dist.bisect_monotone(lambda x: x >= 0.75, 0.0, 1.0, iters=1), 0.75)
        self.assertEqual(dist.bisect_monotone(lambda x: x >= 0.25, 0.0, 1.0, iters=1), 0.25)


class ExactTestsMutationTests(unittest.TestCase):
    """handcrafted.statistics.exact_tests 변이 살상 테스트."""

    def test_lazy_alias_binom_sf_cdf_and_test_greater(self) -> None:
        self.assertIs(et.z, et.normal_quantile)
        with self.assertRaises(AttributeError):
            _ = et.missing_attr

        with self.assertRaises(ValueError):
            et.binom_sf(1, -1, 0.5)
        with self.assertRaises(ValueError):
            et.binom_sf(1, 5, 1.2)
        with self.assertRaises(ValueError):
            et.binom_cdf(1, -1, 0.5)
        with self.assertRaises(ValueError):
            et.binom_cdf(1, 5, -0.1)

        # trials==0 및 binom_sf(n, n, p) == p**n (L61, L65, L76 살상)
        self.assertEqual(et.binom_sf(0, 0, 0.5), 1.0)
        self.assertEqual(et.binom_sf(0, 5, 0.3), 1.0)
        self.assertEqual(et.binom_sf(-1, 5, 0.3), 1.0)
        self.assertAlmostEqual(et.binom_sf(5, 5, 0.3), 0.3**5, places=12)
        self.assertEqual(et.binom_sf(6, 5, 0.3), 0.0)
        self.assertAlmostEqual(et.binom_sf(2, 4, 0.5), 11.0 / 16.0, places=12)
        self.assertEqual(et.binom_sf(1, 5, 0.0), 0.0)
        self.assertEqual(et.binom_sf(5, 5, 1.0), 1.0)

        self.assertEqual(et.binom_cdf(0, 0, 0.5), 1.0)
        self.assertEqual(et.binom_cdf(-1, 5, 0.3), 0.0)
        self.assertAlmostEqual(et.binom_cdf(0, 5, 0.3), 0.7**5, places=12)
        self.assertAlmostEqual(et.binom_cdf(4, 5, 0.3), 1.0 - 0.3**5, places=12)
        self.assertEqual(et.binom_cdf(5, 5, 0.3), 1.0)
        self.assertEqual(et.binom_cdf(6, 5, 0.3), 1.0)
        self.assertAlmostEqual(et.binom_cdf(2, 4, 0.5), 11.0 / 16.0, places=12)

        self.assertAlmostEqual(et.binom_test_greater(4, 5, 0.5), 6.0 / 32.0, places=12)
        with self.assertRaises(ValueError):
            et.binom_test_greater(-1, 5, 0.5)

    def test_clopper_pearson_mcnemar_sign_and_fisher(self) -> None:
        for bad_k, bad_n, bad_a in ((-1, 10, 0.05), (11, 10, 0.05), (5, 10, 0.0), (5, 10, 1.0)):
            with self.assertRaises(ValueError):
                et.clopper_pearson(bad_k, bad_n, bad_a)
        self.assertEqual(et.clopper_pearson(0, 0, 0.05), (0.0, 1.0))
        lo1, hi1 = et.clopper_pearson(1, 1, 0.05)
        self.assertAlmostEqual(lo1, 0.025, places=10)
        self.assertEqual(hi1, 1.0)

        lo0, hi0 = et.clopper_pearson(0, 10, 0.05)
        self.assertEqual(lo0, 0.0)
        self.assertAlmostEqual(hi0, 1.0 - 0.025 ** (1.0 / 10.0), places=10)
        lo7, hi7 = et.clopper_pearson(7, 10, 0.05)
        self.assertAlmostEqual(et.binom_sf(7, 10, lo7), 0.025, places=10)
        self.assertAlmostEqual(et.binom_cdf(7, 10, hi7), 0.025, places=10)
        lo_strict, hi_strict = et.clopper_pearson(7, 10)
        self.assertLess(lo_strict, lo7)
        self.assertGreater(hi_strict, hi7)

        for b_bad, c_bad in ((True, 1), (1, True), (-1, 2), (2, -1)):
            with self.assertRaises(ValueError):
                et.mcnemar_exact(b_bad, c_bad)  # type: ignore[arg-type]
        self.assertEqual(et.mcnemar_exact(0, 0), 1.0)
        self.assertEqual(et.mcnemar_exact(1, 0), 0.5)
        self.assertAlmostEqual(et.mcnemar_exact(8, 2), 56.0 / 1024.0, places=12)
        self.assertEqual(et.mcnemar_exact(0, 5), 1.0)

        with self.assertRaises(ValueError):
            et.sign_test_less([math.nan])
        self.assertEqual(et.sign_test_less([]), 1.0)
        self.assertEqual(et.sign_test_less([0.0, 0.0]), 1.0)
        self.assertAlmostEqual(et.sign_test_less([-1.0, -2.0, -3.0, 0.0, 1.0]), 5.0 / 16.0, places=12)

    def test_fisher_and_holm_stepdown_monotonicity(self) -> None:
        with self.assertRaises(ValueError):
            et.two_proportion_exact_fisher(1, 5, 1, 5, alpha=0.0)
        with self.assertRaises(ValueError):
            et.two_proportion_exact_fisher(6, 5, 1, 5)
        zero_res = {"p1": 0.0, "p2": 0.0, "diff": 0.0, "diff_ci": (0.0, 0.0), "p_value": 1.0}
        self.assertEqual(et.two_proportion_exact_fisher(0, 0, 2, 5), zero_res)
        self.assertEqual(et.two_proportion_exact_fisher(2, 5, 0, 0), zero_res)
        self.assertEqual(
            et.two_proportion_exact_fisher(5, 7, 1, 7, alpha=0.05),
            {"p1": 0.7143, "p2": 0.1429, "diff": 0.5714, "diff_ci": (0.1481, 0.9947), "p_value": 0.102564},
        )
        self.assertEqual(et.two_proportion_exact_fisher(4, 4, 0, 4, alpha=0.05)["diff_ci"], (1.0, 1.0))
        self.assertEqual(et.two_proportion_exact_fisher(0, 4, 4, 4, alpha=0.05)["diff_ci"], (-1.0, -1.0))
        self.assertEqual(et.two_proportion_exact_fisher(5, 10, 5, 10)["p_value"], 1.0)

        for bad_map, bad_a in (({"a": math.nan}, 0.05), ({"a": -0.1}, 0.05), ({"a": 1.1}, 0.05), ({"a": 0.01}, 0.0)):
            with self.assertRaises(ValueError):
                et.holm(bad_map, alpha=bad_a)
            with self.assertRaises(ValueError):
                et.holm_stepdown(bad_map, alpha=bad_a)

        self.assertEqual(et.holm({}, alpha=0.05), {})
        self.assertEqual(et.holm_stepdown({}, alpha=0.05), {})

        # 선행 기각 후 p=1.0 비기각 및 Step-Down 단조성 (L191, L207 and->or, L209-210 round 살상)
        self.assertEqual(et.holm({"h1": 0.001, "h2": 1.0}, alpha=0.05), {"h1": True, "h2": False})
        sd_pair = et.holm_stepdown({"h1": 0.001, "h2": 1.0}, alpha=0.05)
        self.assertEqual(sd_pair["h1"], {"raw_p": 0.001, "adj_p": 0.002, "rejected": True})
        self.assertEqual(sd_pair["h2"], {"raw_p": 1.0, "adj_p": 1.0, "rejected": False})

        pvals = {"h2": 0.04, "h1": 0.01, "h3": 0.03}
        self.assertEqual(et.holm(pvals, alpha=0.05), {"h1": True, "h3": False, "h2": False})
        sd = et.holm_stepdown(pvals, alpha=0.05)
        self.assertEqual(sd["h1"], {"raw_p": 0.01, "adj_p": 0.03, "rejected": True})
        self.assertEqual(sd["h3"], {"raw_p": 0.03, "adj_p": 0.06, "rejected": False})
        self.assertEqual(sd["h2"], {"raw_p": 0.04, "adj_p": 0.06, "rejected": False})

        self.assertEqual(et.holm({"a": 0.025, "b": 0.6}, alpha=0.05), {"a": True, "b": False})
        self.assertTrue(et.holm_stepdown({"a": 0.025, "b": 0.6}, alpha=0.05)["a"]["rejected"])
        sd_nt = et.holm_stepdown({"a": 1.0 / 700.0, "b": 1.0 / 300.0}, alpha=0.05)
        self.assertEqual(sd_nt["a"], {"raw_p": 0.001429, "adj_p": 0.002857, "rejected": True})
        self.assertEqual(sd_nt["b"], {"raw_p": 0.003333, "adj_p": 0.003333, "rejected": True})
        self.assertEqual(et.holm_stepdown({"a": 0.6, "b": 0.7}, alpha=0.05)["a"]["adj_p"], 1.0)


class MartingaleMutationTests(unittest.TestCase):
    """handcrafted.statistics.martingale 변이 살상 테스트."""

    def test_e_value_guards_boundaries_and_step_mechanics(self) -> None:
        for bad_p0, bad_pop in ((-0.1, 10), (1.1, 10), (math.nan, 10), (0.5, 0), (0.5, 2), (0.5, True)):
            with self.assertRaises(ValueError):
                mg.e_value_without_replacement([1, 0, 1], bad_p0, population=bad_pop)  # type: ignore[arg-type]

        # 기본 population=7344, population=1, 빈 시퀀스 및 p0=1.0/0.0 (L86-95, L110 살상)
        self.assertAlmostEqual(mg.e_value_without_replacement([1, 0, 1], 0.5), 0.9000690658236769, places=12)
        self.assertAlmostEqual(mg._e_value_two_sided_wo_replacement([1, 0, 1], 0.5), 0.8875345329118385, places=12)
        self.assertEqual(mg.e_value_without_replacement([], 0.0, population=1), 1.0)
        self.assertEqual(mg.e_value_without_replacement([], 1.0, population=10), 1.0)
        self.assertEqual(mg.e_value_without_replacement([1, 1], 1.0, population=10), 0.0)
        self.assertEqual(mg.e_value_without_replacement([0, 0], 0.0, population=10), 1.0)
        self.assertEqual(mg.e_value_without_replacement([0, 1], 0.0, population=10), math.inf)

        # cond_mean >= 1.0 / <= 0.0 중도 도달 및 multiplier <= 1e-15 가드 (L66-77 살상)
        self.assertEqual(mg.e_value_without_replacement([0, 0, 1], 0.75, population=4), 0.0)
        self.assertAlmostEqual(mg.e_value_without_replacement([0, 1, 1], 0.75, population=4), 0.8125, places=12)
        self.assertEqual(mg.e_value_without_replacement([1, 1], 0.25, population=4), math.inf)
        self.assertAlmostEqual(mg.e_value_without_replacement([1, 0], 0.25, population=4), 1.1875, places=12)
        st_zero = mg._BettingAccumulator()
        self.assertEqual(
            mg._step_betting_wealth(st_zero, step_index=0, outcome_value=0.5 - 4.0 * (1.0 - 1e-15), cond_mean=0.5),
            0.0,
        )

        # 단계별 수식·음수 잔차 클램핑·0.85/cond_mean 상한·양측 대칭
        self.assertAlmostEqual(mg.e_value_without_replacement([0, 0], 0.5, population=20), 0.875, places=12)
        mu1 = 9.0 / 19.0
        bet1 = 0.5 / (0.2501 + 1.0)
        self.assertAlmostEqual(mg.e_value_without_replacement([1, 1], 0.5, population=20), 1.125 * (1.0 + bet1 * (1.0 - mu1)), places=12)
        e_capped = mg.e_value_without_replacement([1] * 40, 0.95, population=500)
        self.assertTrue(math.isfinite(e_capped) and 4.0 < e_capped < 10.0)
        e_up = mg.e_value_without_replacement([1, 1, 0, 1], 0.5, population=20)
        e_lo = mg.e_value_without_replacement([0, 0, 1, 0], 0.5, population=20)
        self.assertAlmostEqual(mg._e_value_two_sided_wo_replacement([1, 1, 0, 1], 0.5, population=20), 0.5 * (e_up + e_lo), places=12)

    def test_betting_cs_without_replacement_and_null_non_rejection(self) -> None:
        for bad_a, bad_p0, bad_pop in ((0.0, 0.5, 10), (1.0, 0.5, 10), (0.05, -0.1, 10), (0.05, 0.5, 1)):
            with self.assertRaises(ValueError):
                mg.betting_cs_without_replacement([1, 0], p0=bad_p0, population=bad_pop, alpha=bad_a)

        def_empty = mg.betting_cs_without_replacement([], p0=0.5)
        self.assertEqual(def_empty, mg.BettingProcessResult(0, 7344, 0.0, 1.0, 1.0, 0.0, 1.0))
        self.assertEqual(mg.betting_cs_without_replacement([], p0=0.5, population=1).population, 1)
        self.assertEqual(def_empty.n, 0)
        with self.assertRaises(AttributeError):
            _ = def_empty.no_such_field

        # 비기각 귀무가설 & 비종결 소수 mean_obs(5/7=0.7143) & iters=45 계약 검증
        null_res = mg.betting_cs_without_replacement([1, 0] * 5, p0=0.5, population=50, alpha=0.05)
        self.assertTrue(math.isfinite(null_res.e_value_at_p0))
        self.assertEqual(null_res, mg.BettingProcessResult(10, 50, 0.5, 0.5823, 1.0, 0.08, 0.92))
        self.assertEqual(null_res.n, 10)

        frac_res = mg.betting_cs_without_replacement([1, 1, 1, 1, 1, 0, 0], p0=0.5, population=20, alpha=0.05)
        self.assertEqual(frac_res.mean_obs, 0.7143)
        self.assertEqual(frac_res.e_value_at_p0, 1.9599)
        self.assertEqual(frac_res.always_valid_p_value, 0.510219)

        alt_res = mg.betting_cs_without_replacement([1] * 8 + [0] * 2, p0=0.5, population=30, alpha=0.05)
        self.assertEqual(alt_res, mg.BettingProcessResult(10, 30, 0.8, 8.2447, 0.121291, 0.3123, 0.9667))

        self.assertEqual(mg.betting_cs_without_replacement([0] * 8, p0=0.5, population=30, alpha=0.05).cs_lower, 0.0)
        self.assertEqual(mg.betting_cs_without_replacement([0] * 8, p0=0.5, population=30, alpha=0.05).cs_upper, 0.6437)
        self.assertEqual(mg.betting_cs_without_replacement([1] * 8, p0=0.5, population=30, alpha=0.05).cs_lower, 0.3563)
        self.assertEqual(mg.betting_cs_without_replacement([1] * 8, p0=0.5, population=30, alpha=0.05).cs_upper, 1.0)

        with patch("handcrafted.statistics.martingale.bisect_monotone", wraps=dist.bisect_monotone) as spy_bisect:
            mg.betting_cs_without_replacement([1, 0, 1], p0=0.5, population=10, alpha=0.05)
        self.assertEqual([call.kwargs.get("iters") for call in spy_bisect.call_args_list], [45, 45])


class SampleSizeMutationTests(unittest.TestCase):
    """handcrafted.statistics.sample_size 변이 살상 테스트."""

    def test_fpc_n_estimate_and_n_zero_failure(self) -> None:
        self.assertIs(ss.fpc, ss.finite_population_correction)
        for bad_n, bad_pop in ((0, 100), (-5, 100), (math.nan, 100), (10, 0), (10, -5), (10, True), (10, 5.5)):
            with self.assertRaises(ValueError):
                ss.finite_population_correction(bad_n, bad_pop)  # type: ignore[arg-type]

        self.assertEqual(ss.finite_population_correction(25.0, None), 25.0)
        self.assertAlmostEqual(ss.finite_population_correction(10.0, 100), 10.0 / 1.09, places=12)
        self.assertAlmostEqual(ss.finite_population_correction(1.0, 1), 1.0, places=12)
        self.assertAlmostEqual(ss.finite_population_correction(1.0, 10), 1.0, places=12)

        for bad_m, bad_a, bad_p in ((0.0, 0.05, 0.5), (-0.1, 0.05, 0.5), (0.05, 0.0, 0.5), (0.05, 0.05, 0.0), (0.05, 0.05, 1.0)):
            with self.assertRaises(ValueError):
                ss.n_estimate(bad_m, alpha=bad_a, probability=bad_p)
        self.assertEqual(ss.n_estimate(0.05, alpha=0.05, probability=0.5), 385)
        self.assertEqual(ss.n_estimate(0.05, alpha=0.05, probability=0.2), 246)
        self.assertEqual(ss.n_estimate(0.05, alpha=0.05, probability=0.5, population=500), 218)

        for bad_pmax, bad_a in ((0.0, 0.05), (1.0, 0.05), (0.05, 0.0), (0.05, 1.0)):
            with self.assertRaises(ValueError):
                ss.n_zero_failure(bad_pmax, alpha=bad_a)
        self.assertEqual(ss.n_zero_failure(0.05, alpha=0.05), 59)
        self.assertEqual(ss.n_zero_failure(0.10, alpha=0.01), 44)

    def test_n_binomial_exact_n_mcnemar_and_plan(self) -> None:
        for bad_args in ((0.0, 0.8, 0.05, 0.8), (0.5, 1.0, 0.05, 0.8), (0.8, 0.8, 0.05, 0.8), (0.8, 0.7, 0.05, 0.8), (0.5, 0.8, 0.0, 0.8), (0.5, 0.8, 0.05, 0.0)):
            with self.assertRaises(ValueError):
                ss.n_binomial_exact(*bad_args)
        # 정확 경계 n=1, k=1, binom_sf==alpha, binom_sf==power, n_max==1 및 n_max=12 실패
        self.assertEqual(ss.n_binomial_exact(0.0625, 0.75, alpha=0.0625, power=0.75, n_max=1), (1, 1))
        with self.assertRaises(ValueError):
            ss.n_binomial_exact(0.5, 0.85, alpha=0.05, power=0.80, n_max=12)
        exact_n, exact_k = ss.n_binomial_exact(0.5, 0.85, alpha=0.05, power=0.80)
        self.assertEqual((exact_n, exact_k), (13, 10))

        for bad_m in ((-0.1, 0.2), (0.6, 0.5), (0.1, 0.1), (1e-12, 0.0)):
            with self.assertRaises(ValueError):
                ss.n_mcnemar(bad_m[0], bad_m[1], alpha=0.05, power=0.80)
        with self.assertRaises(ValueError):
            ss.n_mcnemar(0.3, 0.05, alpha=0.0, power=0.80)
        with self.assertRaises(ValueError):
            ss.n_mcnemar(0.3, 0.05, alpha=0.05, power=1.0)
        self.assertEqual(ss.n_mcnemar(0.30, 0.05, alpha=0.05, power=0.80), 33)
        self.assertEqual(ss.n_mcnemar(0.80, 0.20, alpha=0.05, power=0.80), 15)
        self.assertEqual(ss.n_mcnemar(0.50, 0.00, alpha=0.05, power=0.80), 11)

        with self.assertRaises(TypeError):
            ss.plan(500, unknown_kw=1)
        for bad_ec in (0, -1, True, 2.5):
            with self.assertRaises(ValueError):
                ss.plan(500, p0=0.5, p1=0.85, alpha=0.05, power=0.80, element_classes=bad_ec)

        cfg = ss.SizePlanConfig(
            alpha=0.05, margin=0.10, p_max=0.10, p0=0.5, p1=0.85,
            p10=0.30, p01=0.05, power=0.80, element_classes=4, element_pmax=0.15,
        )
        sp = ss.plan(500, config=cfg, margin=0.05)
        self.assertEqual((sp.population, sp.alpha, sp.estimate_margin, sp.estimate_n), (500, 0.05, 0.05, 218))
        self.assertEqual((sp.exact_n, sp.exact_k, sp.mcnemar_n), (13, 10, 33))
        self.assertEqual(sp.element_n, ss.n_zero_failure(0.15, 0.05 / 4))
        self.assertEqual(sp.hypothesis_n, max(sp.zero_failure_n, sp.exact_n, sp.mcnemar_n))

        sp_ec1 = ss.plan(500, alpha=0.05, p0=0.5, p1=0.85, power=0.80, element_classes=1)
        self.assertEqual(sp_ec1.element_classes, 1)
        self.assertEqual(sp_ec1.estimate_margin, 0.05)


class PairedTestsMutationTests(unittest.TestCase):
    """handcrafted.statistics.paired_tests 변이 살상 테스트."""

    def test_wilcoxon_exact_ties_and_large_n(self) -> None:
        with self.assertRaises(ValueError):
            pt.wilcoxon_signed_rank([-1.0], alternative="bad")
        with self.assertRaises(ValueError):
            pt.wilcoxon_signed_rank([math.nan])

        zero_out = {"w_plus": 0.0, "w_minus": 0.0, "n_nonzero": 0.0, "p_value": 1.0}
        self.assertEqual(pt.wilcoxon_signed_rank([]), zero_out)
        self.assertEqual(pt.wilcoxon_signed_rank([0.0, 1e-12]), zero_out)
        self.assertEqual(pt.wilcoxon_signed_rank([-1.0]), {"w_plus": 0.0, "w_minus": 1.0, "n_nonzero": 1.0, "p_value": 0.5})

        # 무동점 정확 DP + 소수부 (-0.5, +0.25) 및 1e-12 필터링 (L87, L89, L92-93 살상)
        diffs = [-0.5, 0.25, -2.0, -3.0, -5.0, 1e-12]
        self.assertEqual(pt.wilcoxon_signed_rank(diffs, alternative="less"), {"w_plus": 1.0, "w_minus": 14.0, "n_nonzero": 5.0, "p_value": round(2.0 / 32.0, 6)})
        self.assertEqual(pt.wilcoxon_signed_rank(diffs, alternative="greater"), {"w_plus": 1.0, "w_minus": 14.0, "n_nonzero": 5.0, "p_value": round(31.0 / 32.0, 6)})
        self.assertEqual(pt.wilcoxon_signed_rank(diffs, alternative="two-sided"), {"w_plus": 1.0, "w_minus": 14.0, "n_nonzero": 5.0, "p_value": round(4.0 / 32.0, 6)})
        self.assertEqual(pt.wilcoxon_signed_rank([-1.0, 2.0, 3.0, -4.0], alternative="two-sided")["p_value"], 1.0)

        # 동점 정규근사 3개 대립가설
        tied = [-1.0, -1.0, -1.0, 2.0, -2.0, -3.0]
        tie_corr = (3 * 8 + 2 * 3) / 48.0
        se_t = math.sqrt(6 * 7 * 13 / 24.0 - tie_corr)
        exp_w = 6 * 7 / 4.0
        self.assertEqual(pt.wilcoxon_signed_rank(tied, alternative="less"), {"w_plus": 4.5, "w_minus": 16.5, "n_nonzero": 6.0, "p_value": round(dist.STANDARD_NORMAL.cdf((4.5 + 0.5 - exp_w) / se_t), 6)})
        self.assertEqual(pt.wilcoxon_signed_rank(tied, alternative="greater")["p_value"], round(1.0 - dist.STANDARD_NORMAL.cdf((4.5 - 0.5 - exp_w) / se_t), 6))
        self.assertEqual(pt.wilcoxon_signed_rank(tied, alternative="two-sided")["p_value"], round(2.0 * (1.0 - dist.STANDARD_NORMAL.cdf((abs(4.5 - exp_w) - 0.5) / se_t)), 6))

        # m==50 정확 DP vs m==51 정규근사 경계 (L96 살상)
        d50 = [-(i + 1) * 0.1 if i < 34 else (i + 1) * 0.1 for i in range(50)]
        d51 = [-(i + 1) * 0.1 if i < 34 else (i + 1) * 0.1 for i in range(51)]
        self.assertEqual(pt.wilcoxon_signed_rank(d50, alternative="less")["p_value"], 0.659678)
        self.assertEqual(pt.wilcoxon_signed_rank(d51, alternative="less")["p_value"], 0.73959)
        self.assertEqual(pt.wilcoxon_signed_rank([-1.0, 1.0, -1.0, 1.0], alternative="two-sided")["p_value"], 1.0)

    def test_paired_permutation_exact_and_monte_carlo(self) -> None:
        sig = inspect.signature(pt.paired_permutation_test)
        self.assertEqual(sig.parameters["n_perms"].default, 10000)
        self.assertEqual(sig.parameters["seed"].default, 0)

        with self.assertRaises(ValueError):
            pt.paired_permutation_test([-1.0], alternative="bad")
        for bad_np in (0, -5, True, 1.5):
            with self.assertRaises(ValueError):
                pt.paired_permutation_test([-1.0], n_perms=bad_np)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            pt.paired_permutation_test([math.inf])

        self.assertEqual(pt.paired_permutation_test([]), {"obs_mean_diff": 0.0, "p_value": 1.0, "exact": 1.0})
        self.assertEqual(pt.paired_permutation_test([0.0, 1e-12]), {"obs_mean_diff": 0.0, "p_value": 1.0, "exact": 1.0})
        self.assertEqual(pt.paired_permutation_test([-1.0], n_perms=1)["p_value"], 0.5)

        diffs = [-4.0, -3.0, -2.0, 1.0, 1e-12]
        self.assertEqual(pt.paired_permutation_test(diffs, alternative="less"), {"obs_mean_diff": -1.6, "p_value": 0.125, "exact": 1.0})
        self.assertEqual(pt.paired_permutation_test(diffs, alternative="greater"), {"obs_mean_diff": -1.6, "p_value": 0.9375, "exact": 1.0})
        self.assertEqual(pt.paired_permutation_test(diffs, alternative="two-sided"), {"obs_mean_diff": -1.6, "p_value": 0.25, "exact": 1.0})

        # 혼합 부호 몬테카를로(len=17 > 16, 기본 seed=0 vs seed=1, 비종결 obs_mean_diff -> L132, L138, L163 살상)
        mc_mix = [-3.0, 2.0, -1.5, 1.0, -2.5, 0.5, -1.0, 2.5, -3.5, 1.5, -0.5, 2.0, -4.0, 1.0, -2.0, 0.5, -1.0]
        self.assertEqual(pt.paired_permutation_test(mc_mix, n_perms=50), {"obs_mean_diff": -0.470588, "p_value": 0.196078, "exact": 0.0})
        self.assertEqual(pt.paired_permutation_test(mc_mix, n_perms=50, seed=1)["p_value"], 0.156863)

    def test_bowker_stuart_maxwell_and_obuchowski(self) -> None:
        for bad_tbl in ([[1, 2]], [[1]], [[0, -1], [0, 0]], [[True, 0], [0, 1]]):
            with self.assertRaises(ValueError):
                pt.bowker_symmetry_test(bad_tbl)  # type: ignore[arg-type]
        self.assertEqual(pt.bowker_symmetry_test([[5, 0], [0, 3]]), {"q_stat": 0.0, "df": 1.0, "p_value": 1.0})
        self.assertEqual(pt.bowker_symmetry_test([[5, 1], [0, 5]]), {"q_stat": 1.0, "df": 1.0, "p_value": round(dist.chi2_sf(1.0, 1), 6)})
        self.assertEqual(pt.bowker_symmetry_test([[10, 12], [2, 10]]), {"q_stat": round(100.0 / 14.0, 4), "df": 1.0, "p_value": round(dist.chi2_sf(100.0 / 14.0, 1), 6)})
        self.assertEqual(pt.bowker_symmetry_test([[10, 4, 2], [4, 10, 3], [2, 3, 10]]), {"q_stat": 0.0, "df": 3.0, "p_value": 1.0})
        self.assertEqual(pt.bowker_symmetry_test([[10, 9, 1], [1, 10, 6], [1, 2, 10]]), {"q_stat": 8.4, "df": 3.0, "p_value": round(dist.chi2_sf(8.4, 3), 6)})

        with self.assertRaises(ValueError):
            pt.stuart_maxwell_test([[1, 2], [3, 4]])
        with self.assertRaises(ValueError):
            pt.stuart_maxwell_test([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])
        self.assertEqual(pt.stuart_maxwell_test([[10, 3, 2], [3, 10, 4], [2, 4, 10]]), {"q_stat": 0.0, "df": 2.0, "p_value": 1.0})
        self.assertEqual(pt.stuart_maxwell_test([[5, 2, 3], [5, 6, 5], [0, 1, 7]]), {"q_stat": 6.0494, "df": 2.0, "p_value": 0.048573})
        self.assertEqual(pt.stuart_maxwell_test([[5, 8, 4], [2, 6, 10], [1, 2, 7]]), {"q_stat": round(2202.0 / 230.0, 4), "df": 2.0, "p_value": round(dist.chi2_sf(2202.0 / 230.0, 2), 6)})
        self.assertEqual(pt.stuart_maxwell_test([[5, 5, 0], [2, 5, 0], [0, 0, 10]]), {"q_stat": 1.2857, "df": 1.0, "p_value": 0.256839})

        for bad_pair in ([(-1, 2)], [(2, -1)], [(True, 0)], [(0, 1.5)]):
            with self.assertRaises(ValueError):
                pt.obuchowski_cluster_mcnemar(bad_pair)  # type: ignore[arg-type]
        zero_ob = {"z_stat": 0.0, "p_value_one_sided": 1.0, "deff": 1.0, "active_clusters": 0.0}
        self.assertEqual(pt.obuchowski_cluster_mcnemar([]), zero_ob)
        self.assertEqual(pt.obuchowski_cluster_mcnemar([(0, 0), (0, 0)]), zero_ob)
        self.assertEqual(pt.obuchowski_cluster_mcnemar([(1, 0)]), {"z_stat": 1.0, "p_value_one_sided": 0.158655, "deff": 1.0, "active_clusters": 1.0})
        self.assertEqual(pt.obuchowski_cluster_mcnemar([(0, 0), (4, 1)]), {"z_stat": 1.0, "p_value_one_sided": 0.158655, "deff": 1.8, "active_clusters": 1.0})
        self.assertEqual(pt.obuchowski_cluster_mcnemar([(6, 0), (0, 4)]), {"z_stat": 0.2, "p_value_one_sided": round(1.0 - dist.STANDARD_NORMAL.cdf(0.2), 6), "deff": 10.0, "active_clusters": 2.0})
        self.assertEqual(pt.obuchowski_cluster_mcnemar([(3, 0), (0, 2), (1, 1)]), {"z_stat": 0.2294, "p_value_one_sided": 0.409273, "deff": 2.7143, "active_clusters": 3.0})
        self.assertEqual(pt.obuchowski_cluster_mcnemar([(4, 1), (4, 1), (4, 1)])["deff"], 1.8)


class SequentialMutationTests(unittest.TestCase):
    """handcrafted.statistics.sequential 변이 살상 테스트."""

    def test_alpha_star_remaining_failures_and_boundaries(self) -> None:
        self.assertEqual(sq.SequentialDesignOptions().population, 7344)
        self.assertEqual(sq.SequentialPlan(1, 1, 0.5, 0.9, 0.05, 0.05, 0.0, 0.0, 1.0, [1], [None], 0).population, 7344)
        sig = inspect.signature(sq.sequential_plan)
        self.assertEqual((sig.parameters["rounds"].default, sig.parameters["per_round"].default), (30, 50))

        self.assertEqual(sq._remaining_max_failures([10, 20, 30], [None, 18, 25]), [5, 5, 5])
        self.assertEqual(sq._remaining_max_failures([10, 20, 30], [8, 19, 29]), [2, 1, 1])
        self.assertEqual(sq._remaining_max_failures([10, 20], [None, None]), [None, None])

        for bad_t, bad_a, bad_s in ((math.nan, 0.05, "pocock"), (0.5, 0.0, "pocock"), (0.5, 0.05, "invalid")):
            with self.assertRaises(ValueError):
                sq.lan_demets_alpha_star(bad_t, alpha=bad_a, spending=bad_s)
        self.assertEqual(sq.lan_demets_alpha_star(0.0, 0.05), 0.0)
        self.assertEqual(sq.lan_demets_alpha_star(-0.2, 0.05), 0.0)
        self.assertEqual(sq.lan_demets_alpha_star(1.0, 0.05), 0.05)
        self.assertEqual(sq.lan_demets_alpha_star(1.5, 0.05), 0.05)

        obf_expected = 2.0 * (1.0 - dist.STANDARD_NORMAL.cdf(dist.normal_quantile(0.975) / math.sqrt(0.5)))
        pocock_expected = 0.05 * math.log(1.0 + (math.e - 1.0) * 0.5)
        hsd_expected = 0.05 * (1.0 - math.exp(2.0)) / (1.0 - math.exp(4.0))
        self.assertAlmostEqual(sq.lan_demets_alpha_star(0.5, 0.05, "obrien_fleming"), obf_expected, places=12)
        self.assertAlmostEqual(sq.lan_demets_alpha_star(0.5, 0.05, "lan_demets_obf"), obf_expected, places=12)
        self.assertAlmostEqual(sq.lan_demets_alpha_star(0.5, 0.05, "pocock"), pocock_expected, places=12)
        self.assertAlmostEqual(sq.lan_demets_alpha_star(0.5, 0.05, "hwang_shih_decani", gamma=-4.0), hsd_expected, places=12)
        self.assertAlmostEqual(sq.lan_demets_alpha_star(0.5, 0.05, "hwang_shih_decani", gamma=0.0), 0.025, places=12)
        self.assertEqual(sq.lan_demets_alpha_star(1.0, 0.05, "hwang_shih_decani", gamma=-1000.0), 0.05)
        self.assertNotEqual(sq.lan_demets_alpha_star(0.5, 0.05, "hwang_shih_decani", gamma=1e-9), 0.025)

        for bad_ns, bad_s, bad_pop in (([], "pocock", None), ([10, 10], "pocock", None), ([10, 20], "bad", None), ([10, 20], "pocock", 15)):
            with self.assertRaises(ValueError):
                sq.lan_demets_boundaries(bad_ns, 0.5, 0.05, spending=bad_s, population=bad_pop)
        self.assertEqual(sq.lan_demets_boundaries([10, 20], 0.5, 0.05, spending="obrien_fleming"), [10, 15])
        self.assertEqual(sq.lan_demets_boundaries([10, 20], 0.5, 0.05, spending="pocock"), [9, 15])
        self.assertEqual(sq.lan_demets_boundaries([4, 8], 0.5, 0.20, spending="pocock"), [4, 6])
        self.assertEqual(sq.lan_demets_boundaries([5, 20], 0.5, 0.01, spending="obrien_fleming"), [None, 16])
        self.assertEqual(sq.lan_demets_boundaries([10, 20], 0.5, 0.05, spending="pocock", population=25), [8, 12])
        self.assertEqual(sq.lan_demets_boundaries([10, 20], 0.5, 0.05, spending="pocock", population=20), [8, 11])

    def test_type1_power_and_sequential_plan(self) -> None:
        for bad_ns, bad_ks, bad_pop in (([], [], None), ([10, 20], [9], None), ([10, 20], [9, 15], 15)):
            with self.assertRaises(ValueError):
                sq.sequential_type1_and_power(bad_ns, bad_ks, 0.5, population=bad_pop)
        t1_one, en_one = sq.sequential_type1_and_power([10], [9], 0.5)
        self.assertAlmostEqual(t1_one, 11.0 / 1024.0, places=12)
        self.assertAlmostEqual(en_one, 10.0, places=12)

        t1_fut, en_fut = sq.sequential_type1_and_power([5, 10], [5, 9], 0.5, stop_on_futility=True)
        t1_nofut, en_nofut = sq.sequential_type1_and_power([5, 10], [5, 9], 0.5, stop_on_futility=False)
        self.assertAlmostEqual(t1_fut, t1_nofut, places=12)
        self.assertLess(en_fut, en_nofut)
        self.assertLess(sq.sequential_type1_and_power([10, 20], [8, 14], 0.5, population=20)[0], sq.sequential_type1_and_power([10, 20], [8, 14], 0.5)[0])

        with self.assertRaises(ValueError):
            sq._search_discrete_boundaries([10, 20], 0.5, 0.05, "hwang_shih_decani")
        # _search_discrete_boundaries 미반올림 경계·이분탐색 반복수 정밀 검증 (L278, L281, L292, L294, L297 살상)
        self.assertEqual(sq._search_discrete_boundaries([6, 12], 0.5, 0.05, "pocock"), ([6, 10], 0.05))
        self.assertEqual(sq._search_discrete_boundaries([1], 0.5, 0.5, "pocock"), ([1], 0.5))
        self.assertEqual(sq._search_discrete_boundaries([1, 2], 0.5, 0.25, "pocock"), ([None, 2], 0.25))
        self.assertEqual(sq._search_discrete_boundaries([10, 20, 30], 0.5, 0.05, "pocock"), ([9, 15, 21], 0.049368573228518176))
        self.assertEqual(sq._search_discrete_boundaries([2], 0.5, 0.8, "obrien_fleming"), ([1], 0.9999999523162841))

        with self.assertRaisesRegex(ValueError, "per_round"):
            sq.sequential_plan(2, 0)
        for bad_r, bad_pr, bad_kw in ((0, 10, {}), (2, -1, {}), (2, 10, {"spending": "bad"}), (2, 10, {"population": 15})):
            with self.assertRaises(ValueError):
                sq.sequential_plan(bad_r, bad_pr, **bad_kw)
        with self.assertRaises(TypeError):
            sq.sequential_plan(2, 10, unexpected=1)

        # rounds=1, per_round=1/5(rem_failures 길이 1 -> L338 살상) + OBF high_scale>alpha + Pocock lower_k==current_n
        self.assertEqual(sq.sequential_plan(1, 1, p0=0.5, p1=0.9, alpha=0.05, population=5).ns, [1])
        self.assertEqual(sq.sequential_plan(1, 5, p0=0.5, p1=0.9, alpha=0.05, population=10).futility_max_failures, 1)
        p_obf2 = sq.sequential_plan(2, 6, p0=0.5, p1=0.9, alpha=0.05, population=20, spending="obrien_fleming")
        self.assertEqual((p_obf2.ks, p_obf2.alpha_per_look), ([None, 10], 0.07299804))
        p_poc2 = sq.sequential_plan(2, 6, p0=0.5, p1=0.9, alpha=0.05, population=20, spending="pocock")
        self.assertEqual((p_poc2.ks, p_poc2.alpha_per_look), ([6, 10], 0.05))

        p_poc = sq.sequential_plan(3, 10, p0=0.5, p1=0.85, alpha=0.05, population=50, spending="pocock")
        self.assertEqual((p_poc.ns, p_poc.ks, p_poc.alpha_per_look), ([10, 20, 30], [9, 15, 21], 0.04936857))
        self.assertEqual((p_poc.type1_exact, p_poc.fpc_type1_exact, p_poc.power_exact), (0.038414, 0.009205, 0.9919))
        self.assertEqual((p_poc.expected_n_h1, p_poc.expected_n_h0, p_poc.futility_max_failures), (15.2, 23.7, 10))

        p_obf = sq.sequential_plan(3, 10, p0=0.5, p1=0.85, alpha=0.05, population=50, spending="obrien_fleming")
        self.assertEqual((p_obf.ks, p_obf.type1_exact, p_obf.expected_n_h1, p_obf.expected_n_h0), ([None, 16, 21], 0.023326, 21.7, 24.1))

        opts = sq.SequentialDesignOptions(p0=0.5, p1=0.85, alpha=0.05, population=50, spending="lan_demets_obf")
        p_ld = sq.sequential_plan(3, 10, options=opts)
        self.assertEqual(p_ld.ks, sq.lan_demets_boundaries([10, 20, 30], 0.5, 0.05, spending="lan_demets_obf"))
        self.assertEqual(p_ld.alpha_per_look, round(0.05 / 3, 8))
        self.assertEqual(sq.sequential_plan(2, 5, p0=0.5, p1=0.85, alpha=0.0005, population=20, spending="pocock").futility_max_failures, 0)

    def test_sequential_p_and_ci_alpha_half_and_boundaries(self) -> None:
        with self.assertRaisesRegex(ValueError, "stop_round"):
            sq.sequential_p_and_ci([4, 8], [4, 7], 0, 2, p0=0.5, alpha=0.05)
        for bad_args in (([], [], 1, 0), ([4, 8], [4], 1, 2), ([4, 8], [4, 7], 3, 2)):
            with self.assertRaises(ValueError):
                sq.sequential_p_and_ci(*bad_args, p0=0.5, alpha=0.05)

        p_r2, (lo_r2, hi_r2) = sq.sequential_p_and_ci([4, 8], [4, 7], 2, 7, p0=0.5, alpha=0.05)
        self.assertAlmostEqual(p_r2, 0.078125, places=10)
        self.assertAlmostEqual(lo_r2, 0.38480301399534456, places=6)
        self.assertAlmostEqual(hi_r2, 0.9968402764687481, places=6)

        p_norej, (lo_nr, hi_nr) = sq.sequential_p_and_ci([4, 8], [4, 7], 2, 5, p0=0.5, alpha=0.05)
        self.assertAlmostEqual(p_norej, et.binom_sf(5, 8, 0.5), places=12)
        self.assertAlmostEqual(lo_nr, 0.24486321636655167, places=6)
        self.assertAlmostEqual(hi_nr, 0.9147665858627472, places=6)

        # k_obs==0, k_obs==1(L391 0->1 살상), k_obs==stopped_n
        _, (lo_z, hi_z) = sq.sequential_p_and_ci([4, 8], [4, 7], 1, 0, p0=0.5, alpha=0.05)
        self.assertEqual(lo_z, 0.0)
        self.assertAlmostEqual(hi_z, 0.6023646356164778, places=6)
        _, (lo_one, hi_one) = sq.sequential_p_and_ci([4, 8], [4, 7], 1, 1, p0=0.5, alpha=0.05)
        self.assertAlmostEqual(lo_one, 0.006309463209709872, places=6)
        self.assertAlmostEqual(hi_one, 0.805879550316758, places=6)
        p_full, (lo_f, hi_f) = sq.sequential_p_and_ci([4, 8], [4, 7], 1, 4, p0=0.5, alpha=0.05)
        self.assertAlmostEqual(p_full, 0.0625, places=12)
        self.assertEqual(hi_f, 1.0)
        self.assertAlmostEqual(lo_f, 0.3976353643835253, places=6)


class SurveyCalibrationMutationTests(unittest.TestCase):
    """handcrafted.statistics.survey_calibration 변이 살상 테스트."""

    def test_korn_graubard_and_cluster_ratio(self) -> None:
        for bad_kw in ({"alpha": 0.0}, {"r_hat": -0.1}, {"se": -0.1}, {"n_clusters": True}, {"df": 0}, {"df": True}):
            params: dict[str, object] = {"r_hat": 0.8, "se": 0.05, "n_clusters": 10, "df": None, "alpha": 0.05}
            params.update(bad_kw)
            with self.assertRaises(ValueError):
                sc.korn_graubard_beta_ci(**params)  # type: ignore[arg-type]

        self.assertEqual(sc.korn_graubard_beta_ci(0.8, 0.05, 0, alpha=0.05), (0.0, 1.0))
        self.assertEqual(sc.korn_graubard_beta_ci(0.8, 0.0, 10, alpha=0.05), et.clopper_pearson(8, 10, 0.05))
        self.assertEqual(sc.korn_graubard_beta_ci(0.0, 0.05, 10, alpha=0.05), et.clopper_pearson(0, 10, 0.05))
        self.assertEqual(sc.korn_graubard_beta_ci(1.0, 0.05, 10, alpha=0.05), et.clopper_pearson(10, 10, 0.05))

        # df=1, n_clusters=1/2(df=max(1, n-1)=1), eff_n=1, eff_k=0 및 상한 캡 (L60-69 살상)
        kg_df1 = (0.18405156764008296, 0.9010117215574922)
        for kg_res in (
            sc.korn_graubard_beta_ci(0.5, 0.03, 5, df=1, alpha=0.05),
            sc.korn_graubard_beta_ci(0.5, 0.03, 1, alpha=0.05),
            sc.korn_graubard_beta_ci(0.5, 0.03, 2, alpha=0.05),
        ):
            self.assertAlmostEqual(kg_res[0], kg_df1[0], places=6)
            self.assertAlmostEqual(kg_res[1], kg_df1[1], places=6)
        self.assertAlmostEqual(sc.korn_graubard_beta_ci(0.5, 0.9, 5, alpha=0.05)[1], 0.975, places=6)
        self.assertEqual(sc.korn_graubard_beta_ci(0.05, 0.5, 5, alpha=0.05)[0], 0.0)
        lo_d5, hi_d5 = sc.korn_graubard_beta_ci(0.8, 0.12, 5, alpha=0.05)
        self.assertAlmostEqual(lo_d5, 0.3587654210023251, places=6)
        self.assertAlmostEqual(hi_d5, 0.9957892554855106, places=6)
        self.assertLess(sc.korn_graubard_beta_ci(0.8, 0.12, 5, df=2, alpha=0.05)[0], lo_d5)
        self.assertAlmostEqual(sc.korn_graubard_beta_ci(0.8, 0.001, 1, alpha=0.05)[0], 0.6628168916165114, places=6)

        # cluster_ratio_ci & cluster_ratio_test 정밀 값 및 경계 (L87-133 살상)
        self.assertEqual(sc.cluster_ratio_ci([], [], alpha=0.05), (0.0, (0.0, 1.0)))
        self.assertEqual(sc.cluster_ratio_ci([0, 0], [0, 0], alpha=0.05), (0.0, (0.0, 1.0)))
        self.assertEqual(sc.cluster_ratio_ci([1], [1], alpha=0.05), (1.0, et.clopper_pearson(1, 1, 0.05)))
        self.assertEqual(sc.cluster_ratio_ci([4, 8], [5, 10], alpha=0.05), (0.8, et.clopper_pearson(2, 2, 0.05)))
        r_hi, (lo_hi, hi_hi) = sc.cluster_ratio_ci([10, 9, 10, 9, 10], [10, 10, 10, 10, 10], alpha=0.05)
        self.assertAlmostEqual(r_hi, 0.96, places=12)
        self.assertAlmostEqual(lo_hi, 0.43817624989501847, places=6)
        self.assertEqual(hi_hi, 1.0)
        r_lo, (lo_lo, hi_lo) = sc.cluster_ratio_ci([1, 2, 1, 2, 1], [10, 10, 10, 10, 10], alpha=0.05)
        self.assertAlmostEqual(r_lo, 0.14, places=12)
        self.assertAlmostEqual(lo_lo, 0.09199088323644694, places=6)
        self.assertAlmostEqual(hi_lo, 0.6618237501049814, places=6)
        r_eq, (lo_eq, hi_eq) = sc.cluster_ratio_ci([51, 49, 50, 50, 50], [100] * 5, alpha=0.05)
        self.assertEqual((r_eq, lo_eq), (0.5, 0.0))
        self.assertAlmostEqual(hi_eq, 0.5061979503230456, places=6)

        self.assertEqual(sc.cluster_ratio_test([], [], r0=0.8, alpha=0.05), {"r_hat": 0.0, "p_value": 1.0, "rejected": False})
        self.assertEqual(sc.cluster_ratio_test([1], [1], r0=0.5, alpha=0.05)["r_hat"], 1.0)
        self.assertEqual(sc.cluster_ratio_test([5, 5, 5, 5], [5, 5, 5, 5], r0=0.5, alpha=0.0625), {"r_hat": 1.0, "p_value": 0.0625, "rejected": True})
        self.assertEqual(sc.cluster_ratio_test([5, 6], [7, 7], r0=0.5, alpha=0.05), {"r_hat": 0.7857, "p_value": 3.2e-05, "rejected": True})
        self.assertFalse(sc.cluster_ratio_test([6, 7, 5, 6, 6], [10] * 5, r0=0.80, alpha=0.05)["rejected"])

    def test_horvitz_thompson_and_stratified_cluster_ratio(self) -> None:
        with self.assertRaises(ValueError):
            sc.horvitz_thompson_stratified_ci({"a": 1}, {"a": [True, False]}, alpha=0.05)
        self.assertEqual(
            sc.horvitz_thompson_stratified_ci({"a": 10}, {"a": []}, alpha=0.05),
            {"p_ht": 0.0, "se_ht": 0.0, "ci_ht": (0.0, 1.0), "df_satterthwaite": 0.0},
        )
        ht_zero = sc.horvitz_thompson_stratified_ci({"a": 10, "b": 10}, {"a": [True, True, True], "b": [True, True]}, alpha=0.05)
        cp5 = et.clopper_pearson(5, 5, 0.05)
        self.assertEqual(ht_zero, {"p_ht": 1.0, "se_ht": 0.0, "ci_ht": (round(cp5[0], 4), round(cp5[1], 4)), "df_satterthwaite": 3.0})
        self.assertEqual(
            sc.horvitz_thompson_stratified_ci({"a": 100, "b": 40, "c": 1}, {"a": [True, True, False, True], "b": [False, True], "c": [True], "empty": []}, alpha=0.05),
            {"p_ht": 0.6809, "se_ht": 0.222021, "ci_ht": (0.0126, 0.9874), "df_satterthwaite": 3.63},
        )
        self.assertEqual(
            sc.horvitz_thompson_stratified_ci({"a": 20, "b": 100}, {"a": [True, False], "b": [True] * 8}, alpha=0.05),
            {"p_ht": 0.9167, "se_ht": 0.079057, "ci_ht": (0.025, 1.0), "df_satterthwaite": 1.0},
        )

        for bad_c, bad_t in (({"a": [(-1, 5)]}, None), ({"a": [(6, 5)]}, None), ({"a": [(3, 5), (4, 5)]}, {"a": -10}), ({"a": [(3, 5), (4, 5)]}, {"a": 1})):
            with self.assertRaises(ValueError):
                sc.stratified_cluster_ratio_ci(bad_c, bad_t, alpha=0.05)
        empty_sc = {"r_strat": 0.0, "se_strat": 0.0, "ci_strat": (0.0, 1.0)}
        self.assertEqual(sc.stratified_cluster_ratio_ci({}, alpha=0.05), empty_sc)
        self.assertEqual(sc.stratified_cluster_ratio_ci({"a": [(0, 0), (0, 0)]}, alpha=0.05), empty_sc)
        self.assertEqual(sc.stratified_cluster_ratio_ci({"a": [(1, 1)]}, alpha=0.05)["r_strat"], 1.0)
        sc_zero = sc.stratified_cluster_ratio_ci({"a": [(5, 5), (10, 10)]}, {"a": 20}, alpha=0.05)
        cp2 = et.clopper_pearson(2, 2, 0.05)
        self.assertEqual(sc_zero, {"r_strat": 1.0, "se_strat": 0.0, "ci_strat": (round(cp2[0], 4), round(cp2[1], 4))})
        self.assertEqual(
            sc.stratified_cluster_ratio_ci({"a": [(8, 10), (6, 10), (9, 10)], "b": [(4, 5), (2, 5)], "c": [(5, 5)], "skip": []}, {"a": 30, "b": 20, "c": 5}, alpha=0.05),
            {"r_strat": 0.7412, "se_strat": 0.074034, "ci_strat": (0.4619, 0.9496)},
        )
        self.assertEqual(
            sc.stratified_cluster_ratio_ci({"a": [(49, 100), (51, 100)]}, {"a": 10}, alpha=0.05),
            {"r_strat": 0.5, "se_strat": 0.008944, "ci_strat": (0.3814, 0.6186)},
        )

    def test_rao_wu_rescaled_bootstrap(self) -> None:
        sig = inspect.signature(sc.rao_wu_rescaled_bootstrap)
        self.assertEqual((sig.parameters["num_replicates"].default, sig.parameters["seed"].default), (1000, 0))
        with self.assertRaises(TypeError):
            sc.rao_wu_rescaled_bootstrap({"a": [(4, 5)]}, bogus=1)
        for bad_c, bad_t, bad_r in (({"a": [(-1, 5)]}, None, 50), ({"a": [(6, 5)]}, None, 50), ({"a": [(3, 5), (4, 5)]}, {"a": -5}, 50), ({"a": [(3, 5), (4, 5)]}, {"a": 1}, 50), ({"a": [(3, 5)]}, None, 0)):
            with self.assertRaises(ValueError):
                sc.rao_wu_rescaled_bootstrap(bad_c, bad_t, num_replicates=bad_r)
        self.assertEqual(sc.rao_wu_rescaled_bootstrap({}, num_replicates=20), (0.0, 1.0))
        self.assertEqual(sc.rao_wu_rescaled_bootstrap({"a": [(0, 0), (0, 0)]}, num_replicates=20), (0.0, 1.0))
        self.assertEqual(sc.rao_wu_rescaled_bootstrap({"a": [(1, 1)]}, num_replicates=5, seed=0), (1.0, 1.0))
        self.assertEqual(sc.rao_wu_rescaled_bootstrap({"a": [(1, 2), (2, 2)]}, {"a": 10}, num_replicates=1, seed=0), (0.9736, 0.9736))
        self.assertEqual(sc.rao_wu_rescaled_bootstrap({"a": [(9, 10), (8, 10), (10, 10), (7, 10)]}, {"a": 40}, alpha=0.05, num_replicates=10, seed=0), (0.7709, 0.8974))
        self.assertEqual(sc.rao_wu_rescaled_bootstrap({"a": [(9, 10), (8, 10), (10, 10), (7, 10)]}, {"a": 40}, alpha=0.05, num_replicates=40), (0.7709, 0.9607))

        rw_strata = {"a": [(9, 10), (8, 10), (10, 10), (7, 10)], "b": [(9, 10), (8, 10), (9, 10)], "c": [(9, 10)]}
        rw_totals = {"a": 40, "b": 30, "c": 5}
        rw_lo, rw_hi = sc.rao_wu_rescaled_bootstrap(rw_strata, rw_totals, alpha=0.05, num_replicates=200, seed=0)
        self.assertEqual((rw_lo, rw_hi), (0.7925, 0.9296))
        self.assertTrue(0.7 < rw_lo < rw_hi < 1.0)
        self.assertEqual(
            sc.rao_wu_rescaled_bootstrap(rw_strata, rw_totals, alpha=0.05, B=150, seed=0),
            sc.rao_wu_rescaled_bootstrap(rw_strata, rw_totals, alpha=0.05, num_replicates=150, seed=0),
        )
        rw_lo_20, rw_hi_20 = sc.rao_wu_rescaled_bootstrap(rw_strata, rw_totals, alpha=0.20, num_replicates=200, seed=0)
        self.assertGreater(rw_lo_20, rw_lo)
        self.assertLess(rw_hi_20, rw_hi)

    def test_neyman_and_ppi_rectified_ci(self) -> None:
        with self.assertRaises(ValueError):
            sc.neyman_optimal_allocation_diagnostics({"a": 0}, {"a": 1})
        with self.assertRaises(ValueError):
            sc.neyman_optimal_allocation_diagnostics({"a": 10}, {"a": -1})
        self.assertEqual(sc.neyman_optimal_allocation_diagnostics({}, {}), {"kish_deff_w": 1.0, "optimal_shares": {}})
        self.assertEqual(sc.neyman_optimal_allocation_diagnostics({"a": 100}, {"a": 0}), {"kish_deff_w": 1.0, "optimal_shares": {}})
        self.assertEqual(sc.neyman_optimal_allocation_diagnostics({"a": 1}, {"a": 1}), {"kish_deff_w": 1.0, "optimal_shares": {"a": 1.0}})
        self.assertEqual(sc.neyman_optimal_allocation_diagnostics({"a": 100, "b": 200}, {"a": 10, "b": 20}), {"kish_deff_w": 1.0, "optimal_shares": {"a": 0.3333, "b": 0.6667}})
        # 누락 stratum 'c' in samples (L330, L351 .get(sid, 0) 살상)
        ney = sc.neyman_optimal_allocation_diagnostics({"a": 100, "b": 300, "c": 50}, {"a": 20, "b": 10}, {"a": 0.30, "b": 0.001, "c": 0.10})
        self.assertEqual(ney["optimal_shares"], {"a": round(30.0 / 38.0, 4), "b": round(3.0 / 38.0, 4), "c": round(5.0 / 38.0, 4)})
        self.assertEqual(ney["kish_deff_w"], round(30 * (20 * 25 + 10 * 900) / (400.0**2), 4))

        for bad_args in (
            (0.9, (0.8,), {}),
            (0.9, (0.95, 0.85), {}),
            (0.9, (0.8, 0.95), {"gold_y": None, "gold_f": [1, 0]}),
            (0.9, (0.8, 0.95), {"gold_y": 5, "gold_f": [1, 0]}),
            (0.9, (0.8, 0.95), {"gold_y": [1, 0], "gold_f": [1]}),
            (0.9, (0.8, 0.95), {"gold_y": [1.0, math.nan], "gold_f": [1.0, 0.0]}),
        ):
            with self.assertRaises(ValueError):
                sc.ppi_rectified_ci(bad_args[0], bad_args[1], alpha=0.05, **bad_args[2])  # type: ignore[arg-type]

        # 미보정 비종결 4자리 반올림(L433-435) + ci_lo==ci_hi(L380) + gold len<2
        uncal_nt = sc.ppi_rectified_ci(1.0 / 3.0, (1.0 / 7.0, 5.0 / 7.0), assumed_max_false_pass=1.0 / 90.0, alpha=0.05)
        self.assertEqual(
            uncal_nt,
            {"mode": "sensitivity_bound_uncalibrated", "gold_n": 0, "lambda_opt": 1.0, "rectifier_delta": 0.0111, "p_ppi": 0.3222, "ci_ppi": (0.1317, 0.7143)},
        )
        self.assertEqual(sc.ppi_rectified_ci(0.9, (0.9, 0.9), gold_y=[1], gold_f=[1], assumed_max_false_pass=0.0, alpha=0.05)["ci_ppi"], (0.9, 0.9))

        # 비영 잔차 PPI & PPI++ (num_gold=3, num_gold=2, 비종결 lambda_opt=0.1667, var_f=0, 음수 공분산)
        ppi = sc.ppi_rectified_ci(0.85, (0.80, 0.90), gold_y=[1, 0, 1, 0, 1, 0], gold_f=[1, 1, 1, 1, 1, 0], alpha=0.05, power_tuning=False)
        crit_z = dist.normal_quantile(0.975)
        rect_se = math.sqrt((2 * (2.0 / 3.0) ** 2 + 4 * (1.0 / 3.0) ** 2) / 30.0)
        hw = crit_z * math.sqrt((0.05 / crit_z) ** 2 + rect_se**2)
        self.assertEqual(
            ppi,
            {"mode": "gold_calibrated_ppi", "gold_n": 6, "lambda_opt": 1.0, "rectifier_delta": 0.3333, "p_ppi": round(0.85 - 1.0 / 3.0, 4), "ci_ppi": (round(0.85 - 1.0 / 3.0 - hw, 4), round(0.85 - 1.0 / 3.0 + hw, 4))},
        )
        ppipp = sc.ppi_rectified_ci(0.85, (0.80, 0.90), gold_y=[1, 0, 1, 0, 1], gold_f=[1, 1, 1, 0, 0], alpha=0.05, power_tuning=True)
        self.assertEqual(ppipp, {"mode": "gold_calibrated_ppi_plusplus", "gold_n": 5, "lambda_opt": 0.1667, "rectifier_delta": 0.0, "p_ppi": 0.6417, "ci_ppi": (0.1682, 1.0)})
        self.assertEqual(sc.ppi_rectified_ci(0.8, (0.7, 0.9), gold_y=[1, 0, 1], gold_f=[1, 1, 0], alpha=0.05, power_tuning=True)["lambda_opt"], 0.0)
        self.assertEqual(sc.ppi_rectified_ci(0.8, (0.7, 0.9), gold_y=[1, 0, 1], gold_f=[1, 1, 1], alpha=0.05, power_tuning=True)["lambda_opt"], 1.0)
        self.assertEqual(sc.ppi_rectified_ci(0.8, (0.7, 0.9), gold_y=[1, 0], gold_f=[0, 1], alpha=0.05, power_tuning=True)["lambda_opt"], 1.0)

    def test_dawid_skene_and_stratum_cvar(self) -> None:
        self.assertEqual(inspect.signature(sc.dawid_skene_em).parameters["max_iters"].default, 100)
        self.assertEqual(
            sc.dawid_skene_em([]),
            {"prevalence": 1.0, "sensitivities": [1.0, 1.0, 1.0], "specificities": [1.0, 1.0, 1.0], "iterations": 0},
        )
        with self.assertRaises(ValueError):
            sc.dawid_skene_em([(1, 1, 1)], max_iters=0)
        views = [(0, 0, 0)] * 12 + [(1, 1, 1)] * 3 + [(1, 0, 0)] * 3 + [(0, 1, 0)] * 2 + [(0, 0, 1)] + [(1, 1, 0)] * 2 + [(0, 1, 1)]
        ds = sc.dawid_skene_em(views)
        self.assertEqual(ds, {"prevalence": 0.2635, "sensitivities": [0.8387, 0.9801, 0.7461], "specificities": [0.8212, 0.875, 0.9339], "iterations": 39})
        self.assertEqual(sc.dawid_skene_em(views, max_iters=1)["iterations"], 1)
        self.assertGreater(sc.dawid_skene_em([(1, 1, 1)] * 10)["prevalence"], 0.9)
        self.assertLess(sc.dawid_skene_em([(0, 0, 0)] * 10)["prevalence"], 0.15)

        for bad_r, bad_w, bad_b in (([math.nan], None, 0.25), ([0.5], None, 0.0), ([0.5], None, 1.1), ([0.5, 0.8], [1.0], 0.25), ([0.5, 0.8], [-1.0, 2.0], 0.25), ([0.5, 0.8], [0.0, 0.0], 0.25)):
            with self.assertRaises(ValueError):
                sc.stratum_cvar(bad_r, bad_w, beta=bad_b)
        self.assertEqual(sc.stratum_cvar([], beta=0.25), 1.0)
        self.assertEqual(sc.stratum_cvar([0.9, 0.5, 0.7, 1.0], beta=0.25), 0.5)
        self.assertEqual(sc.stratum_cvar([1.0 / 3.0, 2.0 / 3.0, 1.0], beta=0.5), 0.4444)
        self.assertEqual(sc.stratum_cvar([0.4, 0.8, 1.0], [1.0, 3.0, 6.0], beta=0.25), 0.64)

    def test_stratum_gate_and_hierarchical_gatekeeping(self) -> None:
        for bad_kw in ({"alpha": 0.0}, {"min_pass_rate": 1.2}, {"min_pages_for_gate": -1}, {"min_pages_for_gate": True}):
            with self.assertRaises(ValueError):
                sc.check_stratum_gate({}, **bad_kw)  # type: ignore[arg-type]
        self.assertEqual(sc.check_stratum_gate({}, min_pages_for_gate=0)["worst_group_book"], "")
        # 기본 min_pages_for_gate=3, 동점 worst_group_book('b_f2'), 비종결 rate(1/3=0.3333), 정확 ci(0.0084, 0.9057)
        gate = sc.check_stratum_gate(
            {"b_ok": [True, True, True, True], "b_f1": [True, False, False], "b_f2": [True, False, False], "b_small": [False, False], "b_empty": []}
        )
        self.assertFalse(gate["passed"])
        self.assertEqual(gate["violated_books"], ["b_f1", "b_f2"])
        self.assertEqual(gate["worst_group_book"], "b_f2")
        self.assertEqual(gate["worst_group_rate"], 0.3333)
        self.assertEqual(gate["cvar_25"], 0.3333)
        self.assertEqual(gate["strata"]["b_f1"]["passed"], 1)
        self.assertEqual(gate["strata"]["b_f1"]["rate"], 0.3333)
        self.assertEqual(gate["strata"]["b_f1"]["ci"], (0.0084, 0.9057))
        self.assertEqual(gate["strata"]["b_f1"]["ci95"], (0.0084, 0.9057))
        self.assertFalse(gate["strata"]["b_f1"]["gate_ok"])
        self.assertTrue(gate["strata"]["b_small"]["gate_ok"])
        self.assertEqual(gate["strata"]["b_empty"]["ci"], (0.0, 1.0))

        gate_a01 = sc.check_stratum_gate({"b_exact": [True, True, True, True, False]}, min_pass_rate=0.80, min_pages_for_gate=5, alpha=0.01)
        self.assertTrue(gate_a01["passed"])
        self.assertNotIn("ci95", gate_a01["strata"]["b_exact"])

        with self.assertRaises(ValueError):
            sc.hierarchical_gatekeeping(seq_p=0.01, unit_p=0.01, stratum_gate_passed=True, rule_pvalues={"r": 1.5}, alpha=0.05)
        h_all = sc.hierarchical_gatekeeping(
            seq_p=1.0 / 700.0, unit_p=1.0 / 300.0, stratum_gate_passed=True,
            rule_pvalues={"r1": 0.001, "r2": 0.002}, elem_pvalues={"e1": 0.001}, alpha=0.05,
        )
        self.assertEqual(h_all["f1_co_primary_iut_p"], 0.003333)
        self.assertTrue(h_all["f1_passed"] and h_all["f2_rules_passed"] and h_all["f3_elements_passed"])

        h_f1_blk = sc.hierarchical_gatekeeping(
            seq_p=0.001, unit_p=0.002, stratum_gate_passed=False,
            rule_pvalues={"r1": 1.0 / 900.0}, elem_pvalues={"e1": 0.001}, alpha=0.05,
        )
        self.assertFalse(h_f1_blk["f1_passed"] or h_f1_blk["f2_rules_passed"] or h_f1_blk["f3_elements_passed"])
        self.assertEqual(h_f1_blk["f2_rules_holm"]["r1"], {"raw_p": 0.001111, "adj_p": 1.0, "rejected": False})
        self.assertEqual(h_f1_blk["f3_elements_holm"]["e1"], {"raw_p": 0.001, "adj_p": 1.0, "rejected": False})

        h_f2_fail = sc.hierarchical_gatekeeping(
            seq_p=0.05, unit_p=0.01, stratum_gate_passed=True,
            rule_pvalues={"r1": 0.001, "r2": 0.5}, elem_pvalues={"e1": 0.001}, alpha=0.05,
        )
        self.assertTrue(h_f2_fail["f1_passed"] and h_f2_fail["f2_rules_holm"]["r1"]["rejected"])
        self.assertFalse(h_f2_fail["f2_rules_passed"] or h_f2_fail["f3_elements_passed"])
        self.assertEqual(h_f2_fail["f3_elements_holm"]["e1"], {"raw_p": 0.001, "adj_p": 1.0, "rejected": False})
        self.assertEqual(sc.hierarchical_gatekeeping(seq_p=0.001, unit_p=0.001, stratum_gate_passed=True, alpha=0.05)["f2_rules_holm"], {})


if __name__ == "__main__":
    unittest.main()
