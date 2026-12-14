# ---
# title: handcrafted.exercises.stats_ml_rules
# description: 통계 가설검정 및 머신러닝·시계열·데이터 거버넌스 맞춤형 실습 규칙
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 798줄 거대 함수(synthesize_contextual_exercise)에서 통계 가설검정(군집 A)과 머신러닝·시계열·거버넌스(군집 F)
#   전략 규칙을 분리하고, PEP 484 pitfalls 튜플 계약·생성 코드 가독성·통계 임계값 출처를 명확히 기록한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.10 (Replace Conditional with Polymorphism / Extract Module),
#   조영호 『오브젝트』 Ch.3 (전략 패턴), 스티브 맥코넬 『Code Complete 2』 §7·§11.7,
#   PEP 8 (https://peps.python.org/pep-0008/), PEP 484 (https://peps.python.org/pep-0484/).
# [동작] 비모수 순위 검정, 2x2 카이제곱 독립성 검정, 일원배치 ANOVA, 독립표본 t-검정, 시계열 1차 차분,
#   KMeans 실루엣, 데이터 품질·PII 마스킹, IQR 이상치 탐지 규칙을 제공한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_advanced_quality.py 전수 통과.
# [한계] 생성된 실습 코드 자체를 실행하려면 해당 도서의 scipy/pandas/scikit-learn 환경이 필요하다.

"""통계 가설검정 및 머신러닝·시계열·데이터 거버넌스 맞춤형 실습 규칙."""

from __future__ import annotations

import re

from handcrafted.exercises.models import ContextualExerciseSpec, ExerciseContext, ExerciseRule

_CHI2_DF1_ALPHA05_CRITICAL = 3.8415
_F_DF2_6_ALPHA05_CRITICAL = 5.1433


def _rule_nonparametric_rank(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"\bfriedmanchisquare\b|\bkruskal\b|\bmannwhitneyu\b|\bwilcoxon\b|비모수\s*검정", context.combined_text, re.I):
        return None
    seed = context.context_seed
    code = (
        "from scipy import stats\n\n\n"
        "def run_nonparametric_rank_test() -> tuple[float, bool]:\n"
        '    """세 대응 표본에 대한 프리드먼 비모수 순위 검정(friedmanchisquare) 통계량을 계산한다."""\n'
        f"    condition_a = [1.0, 2.0, 1.5, 2.5, {float(seed)}]\n"
        f"    condition_b = [5.0, 6.0, 5.5, 6.5, {float(seed + 4)}]\n"
        f"    condition_c = [9.0, 10.0, 9.5, 10.5, {float(seed + 8)}]\n"
        "    statistic, p_value = stats.friedmanchisquare(condition_a, condition_b, condition_c)\n"
        "    return round(float(statistic), 3), bool(float(p_value) < 0.05)\n\n\n"
        'if __name__ == "__main__":\n'
        "    statistic, is_significant = run_nonparametric_rank_test()\n"
        '    print(f"friedman_stat={statistic}, significant={is_significant}")\n'
    )
    test = (
        "def test_run_nonparametric_rank_test():\n"
        "    mod = load_main()\n"
        "    assert mod.run_nonparametric_rank_test() == (10.0, True)\n"
    )
    return ContextualExerciseSpec(
        topic_tag="stats_nonparametric",
        target_code=code,
        expected_output="friedman_stat=10.0, significant=True",
        test_code=test,
        problem_note=f"원서 p.{context.page}의 비모수 순위 검정 맥락에 맞추어 정규성 가정이 깨진 표본들에 `scipy.stats.friedmanchisquare`를 적용합니다.",
        pitfalls=(
            "비모수 검정은 원자료의 값 자체가 아니라 순위(Rank)를 사용하므로 이상치에는 강건하지만 정규성 만족 시 모수 검정보다 검정력이 다소 낮습니다.",
        ),
    )


