# ---
# title: handcrafted.exercises.dl_llm_rules
# description: LLM·RAG 및 딥러닝·신경망 맞춤형 실습 합성 규칙
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] LLM·RAG·양자화(군집 B)와 딥러닝·신경망(군집 C) 실습 합성 규칙을 분리해 중첩 분기를 평탄화하고,
#   PEP 484 pitfalls 튜플 계약·생성 코드 가독성·Absmax INT8/DPO 수식 근거를 명확히 정제한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.10 (Replace Nested Conditional with Guard Clauses),
#   스티브 맥코넬 『Code Complete 2』 §11.7·중첩 ≤3단, 더스틴 보즈웰·트레버 파우커 『읽기 쉬운 코드』 Ch.2~3,
#   PEP 8 (https://peps.python.org/pep-0008/), PEP 484 (https://peps.python.org/pep-0484/).
# [동작] LLM 도메인(INT8 양자화, DPO 마진, RAG 검색)과 딥러닝 도메인(합성곱 차원, 2층 XOR 퍼셉트론,
#   계산 그래프 연쇄법칙) 규칙을 독립 함수로 제공한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_advanced_quality.py 전수 통과.
# [한계] 도서명 문자열과 키워드 정규식으로 도메인을 판별하므로 신규 시리즈명 추가 시 규칙 확장이 필요하다.

"""LLM·RAG 및 딥러닝·신경망 맞춤형 실습 합성 규칙."""

from __future__ import annotations

import math
import re

from handcrafted.exercises.models import ContextualExerciseSpec, ExerciseContext, ExerciseRule

_LLM_DOMAIN_RE = re.compile(
    r"\bRAG\b|벡터\s*데이터베이스|임베딩\s*모델|청킹|리랭킹|프롬프트|양자화|QLoRA|DPO|RLHF|토크나이저",
    re.I,
)
_DL_DOMAIN_RE = re.compile(
    r"역전파|계산\s*그래프|신경망|합성곱|퍼셉트론|경사하강법|미니배치|가중치\s*초깃값|DeZero|Variable"
)


def _build_int8_quant_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    scale_input = float(context.context_seed)
    code = (  # ---- 1
        "import numpy as np\n\n\n"
        "def absmax_int8_quantize(weights: list[float]) -> tuple[list[int], float]:\n"
        '    """FP32 가중치 벡터를 대칭 Absmax INT8[-127, 127]로 양자화하고 복원 최대 절대오차를 계산한다."""\n'
        "    weight_array = np.asarray(weights, dtype=np.float32)\n"
        "    scale = float(np.max(np.abs(weight_array))) / 127.0\n"
        "    quantized = np.round(weight_array / scale).astype(np.int8)\n"
        "    dequantized = quantized.astype(np.float32) * scale\n"
        "    max_error = round(float(np.max(np.abs(weight_array - dequantized))), 4)\n"
        "    return quantized.tolist(), max_error\n\n\n"
        'if __name__ == "__main__":\n'
        f"    quantized_values, max_error = absmax_int8_quantize([-{scale_input}, 0.0, {scale_input / 2.0}, {scale_input}])\n"
        '    print(f"q_ends={(quantized_values[0], quantized_values[-1])}, low_error={max_error < 0.05}")\n'
    )
    test = (
        "def test_absmax_int8_quantize():\n"
        "    mod = load_main()\n"
        f"    quantized_values, max_error = mod.absmax_int8_quantize([-{scale_input}, 0.0, {scale_input / 2.0}, {scale_input}])\n"
        "    assert (quantized_values[0], quantized_values[-1]) == (-127, 127)\n"
        "    assert max_error < 0.05\n"
    )
    return ContextualExerciseSpec(
        topic_tag="llm_int8_quant",
        target_code=code,
        expected_output="q_ends=(-127, 127), low_error=True",
        test_code=test,
        problem_note=f"원서 p.{context.page}의 LLM 추론 메모리 최적화·양자화 맥락에 맞춰 Absmax INT8 양자화 및 역양자화 오차를 검증합니다.",
        pitfalls=(
            "단일 거대 이상치(Outlier feature)가 존재하면 전체 scale이 커져 일반 가중치의 양자화 정밀도가 급락하므로 블록/채널 단위 양자화가 필요합니다.",
        ),
    )


