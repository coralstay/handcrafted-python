# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-02_CPython_바이트코드와_평가루프_002_ceval_eval_frame_stack_vm_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/02_CPython_바이트코드와_평가루프/002_ceval_eval_frame_stack_vm/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [2장. CPython 바이트코드 컴파일러와 평가 루프 (Python/ceval.c)]
# 002. _PyEval_EvalFrameDefault 바이트코드 스택 가상머신(VM) 직접 구현 (p.68 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (C) ---
# /* CPython 3.13: Python/bytecodes.c & Python/ceval.c */
# inst(LOAD_FAST, ( -- value)) {
#     value = GETLOCAL(oparg);
#     assert(value != NULL);
#     Py_INCREF(value);
# }
#
# inst(STORE_FAST, (value -- )) {
#     SETLOCAL(oparg, value);
# }
#
# inst(RETURN_VALUE, (retval -- )) {
#     _PyFrame_SetStackPointer(frame, stack_pointer);
#     return retval;
# }
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# vm_result=17


def main() -> None:
    # Step 1: eval_stack 리스트를 준비하고 instructions의 (opcode, oparg)를 순회합니다.
    # Step 2: LOAD_FAST, LOAD_CONST, STORE_FAST, BINARY_ADD, BINARY_MUL, RETURN_VALUE를 스택 PUSH/POP으로 구현합니다.
    pass


if __name__ == "__main__":
    main()
