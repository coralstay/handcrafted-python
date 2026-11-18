# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-05_필독_PEP와_CPython_최신진화_002_pep703_nogil_biased_reference_counting_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/05_필독_PEP와_CPython_최신진화/002_pep703_nogil_biased_reference_counting/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [5장. 필독 핵심 PEP & CPython 최신 진화 (GC · PEP 703 · PEP 544)]
# 002. PEP 703 Free-Threaded CPython (No-GIL)과 편향 참조 카운팅(Biased Refcounting) (p.204 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (C) ---
# /* CPython 3.13: Include/object.h — PEP 703 Py_GIL_DISABLED */
# #ifdef Py_GIL_DISABLED
# struct _object {
#     uintptr_t ob_tid;           /* 소유자 스레드 ID (Owner thread ID) */
#     uint16_t _padding;
#     struct PyMutex ob_mutex;    /* 객체별 경량 1바이트 뮤텍스 */
#     uint8_t ob_gc_bits;
#     uint32_t ob_ref_local;      /* 소유자 스레드 전용 빠른 비원자적 카운트 */
#     Py_ssize_t ob_ref_shared;   /* 타 스레드 공유 원자적 카운트 */
#     PyTypeObject *ob_type;
# };
# #endif
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# p1=fast_local, p2=atomic_shared, local=1, shared=1, total=2


def main() -> None:
    # Step 1: owner_tid를 저장하고 ob_ref_local=1, ob_ref_shared=0으로 초기화하는 BiasedRefObject를 작성합니다.
    # Step 2: caller_tid == ob_tid 이면 ob_ref_local을, 다른 스레드이면 ob_ref_shared를 증감합니다.
    pass


if __name__ == "__main__":
    main()