def _rule_chi2_independence(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"\bchi2_contingency\b|카이제곱|교차분석|독립성\s*검정|적합도\s*검정", context.combined_text, re.I):
        return None
    diagonal_count = 30 + context.context_seed * 2
    non_diagonal_count = 10
    yates_chi2 = round(
        2.0 * ((diagonal_count - non_diagonal_count - 1.0) ** 2) / (diagonal_count + non_diagonal_count), 4
    )  # ---- 1
    is_significant = yates_chi2 > _CHI2_DF1_ALPHA05_CRITICAL
    code = (
        "from scipy import stats\n\n\n"
        "def run_chi2_independence_test() -> tuple[float, int, bool]:\n"
        '    """2x2 범주형 분할표에 대해 카이제곱 독립성 검정(chi2_contingency)을 수행한다."""\n'
        f"    table = [[{diagonal_count}, {non_diagonal_count}], [{non_diagonal_count}, {diagonal_count}]]\n"
        "    chi2_stat, p_value, degrees_of_freedom, _ = stats.chi2_contingency(table)\n"
        "    return round(float(chi2_stat), 4), int(degrees_of_freedom), bool(float(p_value) < 0.05)\n\n\n"
        'if __name__ == "__main__":\n'
        "    chi2_stat, degrees_of_freedom, is_significant = run_chi2_independence_test()\n"
        '    print(f"chi2={chi2_stat}, dof={degrees_of_freedom}, significant={is_significant}")\n'
    )
    expected = f"chi2={yates_chi2}, dof=1, significant={is_significant}"
    test = (
        "def test_run_chi2_independence_test():\n"
        "    mod = load_main()\n"
        f"    assert mod.run_chi2_independence_test() == ({yates_chi2}, 1, {is_significant})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="stats_chi2",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 카이제곱($\\chi^2$) 교차표 검정을 `scipy.stats.chi2_contingency`로 수행하고 자유도와 유의성을 확인합니다.",
        pitfalls=(
            "기대빈도가 5 미만인 셀이 전체의 20%를 넘으면 카이제곱 근사가 부정확해지므로 피셔의 정확검정(fisher_exact)을 고려해야 합니다.",
        ),
    )


def _rule_oneway_anova(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"\bf_oneway\b|분산분석|ANOVA|일원배치|집단\s*간\s*분산", context.combined_text, re.I):
        return None
    seed = context.context_seed
    group_1 = [10.0, 11.0, 12.0]
    group_2 = [10.0 + seed, 11.0 + seed, 12.0 + seed]
    group_3 = [10.0 + 2 * seed, 11.0 + 2 * seed, 12.0 + 2 * seed]
    f_statistic_rounded = round(3.0 * seed * seed, 2)  # ---- 2
    is_significant = f_statistic_rounded > _F_DF2_6_ALPHA05_CRITICAL
    code = (
        "from scipy import stats\n\n\n"
        "def run_oneway_anova() -> tuple[float, bool]:\n"
        '    """세 집단 이상의 평균 차이를 검정하는 일원배치 분산분석(f_oneway)을 수행한다."""\n'
        f"    group_1, group_2, group_3 = {group_1!r}, {group_2!r}, {group_3!r}\n"
        "    f_statistic, p_value = stats.f_oneway(group_1, group_2, group_3)\n"
        "    return round(float(f_statistic), 2), bool(float(p_value) < 0.05)\n\n\n"
        'if __name__ == "__main__":\n'
        "    f_statistic, is_significant = run_oneway_anova()\n"
        '    print(f"f_stat={f_statistic}, significant={is_significant}")\n'
    )
    expected = f"f_stat={f_statistic_rounded}, significant={is_significant}"
    test = (
        "def test_run_oneway_anova():\n"
        "    mod = load_main()\n"
        f"    assert mod.run_oneway_anova() == ({f_statistic_rounded}, {is_significant})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="stats_anova",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 분산분석(ANOVA) 원리에 따라 집단 간 분산 대 집단 내 분산 비율($F$-통계량)을 검정합니다.",
        pitfalls=(
            "세 집단 이상에서 t-검정을 여러 번 반복하면 제1종 오류(가족별 오류율 FWER)가 급증하므로 반드시 ANOVA 후 사후검정(Tukey HSD 등)을 수행해야 합니다.",
        ),
    )


