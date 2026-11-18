# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-01_NumPy_PyArrayObject_스트라이드와_벡터화_001_numpy_pyarrayobject_strides_and_views_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/01_NumPy_PyArrayObject_스트라이드와_벡터화/001_numpy_pyarrayobject_strides_and_views/main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [1장. NumPy 내부 구조(PyArrayObject)와 SciPy 선형대수·통계검정]
# 001. PyArrayObject C 구조체와 Strides 기반 Zero-Copy 슬라이딩 윈도우 (p.10 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (C) ---
# /* NumPy 2.x: numpy/_core/include/numpy/ndarraytypes.h */
# typedef struct tagPyArrayObject_fields {
#     PyObject_HEAD
#     /* Pointer to the raw data buffer */
#     char *data;
#     /* The number of dimensions, also called 'ndim' */
#     int nd;
#     /* The size in each dimension, also called 'shape' */
#     npy_intp *dimensions;
#     /* Number of bytes to jump to get to the next element in each dimension */
#     npy_intp *strides;
#     /* Borrowed reference to base object that owns the data */
#     PyObject *base;
#     PyArray_Descr *descr;
#     int flags;
# } PyArrayObject_fields;
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# shape=(4, 3), strides=(8, 8), shared=True, sums=[6, 9, 12, 15]


def main() -> None:
    # Step 1: np.arange(1, 7, dtype=np.int64)로 원소당 8바이트인 1차원 배열을 생성합니다.
    # Step 2: as_strided로 shape=(4, 3), strides=(8, 8) 뷰를 만들고 np.shares_memory와 행별 합계를 확인합니다.
    pass


if __name__ == "__main__":
    main()
