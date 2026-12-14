# ---
# title: handcrafted.exercises.r_translator
# description: 원서 R 통계·머신러닝 코드 추출 및 결정론적 파이썬 실습 변환기
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] newbook.py에 혼재하던 190줄 R→Python 변환 로직을 독립 전략 모듈로 분리해 단일 책임 원칙(SRP)을 회복하고,
#   빈 리스트 입력 시 min()/max() 크래시, 학습자 코드 템플릿의 축약 변수명,
#   및 _R_LINE_RE의 `^\s*(?:...|.*(?:%>%|\|>).*|...)` 이차 역추적(CWE-1333 ReDoS)을 제거한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.10 (Extract Module / Decompose Conditional),
#   스티브 맥코넬 『Code Complete 2』 §7·§11.7 (루틴 길이·축약어 금지),
#   더스틴 보즈웰·트레버 파우커 『읽기 쉬운 코드』 Ch.2~3,
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(알고리즘 복잡도),
#   MITRE CWE-1333, OWASP ASVS v5.0, PEP 8 (https://peps.python.org/pep-0008/).
# [동작] 원문 페이지에서 R 코드 블록/명령줄을 추출하고, 7개 통계·ML 패턴 전략과
#   안전한 기본 요약 통계 폴백을 순차 적용해 RTranslationResult를 반환한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_advanced_quality.py 전수 통과.
# [한계] 정적 키워드·정규식 패턴 기반 변환이므로 임의의 R AST 전체를 기계 번역하지는 않는다.

"""원서 R 통계·머신러닝 코드 추출 및 결정론적 파이썬 실습 변환기."""

from __future__ import annotations

import re
from collections.abc import Callable

from handcrafted.exercises.models import RTranslationResult

_R_LINE_RE = re.compile(
    r"^\s*(?:>\s*\S|\[1\]\s+\S|[A-Za-z0-9_.]+\s*<-\s*|"
    r"(?:library|require|data\.frame|ctree|rpart|lm|glm|kmeans|hclust|prcomp|princomp|"
    r"randomForest|svm|naiveBayes|knn|arima|auto\.arima|HoltWinters|survfit|coxph|apriori|"
    r"nnet|neuralnet|summary|plot|predict|table|xtabs|t\.test|aov|anova|chisq\.test|cor\.test|"
    r"shapiro\.test|wilcox\.test|kruskal\.test|group_by|summarise|mutate)\s*\()"
)
_FENCED_R_BLOCK_RE = re.compile(r"```(?:r|R)\s*\n(.*?)```", re.DOTALL)


def _is_r_code_line(line: str) -> bool:
    """단일 줄이 R 파이프(`%>%`/`|>`) 또는 R 구문인지 선형 O(N)으로 판별한다 (CWE-1333 ReDoS 방어)."""
    return "%>%" in line or "|>" in line or bool(_R_LINE_RE.search(line))


def extract_r_code_from_text(text: str) -> str:
    """페이지 텍스트에서 R 코드 블록(```r ... ```) 또는 R 콘솔·스크립트 줄을 추출한다."""
    fenced_match = _FENCED_R_BLOCK_RE.search(text)
    if fenced_match and fenced_match.group(1).strip():
        return fenced_match.group(1).strip()
    r_lines = [line.rstrip() for line in text.splitlines() if _is_r_code_line(line)]
    return "\n".join(r_lines).strip()