def _rule_two_sample_ttest(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"\bttest_ind\b|\bttest_rel\b|\bttest_1samp\b|t-검정|t검정|유의수준|귀무가설|대립가설|p-value", context.combined_text, re.I):
        return None
    mean_shift = float(context.context_seed + 6)
    code = (
        "import numpy as np\n"
        "from scipy import stats\n\n\n"
        "def run_two_sample_ttest() -> tuple[float, bool]:\n"
        '    """독립표본 t-검정(ttest_ind)으로 두 집단 평균 차이의 통계적 유의성을 판정한다."""\n'
        "    control = np.array([10.0, 10.0, 11.0, 13.0])\n"
        f"    treatment = control + {mean_shift}\n"
        "    result = stats.ttest_ind(control, treatment, equal_var=True)\n"
        "    t_abs = round(abs(float(result.statistic)), 2)\n"
        "    reject_null = bool(float(result.pvalue) < 0.05)\n"
        "    return t_abs, reject_null\n\n\n"
        'if __name__ == "__main__":\n'
        "    t_abs, reject_null = run_two_sample_ttest()\n"
        '    print(f"t_abs={t_abs}, reject_h0={reject_null}")\n'
    )
    expected = f"t_abs={mean_shift}, reject_h0=True"
    test = (
        "def test_run_two_sample_ttest():\n"
        "    mod = load_main()\n"
        f"    assert mod.run_two_sample_ttest() == ({mean_shift}, True)\n"
    )
    return ContextualExerciseSpec(
        topic_tag="stats_ttest",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 통계적 가설검정 절차에 맞춰 독립표본 $t$-검정통계량과 유의수준 $\\alpha=0.05$ 기준 기각 여부를 판정합니다.",
        pitfalls=(
            "두 집단의 등분산성(Levene/Bartlett 검정)이 기각될 경우 equal_var=False(Welch's t-test)를 지정해야 합니다.",
        ),
    )


def _rule_timeseries_diff(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"시계열|정상성|차분|자기상관|ARIMA|이동평균", context.combined_text):
        return None
    seed = context.context_seed
    series = [10.0, 10.0 + seed, 10.0 + 2 * seed, 10.0 + 3 * seed, 10.0 + 4 * seed]
    diff_list = [float(seed)] * 4
    code = (
        "import numpy as np\n\n\n"
        "def first_difference_and_stationarity(series: list[float]) -> tuple[list[float], float]:\n"
        '    """추세 시계열에 1차 차분(np.diff)을 적용해 평균 일정성과 차분 분산을 확인한다."""\n'
        "    differences = np.diff(np.asarray(series, dtype=np.float64))\n"
        "    return differences.tolist(), round(float(np.var(differences)), 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    differences, diff_variance = first_difference_and_stationarity({series!r})\n"
        '    print(f"diffs={differences}, var={diff_variance}")\n'
    )
    expected = f"diffs={diff_list}, var=0.0"
    test = (
        "def test_first_difference_and_stationarity():\n"
        "    mod = load_main()\n"
        f"    assert mod.first_difference_and_stationarity({series!r}) == ({diff_list!r}, 0.0)\n"
    )
    return ContextualExerciseSpec(
        topic_tag="ml_timeseries_diff",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 시계열 정상화(Stationarity) 원리에 따라 선형 추세 시계열을 1차 차분(`np.diff`)하여 추세를 제거합니다.",
        pitfalls=(
            "비정상(Non-stationary) 시계열을 차분 없이 바로 회귀하면 허구적 회귀(Spurious Regression)로 인해 R^2가 비정상적으로 높게 왜곡될 수 있습니다.",
        ),
    )


