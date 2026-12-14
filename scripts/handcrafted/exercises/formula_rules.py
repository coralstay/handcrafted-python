# ---
# title: handcrafted.exercises.formula_rules
# description: LaTeX 수식 문맥 맞춤형 파이썬 실습 합성 전략 모듈
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 335줄 단일 조건 분기 함수(synthesize_formula_exercise)를 10개 전략 규칙으로 분해해 함수 길이를 ≤65줄로 낮추고,
#   PEP 484 pitfalls 튜플 계약 및 호스트·생성 코드 템플릿 양쪽의 축약 변수명을 명확히 정제한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.10 (Decompose Conditional / Replace Conditional with Polymorphism),
#   스티브 맥코넬 『Code Complete 2』 §7·§11.7, 더스틴 보즈웰·트레버 파우커 『읽기 쉬운 코드』 Ch.2~3,
#   PEP 8 (https://peps.python.org/pep-0008/), PEP 484 (https://peps.python.org/pep-0484/).
# [동작] 원문 수식과 문맥 텍스트를 ExerciseContext에 담아 FORMULA_RULES를 순차 탐색하고,
#   일치 규칙이 없으면 벡터 L2 노름·표준화 Z-점수 기본 실습 명세를 반환한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_advanced_quality.py 전수 통과.
# [한계] 정규식 기반 수식 패턴 분류이므로 미등록 특수 기호 수식은 벡터 Z-점수 기본 규칙으로 폴백한다.

