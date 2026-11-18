# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-02_Pandas_PyArrow_Polars_데이터엔진_002_pandas_groupby_split_apply_combine_and_window_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/02_Pandas_PyArrow_Polars_데이터엔진/002_pandas_groupby_split_apply_combine_and_window/main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [2장. Pandas · PyArrow · Polars 컬럼나 엔진과 데이터 파이프라인]
# 002. GroupBy Split-Apply-Combine (`transform` 그룹 정규화 & `rolling` 윈도우) (p.21 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 예상 실행 결과 ---
# filled=[80.0, 90.0, 100.0, 50.0, 70.0], centered=[-10.0, 0.0, 10.0, -10.0, 10.0]


def main() -> None:
    # Step 1: df.groupby('dept')['score'].transform('mean')으로 부서별 평균을 구해 결측치를 채웁니다.
    # Step 2: 채워진 점수에서 부서별 평균을 빼 그룹 내 중심화 편차(centered) 리스트를 반환합니다.
    pass


if __name__ == "__main__":
    main()