def _rule_kmeans_silhouette(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"군집|KMeans|실루엣|차원\s*축소|PCA|주성분", context.combined_text, re.I):
        return None
    offset = context.context_seed + 8
    code = (
        "import numpy as np\n"
        "from sklearn.cluster import KMeans\n"
        "from sklearn.metrics import silhouette_score\n\n\n"
        "def fit_kmeans_and_silhouette() -> tuple[int, bool]:\n"
        '    """2개 군집 합성 데이터에 KMeans를 적합하고 실루엣 계수(silhouette_score) 품질을 평가한다."""\n'
        f"    features = np.array([[0.0, 0.0], [0.2, 0.1], [0.1, 0.2], [{offset}.0, {offset}.0], [{offset}.2, {offset}.1], [{offset}.1, {offset}.2]])\n"
        "    kmeans = KMeans(n_clusters=2, n_init=10, random_state=42).fit(features)\n"
        "    silhouette = float(silhouette_score(features, kmeans.labels_))\n"
        "    return int(len(set(kmeans.labels_))), bool(silhouette > 0.85)\n\n\n"
        'if __name__ == "__main__":\n'
        "    cluster_count, high_silhouette = fit_kmeans_and_silhouette()\n"
        '    print(f"clusters={cluster_count}, high_silhouette={high_silhouette}")\n'
    )
    test = (
        "def test_fit_kmeans_and_silhouette():\n"
        "    mod = load_main()\n"
        "    assert mod.fit_kmeans_and_silhouette() == (2, True)\n"
    )
    return ContextualExerciseSpec(
        topic_tag="ml_kmeans_silhouette",
        target_code=code,
        expected_output="clusters=2, high_silhouette=True",
        test_code=test,
        problem_note=f"원서 p.{context.page}의 비지도 군집화·차원축소 맥락에 맞춰 `KMeans` 적합과 군집 응집도·분리도 지표인 실루엣 계수를 검증합니다.",
        pitfalls=(
            "거리 기반 알고리즘(KMeans, KNN, PCA)은 변수 스케일에 민감하므로 적합 전에 반드시 표준화(StandardScaler) 여부를 점검해야 합니다.",
        ),
    )


def _rule_data_governance_pii(context: ExerciseContext) -> ContextualExerciseSpec | None:
    pattern = r"거버넌스|비식별|익명화|마스터플랜|개인정보|메타데이터|데이터\s*품질|결측|완전성|유효성|데이터\s*웨어하우스|빅데이터\s*활용"
    if not re.search(pattern, context.combined_text):
        return None
    metric_value = float(10 * context.context_seed)
    code = (
        "import pandas as pd\n\n\n"
        "def audit_data_quality_and_mask_pii() -> tuple[float, list[str]]:\n"
        '    """데이터프레임의 완전성(비결측 비율) 품질 지표를 산출하고 개인식별정보(이름)를 마스킹 비식별화한다."""\n'
        "    frame = pd.DataFrame({\n"
        '        "name": ["KimMinSu", "LeeJiEun", "ParkSeoJun", "ChoiYuRi", "JungWoo"],\n'
        f'        "metric": [10.0, 20.0, None, {metric_value}, 50.0],\n'
        "    })\n"
        '    completeness = round(float(frame["metric"].notna().mean()), 2)\n'
        '    masked = [name[:3] + "*" * (len(name) - 3) for name in frame["name"]]\n'
        "    return completeness, masked[:2]\n\n\n"
        'if __name__ == "__main__":\n'
        "    completeness, masked_samples = audit_data_quality_and_mask_pii()\n"
        '    print(f"completeness={completeness}, masked={masked_samples}")\n'
    )
    test = (
        "def test_audit_data_quality_and_mask_pii():\n"
        "    mod = load_main()\n"
        '    assert mod.audit_data_quality_and_mask_pii() == (0.8, ["Kim*****", "Lee*****"])\n'
    )
    return ContextualExerciseSpec(
        topic_tag="data_governance_pii",
        target_code=code,
        expected_output="completeness=0.8, masked=['Kim*****', 'Lee*****']",
        test_code=test,
        problem_note=f"원서 p.{context.page}의 데이터 품질 관리·개인정보 비식별화(마스킹) 원칙을 Pandas 품질 감사 파이프라인으로 구현합니다.",
        pitfalls=(
            "단순 식별자(이름, 주민번호)만 가려도 준식별자(나이, 우편번호, 성별) 조합으로 재식별될 수 있으므로 k-익명성 기준을 함께 검토해야 합니다.",
        ),
    )


