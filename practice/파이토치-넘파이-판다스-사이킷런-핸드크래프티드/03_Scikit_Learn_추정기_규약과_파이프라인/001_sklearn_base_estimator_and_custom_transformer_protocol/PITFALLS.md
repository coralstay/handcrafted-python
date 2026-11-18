<!--
==============================================================================
@file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-03_Scikit_Learn_추정기_규약과_파이프라인_001_sklearn_base_estimator_and_custom_transformer_protocol_PITFALLS.md
@path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/03_Scikit_Learn_추정기_규약과_파이프라인/001_sklearn_base_estimator_and_custom_transformer_protocol/PITFALLS.md
@book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
==============================================================================
-->

# 주의할 점 (Pitfalls)

- 데이터 누수(Data Leakage)를 막기 위해 전처리 변환기의 fit()은 훈련 데이터에만 호출하고 검증·테스트 데이터에는 transform()만 적용해야 합니다.
