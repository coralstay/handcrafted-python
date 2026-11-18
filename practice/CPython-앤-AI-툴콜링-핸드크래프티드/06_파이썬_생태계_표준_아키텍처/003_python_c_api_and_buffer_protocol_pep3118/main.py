# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-06_파이썬_생태계_표준_아키텍처_003_python_c_api_and_buffer_protocol_pep3118_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/06_파이썬_생태계_표준_아키텍처/003_python_c_api_and_buffer_protocol_pep3118/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [6장. 현대 파이썬 생태계 표준 (PEP 517/621 패키징 · asyncio · C-ABI)]
# 003. PEP 3118 버퍼 프로토콜(memoryview Zero-Copy)과 네이티브 C/Rust 생태계 연동 (p.268 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (C) ---
# /* CPython 3.13: Include/cpython/object.h — PEP 3118 Buffer Protocol */
# typedef struct bufferinfo {
#     void *buf;              /* 원시 C 메모리 시작 주소 (Zero-copy pointer) */
#     PyObject *obj;          /* 소유자 객체 참조 */
#     Py_ssize_t len;         /* 전체 바이트 크기 */
#     Py_ssize_t itemsize;    /* 원소당 바이트 크기 */
#     int readonly;
#     int ndim;
#     char *format;
#     Py_ssize_t *shape;
#     Py_ssize_t *strides;
# } Py_buffer;
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# buffer=CPYTHON_FAS, itemsize=1


def main() -> None:
    # Step 1: bytearray(b'CPYTHON_GIL')에 대한 memoryview를 생성하고 view[8:11] 부분 뷰를 만듭니다.
    # Step 2: sub_view[:]에 b'FAS'를 대입해 원본 raw_buffer가 복사 없이 즉시 바뀌는지 확인합니다.
    pass


if __name__ == "__main__":
    main()
