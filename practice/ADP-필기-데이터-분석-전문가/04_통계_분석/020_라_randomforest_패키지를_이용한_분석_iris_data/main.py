# ==============================================================================
# @file: ADP-필기-데이터-분석-전문가-04_통계_분석_020_라_randomforest_패키지를_이용한_분석_iris_data_main.py
# @path: practice/ADP-필기-데이터-분석-전문가/04_통계_분석/020_라_randomforest_패키지를_이용한_분석_iris_data/main.py
# @book: 《ADP 필기 데이터 분석 전문가》
# ==============================================================================

# [4장. 통계 분석]
# 020. 라) randomforest 패키지를 이용한 분석(iris data) (p.571 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (R) ---
# > idx <- sample(2, nrow(iris), replace=TRUE, prob=c(0.7, 0.3))
# > train.data <- iris[idx==2,]
# > test.data <- iris[idx==1,]
# > r.f <- randomForest(Species~.,data=train.data,ntree=100,proximity=TRUE)
#
# > table(predict(r.f), train.data$Species)
#
#              setosa versicolor virginica
#   setosa         16          0         0
#   versicolor      0         11         0
#   virginica       0          1        14
#
# > plot(r.f)
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# Petal(1.4, 0.2) -> setosa
# Petal(4.5, 1.5) -> versicolor
# Petal(5.8, 2.2) -> virginica


def main() -> None:
    # Step 1: README.md의 '라) randomforest 패키지를 이용한 분석(iris data)' 원문 문단과 수식·표·도해 해설을 읽습니다.
    # Step 2: README.md의 따라 칠 목표 코드를 보며 main.py에 직접 파이썬 코드를 타이핑합니다.
    pass


if __name__ == "__main__":
    main()