"""LaTeX 수식 문맥 맞춤형 파이썬 실습 합성 전략 모듈."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence

from handcrafted.exercises.models import ContextualExerciseSpec, ExerciseContext, ExerciseRule


def _formula_mul_backprop(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"\\frac\{\\partial\s*z\}\{\\partial\s*x\}\s*&?=\s*y|곱셈\s*노드.*역전파", context.formula_text):
        return None
    seed = context.formula_seed
    x_value, y_value, upstream_grad = float(seed), float(seed + 3), 2.0
    grad_x, grad_y = upstream_grad * y_value, upstream_grad * x_value
    product = round(x_value * y_value, 4)
    code = (
        "def mul_layer_backward(x_value: float, y_value: float, upstream_grad: float) -> tuple[float, float, float]:\n"
        '    """곱셈 노드 순전파(z = x * y)와 입력 신호를 서로 바꾼 역전파(gx = dout * y, gy = dout * x)를 계산한다."""\n'
        "    product = x_value * y_value\n"
        "    grad_x = upstream_grad * y_value\n"
        "    grad_y = upstream_grad * x_value\n"
        "    return round(product, 4), round(grad_x, 4), round(grad_y, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    product, grad_x, grad_y = mul_layer_backward({x_value}, {y_value}, {upstream_grad})\n"
        '    print(f"z={product}, gx={grad_x}, gy={grad_y}")\n'
    )
    expected = f"z={product}, gx={round(grad_x, 4)}, gy={round(grad_y, 4)}"
    test = (
        "def test_mul_layer_backward():\n"
        "    mod = load_main()\n"
        f"    assert mod.mul_layer_backward({x_value}, {y_value}, {upstream_grad}) == "
        f"({product}, {round(grad_x, 4)}, {round(grad_y, 4)})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="formula_mul_backprop",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=(
            f"원서 p.{context.page}의 곱셈 노드 미분 수식($\\partial z/\\partial x = y, "
            "$\\partial z/\\partial y = x$)을 순전파·역전파 함수로 직접 구현합니다."
        ),
        pitfalls=(
            "곱셈 계층의 역전파는 순전파 당시의 입력값 x, y를 캐시해 두었다가 서로 위치를 바꾸어 상류 미분(dout)에 곱해야 합니다.",
        ),
    )


def _formula_sin_higher_grad(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"\\sin|\\cos|2차\s*미분|고차\s*미분", context.formula_text):
        return None
    x_radians = round(math.pi / (context.formula_seed + 1), 6)
    sin_value = round(math.sin(x_radians), 4)
    first_derivative = round(math.cos(x_radians), 4)
    second_derivative = round(-math.sin(x_radians), 4)
    code = (
        "import math\n\n\n"
        "def sin_higher_order_derivatives(angle_rad: float) -> tuple[float, float, float]:\n"
        '    """y = sin(x)의 함수값, 1차 도함수(cos x), 2차 도함수(-sin x)를 계산한다."""\n'
        "    sin_value = math.sin(angle_rad)\n"
        "    first_grad = math.cos(angle_rad)\n"
        "    second_grad = -math.sin(angle_rad)\n"
        "    return round(sin_value, 4), round(first_grad, 4), round(second_grad, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    sin_value, first_grad, second_grad = sin_higher_order_derivatives({x_radians})\n"
        '    print(f"y={sin_value}, dy={first_grad}, d2y={second_grad}")\n'
    )
    expected = f"y={sin_value}, dy={first_derivative}, d2y={second_derivative}"
    test = (
        "def test_sin_higher_order_derivatives():\n"
        "    mod = load_main()\n"
        f"    assert mod.sin_higher_order_derivatives({x_radians}) == ({sin_value}, {first_derivative}, {second_derivative})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="formula_sin_higher_grad",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=(
            f"원서 p.{context.page}의 삼각함수 미분 및 고차 미분"
            "($y=\\sin x \\Rightarrow y'=\\cos x \\Rightarrow y''=-\\sin x$) 관계를 수치적으로 검증합니다."
        ),
        pitfalls=(
            "sin(x)를 두 번 미분하면 부호가 반전된 -sin(x)가 되며, 계산 그래프에서는 역전파 그래프를 다시 역전파하여 구합니다.",
        ),
    )


def _formula_combinations(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"\\binom|조합|부분집합.*개수|이항분포", context.formula_text):
        return None
    feature_count = context.formula_seed + 5
    select_count = 3
    combination_count = math.comb(feature_count, select_count)
    total_subsets = (1 << feature_count) - 1
    code = (
        "import math\n\n\n"
        "def count_feature_subsets(num_features: int, select_count: int) -> tuple[int, int]:\n"
        '    """n개 특징 중 크기 k인 부분집합 개수 C(n, k)와 공집합을 제외한 전체 부분집합 수를 계산한다."""\n'
        "    subset_count = math.comb(num_features, select_count)\n"
        "    all_non_empty = (2 ** num_features) - 1\n"
        "    return subset_count, all_non_empty\n\n\n"
        'if __name__ == "__main__":\n'
        f"    subset_count, total_non_empty = count_feature_subsets({feature_count}, {select_count})\n"
        '    print(f"comb={subset_count}, total_non_empty={total_non_empty}")\n'
    )
    expected = f"comb={combination_count}, total_non_empty={total_subsets}"
    test = (
        "def test_count_feature_subsets():\n"
        "    mod = load_main()\n"
        f"    assert mod.count_feature_subsets({feature_count}, {select_count}) == ({combination_count}, {total_subsets})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="formula_combinations",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 이항계수 $\\binom{{n}}{{k}}$ 및 특징 부분집합 조합 폭발 현상을 파이썬 `math.comb`로 계산합니다.",
        pitfalls=(
            "특징 수 n이 커질 때 부분집합 수 2^n이 지수적으로 증가하므로 전수 탐색 시 과적합과 계산 비용에 주의해야 합니다.",
        ),
    )


def _formula_softmax(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"softmax|\\sum.*\\exp|소프트맥스", context.formula_text, re.I):
        return None
    seed = context.formula_seed
    logit_values = [1000.0, 1001.0, float(1000 + seed)]
    max_logit = max(logit_values)
    shifted_exps = [math.exp(value - max_logit) for value in logit_values]  # ---- 1
    exp_sum = sum(shifted_exps)
    probabilities = [round(value / exp_sum, 4) for value in shifted_exps]
    code = (
        "import numpy as np\n\n\n"
        "def stable_softmax(logits: list[float]) -> tuple[list[float], float]:\n"
        '    """최댓값 차감(max-shift)으로 지수 오버플로를 방지한 소프트맥스 확률 분포를 계산한다."""\n'
        "    logit_array = np.asarray(logits, dtype=np.float64)\n"
        "    shifted_logits = logit_array - np.max(logit_array)\n"
        "    exp_values = np.exp(shifted_logits)\n"
        "    probabilities = exp_values / np.sum(exp_values)\n"
        "    return [round(float(prob), 4) for prob in probabilities], round(float(np.sum(probabilities)), 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    probabilities, total = stable_softmax([1000.0, 1001.0, {1000 + seed}.0])\n"
        '    print(f"probs={probabilities}, sum={total}")\n'
    )
    expected = f"probs={probabilities}, sum=1.0"
    test = (
        "def test_stable_softmax():\n"
        "    mod = load_main()\n"
        f"    probabilities, total = mod.stable_softmax([1000.0, 1001.0, {1000 + seed}.0])\n"
        f"    assert probabilities == {probabilities!r}\n"
        "    assert total == 1.0\n"
    )
    return ContextualExerciseSpec(
        topic_tag="formula_softmax",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 소프트맥스(Softmax) 정규화 수식을 수치적으로 안정적인 `x - max(x)` 형태로 구현합니다.",
        pitfalls=(
            "큰 입력값(예: 1000)에 곧바로 exp()를 취하면 inf 오버플로가 발생하므로 반드시 최댓값을 먼저 빼야 합니다.",
        ),
    )


def _formula_sigmoid(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"sigmoid|1\s*/\s*\(1\s*\+\s*e\^|\\frac\{1\}\{1\s*\+\s*e|시그모이드|로지스틱|승산비|오즈", context.formula_text, re.I):
        return None
    logit_input = float(context.formula_seed - 1)
    raw_sigmoid = 1.0 / (1.0 + math.exp(-logit_input))
    sigmoid_value = round(raw_sigmoid, 4)
    local_grad = round(raw_sigmoid * (1.0 - raw_sigmoid), 4)
    code = (
        "import math\n\n\n"
        "def sigmoid_and_derivative(logit: float) -> tuple[float, float]:\n"
        '    """시그모이드 확률 s = 1 / (1 + exp(-z))와 국소 미분 s * (1 - s)를 계산한다."""\n'
        "    probability = 1.0 / (1.0 + math.exp(-logit))\n"
        "    local_grad = probability * (1.0 - probability)\n"
        "    return round(probability, 4), round(local_grad, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    probability, local_grad = sigmoid_and_derivative({logit_input})\n"
        '    print(f"sigmoid={probability}, grad={local_grad}")\n'
    )
    expected = f"sigmoid={sigmoid_value}, grad={local_grad}"
    test = (
        "def test_sigmoid_and_derivative():\n"
        "    mod = load_main()\n"
        f"    assert mod.sigmoid_and_derivative({logit_input}) == ({sigmoid_value}, {local_grad})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="formula_sigmoid",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 시그모이드(로지스틱) 변환 수식과 도함수 성질을 파이썬으로 검증합니다.",
        pitfalls=(
            "시그모이드의 미분 최댓값은 z=0에서 0.25이므로 깊은 층을 쌓으면 기울기 소실(Vanishing Gradient)이 발생할 수 있습니다.",
        ),
    )


def _formula_entropy_gini(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"교차\s*엔트로피|cross[- ]?entropy|엔트로피|지니|gini|\\log_?2?\s*p", context.formula_text, re.I):
        return None
    first_probability = round(1.0 / context.formula_seed, 4)
    second_probability = round(1.0 - first_probability, 4)
    entropy_value = round(
        -(first_probability * math.log2(first_probability) + second_probability * math.log2(second_probability)), 4
    )
    gini_value = round(1.0 - (first_probability ** 2 + second_probability ** 2), 4)
    code = (
        "import math\n\n\n"
        "def compute_entropy_and_gini(probabilities: list[float]) -> tuple[float, float]:\n"
        '    """클래스 확률 분포의 섀넌 엔트로피(-sum p log2 p)와 지니 불순도(1 - sum p^2)를 계산한다."""\n'
        "    entropy = -sum(prob * math.log2(prob) for prob in probabilities if prob > 0.0)\n"
        "    gini = 1.0 - sum(prob * prob for prob in probabilities)\n"
        "    return round(entropy, 4), round(gini, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    entropy_value, gini_value = compute_entropy_and_gini([{first_probability}, {second_probability}])\n"
        '    print(f"entropy={entropy_value}, gini={gini_value}")\n'
    )
    expected = f"entropy={entropy_value}, gini={gini_value}"
    test = (
        "def test_compute_entropy_and_gini():\n"
        "    mod = load_main()\n"
        f"    assert mod.compute_entropy_and_gini([{first_probability}, {second_probability}]) == "
        f"({entropy_value}, {gini_value})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="formula_entropy_gini",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 정보 엔트로피·불순도 수식을 확률 벡터에 대해 직접 계산합니다.",
        pitfalls=(
            "확률 p=0인 항에서 math.log2(0)을 호출하면 ValueError가 발생하므로 p > 0 조건(또는 작은 epsilon 1e-12)을 적용해야 합니다.",
        ),
    )


def _formula_rmse_rmsle(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"MSE|RMSE|RMSLE|MAE|오차제곱합|평균제곱오차|잔차제곱합|RSS|SSR", context.formula_text, re.I):
        return None
    seed = context.formula_seed
    true_values = [10.0, 20.0, 30.0]
    predicted_values = [10.0 + seed, 20.0 - seed, 30.0 + seed]
    rmse = round(
        math.sqrt(
            sum((true_value - predicted_value) ** 2 for true_value, predicted_value in zip(true_values, predicted_values))
            / 3.0
        ),
        4,
    )
    rmsle = round(
        math.sqrt(
            sum(
                (math.log1p(true_value) - math.log1p(predicted_value)) ** 2
                for true_value, predicted_value in zip(true_values, predicted_values)
            )
            / 3.0
        ),
        4,
    )
    code = (
        "import numpy as np\n\n\n"
        "def compute_rmse_and_rmsle(y_true: list[float], y_pred: list[float]) -> tuple[float, float]:\n"
        '    """실젯값과 예측값 사이의 RMSE와 로그 스케일 오차 RMSLE(log1p 사용)를 계산한다."""\n'
        "    true_array = np.asarray(y_true, dtype=np.float64)\n"
        "    pred_array = np.asarray(y_pred, dtype=np.float64)\n"
        "    rmse = float(np.sqrt(np.mean((true_array - pred_array) ** 2)))\n"
        "    rmsle = float(np.sqrt(np.mean((np.log1p(true_array) - np.log1p(pred_array)) ** 2)))\n"
        "    return round(rmse, 4), round(rmsle, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    rmse_value, rmsle_value = compute_rmse_and_rmsle({true_values!r}, {predicted_values!r})\n"
        '    print(f"rmse={rmse_value}, rmsle={rmsle_value}")\n'
    )
    expected = f"rmse={rmse}, rmsle={rmsle}"
    test = (
        "def test_compute_rmse_and_rmsle():\n"
        "    mod = load_main()\n"
        f"    assert mod.compute_rmse_and_rmsle({true_values!r}, {predicted_values!r}) == ({rmse}, {rmsle})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="formula_rmse_rmsle",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 회귀 오차 평가 수식(RMSE / RMSLE)을 `np.log1p`를 이용해 안전하게 구현합니다.",
        pitfalls=(
            "0이 포함될 수 있는 타깃에 np.log(y)를 직접 쓰면 -inf가 발생하므로 반드시 np.log1p(y) (= log(y + 1))를 사용해야 합니다.",
        ),
    )


def _formula_bayes(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"P\s*\(\s*[A-Za-z]\s*\|\s*[A-Za-z]\s*\)|베이즈|사후확률|사전확률|조건부\s*확률", context.formula_text):
        return None
    prior_probability = round(0.01 * context.formula_seed, 4)
    sensitivity = 0.95
    false_positive_rate = 0.05
    posterior = round(
        (sensitivity * prior_probability)
        / (sensitivity * prior_probability + false_positive_rate * (1.0 - prior_probability)),
        4,
    )
    code = (
        "def bayes_posterior(prior: float, sensitivity: float, false_positive_rate: float) -> float:\n"
        '    """베이즈 정리 P(A|B) = P(B|A)P(A) / [P(B|A)P(A) + P(B|~A)P(~A)]로 사후확률을 계산한다."""\n'
        "    evidence = sensitivity * prior + false_positive_rate * (1.0 - prior)\n"
        "    return round((sensitivity * prior) / evidence, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    posterior_prob = bayes_posterior({prior_probability}, 0.95, 0.05)\n"
        '    print(f"posterior={posterior_prob}")\n'
    )
    expected = f"posterior={posterior}"
    test = (
        "def test_bayes_posterior():\n"
        "    mod = load_main()\n"
        f"    assert mod.bayes_posterior({prior_probability}, 0.95, 0.05) == {posterior}\n"
    )
    return ContextualExerciseSpec(
        topic_tag="formula_bayes",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 조건부 확률 및 베이즈 정리 수식을 사후확률 업데이트 함수로 구현합니다.",
        pitfalls=(
            "기저율(사전확률 P(A))이 낮을 때는 검사 민감도가 높아도 오탐률 P(B|~A)로 인해 사후확률이 생각보다 낮아지는 기저율 오류에 유의해야 합니다.",
        ),
    )


def _formula_big_o(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if not re.search(r"O\s*\(\s*[nN1\\log]|시간\s*복잡도|공간\s*복잡도|점근적", context.formula_text):
        return None
    input_size = 16 * context.formula_seed
    log_steps = round(math.log2(input_size), 2)
    nlogn_steps = round(input_size * math.log2(input_size), 2)
    quadratic_steps = input_size * input_size
    code = (
        "import math\n\n\n"
        "def compare_asymptotic_costs(input_size: int) -> tuple[float, float, int]:\n"
        '    """입력 크기 n에 대한 O(log n), O(n log n), O(n^2) 연산 횟수 스케일을 비교한다."""\n'
        "    return round(math.log2(input_size), 2), round(input_size * math.log2(input_size), 2), input_size * input_size\n\n\n"
        'if __name__ == "__main__":\n'
        f"    log_steps, nlogn_steps, quadratic_steps = compare_asymptotic_costs({input_size})\n"
        '    print(f"log2={log_steps}, nlogn={nlogn_steps}, n2={quadratic_steps}")\n'
    )
    expected = f"log2={log_steps}, nlogn={nlogn_steps}, n2={quadratic_steps}"
    test = (
        "def test_compare_asymptotic_costs():\n"
        "    mod = load_main()\n"
        f"    assert mod.compare_asymptotic_costs({input_size}) == ({log_steps}, {nlogn_steps}, {quadratic_steps})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="formula_big_o",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}에서 다루는 점근적 시간·공간 복잡도 수식의 입력 크기별 증가율을 수치로 검증합니다.",
        pitfalls=(
            "상수 계수보다 차수(O(n log n) vs O(n^2))가 대규모 입력에서의 실행 시간 한계(TLE 여부)를 결정합니다.",
        ),
    )


def _formula_vector_zscore(context: ExerciseContext) -> ContextualExerciseSpec:
    seed = context.formula_seed
    sample_values = [float(seed), float(seed + 2), float(seed + 4), float(seed + 6)]
    mean_value = sum(sample_values) / len(sample_values)
    std_value = math.sqrt(sum((value - mean_value) ** 2 for value in sample_values) / len(sample_values))
    last_zscore = round((sample_values[-1] - mean_value) / std_value, 4)
    l2_norm = round(math.sqrt(sum(value * value for value in sample_values)), 4)
    code = (
        "import numpy as np\n\n\n"
        "def evaluate_vector_norm_and_zscore(values: list[float]) -> tuple[float, float]:\n"
        '    """수치 벡터의 L2 노름(||x||_2)과 마지막 원소의 표준화 Z-점수((x - mu) / sigma)를 계산한다."""\n'
        "    vector = np.asarray(values, dtype=np.float64)\n"
        "    l2_norm = float(np.linalg.norm(vector))\n"
        "    last_zscore = float((vector[-1] - np.mean(vector)) / np.std(vector))\n"
        "    return round(l2_norm, 4), round(last_zscore, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    l2_norm, last_zscore = evaluate_vector_norm_and_zscore({sample_values!r})\n"
        '    print(f"l2_norm={l2_norm}, z_last={last_zscore}")\n'
    )
    expected = f"l2_norm={l2_norm}, z_last={last_zscore}"
    test = (
        "def test_evaluate_vector_norm_and_zscore():\n"
        "    mod = load_main()\n"
        f"    assert mod.evaluate_vector_norm_and_zscore({sample_values!r}) == ({l2_norm}, {last_zscore})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="formula_vector_zscore",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 수식 표현을 바탕으로 수치 벡터의 L2 크기와 표준화 점수를 NumPy로 계산합니다.",
        pitfalls=(
            "모표준편차(ddof=0)와 표본표준편차(ddof=1)는 분모가 n과 n-1로 다르므로 분석 목적에 맞는 ddof 설정을 확인해야 합니다.",
        ),
    )


FORMULA_RULES: tuple[ExerciseRule, ...] = (
    _formula_mul_backprop,
    _formula_sin_higher_grad,
    _formula_combinations,
    _formula_softmax,
    _formula_sigmoid,
    _formula_entropy_gini,
    _formula_rmse_rmsle,
    _formula_bayes,
    _formula_big_o,
)


def synthesize_formula_exercise(
    context: ExerciseContext | None = None,
    *,
    formulas: Sequence[str] = (),
    **legacy_fields: object,
) -> ContextualExerciseSpec:
    """원문 문단의 LaTeX 수식과 본문 맥락에 대응하는 실제 수치 계산 코드를 생성한다."""
    if context is None:
        full_text = str(legacy_fields.get("full_context", legacy_fields.get("full_ctx", "")))  # ---- 2
        context = ExerciseContext(
            book_name=str(legacy_fields.get("book_name", "")),
            page=int(legacy_fields.get("page", 1)),  # type: ignore[arg-type]
            unit_num=int(legacy_fields.get("unit_num", 1)),  # type: ignore[arg-type]
            section_title=str(legacy_fields.get("section_title", "")),
            title=str(legacy_fields.get("title", "")),
            full_context=full_text,
            formulas=tuple(formulas),
        )
    for rule in FORMULA_RULES:
        spec = rule(context)
        if spec is not None:
            return spec
    return _formula_vector_zscore(context)


# ======== 노트 ========
# 1 Softmax 최댓값 차감(Log-Sum-Exp Shift) 수치 안정성
#   설명: 큰 로짓(1000+)에 직접 exp()를 적용하면 float64 오버플로(inf/nan)가 발생하므로 max(logits)를 먼저 차감한다.
#   관련: 『밑바닥부터 시작하는 딥러닝』 Ch.3.5.2, IEEE 754-2019
#   개념: Numerical Stability · Max-Shift Softmax
# 2 레거시 키워드 인자(full_ctx) 하위 호환 브리지
#   설명: 기존 context_exercises.synthesize_formula_exercise(..., full_ctx=...) 호출자를 깨지 않고 ExerciseContext로 변환한다.
#   관련: scripts/handcrafted/context_exercises.py, 『레거시코드활용전략』 Ch.4
#   개념: Backward-Compatible Seam