def _rule_decision_tree(lowered_r_code: str) -> RTranslationResult | None:
    if not any(keyword in lowered_r_code for keyword in ("ctree", "rpart", "iris")):
        return None
    target_code = (
        "def classify_iris(petal_length: float, petal_width: float) -> str:\n"
        '    """R의 ctree(Species ~ ., data=iris) 조건부 추론 나무 분기 규칙을 파이썬으로 해석한 함수."""\n'
        "    if petal_length <= 1.9:\n"
        '        return "setosa"\n'
        "    if petal_width <= 1.7:\n"
        '        return "versicolor" if petal_length <= 4.8 else "versicolor/virginica"\n'
        '    return "virginica"\n\n\n'
        'if __name__ == "__main__":\n'
        "    samples = [(1.4, 0.2), (4.5, 1.5), (5.8, 2.2)]\n"
        "    for petal_length, petal_width in samples:\n"
        '        print(f"Petal({petal_length}, {petal_width}) -> {classify_iris(petal_length, petal_width)}")\n'
    )
    expected_output = (
        "Petal(1.4, 0.2) -> setosa\n"
        "Petal(4.5, 1.5) -> versicolor\n"
        "Petal(5.8, 2.2) -> virginica"
    )
    test_code = (
        "def test_classify_iris():\n"
        "    mod = load_main()\n"
        '    assert mod.classify_iris(1.4, 0.2) == "setosa"\n'
        '    assert mod.classify_iris(4.5, 1.5) == "versicolor"\n'
        '    assert mod.classify_iris(5.8, 2.2) == "virginica"\n'
    )
    return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)


def _rule_ols_regression(lowered_r_code: str) -> RTranslationResult | None:
    if not re.search(r"\blm\s*\(", lowered_r_code):
        return None
    target_code = (
        "def fit_ols_regression(x_values: list[float], y_values: list[float]) -> tuple[float, float, float]:\n"
        '    """R의 lm(y ~ x) 최소제곱 선형회귀(절편, 기울기, 결정계수 R^2)를 파이썬으로 구현한 함수."""\n'
        "    count = len(x_values)\n"
        "    mean_x = sum(x_values) / count\n"
        "    mean_y = sum(y_values) / count\n"
        "    sum_xy = sum((x_val - mean_x) * (y_val - mean_y) for x_val, y_val in zip(x_values, y_values))\n"
        "    sum_xx = sum((x_val - mean_x) ** 2 for x_val in x_values)\n"
        "    sum_yy = sum((y_val - mean_y) ** 2 for y_val in y_values)\n"
        "    slope = sum_xy / sum_xx\n"
        "    intercept = mean_y - slope * mean_x\n"
        "    r_squared = (sum_xy ** 2) / (sum_xx * sum_yy) if sum_xx * sum_yy > 0 else 1.0\n"
        "    return round(intercept, 4), round(slope, 4), round(r_squared, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        "    intercept, slope, r_squared = fit_ols_regression([1.0, 2.0, 3.0, 4.0], [3.0, 5.0, 7.0, 9.0])\n"
        '    print(f"intercept={intercept:.1f}, slope={slope:.1f}, R2={r_squared:.2f}")\n'
    )
    expected_output = "intercept=1.0, slope=2.0, R2=1.00"
    test_code = (
        "def test_fit_ols_regression():\n"
        "    mod = load_main()\n"
        "    intercept, slope, r_squared = mod.fit_ols_regression([1.0, 2.0, 3.0, 4.0], [3.0, 5.0, 7.0, 9.0])\n"
        "    assert (intercept, slope, r_squared) == (1.0, 2.0, 1.0)\n"
    )
    return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)


def _rule_logistic_glm(lowered_r_code: str) -> RTranslationResult | None:
    if not re.search(r"\bglm\s*\(", lowered_r_code):
        return None
    target_code = (
        "import math\n\n\n"
        "def predict_logistic_prob(feature_value: float, beta0: float = -2.0, beta1: float = 1.0) -> float:\n"
        '    """R의 glm(y ~ x, family=binomial) 로지스틱 시그모이드 확률 예측을 파이썬으로 구현한 함수."""\n'
        "    logit = beta0 + beta1 * feature_value\n"
        "    return round(1.0 / (1.0 + math.exp(-logit)), 4)\n\n\n"
        'if __name__ == "__main__":\n'
        "    prob_low = predict_logistic_prob(0.0)\n"
        "    prob_mid = predict_logistic_prob(2.0)\n"
        "    prob_high = predict_logistic_prob(4.0)\n"
        '    print(f"p(0)={prob_low:.4f}, p(2)={prob_mid:.4f}, p(4)={prob_high:.4f}")\n'
    )
    expected_output = "p(0)=0.1192, p(2)=0.5000, p(4)=0.8808"
    test_code = (
        "def test_predict_logistic_prob():\n"
        "    mod = load_main()\n"
        "    assert mod.predict_logistic_prob(2.0) == 0.5\n"
        "    assert mod.predict_logistic_prob(4.0) > 0.85\n"
    )
    return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)


