# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-05_필독_PEP와_CPython_최신진화_001_cpython_cyclic_gc_and_generations_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/05_필독_PEP와_CPython_최신진화/001_cpython_cyclic_gc_and_generations/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [5장. 필독 핵심 PEP & CPython 최신 진화 (GC · PEP 703 · PEP 544)]
# 001. Python/gc.c 순환 참조 가비지 컬렉터(Cyclic GC)와 임시 참조 차감 알고리즘 (p.188 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (C) ---
# /* CPython 3.13: Include/internal/pycore_gc.h & Python/gc.c */
# typedef struct _gc_head {
#     uintptr_t _gc_next;
#     uintptr_t _gc_prev;
# } PyGC_Head;
#
# static void
# update_refs(PyGC_Head *containers) {
#     for (PyGC_Head *gc = GC_NEXT(containers); gc != containers; gc = GC_NEXT(gc)) {
#         gc_reset_refs(gc, Py_REFCNT(FROM_GC(gc)));
#     }
# }
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# unreachable=['A', 'B']


def main() -> None:
    # Step 1: refcounts 사전을 복사해 작업용 gc_refs 사전을 초기화합니다.
    # Step 2: edges의 모든 내부 참조 대상(target)의 gc_refs를 1씩 차감한 뒤 gc_refs == 0인 노드 목록을 정렬해 반환합니다.
    pass


if __name__ == "__main__":
    main()
