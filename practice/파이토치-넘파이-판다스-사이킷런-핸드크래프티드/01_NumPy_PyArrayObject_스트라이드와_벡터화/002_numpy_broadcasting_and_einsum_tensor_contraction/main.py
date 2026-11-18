# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-01_NumPy_PyArrayObject_스트라이드와_벡터화_002_numpy_broadcasting_and_einsum_tensor_contraction_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/01_NumPy_PyArrayObject_스트라이드와_벡터화/002_numpy_broadcasting_and_einsum_tensor_contraction/main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [1장. NumPy 내부 구조(PyArrayObject)와 SciPy 선형대수·통계검정]
# 002. 브로드캐스팅(stride=0) 규칙과 np.einsum 다차원 텐서 축약 (p.11 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 예상 실행 결과 ---
# diag=[0.0, 0.0, 0.0], d01=25.0, attn_shape=(2, 2, 3, 5)


def main() -> None:
    # Step 1: pts[:, None, :] - pts[None, :, :] 브로드캐스팅으로 (3, 3) 제곱거리 행렬을 계산합니다.
    # Step 2: np.einsum('bhqd,bhkd->bhqk', q, k)로 4차원 어텐션 로짓 텐서의 shape를 검증합니다.
    pass


if __name__ == "__main__":
    main()
