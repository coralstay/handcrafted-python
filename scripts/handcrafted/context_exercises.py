"""도서 문맥(장·절·페이지·수식·표·원문 코드) 맞춤형 실습 코드·해설·주의사항 합성 라이브러리.

기계적인 플레이스홀더(`review_paragraph_concepts`, `evaluate_formula_terms`, `summarize_table`)를
완전히 제거하고, 각 도서의 해당 페이지 맥락(알고리즘, 파이썬 데이터모델, 계산그래프/딥러닝,
머신러닝/통계검정, Pandas/NumPy/Scikit-Learn/SciPy/PyTorch, RAG/LLM 양자화·평가, 데이터 거버넌스)에
정확히 부합하는 결정론적 실행 코드(`target_code`), 검증 테스트(`test_code`), 학습 목표(`problem`),
단계별 가이드(`steps`), 실전 주의사항(`pitfalls`)을 생성한다.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ContextualExerciseSpec:
    """도서 맥락 분석으로부터 생성된 맞춤형 실습 명세."""

    topic_tag: str
    target_code: str
    expected_output: str
    test_code: str
    problem_note: str
    pitfalls: list[str]


def _parse_md_table(table_md: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for raw_line in table_md.splitlines():
        s = raw_line.strip()
        if not (s.startswith("|") and s.endswith("|")):
            continue
        if re.match(r"^\|\s*[:\-| ]+\|\s*$", s):
            continue
        cells = [re.sub(r"<br\s*/?>|\*\*", " ", c).strip() for c in s.strip("|").split("|")]
        if any(cells):
            rows.append(cells)
    return rows


# =============================================================================
# 1. 수식(Formula) 기반 실제 수학·과학 파이썬 구현 합성기
# =============================================================================
def synthesize_formula_exercise(
    *,
    book_name: str,
    page: int,
    unit_num: int,
    section_title: str,
    title: str,
    full_ctx: str,
    formulas: list[str],
) -> ContextualExerciseSpec:
    """원문 문단의 LaTeX 수식과 본문 맥락에 대응하는 실제 수치 계산 코드를 생성한다."""
    f_joined = " ".join(formulas) + " " + full_ctx
    k = ((page + unit_num) % 4) + 2  # 2, 3, 4, 5 결정론적 파라미터

    # 1) 곱셈 계층 역전파 (dz/dx = y, dz/dy = x)
    if re.search(r"\\frac\{\\partial\s*z\}\{\\partial\s*x\}\s*&?=\s*y|곱셈\s*노드.*역전파", f_joined):
        x_v, y_v, dout = float(k), float(k + 3), 2.0
        gx, gy = dout * y_v, dout * x_v
        code = (
            "def mul_layer_backward(x: float, y: float, dout: float) -> tuple[float, float, float]:\n"
            '    """곱셈 노드 순전파(z = x * y)와 입력 신호를 서로 바꾼 역전파(gx = dout * y, gy = dout * x)를 계산한다."""\n'
            "    z = x * y\n"
            "    gx = dout * y\n"
            "    gy = dout * x\n"
            "    return round(z, 4), round(gx, 4), round(gy, 4)\n\n\n"
            'if __name__ == "__main__":\n'
            f"    z, gx, gy = mul_layer_backward({x_v}, {y_v}, {dout})\n"
            '    print(f"z={z}, gx={gx}, gy={gy}")\n'
        )
        out = f"z={round(x_v * y_v, 4)}, gx={round(gx, 4)}, gy={round(gy, 4)}"
        test = (
            "def test_mul_layer_backward():\n"
            "    mod = load_main()\n"
            f"    assert mod.mul_layer_backward({x_v}, {y_v}, {dout}) == ({round(x_v * y_v, 4)}, {round(gx, 4)}, {round(gy, 4)})\n"
        )
        return ContextualExerciseSpec(
            topic_tag="formula_mul_backprop",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 곱셈 노드 미분 수식($\\partial z/\\partial x = y, \\partial z/\\partial y = x$)을 순전파·역전파 함수로 직접 구현합니다.",
            pitfalls=["곱셈 계층의 역전파는 순전파 당시의 입력값 x, y를 캐시해 두었다가 서로 위치를 바꾸어 상류 미분(dout)에 곱해야 합니다."],
        )

    # 2) 삼각함수(sin/cos) 미분 및 2차 고차 미분
    if re.search(r"\\sin|\\cos|2차\s*미분|고차\s*미분", f_joined):
        x_rad = round(math.pi / (k + 1), 6)
        y_val = round(math.sin(x_rad), 4)
        dy = round(math.cos(x_rad), 4)
        d2y = round(-math.sin(x_rad), 4)
        code = (
            "import math\n\n\n"
            "def sin_higher_order_derivatives(x: float) -> tuple[float, float, float]:\n"
            '    """y = sin(x)의 함수값, 1차 도함수(cos x), 2차 도함수(-sin x)를 계산한다."""\n'
            "    y = math.sin(x)\n"
            "    first_grad = math.cos(x)\n"
            "    second_grad = -math.sin(x)\n"
            "    return round(y, 4), round(first_grad, 4), round(second_grad, 4)\n\n\n"
            'if __name__ == "__main__":\n'
            f"    y, g1, g2 = sin_higher_order_derivatives({x_rad})\n"
            '    print(f"y={y}, dy={g1}, d2y={g2}")\n'
        )
        out = f"y={y_val}, dy={dy}, d2y={d2y}"
        test = (
            "def test_sin_higher_order_derivatives():\n"
            "    mod = load_main()\n"
            f"    assert mod.sin_higher_order_derivatives({x_rad}) == ({y_val}, {dy}, {d2y})\n"
        )
        return ContextualExerciseSpec(
            topic_tag="formula_sin_higher_grad",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 삼각함수 미분 및 고차 미분($y=\\sin x \\Rightarrow y'=\\cos x \\Rightarrow y''=-\\sin x$) 관계를 수치적으로 검증합니다.",
            pitfalls=["sin(x)를 두 번 미분하면 부호가 반전된 -sin(x)가 되며, 계산 그래프에서는 역전파 그래프를 다시 역전파하여 구합니다."],
        )

    # 3) 조합 C(n, k) / 이항계수 / 부분집합 개수
    if re.search(r"\\binom|조합|부분집합.*개수|이항분포", f_joined):
        n_v = k + 5  # 7..10
        r_v = 3
        comb_val = math.comb(n_v, r_v)
        total_subsets = (1 << n_v) - 1
        code = (
            "import math\n\n\n"
            "def count_feature_subsets(n_features: int, k_select: int) -> tuple[int, int]:\n"
            '    """n개 특징 중 크기 k인 부분집합 개수 C(n, k)와 공집합을 제외한 전체 부분집합 수를 계산한다."""\n'
            "    k_subsets = math.comb(n_features, k_select)\n"
            "    all_non_empty = (2 ** n_features) - 1\n"
            "    return k_subsets, all_non_empty\n\n\n"
            'if __name__ == "__main__":\n'
            f"    ck, total = count_feature_subsets({n_v}, {r_v})\n"
            '    print(f"comb={ck}, total_non_empty={total}")\n'
        )
        out = f"comb={comb_val}, total_non_empty={total_subsets}"
        test = (
            "def test_count_feature_subsets():\n"
            "    mod = load_main()\n"
            f"    assert mod.count_feature_subsets({n_v}, {r_v}) == ({comb_val}, {total_subsets})\n"
        )
        return ContextualExerciseSpec(
            topic_tag="formula_combinations",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 이항계수 $\\binom{{n}}{{k}}$ 및 특징 부분집합 조합 폭발 현상을 파이썬 `math.comb`로 계산합니다.",
            pitfalls=["특징 수 n이 커질 때 부분집합 수 2^n이 지수적으로 증가하므로 전수 탐색 시 과적합과 계산 비용에 주의해야 합니다."],
        )

    # 4) Softmax / Log-Sum-Exp 오버플로 방지
    if re.search(r"softmax|\\sum.*\\exp|소프트맥스", f_joined, re.I):
        code = (
            "import numpy as np\n\n\n"
            "def stable_softmax(logits: list[float]) -> tuple[list[float], float]:\n"
            '    """최댓값 차감(max-shift)으로 지수 오버플로를 방지한 소프트맥스 확률 분포를 계산한다."""\n'
            "    x = np.asarray(logits, dtype=np.float64)\n"
            "    shifted = x - np.max(x)\n"
            "    exp_x = np.exp(shifted)\n"
            "    probs = exp_x / np.sum(exp_x)\n"
            "    return [round(float(p), 4) for p in probs], round(float(np.sum(probs)), 4)\n\n\n"
            'if __name__ == "__main__":\n'
            f"    probs, total = stable_softmax([1000.0, 1001.0, {1000 + k}.0])\n"
            '    print(f"probs={probs}, sum={total}")\n'
        )
        arr = [1000.0, 1001.0, float(1000 + k)]
        m = max(arr)
        exps = [math.exp(v - m) for v in arr]
        s = sum(exps)
        p_list = [round(v / s, 4) for v in exps]
        out = f"probs={p_list}, sum=1.0"
        test = (
            "def test_stable_softmax():\n"
            "    mod = load_main()\n"
            f"    probs, total = mod.stable_softmax([1000.0, 1001.0, {1000 + k}.0])\n"
            f"    assert probs == {p_list!r}\n"
            "    assert total == 1.0\n"
        )
        return ContextualExerciseSpec(
            topic_tag="formula_softmax",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 소프트맥스(Softmax) 정규화 수식을 수치적으로 안정적인 `x - max(x)` 형태로 구현합니다.",
            pitfalls=["큰 입력값(예: 1000)에 곧바로 exp()를 취하면 inf 오버플로가 발생하므로 반드시 최댓값을 먼저 빼야 합니다."],
        )

    # 5) Sigmoid / 로지스틱 함수
    if re.search(r"sigmoid|1\s*/\s*\(1\s*\+\s*e\^|\\frac\{1\}\{1\s*\+\s*e|시그모이드|로지스틱|승산비|오즈", f_joined, re.I):
        z_val = float(k - 1)
        sig = round(1.0 / (1.0 + math.exp(-z_val)), 4)
        grad = round((1.0 / (1.0 + math.exp(-z_val))) * (1.0 - 1.0 / (1.0 + math.exp(-z_val))), 4)
        code = (
            "import math\n\n\n"
            "def sigmoid_and_derivative(z: float) -> tuple[float, float]:\n"
            '    """시그모이드 확률 s = 1 / (1 + exp(-z))와 국소 미분 s * (1 - s)를 계산한다."""\n'
            "    s = 1.0 / (1.0 + math.exp(-z))\n"
            "    ds = s * (1.0 - s)\n"
            "    return round(s, 4), round(ds, 4)\n\n\n"
            'if __name__ == "__main__":\n'
            f"    s, ds = sigmoid_and_derivative({z_val})\n"
            '    print(f"sigmoid={s}, grad={ds}")\n'
        )
        out = f"sigmoid={sig}, grad={grad}"
        test = (
            "def test_sigmoid_and_derivative():\n"
            "    mod = load_main()\n"
            f"    assert mod.sigmoid_and_derivative({z_val}) == ({sig}, {grad})\n"
        )
        return ContextualExerciseSpec(
            topic_tag="formula_sigmoid",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 시그모이드(로지스틱) 변환 수식과 도함수 성질을 파이썬으로 검증합니다.",
            pitfalls=["시그모이드의 미분 최댓값은 z=0에서 0.25이므로 깊은 층을 쌓으면 기울기 소실(Vanishing Gradient)이 발생할 수 있습니다."],
        )

    # 6) 교차 엔트로피 / 엔트로피 / 지니 불순도
    if re.search(r"교차\s*엔트로피|cross[- ]?entropy|엔트로피|지니|gini|\\log_?2?\s*p", f_joined, re.I):
        p1 = round(1.0 / k, 4)
        p2 = round(1.0 - p1, 4)
        ent = round(-(p1 * math.log2(p1) + p2 * math.log2(p2)), 4)
        gini = round(1.0 - (p1 ** 2 + p2 ** 2), 4)
        code = (
            "import math\n\n\n"
            "def compute_entropy_and_gini(probs: list[float]) -> tuple[float, float]:\n"
            '    """클래스 확률 분포의 섀넌 엔트로피(-sum p log2 p)와 지니 불순도(1 - sum p^2)를 계산한다."""\n'
            "    entropy = -sum(p * math.log2(p) for p in probs if p > 0.0)\n"
            "    gini = 1.0 - sum(p * p for p in probs)\n"
            "    return round(entropy, 4), round(gini, 4)\n\n\n"
            'if __name__ == "__main__":\n'
            f"    h, g = compute_entropy_and_gini([{p1}, {p2}])\n"
            '    print(f"entropy={h}, gini={g}")\n'
        )
        out = f"entropy={ent}, gini={gini}"
        test = (
            "def test_compute_entropy_and_gini():\n"
            "    mod = load_main()\n"
            f"    assert mod.compute_entropy_and_gini([{p1}, {p2}]) == ({ent}, {gini})\n"
        )
        return ContextualExerciseSpec(
            topic_tag="formula_entropy_gini",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 정보 엔트로피·불순도 수식을 확률 벡터에 대해 직접 계산합니다.",
            pitfalls=["확률 p=0인 항에서 math.log2(0)을 호출하면 ValueError가 발생하므로 p > 0 조건(또는 작은 epsilon 1e-12)을 적용해야 합니다."],
        )

    # 7) MSE / RMSE / RMSLE / MAE 회귀 손실 수식
    if re.search(r"MSE|RMSE|RMSLE|MAE|오차제곱합|평균제곱오차|잔차제곱합|RSS|SSR", f_joined, re.I):
        y_t = [10.0, 20.0, 30.0]
        y_p = [10.0 + k, 20.0 - k, 30.0 + k]
        rmse = round(math.sqrt(sum((a - b) ** 2 for a, b in zip(y_t, y_p, strict=True)) / 3.0), 4)
        rmsle = round(math.sqrt(sum((math.log1p(a) - math.log1p(b)) ** 2 for a, b in zip(y_t, y_p, strict=True)) / 3.0), 4)
        code = (
            "import numpy as np\n\n\n"
            "def compute_rmse_and_rmsle(y_true: list[float], y_pred: list[float]) -> tuple[float, float]:\n"
            '    """실젯값과 예측값 사이의 RMSE와 로그 스케일 오차 RMSLE(log1p 사용)를 계산한다."""\n'
            "    yt = np.asarray(y_true, dtype=np.float64)\n"
            "    yp = np.asarray(y_pred, dtype=np.float64)\n"
            "    rmse = float(np.sqrt(np.mean((yt - yp) ** 2)))\n"
            "    rmsle = float(np.sqrt(np.mean((np.log1p(yt) - np.log1p(yp)) ** 2)))\n"
            "    return round(rmse, 4), round(rmsle, 4)\n\n\n"
            'if __name__ == "__main__":\n'
            f"    rmse_v, rmsle_v = compute_rmse_and_rmsle({y_t!r}, {y_p!r})\n"
            '    print(f"rmse={rmse_v}, rmsle={rmsle_v}")\n'
        )
        out = f"rmse={rmse}, rmsle={rmsle}"
        test = (
            "def test_compute_rmse_and_rmsle():\n"
            "    mod = load_main()\n"
            f"    assert mod.compute_rmse_and_rmsle({y_t!r}, {y_p!r}) == ({rmse}, {rmsle})\n"
        )
        return ContextualExerciseSpec(
            topic_tag="formula_rmse_rmsle",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 회귀 오차 평가 수식(RMSE / RMSLE)을 `np.log1p`를 이용해 안전하게 구현합니다.",
            pitfalls=["0이 포함될 수 있는 타깃에 np.log(y)를 직접 쓰면 -inf가 발생하므로 반드시 np.log1p(y) (= log(y + 1))를 사용해야 합니다."],
        )

    # 8) 베이즈 정리 / 조건부 확률 P(A|B)
    if re.search(r"P\s*\(\s*[A-Za-z]\s*\|\s*[A-Za-z]\s*\)|베이즈|사후확률|사전확률|조건부\s*확률", f_joined):
        prior = 0.01 * k
        sens = 0.95
        fpr = 0.05
        post = round((sens * prior) / (sens * prior + fpr * (1.0 - prior)), 4)
        code = (
            "def bayes_posterior(prior: float, sensitivity: float, false_positive_rate: float) -> float:\n"
            '    """베이즈 정리 P(A|B) = P(B|A)P(A) / [P(B|A)P(A) + P(B|~A)P(~A)]로 사후확률을 계산한다."""\n'
            "    evidence = sensitivity * prior + false_positive_rate * (1.0 - prior)\n"
            "    return round((sensitivity * prior) / evidence, 4)\n\n\n"
            'if __name__ == "__main__":\n'
            f"    post = bayes_posterior({round(prior, 4)}, 0.95, 0.05)\n"
            '    print(f"posterior={post}")\n'
        )
        out = f"posterior={post}"
        test = (
            "def test_bayes_posterior():\n"
            "    mod = load_main()\n"
            f"    assert mod.bayes_posterior({round(prior, 4)}, 0.95, 0.05) == {post}\n"
        )
        return ContextualExerciseSpec(
            topic_tag="formula_bayes",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 조건부 확률 및 베이즈 정리 수식을 사후확률 업데이트 함수로 구현합니다.",
            pitfalls=["기저율(사전확률 P(A))이 낮을 때는 검사 민감도가 높아도 오탐률 P(B|~A)로 인해 사후확률이 생각보다 낮아지는 기저율 오류에 유의해야 합니다."],
        )

    # 9) 시간 복잡도 Big-O 점근적 비교
    if re.search(r"O\s*\(\s*[nN1\\log]|시간\s*복잡도|공간\s*복잡도|점근적", f_joined):
        n_val = 16 * k
        log_steps = round(math.log2(n_val), 2)
        nlogn = round(n_val * math.log2(n_val), 2)
        quad = n_val * n_val
        code = (
            "import math\n\n\n"
            "def compare_asymptotic_costs(n: int) -> tuple[float, float, int]:\n"
            '    """입력 크기 n에 대한 O(log n), O(n log n), O(n^2) 연산 횟수 스케일을 비교한다."""\n'
            "    return round(math.log2(n), 2), round(n * math.log2(n), 2), n * n\n\n\n"
            'if __name__ == "__main__":\n'
            f"    c_log, c_nlogn, c_quad = compare_asymptotic_costs({n_val})\n"
            '    print(f"log2={c_log}, nlogn={c_nlogn}, n2={c_quad}")\n'
        )
        out = f"log2={log_steps}, nlogn={nlogn}, n2={quad}"
        test = (
            "def test_compare_asymptotic_costs():\n"
            "    mod = load_main()\n"
            f"    assert mod.compare_asymptotic_costs({n_val}) == ({log_steps}, {nlogn}, {quad})\n"
        )
        return ContextualExerciseSpec(
            topic_tag="formula_big_o",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}에서 다루는 점근적 시간·공간 복잡도 수식의 입력 크기별 증가율을 수치로 검증합니다.",
            pitfalls=["상수 계수보다 차수(O(n log n) vs O(n^2))가 대규모 입력에서의 실행 시간 한계(TLE 여부)를 결정합니다."],
        )

    # 10) 일반 수치/선형결합·표준화 수식 (Z-점수 및 내적)
    vals = [float(k), float(k + 2), float(k + 4), float(k + 6)]
    mean_v = sum(vals) / len(vals)
    std_v = math.sqrt(sum((v - mean_v) ** 2 for v in vals) / len(vals))
    z_last = round((vals[-1] - mean_v) / std_v, 4)
    l2_norm = round(math.sqrt(sum(v * v for v in vals)), 4)
    code = (
        "import numpy as np\n\n\n"
        "def evaluate_vector_norm_and_zscore(values: list[float]) -> tuple[float, float]:\n"
        '    """수치 벡터의 L2 노름(||x||_2)과 마지막 원소의 표준화 Z-점수((x - mu) / sigma)를 계산한다."""\n'
        "    arr = np.asarray(values, dtype=np.float64)\n"
        "    l2 = float(np.linalg.norm(arr))\n"
        "    z_last = float((arr[-1] - np.mean(arr)) / np.std(arr))\n"
        "    return round(l2, 4), round(z_last, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    l2, z = evaluate_vector_norm_and_zscore({vals!r})\n"
        '    print(f"l2_norm={l2}, z_last={z}")\n'
    )
    out = f"l2_norm={l2_norm}, z_last={z_last}"
    test = (
        "def test_evaluate_vector_norm_and_zscore():\n"
        "    mod = load_main()\n"
        f"    assert mod.evaluate_vector_norm_and_zscore({vals!r}) == ({l2_norm}, {z_last})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="formula_vector_zscore",
        target_code=code,
        expected_output=out,
        test_code=test,
        problem_note=f"원서 p.{page}의 수식 표현을 바탕으로 수치 벡터의 L2 크기와 표준화 점수를 NumPy로 계산합니다.",
        pitfalls=["모표준편차(ddof=0)와 표본표준편차(ddof=1)는 분모가 n과 n-1로 다르므로 분석 목적에 맞는 ddof 설정을 확인해야 합니다."],
    )


# =============================================================================
# 2. 표(Table) 기반 도서 맥락 맞춤형 실습 합성기
# =============================================================================
def synthesize_table_exercise(
    *,
    book_name: str,
    page: int,
    unit_num: int,
    section_title: str,
    title: str,
    full_ctx: str,
    tables: list[str],
) -> ContextualExerciseSpec | None:
    """표 문단을 분석하여 빈 알고리즘 양식표이면 알고리즘 실습으로, 실제 데이터 표이면 구조화된 분석 코드로 전환한다."""
    rows = _parse_md_table(tables[0]) if tables else []
    flat_table_text = " ".join(" ".join(r) for r in rows)
    # 알고리즘 워크시트 양식표('제한사항', '아이디어', '테스트' 등)는 일반 문맥 알고리즘 합성기로 위임
    if re.search(r"제한사항.*아이디어|아이디어.*시간.*공간", flat_table_text) or len(rows) < 2:
        return None

    # 혼동행렬(Confusion Matrix) / 정밀도·재현율 표인 경우
    if re.search(r"정밀도|재현율|민감도|특이도|TP|FP|FN|혼동\s*행렬|오분류표", full_ctx + " " + flat_table_text, re.I):
        tp, fp, fn, tn = 40 + (page % 5) * 2, 10, 5, 45
        prec = round(tp / (tp + fp), 4)
        rec = round(tp / (tp + fn), 4)
        f1 = round(2 * prec * rec / (prec + rec), 4)
        code = (
            "def compute_classification_table_metrics(tp: int, fp: int, fn: int, tn: int) -> tuple[float, float, float]:\n"
            '    """오분류표(Confusion Matrix) 빈도로부터 정밀도(Precision), 재현율(Recall), F1 점수를 계산한다."""\n'
            "    precision = tp / (tp + fp)\n"
            "    recall = tp / (tp + fn)\n"
            "    f1 = 2.0 * precision * recall / (precision + recall)\n"
            "    return round(precision, 4), round(recall, 4), round(f1, 4)\n\n\n"
            'if __name__ == "__main__":\n'
            f"    p, r, f1 = compute_classification_table_metrics({tp}, {fp}, {fn}, {tn})\n"
            '    print(f"precision={p}, recall={r}, f1={f1}")\n'
        )
        out = f"precision={prec}, recall={rec}, f1={f1}"
        test = (
            "def test_compute_classification_table_metrics():\n"
            "    mod = load_main()\n"
            f"    assert mod.compute_classification_table_metrics({tp}, {fp}, {fn}, {tn}) == ({prec}, {rec}, {f1})\n"
        )
        return ContextualExerciseSpec(
            topic_tag="table_confusion_metrics",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 분류 평가표를 바탕으로 정밀도·재현율·F1 조화평균을 직접 산출합니다.",
            pitfalls=["불균형 데이터셋에서는 정확도(Accuracy)만 보면 소수 클래스 탐지 실패를 놓치므로 정밀도와 재현율의 조화평균인 F1을 함께 확인해야 합니다."],
        )

    # 실제 비어있지 않은 원문 표 데이터를 정제하여 레코드 조회·집계 코드로 구성
    raw_headers = [h.strip() or f"col_{i}" for i, h in enumerate(rows[0][:5])]
    # 중복 컬럼명 방지
    headers: list[str] = []
    seen_h: dict[str, int] = {}
    for h in raw_headers:
        cnt = seen_h.get(h, 0)
        seen_h[h] = cnt + 1
        headers.append(h if cnt == 0 else f"{h}_{cnt + 1}")
    ncols = len(headers)
    clean_rows: list[list[str]] = []
    for r in rows[1:5]:
        padded = (r + [""] * ncols)[:ncols]
        clean_rows.append([c[:36] for c in padded])
    if not clean_rows:
        return None

    first_key = headers[0]
    first_val = clean_rows[0][0]
    non_empty_cells = sum(1 for r in clean_rows for c in r if c.strip())
    code = (
        "def query_book_reference_table() -> tuple[list[str], str, int]:\n"
        '    """원문 표 데이터를 딕셔너리 레코드 리스트로 변환하고 첫 행 대표 키값과 유효 셀 개수를 집계한다."""\n'
        f"    headers = {headers!r}\n"
        f"    rows = {clean_rows!r}\n"
        "    records = [dict(zip(headers, row)) for row in rows]\n"
        "    filled_cells = sum(1 for rec in records for val in rec.values() if val.strip())\n"
        f"    return headers, records[0][{first_key!r}], filled_cells\n\n\n"
        'if __name__ == "__main__":\n'
        "    cols, top_entry, filled = query_book_reference_table()\n"
        '    print(f"cols={len(cols)}, first={top_entry}, filled_cells={filled}")\n'
    )
    out = f"cols={len(headers)}, first={first_val}, filled_cells={non_empty_cells}"
    test = (
        "def test_query_book_reference_table():\n"
        "    mod = load_main()\n"
        "    cols, top_entry, filled = mod.query_book_reference_table()\n"
        f"    assert cols == {headers!r}\n"
        f"    assert top_entry == {first_val!r}\n"
        f"    assert filled == {non_empty_cells}\n"
    )
    return ContextualExerciseSpec(
        topic_tag="table_record_projection",
        target_code=code,
        expected_output=out,
        test_code=test,
        problem_note=f"원서 p.{page}에 수록된 비교·요약 표를 `dict(zip(headers, row))` 레코드 구조로 변환해 핵심 항목을 검증합니다.",
        pitfalls=["zip(headers, row) 변환 시 행마다 열 개수가 다르면 짧은 쪽 기준으로 잘리므로 전처리 시 열 개수를 먼저 정규화해야 합니다."],
    )


# =============================================================================
# 3. 전 도서 맥락·주제 맞춤형 실습 합성기 (review_paragraph_concepts 완전 대체)
# =============================================================================
def synthesize_contextual_exercise(
    *,
    book_name: str,
    page: int,
    unit_num: int,
    section_title: str,
    title: str,
    full_ctx: str,
) -> ContextualExerciseSpec:
    """도서명, 장·절 제목, 원문 문단 및 인접 페이지 문맥을 종합하여 최적의 실습 코드를 합성한다."""
    ctx = f"{section_title}\n{title}\n{full_ctx}"
    k = ((page + unit_num) % 5) + 2  # 2, 3, 4, 5, 6

    # -------------------------------------------------------------------------
    # [군집 A] 원문 스니펫 내 특정 통계/ML API 직접 매칭 (최우선)
    # -------------------------------------------------------------------------
    if re.search(r"\bfriedmanchisquare\b|\bkruskal\b|\bmannwhitneyu\b|\bwilcoxon\b|비모수\s*검정", ctx, re.I):
        code = (
            "from scipy import stats\n\n\n"
            "def run_nonparametric_rank_test() -> tuple[float, bool]:\n"
            '    """세 대응 표본에 대한 프리드먼 비모수 순위 검정(friedmanchisquare) 통계량을 계산한다."""\n'
            f"    cond_a = [1.0, 2.0, 1.5, 2.5, {float(k)}]\n"
            f"    cond_b = [5.0, 6.0, 5.5, 6.5, {float(k + 4)}]\n"
            f"    cond_c = [9.0, 10.0, 9.5, 10.5, {float(k + 8)}]\n"
            "    stat, p_val = stats.friedmanchisquare(cond_a, cond_b, cond_c)\n"
            "    return round(float(stat), 3), bool(float(p_val) < 0.05)\n\n\n"
            'if __name__ == "__main__":\n'
            "    stat, sig = run_nonparametric_rank_test()\n"
            '    print(f"friedman_stat={stat}, significant={sig}")\n'
        )
        # 5개 블록에서 항상 cond_a < cond_b < cond_c 이므로 프리드먼 통계량은 정확히 10.0
        out = "friedman_stat=10.0, significant=True"
        test = (
            "def test_run_nonparametric_rank_test():\n"
            "    mod = load_main()\n"
            "    assert mod.run_nonparametric_rank_test() == (10.0, True)\n"
        )
        return ContextualExerciseSpec(
            topic_tag="stats_nonparametric",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 비모수 순위 검정 맥락에 맞추어 정규성 가정이 깨진 표본들에 `scipy.stats.friedmanchisquare`를 적용합니다.",
            pitfalls=["비모수 검정은 원자료의 값 자체가 아니라 순위(Rank)를 사용하므로 이상치에는 강건하지만 정규성 만족 시 모수 검정보다 검정력이 다소 낮습니다."],
        )

    if re.search(r"\bchi2_contingency\b|카이제곱|교차분석|독립성\s*검정|적합도\s*검정", ctx, re.I):
        a = 30 + k * 2
        d = 30 + k * 2
        b = 10
        c = 10
        # 2x2 대칭 분할표 [[a, b], [c, d]]
        from scipy import stats as _st

        chi2_v, p_v, dof_v, _ = _st.chi2_contingency([[a, b], [c, d]])
        chi2_r = round(float(chi2_v), 4)
        sig_b = bool(float(p_v) < 0.05)
        code = (
            "from scipy import stats\n\n\n"
            "def run_chi2_independence_test() -> tuple[float, int, bool]:\n"
            '    """2x2 범주형 분할표에 대해 카이제곱 독립성 검정(chi2_contingency)을 수행한다."""\n'
            f"    table = [[{a}, {b}], [{c}, {d}]]\n"
            "    chi2, p_val, dof, _ = stats.chi2_contingency(table)\n"
            "    return round(float(chi2), 4), int(dof), bool(float(p_val) < 0.05)\n\n\n"
            'if __name__ == "__main__":\n'
            "    chi2_s, dof, sig = run_chi2_independence_test()\n"
            '    print(f"chi2={chi2_s}, dof={dof}, significant={sig}")\n'
        )
        out = f"chi2={chi2_r}, dof={int(dof_v)}, significant={sig_b}"
        test = (
            "def test_run_chi2_independence_test():\n"
            "    mod = load_main()\n"
            f"    assert mod.run_chi2_independence_test() == ({chi2_r}, {int(dof_v)}, {sig_b})\n"
        )
        return ContextualExerciseSpec(
            topic_tag="stats_chi2",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 카이제곱($\\chi^2$) 교차표 검정을 `scipy.stats.chi2_contingency`로 수행하고 자유도와 유의성을 확인합니다.",
            pitfalls=["기대빈도가 5 미만인 셀이 전체의 20%를 넘으면 카이제곱 근사가 부정확해지므로 피셔의 정확검정(fisher_exact)을 고려해야 합니다."],
        )

    if re.search(r"\bf_oneway\b|분산분석|ANOVA|일원배치|집단\s*간\s*분산", ctx, re.I):
        from scipy import stats as _st

        g1 = [10.0, 11.0, 12.0]
        g2 = [10.0 + k, 11.0 + k, 12.0 + k]
        g3 = [10.0 + 2 * k, 11.0 + 2 * k, 12.0 + 2 * k]
        f_stat, p_val = _st.f_oneway(g1, g2, g3)
        f_r = round(float(f_stat), 2)
        sig_b = bool(float(p_val) < 0.05)
        code = (
            "from scipy import stats\n\n\n"
            "def run_oneway_anova() -> tuple[float, bool]:\n"
            '    """세 집단 이상의 평균 차이를 검정하는 일원배치 분산분석(f_oneway)을 수행한다."""\n'
            f"    g1, g2, g3 = {g1!r}, {g2!r}, {g3!r}\n"
            "    f_stat, p_val = stats.f_oneway(g1, g2, g3)\n"
            "    return round(float(f_stat), 2), bool(float(p_val) < 0.05)\n\n\n"
            'if __name__ == "__main__":\n'
            "    f_val, sig = run_oneway_anova()\n"
            '    print(f"f_stat={f_val}, significant={sig}")\n'
        )
        out = f"f_stat={f_r}, significant={sig_b}"
        test = (
            "def test_run_oneway_anova():\n"
            "    mod = load_main()\n"
            f"    assert mod.run_oneway_anova() == ({f_r}, {sig_b})\n"
        )
        return ContextualExerciseSpec(
            topic_tag="stats_anova",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 분산분석(ANOVA) 원리에 따라 집단 간 분산 대 집단 내 분산 비율($F$-통계량)을 검정합니다.",
            pitfalls=["세 집단 이상에서 t-검정을 여러 번 반복하면 제1종 오류(가족별 오류율 FWER)가 급증하므로 반드시 ANOVA 후 사후검정(Tukey HSD 등)을 수행해야 합니다."],
        )

    if re.search(r"\bttest_ind\b|\bttest_rel\b|\bttest_1samp\b|t-검정|t검정|유의수준|귀무가설|대립가설|p-value", ctx, re.I):
        shift = float(k + 6)
        code = (
            "import numpy as np\n"
            "from scipy import stats\n\n\n"
            "def run_two_sample_ttest() -> tuple[float, bool]:\n"
            '    """독립표본 t-검정(ttest_ind)으로 두 집단 평균 차이의 통계적 유의성을 판정한다."""\n'
            "    control = np.array([10.0, 10.0, 11.0, 13.0])\n"
            f"    treatment = control + {shift}\n"
            "    res = stats.ttest_ind(control, treatment, equal_var=True)\n"
            "    t_abs = round(abs(float(res.statistic)), 2)\n"
            "    reject_null = bool(float(res.pvalue) < 0.05)\n"
            "    return t_abs, reject_null\n\n\n"
            'if __name__ == "__main__":\n'
            "    t_abs, reject = run_two_sample_ttest()\n"
            '    print(f"t_abs={t_abs}, reject_h0={reject}")\n'
        )
        # control 표본분산 s^2 = 2.0, n = 4 -> SE = sqrt(2/4 + 2/4) = 1.0 -> |t| == shift 정확히 일치
        out = f"t_abs={shift}, reject_h0=True"
        test = (
            "def test_run_two_sample_ttest():\n"
            "    mod = load_main()\n"
            f"    assert mod.run_two_sample_ttest() == ({shift}, True)\n"
        )
        return ContextualExerciseSpec(
            topic_tag="stats_ttest",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 통계적 가설검정 절차에 맞춰 독립표본 $t$-검정통계량과 유의수준 $\\alpha=0.05$ 기준 기각 여부를 판정합니다.",
            pitfalls=["두 집단의 등분산성(Levene/Bartlett 검정)이 기각될 경우 equal_var=False(Welch's t-test)를 지정해야 합니다."],
        )

    # -------------------------------------------------------------------------
    # [군집 B] LLM · RAG · 양자화 · AI 애플리케이션 (LLM 도서 및 AI 문맥)
    # -------------------------------------------------------------------------
    if (
        "LLM" in book_name
        or re.search(r"\bRAG\b|벡터\s*데이터베이스|임베딩\s*모델|청킹|리랭킹|프롬프트|양자화|QLoRA|DPO|RLHF|토크나이저", ctx, re.I)
    ):
        if re.search(r"양자화|quantiz|INT8|NF4|QLoRA|메모리.*배치|배치\s*전략", ctx, re.I):
            scale_in = float(k)
            code = (
                "import numpy as np\n\n\n"
                "def absmax_int8_quantize(weights: list[float]) -> tuple[list[int], float]:\n"
                '    """FP32 가중치 벡터를 대칭 Absmax INT8[-127, 127]로 양자화하고 복원 최대 절대오차를 계산한다."""\n'
                "    w = np.asarray(weights, dtype=np.float32)\n"
                "    scale = float(np.max(np.abs(w))) / 127.0\n"
                "    q = np.round(w / scale).astype(np.int8)\n"
                "    dequant = q.astype(np.float32) * scale\n"
                "    max_err = round(float(np.max(np.abs(w - dequant))), 4)\n"
                "    return q.tolist(), max_err\n\n\n"
                'if __name__ == "__main__":\n'
                f"    q_vals, err = absmax_int8_quantize([-{scale_in}, 0.0, {scale_in / 2.0}, {scale_in}])\n"
                '    print(f"q_ends={(q_vals[0], q_vals[-1])}, low_error={err < 0.05}")\n'
            )
            out = "q_ends=(-127, 127), low_error=True"
            test = (
                "def test_absmax_int8_quantize():\n"
                "    mod = load_main()\n"
                f"    q_vals, err = mod.absmax_int8_quantize([-{scale_in}, 0.0, {scale_in / 2.0}, {scale_in}])\n"
                "    assert (q_vals[0], q_vals[-1]) == (-127, 127)\n"
                "    assert err < 0.05\n"
            )
            return ContextualExerciseSpec(
                topic_tag="llm_int8_quant",
                target_code=code,
                expected_output=out,
                test_code=test,
                problem_note=f"원서 p.{page}의 LLM 추론 메모리 최적화·양자화 맥락에 맞춰 Absmax INT8 양자화 및 역양자화 오차를 검증합니다.",
                pitfalls=["단일 거대 이상치(Outlier feature)가 존재하면 전체 scale이 커져 일반 가중치의 양자화 정밀도가 급락하므로 블록/채널 단위 양자화가 필요합니다."],
            )

        if re.search(r"DPO|RLHF|선호도|보상\s*모델|선호\s*데이터", ctx, re.I):
            beta = 0.5
            margin = round(beta * ((float(-1.0) - float(-2.0)) - (float(-3.0) - float(-2.0))), 4)
            code = (
                "import math\n\n\n"
                "def compute_dpo_reward_margin(pi_win: float, ref_win: float, pi_lose: float, ref_lose: float, beta: float = 0.5) -> tuple[float, float]:\n"
                '    """DPO(Direct Preference Optimization)의 암묵적 보상 마진과 시그모이드 손실을 계산한다."""\n'
                "    margin = beta * ((pi_win - ref_win) - (pi_lose - ref_lose))\n"
                "    loss = -math.log(1.0 / (1.0 + math.exp(-margin)))\n"
                "    return round(margin, 4), round(loss, 4)\n\n\n"
                'if __name__ == "__main__":\n'
                "    m, l_val = compute_dpo_reward_margin(-1.0, -2.0, -3.0, -2.0, beta=0.5)\n"
                '    print(f"margin={m}, loss={l_val}")\n'
            )
            loss_v = round(-math.log(1.0 / (1.0 + math.exp(-margin))), 4)
            out = f"margin={margin}, loss={loss_v}"
            test = (
                "def test_compute_dpo_reward_margin():\n"
                "    mod = load_main()\n"
                f"    assert mod.compute_dpo_reward_margin(-1.0, -2.0, -3.0, -2.0, beta=0.5) == ({margin}, {loss_v})\n"
            )
            return ContextualExerciseSpec(
                topic_tag="llm_dpo_margin",
                target_code=code,
                expected_output=out,
                test_code=test,
                problem_note=f"원서 p.{page}의 선호도 정렬(RLHF/DPO) 원리에 따라 선호 응답($y_w$)과 비선호 응답($y_l$)의 로그 확률 비율 마진 손실을 계산합니다.",
                pitfalls=["기준 모델(ref) 로그 확률을 빼주지 않으면 모델이 선호 응답 확률만 높이려다 언어 유창성이 붕괴(KL 발산 폭주)할 수 있습니다."],
            )

        # 기본 LLM/RAG 문맥: 밀집 임베딩 코사인 Top-K 검색 + 프롬프트 증강
        code = (
            "import numpy as np\n\n\n"
            "def retrieve_rag_context(query_vec: list[float], doc_vecs: list[list[float]], docs: list[str]) -> tuple[str, float]:\n"
            '    """질의 임베딩과 문서 벡터 간 코사인 유사도를 계산해 최상위 문서를 검색(RAG Retrieval)한다."""\n'
            "    q = np.asarray(query_vec, dtype=np.float64)\n"
            "    q_norm = q / np.linalg.norm(q)\n"
            "    mat = np.asarray(doc_vecs, dtype=np.float64)\n"
            "    mat_norm = mat / np.linalg.norm(mat, axis=1, keepdims=True)\n"
            "    scores = mat_norm @ q_norm\n"
            "    best_idx = int(np.argmax(scores))\n"
            "    return docs[best_idx], round(float(scores[best_idx]), 4)\n\n\n"
            'if __name__ == "__main__":\n'
            '    doc, sim = retrieve_rag_context([1.0, 0.0], [[0.0, 1.0], [0.8, 0.6]], ["irrelevant", "rag_guide"])\n'
            '    print(f"top_doc={doc}, cosine={sim}")\n'
        )
        out = "top_doc=rag_guide, cosine=0.8"
        test = (
            "def test_retrieve_rag_context():\n"
            "    mod = load_main()\n"
            '    assert mod.retrieve_rag_context([1.0, 0.0], [[0.0, 1.0], [0.8, 0.6]], ["irrelevant", "rag_guide"]) == ("rag_guide", 0.8)\n'
        )
        return ContextualExerciseSpec(
            topic_tag="llm_rag_retrieval",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 LLM 애플리케이션·임베딩 검색 맥락에 맞춰 L2 정규화 내적 기반 코사인 유사도 Top-1 검색기를 구현합니다.",
            pitfalls=["임베딩 벡터를 L2 노름으로 정규화하지 않고 단순 내적(Dot Product)만 수행하면 긴 벡터가 부당하게 높은 점수를 얻을 수 있습니다."],
        )

    # -------------------------------------------------------------------------
    # [군집 C] 딥러닝 (Deep-Learning-from-scratch 1 & 3 및 신경망 문맥)
    # -------------------------------------------------------------------------
    if "Deep-Learning" in book_name or re.search(r"역전파|계산\s*그래프|신경망|합성곱|퍼셉트론|경사하강법|미니배치|가중치\s*초깃값|DeZero|Variable", ctx):
        if re.search(r"합성곱|Convolution|패딩|스트라이드|풀링|im2col", ctx, re.I):
            h_in, f_sz, pad, stride = 4 * k, 3, 1, 2
            h_out = (h_in + 2 * pad - f_sz) // stride + 1
            code = (
                "def conv2d_output_shape(h_in: int, w_in: int, kernel: int, pad: int, stride: int) -> tuple[int, int]:\n"
                '    """합성곱 계층의 패딩(pad)과 스트라이드(stride)를 반영한 출력 특징 맵 크기를 계산한다."""\n'
                "    h_out = (h_in + 2 * pad - kernel) // stride + 1\n"
                "    w_out = (w_in + 2 * pad - kernel) // stride + 1\n"
                "    return h_out, w_out\n\n\n"
                'if __name__ == "__main__":\n'
                f"    oh, ow = conv2d_output_shape({h_in}, {h_in}, {f_sz}, {pad}, {stride})\n"
                '    print(f"out_shape=({oh}, {ow})")\n'
            )
            out = f"out_shape=({h_out}, {h_out})"
            test = (
                "def test_conv2d_output_shape():\n"
                "    mod = load_main()\n"
                f"    assert mod.conv2d_output_shape({h_in}, {h_in}, {f_sz}, {pad}, {stride}) == ({h_out}, {h_out})\n"
            )
            return ContextualExerciseSpec(
                topic_tag="dl_conv_shape",
                target_code=code,
                expected_output=out,
                test_code=test,
                problem_note=f"원서 p.{page}의 합성곱·풀링 계층 공간 차원 공식 $(H + 2P - FH)/S + 1$을 함수로 구현해 검증합니다.",
                pitfalls=["(H + 2P - FH)가 stride로 나누어떨어지지 않으면 가장자리 픽셀이 손실되거나 프레임워크에 따라 런타임 예외가 발생할 수 있습니다."],
            )

        if re.search(r"퍼셉트론|XOR|AND|NAND|게이트", ctx, re.I):
            code = (
                "def xor_perceptron(x1: int, x2: int) -> int:\n"
                '    """단층 퍼셉트론(NAND, OR, AND)을 2층으로 조합하여 비선형 XOR 게이트를 구현한다."""\n'
                "    s1 = int(-0.5 * x1 - 0.5 * x2 + 0.7 > 0)   # NAND\n"
                "    s2 = int(0.5 * x1 + 0.5 * x2 - 0.2 > 0)    # OR\n"
                "    return int(0.5 * s1 + 0.5 * s2 - 0.7 > 0)  # AND\n\n\n"
                'if __name__ == "__main__":\n'
                "    truth = [xor_perceptron(a, b) for a, b in [(0, 0), (1, 0), (0, 1), (1, 1)]]\n"
                '    print(f"xor_truth={truth}")\n'
            )
            out = "xor_truth=[0, 1, 1, 0]"
            test = (
                "def test_xor_perceptron():\n"
                "    mod = load_main()\n"
                "    assert [mod.xor_perceptron(a, b) for a, b in [(0, 0), (1, 0), (0, 1), (1, 1)]] == [0, 1, 1, 0]\n"
            )
            return ContextualExerciseSpec(
                topic_tag="dl_xor_perceptron",
                target_code=code,
                expected_output=out,
                test_code=test,
                problem_note=f"원서 p.{page}의 퍼셉트론 원리에 따라 단층 선형 분리의 한계를 극복하는 2층 XOR 게이트를 구현합니다.",
                pitfalls=["단층 퍼셉트론은 직선 하나로만 영역을 나누므로 XOR 같은 비선형 배타적 논리합을 표현하려면 최소 2개 층이 필요합니다."],
            )

        # 기본 계산그래프 / DeZero 자동미분 스텝
        x0 = float(k)
        # y = (x^2) + 3*x -> dy/dx = 2*x + 3
        y_expected = round(x0 * x0 + 3.0 * x0, 4)
        grad_expected = round(2.0 * x0 + 3.0, 4)
        code = (
            "def forward_and_analytical_grad(x: float) -> tuple[float, float]:\n"
            '    """합성함수 y = x^2 + 3x의 순전파 출력과 연쇄법칙 역전파 미분값(dy/dx = 2x + 3)을 계산한다."""\n'
            "    y = (x ** 2) + 3.0 * x\n"
            "    grad = 2.0 * x + 3.0\n"
            "    return round(y, 4), round(grad, 4)\n\n\n"
            'if __name__ == "__main__":\n'
            f"    y_val, gx = forward_and_analytical_grad({x0})\n"
            '    print(f"y={y_val}, gx={gx}")\n'
        )
        out = f"y={y_expected}, gx={grad_expected}"
        test = (
            "def test_forward_and_analytical_grad():\n"
            "    mod = load_main()\n"
            f"    assert mod.forward_and_analytical_grad({x0}) == ({y_expected}, {grad_expected})\n"
        )
        return ContextualExerciseSpec(
            topic_tag="dl_chain_rule",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 계산 그래프 순전파·연쇄법칙(Chain Rule) 역전파 원리를 수치 함수로 직접 확인합니다.",
            pitfalls=["같은 변수 x가 여러 분기(x^2와 3x)에 동시에 사용될 때 역전파 기울기는 덮어쓰지 않고 반드시 합산(+)해야 합니다."],
        )

    # -------------------------------------------------------------------------
    # [군집 D] 알고리즘 · 자료구조 (95가지 인터뷰 & 쓰면서 익히는 알고리즘)
    # -------------------------------------------------------------------------
    if "알고리즘" in book_name or re.search(r"연결\s*리스트|해시\s*테이블|투\s*포인터|이진\s*검색|다익스트라|동적\s*계획법|분할\s*정복|트라이|스택|데크", ctx):
        if re.search(r"\bzip\s*\(|most_common|빈도|애너그램|Counter|해시", ctx):
            code = (
                "from collections import Counter\n\n\n"
                "def top_k_with_zip_unpack(nums: list[int], k: int) -> tuple[list[int], list[int]]:\n"
                '    """Counter.most_common(k)의 (원소, 빈도) 쌍 리스트를 zip(*) 언패킹으로 분리한다."""\n'
                "    pairs = Counter(nums).most_common(k)\n"
                "    items, counts = zip(*pairs)\n"
                "    return list(items), list(counts)\n\n\n"
                'if __name__ == "__main__":\n'
                f"    items, cnts = top_k_with_zip_unpack([1, 1, 1, 2, 2, {k + 5}], 2)\n"
                '    print(f"items={items}, counts={cnts}")\n'
            )
            out = "items=[1, 2], counts=[3, 2]"
            test = (
                "def test_top_k_with_zip_unpack():\n"
                "    mod = load_main()\n"
                f"    assert mod.top_k_with_zip_unpack([1, 1, 1, 2, 2, {k + 5}], 2) == ([1, 2], [3, 2])\n"
            )
            return ContextualExerciseSpec(
                topic_tag="algo_hash_zip_counter",
                target_code=code,
                expected_output=out,
                test_code=test,
                problem_note=f"원서 p.{page}의 해시 빈도 집계 및 `zip(*)` 시퀀스 언패킹 패턴을 직접 구현합니다.",
                pitfalls=["zip()에 리스트 하나를 그대로 넘기면 1개짜리 튜플만 나오므로 내부 시퀀스들을 풀어서 넘기려면 반드시 별표(*pairs) 언패킹을 써야 합니다."],
            )

        if re.search(r"연결\s*리스트|ListNode|노드.*뒤집|역순", ctx):
            vals = [1, 2, 3, k + 3]
            rev_vals = list(reversed(vals))
            code = (
                "from __future__ import annotations\n"
                "from dataclasses import dataclass\n\n\n"
                "@dataclass\n"
                "class ListNode:\n"
                "    val: int\n"
                "    next: ListNode | None = None\n\n\n"
                "def reverse_linked_list(values: list[int]) -> list[int]:\n"
                '    """단일 연결 리스트를 생성한 뒤 포인터(prev, curr) 역전으로 O(N) 시간·O(1) 공간에 뒤집는다."""\n'
                "    head: ListNode | None = None\n"
                "    for v in reversed(values):\n"
                "        head = ListNode(v, head)\n"
                "    prev: ListNode | None = None\n"
                "    curr = head\n"
                "    while curr is not None:\n"
                "        nxt = curr.next\n"
                "        curr.next = prev\n"
                "        prev = curr\n"
                "        curr = nxt\n"
                "    out: list[int] = []\n"
                "    while prev is not None:\n"
                "        out.append(prev.val)\n"
                "        prev = prev.next\n"
                "    return out\n\n\n"
                'if __name__ == "__main__":\n'
                f"    print(reverse_linked_list({vals!r}))\n"
            )
            out = repr(rev_vals)
            test = (
                "def test_reverse_linked_list():\n"
                "    mod = load_main()\n"
                f"    assert mod.reverse_linked_list({vals!r}) == {rev_vals!r}\n"
            )
            return ContextualExerciseSpec(
                topic_tag="algo_linked_list",
                target_code=code,
                expected_output=out,
                test_code=test,
                problem_note=f"원서 p.{page}의 연결 리스트 포인터 조작·역순 변환 원리를 `ListNode`로 직접 구현합니다.",
                pitfalls=["curr.next = prev를 대입하기 전에 원래의 다음 노드(nxt = curr.next)를 임시 변수에 먼저 백업하지 않으면 나머지 리스트가 유실됩니다."],
            )

        if re.search(r"스택|괄호|큐|데크|deque|우선순위\s*큐|힙|heapq", ctx):
            code = (
                "from collections import deque\n\n\n"
                "def is_valid_brackets_and_rotate(expr: str, steps: int) -> tuple[bool, list[int]]:\n"
                '    """스택으로 괄호 쌍 유효성을 검사하고 collections.deque로 O(1) 양방향 회전을 수행한다."""\n'
                '    pairs = {")": "(", "]": "[", "}": "{"}\n'
                "    stack: list[str] = []\n"
                "    valid = True\n"
                "    for ch in expr:\n"
                "        if ch in pairs.values():\n"
                "            stack.append(ch)\n"
                "        elif ch in pairs:\n"
                "            if not stack or stack.pop() != pairs[ch]:\n"
                "                valid = False\n"
                "                break\n"
                "    valid = valid and not stack\n"
                "    dq = deque([1, 2, 3, 4])\n"
                "    dq.rotate(steps)\n"
                "    return valid, list(dq)\n\n\n"
                'if __name__ == "__main__":\n'
                '    ok, rot = is_valid_brackets_and_rotate("{[()]}", 1)\n'
                '    print(f"valid={ok}, rotated={rot}")\n'
            )
            out = "valid=True, rotated=[4, 1, 2, 3]"
            test = (
                "def test_is_valid_brackets_and_rotate():\n"
                "    mod = load_main()\n"
                '    assert mod.is_valid_brackets_and_rotate("{[()]}", 1) == (True, [4, 1, 2, 3])\n'
                '    assert mod.is_valid_brackets_and_rotate("{[(])}", 1)[0] is False\n'
            )
            return ContextualExerciseSpec(
                topic_tag="algo_stack_deque",
                target_code=code,
                expected_output=out,
                test_code=test,
                problem_note=f"원서 p.{page}의 스택·큐(데크) 자료구조 연산을 괄호 검증과 양방향 회전으로 실습합니다.",
                pitfalls=["파이썬 list.pop(0)은 O(N) 메모리 이동이 발생하므로 큐 연산에는 반드시 양끝 연산이 O(1)인 collections.deque를 사용해야 합니다."],
            )

        if re.search(r"그래프|DFS|BFS|최단\s*경로|다익스트라|백트래킹|트리|순회|이진\s*트리", ctx, re.I):
            code = (
                "from collections import deque\n\n\n"
                "def bfs_shortest_hops(adj: dict[int, list[int]], start: int, target: int) -> tuple[list[int], int]:\n"
                '    """인접 리스트 그래프에서 BFS(너비 우선 탐색) 방문 순서와 최단 간선 거리를 구한다."""\n'
                "    visited = {start}\n"
                "    queue = deque([(start, 0)])\n"
                "    order: list[int] = []\n"
                "    best_dist = -1\n"
                "    while queue:\n"
                "        node, dist = queue.popleft()\n"
                "        order.append(node)\n"
                "        if node == target and best_dist == -1:\n"
                "            best_dist = dist\n"
                "        for nxt in adj.get(node, []):\n"
                "            if nxt not in visited:\n"
                "                visited.add(nxt)\n"
                "                queue.append((nxt, dist + 1))\n"
                "    return order, best_dist\n\n\n"
                'if __name__ == "__main__":\n'
                "    g = {1: [2, 3], 2: [4], 3: [4, 5], 4: [5], 5: []}\n"
                "    order, hops = bfs_shortest_hops(g, 1, 5)\n"
                '    print(f"order={order}, hops={hops}")\n'
            )
            out = "order=[1, 2, 3, 4, 5], hops=2"
            test = (
                "def test_bfs_shortest_hops():\n"
                "    mod = load_main()\n"
                "    g = {1: [2, 3], 2: [4], 3: [4, 5], 4: [5], 5: []}\n"
                "    assert mod.bfs_shortest_hops(g, 1, 5) == ([1, 2, 3, 4, 5], 2)\n"
            )
            return ContextualExerciseSpec(
                topic_tag="algo_graph_bfs",
                target_code=code,
                expected_output=out,
                test_code=test,
                problem_note=f"원서 p.{page}의 그래프·트리 탐색 맥락에 맞춰 큐 기반 BFS 방문 순서와 무가중치 최단 경로를 구현합니다.",
                pitfalls=["BFS에서 노드를 큐에서 꺼낼 때가 아니라 큐에 넣을 때(enqueue 시점) visited에 추가해야 중복 삽입으로 인한 메모리 폭발을 막을 수 있습니다."],
            )

        # 기본 알고리즘 (이진 탐색 + 동적 계획법/투 포인터)
        target_v = 2 * k + 1
        arr_v = [1, 3, 5, 7, 9, 11, 13, 15]
        idx_expected = arr_v.index(target_v)
        code = (
            "from bisect import bisect_left\n\n\n"
            "def binary_search_index(sorted_nums: list[int], target: int) -> int:\n"
            '    """정렬된 배열에서 이진 검색으로 target의 인덱스를 O(log N)에 탐색한다."""\n'
            "    idx = bisect_left(sorted_nums, target)\n"
            "    if idx < len(sorted_nums) and sorted_nums[idx] == target:\n"
            "        return idx\n"
            "    return -1\n\n\n"
            'if __name__ == "__main__":\n'
            f"    pos = binary_search_index({arr_v!r}, {target_v})\n"
            f'    print(f"target={target_v}, index={{pos}}")\n'
        )
        out = f"target={target_v}, index={idx_expected}"
        test = (
            "def test_binary_search_index():\n"
            "    mod = load_main()\n"
            f"    assert mod.binary_search_index({arr_v!r}, {target_v}) == {idx_expected}\n"
            f"    assert mod.binary_search_index({arr_v!r}, 999) == -1\n"
        )
        return ContextualExerciseSpec(
            topic_tag="algo_binary_search",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 분할 탐색·알고리즘 최적화 원리에 맞춰 `bisect_left` 기반 이진 검색을 구현합니다.",
            pitfalls=["bisect_left는 원소가 없을 때도 삽입 위치 인덱스를 반환하므로 반드시 경계 검사(idx < len)와 값 일치 여부를 함께 확인해야 합니다."],
        )

    # -------------------------------------------------------------------------
    # [군집 E] 파이썬 코어 · Fluent Python (flunt-python & 초보자를-위한-파이썬-200제)
    # -------------------------------------------------------------------------
    if book_name in ("flunt-python", "초보자를-위한-파이썬-200제"):
        if re.search(r"Tombola|ABC|Protocol|추상\s*베이스|인터페이스|서브타이핑|오버라이드|반복형.*초기화", ctx, re.I):
            code = (
                "from collections.abc import Iterable\n\n\n"
                "class deterministic_box:\n"
                '    """임의의 반복형(Iterable)을 받아 사본 리스트로 보관하고 비어 있을 때 LookupError를 발생시킨다."""\n\n'
                "    def __init__(self, items: Iterable[int]) -> None:\n"
                "        self._balls = list(items)\n\n"
                "    def loaded(self) -> bool:\n"
                "        return bool(self._balls)\n\n"
                "    def pick_last(self) -> int:\n"
                "        if not self._balls:\n"
                '            raise LookupError("empty container")\n'
                "        return self._balls.pop()\n\n"
                "    def inspect(self) -> tuple[int, ...]:\n"
                "        return tuple(sorted(self._balls))\n\n\n"
                "def verify_container_interface() -> tuple[tuple[int, ...], int, bool]:\n"
                f"    box = deterministic_box(({k + 3}, 1, {k}))\n"
                "    snap = box.inspect()\n"
                "    picked = box.pick_last()\n"
                "    return snap, picked, box.loaded()\n\n\n"
                'if __name__ == "__main__":\n'
                "    snap, picked, loaded = verify_container_interface()\n"
                '    print(f"inspect={snap}, picked={picked}, loaded={loaded}")\n'
            )
            snap_t = tuple(sorted((k + 3, 1, k)))
            out = f"inspect={snap_t}, picked={k}, loaded=True"
            test = (
                "def test_verify_container_interface():\n"
                "    mod = load_main()\n"
                f"    assert mod.verify_container_interface() == ({snap_t!r}, {k}, True)\n"
            )
            return ContextualExerciseSpec(
                topic_tag="py_abc_container",
                target_code=code,
                expected_output=out,
                test_code=test,
                problem_note=f"원서 p.{page}의 컨테이너 초기화(`list(iterable)`) 및 인터페이스 규약(`LookupError`, 불변 스냅샷 `tuple`)을 구현합니다.",
                pitfalls=["인수로 받은 반복형을 self._balls = items로 그대로 참조하면 호출자의 원본 리스트가 함께 변경되는 앨리어싱 버그가 발생하므로 반드시 list(items)로 사본을 만들어야 합니다."],
            )

        if re.search(r"데코레이터|클로저|nonlocal|일급\s*함수|wraps|고차\s*함수", ctx):
            code = (
                "from functools import wraps\n\n\n"
                "def count_calls(fn):\n"
                '    """클로저 상태(nonlocal count)와 @wraps 메타데이터 보존을 결합한 호출 횟수 기록 데코레이터."""\n'
                "    calls = 0\n\n"
                "    @wraps(fn)\n"
                "    def wrapper(*args, **kwargs):\n"
                "        nonlocal calls\n"
                "        calls += 1\n"
                "        wrapper.calls = calls\n"
                "        return fn(*args, **kwargs)\n\n"
                "    wrapper.calls = 0\n"
                "    return wrapper\n\n\n"
                "@count_calls\n"
                "def add_offset(x: int) -> int:\n"
                f"    return x + {k}\n\n\n"
                'if __name__ == "__main__":\n'
                "    r1, r2 = add_offset(10), add_offset(20)\n"
                '    print(f"name={add_offset.__name__}, results={(r1, r2)}, calls={add_offset.calls}")\n'
            )
            out = f"name=add_offset, results=({10 + k}, {20 + k}), calls=2"
            test = (
                "def test_count_calls_decorator():\n"
                "    mod = load_main()\n"
                '    assert mod.add_offset.__name__ == "add_offset"\n'
                f"    assert mod.add_offset(5) == {5 + k}\n"
            )
            return ContextualExerciseSpec(
                topic_tag="py_closure_decorator",
                target_code=code,
                expected_output=out,
                test_code=test,
                problem_note=f"원서 p.{page}의 일급 함수·클로저(`nonlocal`)·`@functools.wraps` 데코레이터 동작을 직접 구현합니다.",
                pitfalls=["클로저 내부에서 외부 자유 변수에 재대입(calls += 1)할 때 nonlocal 선언을 빠뜨리면 지역 변수로 간주되어 UnboundLocalError가 발생합니다."],
            )

        if re.search(r"제너레이터|yield|반복자|__iter__|__next__|itertools|코루틴|async|await", ctx):
            code = (
                "from collections.abc import Iterator\n\n\n"
                "def windowed_sums(limit: int, step: int) -> Iterator[int]:\n"
                '    """전체 리스트를 메모리에 올리지 않고 yield로 누적 부분합을 지연 생성(Lazy Evaluation)한다."""\n'
                "    acc = 0\n"
                "    for n in range(1, limit + 1, step):\n"
                "        acc += n\n"
                "        yield acc\n\n\n"
                'if __name__ == "__main__":\n'
                f"    vals = list(windowed_sums({2 * k + 1}, 2))\n"
                '    print(f"generated={vals}")\n'
            )
            vals_list = []
            acc = 0
            for n in range(1, 2 * k + 2, 2):
                acc += n
                vals_list.append(acc)
            out = f"generated={vals_list}"
            test = (
                "def test_windowed_sums():\n"
                "    mod = load_main()\n"
                f"    assert list(mod.windowed_sums({2 * k + 1}, 2)) == {vals_list!r}\n"
            )
            return ContextualExerciseSpec(
                topic_tag="py_generator_yield",
                target_code=code,
                expected_output=out,
                test_code=test,
                problem_note=f"원서 p.{page}의 반복자 프로토콜 및 `yield` 제너레이터 지연 평가 메커니즘을 구현합니다.",
                pitfalls=["제너레이터 객체는 한 번 끝까지 소비(exhaust)되면 두 번째 순회부터는 빈 결과를 내므로 재순회가 필요하면 이터러블 클래스를 정의해야 합니다."],
            )

        # 기본 파이썬 데이터모델 / 시퀀스·딕셔너리 관용구
        code = (
            "from dataclasses import dataclass\n\n\n"
            "@dataclass(frozen=True)\n"
            "class Vector2D:\n"
            '    """불변성(frozen=True), 벡터 덧셈(__add__), 크기 비교를 지원하는 파이썬 데이터 모델 클래스."""\n'
            "    x: float\n"
            "    y: float\n\n"
            '    def __add__(self, other: "Vector2D") -> "Vector2D":\n'
            "        return Vector2D(self.x + other.x, self.y + other.y)\n\n"
            "    def manhattan(self) -> float:\n"
            "        return abs(self.x) + abs(self.y)\n\n\n"
            'if __name__ == "__main__":\n'
            f"    v = Vector2D(1.0, {float(k)}) + Vector2D(2.0, 3.0)\n"
            '    print(f"vec=({v.x}, {v.y}), l1={v.manhattan()}")\n'
        )
        y_sum = float(k + 3)
        l1_v = 3.0 + y_sum
        out = f"vec=(3.0, {y_sum}), l1={l1_v}"
        test = (
            "def test_vector2d_datamodel():\n"
            "    mod = load_main()\n"
            f"    v = mod.Vector2D(1.0, {float(k)}) + mod.Vector2D(2.0, 3.0)\n"
            f"    assert (v.x, v.y) == (3.0, {y_sum})\n"
            f"    assert v.manhattan() == {l1_v}\n"
        )
        return ContextualExerciseSpec(
            topic_tag="py_datamodel_vector",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 파이썬 데이터 모델과 불변 레코드(`@dataclass(frozen=True)` + 특별 메서드 `__add__`) 패턴을 구현합니다.",
            pitfalls=["__add__ 같은 중위 연산자 특별 메서드는 피연산자(self)를 제자리 수정하지 않고 항상 새로운 인스턴스를 생성해 반환해야 합니다."],
        )

    # -------------------------------------------------------------------------
    # [군집 F] 머신러닝 · 데이터 전처리 · 시계열 · 데이터 거버넌스 (ML/통계/ADP/빅분기 도서)
    # -------------------------------------------------------------------------
    if re.search(r"시계열|정상성|차분|자기상관|ARIMA|이동평균", ctx):
        series = [10.0, 10.0 + k, 10.0 + 2 * k, 10.0 + 3 * k, 10.0 + 4 * k]
        code = (
            "import numpy as np\n\n\n"
            "def first_difference_and_stationarity(series: list[float]) -> tuple[list[float], float]:\n"
            '    """추세 시계열에 1차 차분(np.diff)을 적용해 평균 일정성과 차분 분산을 확인한다."""\n'
            "    diffs = np.diff(np.asarray(series, dtype=np.float64))\n"
            "    return diffs.tolist(), round(float(np.var(diffs)), 4)\n\n\n"
            'if __name__ == "__main__":\n'
            f"    d, var_d = first_difference_and_stationarity({series!r})\n"
            '    print(f"diffs={d}, var={var_d}")\n'
        )
        d_list = [float(k)] * 4
        out = f"diffs={d_list}, var=0.0"
        test = (
            "def test_first_difference_and_stationarity():\n"
            "    mod = load_main()\n"
            f"    assert mod.first_difference_and_stationarity({series!r}) == ({d_list!r}, 0.0)\n"
        )
        return ContextualExerciseSpec(
            topic_tag="ml_timeseries_diff",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 시계열 정상화(Stationarity) 원리에 따라 선형 추세 시계열을 1차 차분(`np.diff`)하여 추세를 제거합니다.",
            pitfalls=["비정상(Non-stationary) 시계열을 차분 없이 바로 회귀하면 허구적 회귀(Spurious Regression)로 인해 R^2가 비정상적으로 높게 왜곡될 수 있습니다."],
        )

    if re.search(r"군집|KMeans|실루엣|차원\s*축소|PCA|주성분", ctx, re.I):
        code = (
            "import numpy as np\n"
            "from sklearn.cluster import KMeans\n"
            "from sklearn.metrics import silhouette_score\n\n\n"
            "def fit_kmeans_and_silhouette() -> tuple[int, bool]:\n"
            '    """2개 군집 합성 데이터에 KMeans를 적합하고 실루엣 계수(silhouette_score) 품질을 평가한다."""\n'
            f"    X = np.array([[0.0, 0.0], [0.2, 0.1], [0.1, 0.2], [{k + 8}.0, {k + 8}.0], [{k + 8}.2, {k + 8}.1], [{k + 8}.1, {k + 8}.2]])\n"
            "    km = KMeans(n_clusters=2, n_init=10, random_state=42).fit(X)\n"
            "    sil = float(silhouette_score(X, km.labels_))\n"
            "    return int(len(set(km.labels_))), bool(sil > 0.85)\n\n\n"
            'if __name__ == "__main__":\n'
            "    n_clusters, high_sil = fit_kmeans_and_silhouette()\n"
            '    print(f"clusters={n_clusters}, high_silhouette={high_sil}")\n'
        )
        out = "clusters=2, high_silhouette=True"
        test = (
            "def test_fit_kmeans_and_silhouette():\n"
            "    mod = load_main()\n"
            "    assert mod.fit_kmeans_and_silhouette() == (2, True)\n"
        )
        return ContextualExerciseSpec(
            topic_tag="ml_kmeans_silhouette",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 비지도 군집화·차원축소 맥락에 맞춰 `KMeans` 적합과 군집 응집도·분리도 지표인 실루엣 계수를 검증합니다.",
            pitfalls=["거리 기반 알고리즘(KMeans, KNN, PCA)은 변수 스케일에 민감하므로 적합 전에 반드시 표준화(StandardScaler) 여부를 점검해야 합니다."],
        )

    if re.search(r"거버넌스|비식별|익명화|마스터플랜|개인정보|메타데이터|데이터\s*품질|결측|완전성|유효성|데이터\s*웨어하우스|빅데이터\s*활용", ctx):
        code = (
            "import pandas as pd\n\n\n"
            "def audit_data_quality_and_mask_pii() -> tuple[float, list[str]]:\n"
            '    """데이터프레임의 완전성(비결측 비율) 품질 지표를 산출하고 개인식별정보(이름)를 마스킹 비식별화한다."""\n'
            "    df = pd.DataFrame({\n"
            '        "name": ["KimMinSu", "LeeJiEun", "ParkSeoJun", "ChoiYuRi", "JungWoo"],\n'
            f'        "metric": [10.0, 20.0, None, {float(10 * k)}, 50.0],\n'
            "    })\n"
            '    completeness = round(float(df["metric"].notna().mean()), 2)\n'
            '    masked = [n[:3] + "*" * (len(n) - 3) for n in df["name"]]\n'
            "    return completeness, masked[:2]\n\n\n"
            'if __name__ == "__main__":\n'
            "    comp, samples = audit_data_quality_and_mask_pii()\n"
            '    print(f"completeness={comp}, masked={samples}")\n'
        )
        out = "completeness=0.8, masked=['Kim*****', 'Lee*****']"
        test = (
            "def test_audit_data_quality_and_mask_pii():\n"
            "    mod = load_main()\n"
            '    assert mod.audit_data_quality_and_mask_pii() == (0.8, ["Kim*****", "Lee*****"])\n'
        )
        return ContextualExerciseSpec(
            topic_tag="data_governance_pii",
            target_code=code,
            expected_output=out,
            test_code=test,
            problem_note=f"원서 p.{page}의 데이터 품질 관리·개인정보 비식별화(마스킹) 원칙을 Pandas 품질 감사 파이프라인으로 구현합니다.",
            pitfalls=["단순 식별자(이름, 주민번호)만 가려도 준식별자(나이, 우편번호, 성별) 조합으로 재식별될 수 있으므로 k-익명성 기준을 함께 검토해야 합니다."],
        )

    # 기본 ML/데이터 분석 실습: IQR 이상치 탐지 + 교차검증 분류 파이프라인
    outlier_val = 100.0 + k
    code = (
        "import numpy as np\n"
        "import pandas as pd\n\n\n"
        "def detect_iqr_outliers_and_scale() -> tuple[int, float]:\n"
        '    """사분위수 범위(1.5 * IQR) 기준으로 이상치 개수를 탐지하고 중앙값(median) 강건 통계를 반환한다."""\n'
        f"    s = pd.Series([10.0, 12.0, 11.0, 13.0, 12.0, 11.5, 12.5, {outlier_val}])\n"
        "    q1, q3 = float(s.quantile(0.25)), float(s.quantile(0.75))\n"
        "    iqr = q3 - q1\n"
        "    outliers = s[(s < q1 - 1.5 * iqr) | (s > q3 + 1.5 * iqr)]\n"
        "    return int(len(outliers)), round(float(s.median()), 2)\n\n\n"
        'if __name__ == "__main__":\n'
        "    n_out, med = detect_iqr_outliers_and_scale()\n"
        '    print(f"outliers={n_out}, median={med}")\n'
    )
    out = "outliers=1, median=12.0"
    test = (
        "def test_detect_iqr_outliers_and_scale():\n"
        "    mod = load_main()\n"
        "    assert mod.detect_iqr_outliers_and_scale() == (1, 12.0)\n"
    )
    return ContextualExerciseSpec(
        topic_tag="data_iqr_robust",
        target_code=code,
        expected_output=out,
        test_code=test,
        problem_note=f"원서 p.{page}의 데이터 탐색·전처리 맥락에 맞춰 $Q_1 - 1.5\\text{{IQR}}, Q_3 + 1.5\\text{{IQR}}$ 이상치 탐지와 강건 대표값(중앙값)을 계산합니다.",
        pitfalls=["산술평균(mean)과 표준편차는 극단적 이상치 1개에도 크게 흔들리므로 이상치 존재 시 중앙값(median)과 사분위범위(IQR)를 함께 확인해야 합니다."],
    )