def _build_dpo_margin_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    beta = 0.5
    margin = round(beta * ((-1.0 - -2.0) - (-3.0 - -2.0)), 4)  # ---- 2
    loss_value = round(-math.log(1.0 / (1.0 + math.exp(-margin))), 4)
    code = (
        "import math\n\n\n"
        "def compute_dpo_reward_margin(pi_win: float, ref_win: float, pi_lose: float, ref_lose: float, beta: float = 0.5) -> tuple[float, float]:\n"
        '    """DPO(Direct Preference Optimization)의 암묵적 보상 마진과 시그모이드 손실을 계산한다."""\n'
        "    reward_margin = beta * ((pi_win - ref_win) - (pi_lose - ref_lose))\n"
        "    dpo_loss = -math.log(1.0 / (1.0 + math.exp(-reward_margin)))\n"
        "    return round(reward_margin, 4), round(dpo_loss, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        "    reward_margin, dpo_loss = compute_dpo_reward_margin(-1.0, -2.0, -3.0, -2.0, beta=0.5)\n"
        '    print(f"margin={reward_margin}, loss={dpo_loss}")\n'
    )
    expected = f"margin={margin}, loss={loss_value}"
    test = (
        "def test_compute_dpo_reward_margin():\n"
        "    mod = load_main()\n"
        f"    assert mod.compute_dpo_reward_margin(-1.0, -2.0, -3.0, -2.0, beta=0.5) == ({margin}, {loss_value})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="llm_dpo_margin",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 선호도 정렬(RLHF/DPO) 원리에 따라 선호 응답($y_w$)과 비선호 응답($y_l$)의 로그 확률 비율 마진 손실을 계산합니다.",
        pitfalls=(
            "기준 모델(ref) 로그 확률을 빼주지 않으면 모델이 선호 응답 확률만 높이려다 언어 유창성이 붕괴(KL 발산 폭주)할 수 있습니다.",
        ),
    )


def _build_rag_retrieval_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    code = (
        "import numpy as np\n\n\n"
        "def retrieve_rag_context(query_vec: list[float], doc_vecs: list[list[float]], docs: list[str]) -> tuple[str, float]:\n"
        '    """질의 임베딩과 문서 벡터 간 코사인 유사도를 계산해 최상위 문서를 검색(RAG Retrieval)한다."""\n'
        "    query_array = np.asarray(query_vec, dtype=np.float64)\n"
        "    query_unit = query_array / np.linalg.norm(query_array)\n"
        "    doc_matrix = np.asarray(doc_vecs, dtype=np.float64)\n"
        "    doc_unit_matrix = doc_matrix / np.linalg.norm(doc_matrix, axis=1, keepdims=True)\n"
        "    scores = doc_unit_matrix @ query_unit\n"
        "    best_index = int(np.argmax(scores))\n"
        "    return docs[best_index], round(float(scores[best_index]), 4)\n\n\n"
        'if __name__ == "__main__":\n'
        '    top_document, cosine_score = retrieve_rag_context([1.0, 0.0], [[0.0, 1.0], [0.8, 0.6]], ["irrelevant", "rag_guide"])\n'
        '    print(f"top_doc={top_document}, cosine={cosine_score}")\n'
    )
    test = (
        "def test_retrieve_rag_context():\n"
        "    mod = load_main()\n"
        '    assert mod.retrieve_rag_context([1.0, 0.0], [[0.0, 1.0], [0.8, 0.6]], ["irrelevant", "rag_guide"]) == ("rag_guide", 0.8)\n'
    )
    return ContextualExerciseSpec(
        topic_tag="llm_rag_retrieval",
        target_code=code,
        expected_output="top_doc=rag_guide, cosine=0.8",
        test_code=test,
        problem_note=f"원서 p.{context.page}의 LLM 애플리케이션·임베딩 검색 맥락에 맞춰 L2 정규화 내적 기반 코사인 유사도 Top-1 검색기를 구현합니다.",
        pitfalls=(
            "임베딩 벡터를 L2 노름으로 정규화하지 않고 단순 내적(Dot Product)만 수행하면 긴 벡터가 부당하게 높은 점수를 얻을 수 있습니다.",
        ),
    )


