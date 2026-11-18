<!--
==============================================================================
@file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-02_Pandas_PyArrow_Polars_데이터엔진_003_pyarrow_zero_copy_and_polars_lazy_query_optimizer_PITFALLS.md
@path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/02_Pandas_PyArrow_Polars_데이터엔진/003_pyarrow_zero_copy_and_polars_lazy_query_optimizer/PITFALLS.md
@book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
==============================================================================
-->

# 주의할 점 (Pitfalls)

- 함수의 입력 타입·반환값 계약을 명확히 유지하고 부수효과(Side Effect)로 인해 호출자의 인자가 의도치 않게 변경되지 않도록 주의합니다.
