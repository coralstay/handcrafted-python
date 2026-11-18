# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-02_CPython_바이트코드와_평가루프_001_pycodeobject_and_ast_pipeline_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/02_CPython_바이트코드와_평가루프/001_pycodeobject_and_ast_pipeline/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [2장. CPython 바이트코드 컴파일러와 평가 루프 (Python/ceval.c)]
# 001. PEG 파서(AST) → PyCodeObject(__code__) 컴파일 파이프라인 해부 (p.52 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (C) ---
# /* CPython 3.13: Include/cpython/code.h */
# struct PyCodeObject {
#     PyObject_VAR_HEAD
#     PyObject *co_consts;        /* list of constants used */
#     PyObject *co_names;         /* list of strings (names used) */
#     PyObject *co_exceptiontable;/* Byte string encoding exception handling */
#     int co_flags;               /* CO_OPTIMIZED, CO_GENERATOR, ... */
#     int co_argcount;            /* arguments, except *args */
#     int co_stacksize;           /* #entries needed for evaluation stack */
#     PyObject *co_localsplusnames; /* Tuple mapping frame offset to name */
#     char co_code_adaptive[1];   /* 2-byte [opcode, oparg] wordcode array */
# };
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# args=2, vars=('x', 'weight', 'bias'), const10=True, ast=BinOp


def main() -> None:
    # Step 1: compute_linear.__code__에서 co_argcount, co_varnames, co_consts를 추출합니다.
    # Step 2: ast.parse('x * weight + bias', mode='eval')로 최상위 수식 노드 타입(BinOp)을 확인합니다.
    pass


if __name__ == "__main__":
    main()
