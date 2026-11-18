# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-01_CPython_객체모델과_메모리_001_pyobject_refcnt_and_type_pointer_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/01_CPython_객체모델과_메모리/001_pyobject_refcnt_and_type_pointer/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [1장. CPython 객체 모델과 메모리 레이아웃 (Include/object.h)]
# 001. PyObject 구조체와 ob_refcnt · ob_type 메모리 직접 해부 (p.10 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (C) ---
# /* CPython 3.13: Include/object.h */
# struct _object {
#     _PyObject_HEAD_EXTRA
#     union {
#         Py_ssize_t ob_refcnt;
#         PY_UINT32_T ob_refcnt_split[2];
#     };
#     PyTypeObject *ob_type;
# };
# typedef struct _object PyObject;
#
# static inline PyTypeObject* Py_TYPE(const PyObject *ob) {
#     return ob->ob_type;
# }
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# ob_type_match=True, refcnt_delta=1


def main() -> None:
    # Step 1: ctypes.Structure를 상속받아 ob_refcnt(c_ssize_t)와 ob_type(c_void_p) 필드를 가진 CPyObject 클래스를 정의합니다.
    # Step 2: CPyObject.from_address(id(sample))로 실제 RAM의 PyObject 헤더를 읽고 ob_type 포인터와 참조 횟수 변화량(1)을 반환합니다.
    pass


if __name__ == "__main__":
    main()
