<!--
==============================================================================
@file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-01_NumPy_PyArrayObject_스트라이드와_벡터화_002_numpy_broadcasting_and_einsum_tensor_contraction_PITFALLS.md
@path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/01_NumPy_PyArrayObject_스트라이드와_벡터화/002_numpy_broadcasting_and_einsum_tensor_contraction/PITFALLS.md
@book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
==============================================================================
-->

# 주의할 점 (Pitfalls)

- NumPy 슬라이싱은 기본적으로 원본 메모리를 공유하는 뷰(View)를 반환하므로 원본 보존이 필요하면 .copy()를 명시해야 합니다.
