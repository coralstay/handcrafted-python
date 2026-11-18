# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-01_CPython_객체모델과_메모리_002_pylongobject_variable_digits_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/01_CPython_객체모델과_메모리/002_pylongobject_variable_digits/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [1장. CPython 객체 모델과 메모리 레이아웃 (Include/object.h)]
# 002. PyLongObject 가변 길이 30비트 배열(ob_digit)과 임의 정밀도 정수 (p.24 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (C) ---
# /* CPython 3.13: Include/cpython/longintrepr.h */
# #define PyLong_SHIFT    30
# #define PyLong_BASE     ((digit)1 << PyLong_SHIFT)
# #define PyLong_MASK     ((digit)(PyLong_BASE - 1))
#
# typedef uint32_t digit;
#
# struct _PyLongValue {
#     uintptr_t lv_tag; /* Number of digits, sign and flags */
#     digit ob_digit[1];
# };
#
# struct _longobject {
#     PyObject_HEAD
#     _PyLongValue long_value;
# };
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# digit_step_bytes=[4, 4]


def main() -> None:
    # Step 1: 1 << 29 (1칸), 1 << 30 (2칸), 1 << 60 (3칸) 정수를 생성합니다.
    # Step 2: sys.getsizeof()로 각 정수의 바이트 크기를 재서 인접 구간의 크기 차이([4, 4])를 반환합니다.
    pass


if __name__ == "__main__":
    main()