def _rule_oneway_anova(lowered_r_code: str) -> RTranslationResult | None:
    if not re.search(r"\b(?:aov|anova)\s*\(", lowered_r_code):
        return None
    target_code = (
        "def oneway_anova_f_stat(groups: list[list[float]]) -> float:\n"
        '    """R의 aov(y ~ group) 일원배치 분산분석 F-통계량(MS_between / MS_within)을 파이썬으로 구현한 함수."""\n'
        "    all_values = [value for group in groups for value in group]\n"
        "    grand_mean = sum(all_values) / len(all_values)\n"
        "    group_count = len(groups)\n"
        "    total_count = len(all_values)\n"
        "    ss_between = sum(len(group) * ((sum(group) / len(group) - grand_mean) ** 2) for group in groups)\n"
        "    ss_within = sum(sum((value - sum(group) / len(group)) ** 2 for value in group) for group in groups)\n"
        "    ms_between = ss_between / (group_count - 1)\n"
        "    ms_within = ss_within / (total_count - group_count)\n"
        "    return round(ms_between / ms_within, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        "    f_statistic = oneway_anova_f_stat([[10.0, 12.0, 11.0], [20.0, 22.0, 21.0]])\n"
        '    print(f"F_stat={f_statistic:.1f}")\n'
    )
    expected_output = "F_stat=150.0"
    test_code = (
        "def test_oneway_anova_f_stat():\n"
        "    mod = load_main()\n"
        "    assert mod.oneway_anova_f_stat([[10.0, 12.0, 11.0], [20.0, 22.0, 21.0]]) == 150.0\n"
    )
    return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)


def _rule_two_sample_t(lowered_r_code: str) -> RTranslationResult | None:
    if "t.test" not in lowered_r_code:
        return None
    target_code = (
        "import math\n\n\n"
        "def two_sample_t_stat(sample_a: list[float], sample_b: list[float]) -> float:\n"
        '    """R의 t.test(a, b) 독립표본 t-통계량을 파이썬으로 구현한 함수."""\n'
        "    mean_a, mean_b = sum(sample_a) / len(sample_a), sum(sample_b) / len(sample_b)\n"
        "    var_a = sum((value - mean_a) ** 2 for value in sample_a) / (len(sample_a) - 1)\n"
        "    var_b = sum((value - mean_b) ** 2 for value in sample_b) / (len(sample_b) - 1)\n"
        "    standard_error = math.sqrt(var_a / len(sample_a) + var_b / len(sample_b))\n"
        "    return round((mean_a - mean_b) / standard_error, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        "    t_statistic = two_sample_t_stat([12.0, 14.0, 16.0], [6.0, 8.0, 10.0])\n"
        '    print(f"t_stat={t_statistic:.2f}")\n'
    )
    expected_output = "t_stat=3.67"
    test_code = (
        "def test_two_sample_t_stat():\n"
        "    mod = load_main()\n"
        "    assert abs(mod.two_sample_t_stat([12.0, 14.0, 16.0], [6.0, 8.0, 10.0]) - 3.6742) < 0.01\n"
    )
    return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)


def _rule_chi_square(lowered_r_code: str) -> RTranslationResult | None:
    if "chisq.test" not in lowered_r_code:
        return None
    target_code = (
        "def chisq_stat(observed: list[float], expected: list[float]) -> float:\n"
        '    """R의 chisq.test() 카이제곱 검정 통계량을 파이썬으로 구현한 함수."""\n'
        "    terms = (((obs_val - exp_val) ** 2) / exp_val for obs_val, exp_val in zip(observed, expected))\n"
        "    return round(sum(terms), 4)\n\n\n"
        'if __name__ == "__main__":\n'
        "    chi2_value = chisq_stat([30.0, 10.0], [20.0, 20.0])\n"
        '    print(f"chi2={chi2_value:.1f}")\n'
    )
    expected_output = "chi2=10.0"
    test_code = (
        "def test_chisq_stat():\n"
        "    mod = load_main()\n"
        "    assert mod.chisq_stat([30.0, 10.0], [20.0, 20.0]) == 10.0\n"
    )
    return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)


