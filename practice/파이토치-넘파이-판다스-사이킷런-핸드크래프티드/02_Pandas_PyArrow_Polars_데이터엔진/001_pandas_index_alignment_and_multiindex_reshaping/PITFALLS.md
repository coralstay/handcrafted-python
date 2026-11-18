<!--
==============================================================================
@file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-02_Pandas_PyArrow_Polars_데이터엔진_001_pandas_index_alignment_and_multiindex_reshaping_PITFALLS.md
@path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/02_Pandas_PyArrow_Polars_데이터엔진/001_pandas_index_alignment_and_multiindex_reshaping/PITFALLS.md
@book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
==============================================================================
-->

# 주의할 점 (Pitfalls)

- Pandas 연산은 위치가 아니라 인덱스(Index) 레이블을 기준으로 자동 정렬되므로 결측 키로 인한 NaN 발생 여부를 항상 점검해야 합니다.