def _rule_llm_domain(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if "LLM" not in context.book_name and not _LLM_DOMAIN_RE.search(context.combined_text):
        return None
    if re.search(r"양자화|quantiz|INT8|NF4|QLoRA|메모리.*배치|배치\s*전략", context.combined_text, re.I):
        return _build_int8_quant_spec(context)
    if re.search(r"DPO|RLHF|선호도|보상\s*모델|선호\s*데이터", context.combined_text, re.I):
        return _build_dpo_margin_spec(context)
    return _build_rag_retrieval_spec(context)


def _build_conv_shape_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    height_in, kernel_size, padding, stride = 4 * context.context_seed, 3, 1, 2
    height_out = (height_in + 2 * padding - kernel_size) // stride + 1
    code = (
        "def conv2d_output_shape(input_height: int, input_width: int, kernel_size: int, padding: int, stride: int) -> tuple[int, int]:\n"
        '    """합성곱 계층의 패딩(padding)과 스트라이드(stride)를 반영한 출력 특징 맵 크기를 계산한다."""\n'
        "    output_height = (input_height + 2 * padding - kernel_size) // stride + 1\n"
        "    output_width = (input_width + 2 * padding - kernel_size) // stride + 1\n"
        "    return output_height, output_width\n\n\n"
        'if __name__ == "__main__":\n'
        f"    output_height, output_width = conv2d_output_shape({height_in}, {height_in}, {kernel_size}, {padding}, {stride})\n"
        '    print(f"out_shape=({output_height}, {output_width})")\n'
    )
    expected = f"out_shape=({height_out}, {height_out})"
    test = (
        "def test_conv2d_output_shape():\n"
        "    mod = load_main()\n"
        f"    assert mod.conv2d_output_shape({height_in}, {height_in}, {kernel_size}, {padding}, {stride}) == ({height_out}, {height_out})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="dl_conv_shape",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 합성곱·풀링 계층 공간 차원 공식 $(H + 2P - FH)/S + 1$을 함수로 구현해 검증합니다.",
        pitfalls=(
            "(H + 2P - FH)가 stride로 나누어떨어지지 않으면 가장자리 픽셀이 손실되거나 프레임워크에 따라 런타임 예외가 발생할 수 있습니다.",
        ),
    )


def _build_xor_perceptron_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    code = (
        "def xor_perceptron(input_a: int, input_b: int) -> int:\n"
        '    """단층 퍼셉트론(NAND, OR, AND)을 2층으로 조합하여 비선형 XOR 게이트를 구현한다."""\n'
        "    nand_output = int(-0.5 * input_a - 0.5 * input_b + 0.7 > 0)\n"
        "    or_output = int(0.5 * input_a + 0.5 * input_b - 0.2 > 0)\n"
        "    return int(0.5 * nand_output + 0.5 * or_output - 0.7 > 0)\n\n\n"
        'if __name__ == "__main__":\n'
        "    truth = [xor_perceptron(first_bit, second_bit) for first_bit, second_bit in [(0, 0), (1, 0), (0, 1), (1, 1)]]\n"
        '    print(f"xor_truth={truth}")\n'
    )
    test = (
        "def test_xor_perceptron():\n"
        "    mod = load_main()\n"
        "    assert [mod.xor_perceptron(first_bit, second_bit) for first_bit, second_bit in [(0, 0), (1, 0), (0, 1), (1, 1)]] == [0, 1, 1, 0]\n"
    )
    return ContextualExerciseSpec(
        topic_tag="dl_xor_perceptron",
        target_code=code,
        expected_output="xor_truth=[0, 1, 1, 0]",
        test_code=test,
        problem_note=f"원서 p.{context.page}의 퍼셉트론 원리에 따라 단층 선형 분리의 한계를 극복하는 2층 XOR 게이트를 구현합니다.",
        pitfalls=(
            "단층 퍼셉트론은 직선 하나로만 영역을 나누므로 XOR 같은 비선형 배타적 논리합을 표현하려면 최소 2개 층이 필요합니다.",
        ),
    )


def _build_chain_rule_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    initial_x = float(context.context_seed)
    y_expected = round(initial_x * initial_x + 3.0 * initial_x, 4)
    grad_expected = round(2.0 * initial_x + 3.0, 4)
    code = (
        "def forward_and_analytical_grad(input_value: float) -> tuple[float, float]:\n"
        '    """합성함수 y = x^2 + 3x의 순전파 출력과 연쇄법칙 역전파 미분값(dy/dx = 2x + 3)을 계산한다."""\n'
        "    output_value = (input_value ** 2) + 3.0 * input_value\n"
        "    grad_value = 2.0 * input_value + 3.0\n"
        "    return round(output_value, 4), round(grad_value, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    output_value, grad_value = forward_and_analytical_grad({initial_x})\n"
        '    print(f"y={output_value}, gx={grad_value}")\n'
    )
    expected = f"y={y_expected}, gx={grad_expected}"
    test = (
        "def test_forward_and_analytical_grad():\n"
        "    mod = load_main()\n"
        f"    assert mod.forward_and_analytical_grad({initial_x}) == ({y_expected}, {grad_expected})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="dl_chain_rule",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 계산 그래프 순전파·연쇄법칙(Chain Rule) 역전파 원리를 수치 함수로 직접 확인합니다.",
        pitfalls=(
            "같은 변수 x가 여러 분기(x^2와 3x)에 동시에 사용될 때 역전파 기울기는 덮어쓰지 않고 반드시 합산(+)해야 합니다.",
        ),
    )


def _rule_dl_domain(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if "Deep-Learning" not in context.book_name and not _DL_DOMAIN_RE.search(context.combined_text):
        return None
    if re.search(r"합성곱|Convolution|패딩|스트라이드|풀링|im2col", context.combined_text, re.I):
        return _build_conv_shape_spec(context)
    if re.search(r"퍼셉트론|XOR|AND|NAND|게이트", context.combined_text, re.I):
        return _build_xor_perceptron_spec(context)
    return _build_chain_rule_spec(context)


DL_LLM_RULES: tuple[ExerciseRule, ...] = (
    _rule_llm_domain,
    _rule_dl_domain,
)

# ======== 노트 ========
# 1 대칭 Absmax INT8 양자화 공식
#   설명: 최대 절댓값 max(|w|)/127 스케일로 [-127, 127] 대칭 정수 영역에 사상하는 LLM.int8() 기본 양자화 규칙이다.
#   관련: Dettmers et al. (NeurIPS 2022) LLM.int8(), https://arxiv.org/abs/2208.07339
#   개념: Symmetric Absmax Quantization
# 2 DPO 암묵적 보상 마진 및 시그모이드 손실
#   설명: L_DPO = -log σ(β[(log π(y_w) - log π_ref(y_w)) - (log π(y_l) - log π_ref(y_l))]) 폐형식 손실을 구현한다.
#   관련: Rafailov et al. (NeurIPS 2023) Direct Preference Optimization, https://arxiv.org/abs/2305.18290
#   개념: Direct Preference Optimization (DPO)
