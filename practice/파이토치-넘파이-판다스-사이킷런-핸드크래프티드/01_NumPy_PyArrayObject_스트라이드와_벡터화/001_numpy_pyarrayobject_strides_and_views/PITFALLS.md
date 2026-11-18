<!--
==============================================================================
@file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-01_NumPy_PyArrayObject_스트라이드와_벡터화_001_numpy_pyarrayobject_strides_and_views_PITFALLS.md
@path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/01_NumPy_PyArrayObject_스트라이드와_벡터화/001_numpy_pyarrayobject_strides_and_views/PITFALLS.md
@book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
==============================================================================
-->

# 주의할 점 (Pitfalls)

- NumPy 슬라이싱은 기본적으로 원본 메모리를 공유하는 뷰(View)를 반환하므로 원본 보존이 필요하면 .copy()를 명시해야 합니다.
