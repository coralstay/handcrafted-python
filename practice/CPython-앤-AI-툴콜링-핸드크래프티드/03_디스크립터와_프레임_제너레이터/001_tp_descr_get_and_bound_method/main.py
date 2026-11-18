# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-03_디스크립터와_프레임_제너레이터_001_tp_descr_get_and_bound_method_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/03_디스크립터와_프레임_제너레이터/001_tp_descr_get_and_bound_method/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [3장. CPython 디스크립터 슬롯 · 제너레이터 프레임 · 클로저]
# 001. Objects/funcobject.c 의 func_descr_get과 self 자동 바인딩 원리 (p.96 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (C) ---
# /* CPython 3.13: Objects/funcobject.c */
# static PyObject *
# func_descr_get(PyObject *func, PyObject *obj, PyObject *type)
# {
#     if (obj == Py_None || obj == NULL) {
#         return Py_NewRef(func);  /* 클래스로 접근 시 원본 함수 그대로 반환 */
#     }
#     return PyMethod_New(func, obj); /* 인스턴스로 접근 시 Bound Method 생성 */
# }
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# CPython: tp_descr_get works!


def main() -> None:
    # Step 1: __get__(self, instance, owner) 메서드를 가진 HandcraftedFunctionDescriptor를 구현합니다.
    # Step 2: instance가 None이면 원본 함수를, 아니면 첫 인자로 instance를 바인딩한 람다를 반환합니다.
    pass


if __name__ == "__main__":
    main()