def build_default_iqr_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    """모든 특수 규칙에 해당하지 않을 때 사용하는 강건 IQR 이상치 탐지 기본 실습."""
    outlier_value = 100.0 + context.context_seed
    code = (
        "import numpy as np\n"
        "import pandas as pd\n\n\n"
        "def detect_iqr_outliers_and_scale() -> tuple[int, float]:\n"
        '    """사분위수 범위(1.5 * IQR) 기준으로 이상치 개수를 탐지하고 중앙값(median) 강건 통계를 반환한다."""\n'
        f"    values = pd.Series([10.0, 12.0, 11.0, 13.0, 12.0, 11.5, 12.5, {outlier_value}])\n"
        "    q1, q3 = float(values.quantile(0.25)), float(values.quantile(0.75))\n"
        "    iqr = q3 - q1\n"
        "    outliers = values[(values < q1 - 1.5 * iqr) | (values > q3 + 1.5 * iqr)]\n"
        "    return int(len(outliers)), round(float(values.median()), 2)\n\n\n"
        'if __name__ == "__main__":\n'
        "    outlier_count, median_value = detect_iqr_outliers_and_scale()\n"
        '    print(f"outliers={outlier_count}, median={median_value}")\n'
    )
    test = (
        "def test_detect_iqr_outliers_and_scale():\n"
        "    mod = load_main()\n"
        "    assert mod.detect_iqr_outliers_and_scale() == (1, 12.0)\n"
    )
    return ContextualExerciseSpec(
        topic_tag="data_iqr_robust",
        target_code=code,
        expected_output="outliers=1, median=12.0",
        test_code=test,
        problem_note=f"원서 p.{context.page}의 데이터 탐색·전처리 맥락에 맞춰 $Q_1 - 1.5\\text{{IQR}}, Q_3 + 1.5\\text{{IQR}}$ 이상치 탐지와 강건 대표값(중앙값)을 계산합니다.",
        pitfalls=(
            "산술평균(mean)과 표준편차는 극단적 이상치 1개에도 크게 흔들리므로 이상치 존재 시 중앙값(median)과 사분위범위(IQR)를 함께 확인해야 합니다.",
        ),
    )


STATS_PRIMARY_RULES: tuple[ExerciseRule, ...] = (
    _rule_nonparametric_rank,
    _rule_chi2_independence,
    _rule_oneway_anova,
    _rule_two_sample_ttest,
)

ML_GOVERNANCE_RULES: tuple[ExerciseRule, ...] = (
    _rule_timeseries_diff,
    _rule_kmeans_silhouette,
    _rule_data_governance_pii,
)

# ======== 노트 ========
# 1 2x2 대칭 분할표 Yates 연속성 보정 폐형식 및 카이제곱 임계값(3.8415)
#   설명: 대칭 2x2 표 [[a, b], [b, a]]에서 기대빈도는 모두 (a+b)/2이며 Yates 보정 χ² = 2*(|a-b|-1)²/(a+b)이다.
#     자유도 df=1, 유의수준 α=0.05 단측 임계값 χ²_{1, 0.95} = 3.8415 (scipy.stats.chi2.ppf(0.95, 1))로
#     런타임 SciPy 없이 결정론적 기대 출력을 계산한다.
#   관련: Yates (1934) JRSS Supplement 1(2):217-235, https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.chi2_contingency.html
#   개념: Yates Continuity Correction · Closed-Form Deterministic Oracle
# 2 등분산 3집단 일원배치 ANOVA 폐형식 및 F-임계값(5.1433)
#   설명: 각 집단 표본 크기 3, 집단 내 분산 MS_within=1.0, 집단 간 평균제곱 MS_between=3*seed²이므로 F=3*seed²이다.
#     자유도 df=(2, 6), α=0.05 임계값 F_{2,6,0.95} = 5.1433 (scipy.stats.f.ppf(0.95, 2, 6))으로 유의성을 판정한다.
#   관련: Fisher (1925) Statistical Methods for Research Workers, https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.f_oneway.html
#   개념: One-Way ANOVA F-Distribution Critical Value