def _rule_kmeans_cluster(lowered_r_code: str) -> RTranslationResult | None:
    if not any(keyword in lowered_r_code for keyword in ("prcomp", "princomp", "kmeans", "hclust")):
        return None
    target_code = (
        "def assign_kmeans_clusters(points: list[float], centroids: tuple[float, float]) -> dict[int, list[float]]:\n"
        '    """R의 kmeans() / 군집 할당 단계를 1차원 중심점 거리 기준으로 파이썬 구현한 함수."""\n'
        "    clusters: dict[int, list[float]] = {0: [], 1: []}\n"
        "    for point in points:\n"
        "        cluster_index = 0 if abs(point - centroids[0]) <= abs(point - centroids[1]) else 1\n"
        "        clusters[cluster_index].append(point)\n"
        "    return clusters\n\n\n"
        'if __name__ == "__main__":\n'
        "    assigned = assign_kmeans_clusters([1.0, 2.0, 9.0, 10.0], (1.5, 9.5))\n"
        '    print(f"cluster0={assigned[0]}, cluster1={assigned[1]}")\n'
    )
    expected_output = "cluster0=[1.0, 2.0], cluster1=[9.0, 10.0]"
    test_code = (
        "def test_assign_kmeans_clusters():\n"
        "    mod = load_main()\n"
        "    assigned = mod.assign_kmeans_clusters([1.0, 2.0, 9.0, 10.0], (1.5, 9.5))\n"
        "    assert assigned[0] == [1.0, 2.0] and assigned[1] == [9.0, 10.0]\n"
    )
    return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)


def _default_vector_summary() -> RTranslationResult:
    target_code = (
        "def run_r_equivalent(values: list[float]) -> dict[str, float]:\n"
        '    """원서 R 코드의 벡터/요약 통계 연산을 파이썬으로 해석한 함수."""\n'
        "    count = len(values)\n"
        "    if count == 0:\n"
        '        return {"count": 0.0, "mean": 0.0, "min": 0.0, "max": 0.0}\n'
        "    mean_value = sum(values) / count\n"
        '    return {"count": float(count), "mean": round(mean_value, 4), "min": min(values), "max": max(values)}\n\n\n'
        'if __name__ == "__main__":\n'
        "    summary = run_r_equivalent([10.0, 20.0, 30.0, 40.0])\n"
        "    print(f\"count={int(summary['count'])}, mean={summary['mean']:.1f}\")\n"
    )
    expected_output = "count=4, mean=25.0"
    test_code = (
        "def test_run_r_equivalent():\n"
        "    mod = load_main()\n"
        "    result = mod.run_r_equivalent([10.0, 20.0, 30.0, 40.0])\n"
        '    assert result["mean"] == 25.0\n'
        '    assert mod.run_r_equivalent([])["count"] == 0.0\n'
    )
    return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)


R_TRANSLATION_RULES: tuple[Callable[[str], RTranslationResult | None], ...] = (  # ---- 1
    _rule_decision_tree,
    _rule_ols_regression,
    _rule_logistic_glm,
    _rule_oneway_anova,
    _rule_two_sample_t,
    _rule_chi_square,
    _rule_kmeans_cluster,
)


def translate_r_to_python(r_code: str) -> RTranslationResult:
    """원서 R 코드 스니펫을 실행 가능한 파이썬 변환 코드·예상출력·테스트로 변환한다."""
    lowered_r_code = r_code.lower()
    for rule in R_TRANSLATION_RULES:
        matched = rule(lowered_r_code)
        if matched is not None:
            return matched
    return _default_vector_summary()


# ======== 노트 ========
# 1 R 통계 함수 패턴 규칙 테이블 및 빈 벡터 폴백 불변식
#   설명: 구체 R 함수(ctree/lm/glm/aov/t.test/chisq.test/kmeans) 순차 매칭 후 기본 폴백은 빈 입력 시
#     min()/max() ValueError를 막기 위해 count==0 조기 반환을 보장한다.
#   관련: scripts/handcrafted/newbook.py, 『Code Complete 2』 §8.1
#   개념: Strategy Table · Boundary Guard
