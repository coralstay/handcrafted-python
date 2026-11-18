# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-03_Scikit_Learn_추정기_규약과_파이프라인_001_sklearn_base_estimator_and_custom_transformer_protocol_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/03_Scikit_Learn_추정기_규약과_파이프라인/001_sklearn_base_estimator_and_custom_transformer_protocol/main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [3장. Scikit-Learn 추정기 규약(BaseEstimator)과 데이터 누수 방지 파이프라인]
# 001. Scikit-Learn BaseEstimator · TransformerMixin 규약과 clone() 불변성 (p.30 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 예상 실행 결과 ---
# params={'q_high': 75.0, 'q_low': 25.0}, clipped=[10.0, 10.0, 20.0, 30.0, 30.0], unfitted_clone=True


def main() -> None:
    # Step 1: BaseEstimator와 TransformerMixin을 상속해 fit에서 lower_bounds_, upper_bounds_를 계산하는 QuantileClipper를 구현합니다.
    # Step 2: fit_transform 결과와 sklearn.base.clone() 복제본이 미학습 상태로 초기화되는지 확인합니다.
    pass


if __name__ == "__main__":
    main()
