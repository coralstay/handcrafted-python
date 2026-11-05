# ==============================================================================
# @file: ADP-필기-데이터-분석-전문가-04_통계_분석_024_나_예상문제_main.py
# @path: practice/ADP-필기-데이터-분석-전문가/04_통계_분석/024_나_예상문제/main.py
# @book: 《ADP 필기 데이터 분석 전문가》
# ==============================================================================

# [4장. 통계 분석]
# 024. 나. 예상문제 (p.688 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (R) ---
# > library(rpart)
# > tree<-rpart(Species~., data=iris)
# > tree
# n= 150
#
# node), split, n, loss, yval, (yprob)
#       * denotes terminal node
#
# 1) root 150 100 setosa (0.33333333 0.33333333 0.33333333)
#   2) Petal.Length< 2.45 50   0 setosa (1.00000000 0.00000000 0.00000000) *
#   3) Petal.Length>=2.45 100  50 versicolor (0.00000000 0.50000000 0.50000000)
#     6) Petal.Width< 1.75  54   5 versicolor (0.00000000 0.90740741 0.09259259) *
#     7) Petal.Width>=1.75  46   1 virginica (0.00000000 0.02173913 0.97826087) *
#
# > library(rpart.plot)
# > prp(tree, type=4, extra=2)
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# Petal(1.4, 0.2) -> setosa
# Petal(4.5, 1.5) -> versicolor
# Petal(5.8, 2.2) -> virginica


def main() -> None:
    # Step 1: README.md의 '나. 예상문제' 원문 문단과 수식·표·도해 해설을 읽습니다.
    # Step 2: README.md의 따라 칠 목표 코드를 보며 main.py에 직접 파이썬 코드를 타이핑합니다.
    pass


if __name__ == "__main__":
    main()
