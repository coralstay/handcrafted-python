# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-03_디스크립터와_프레임_제너레이터_002_generator_frame_suspension_and_resume_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/03_디스크립터와_프레임_제너레이터/002_generator_frame_suspension_and_resume/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [3장. CPython 디스크립터 슬롯 · 제너레이터 프레임 · 클로저]
# 002. Objects/genobject.c 제너레이터의 프레임 보존(gi_frame)과 일시정지·재개 (p.110 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (C) ---
# /* CPython 3.13: Include/internal/pycore_genobject.h */
# struct _PyGenObject {
#     PyObject_HEAD
#     PyObject *gi_weakreflist;
#     PyObject *gi_name;
#     PyObject *gi_qualname;
#     _PyErr_StackItem gi_exc_state;
#     PyObject *gi_origin_or_finalizer;
#     char gi_hooks_inited;
#     char gi_closed;
#     int8_t gi_frame_state;         /* FRAME_CREATED, FRAME_SUSPENDED, ... */
#     _PyInterpreterFrame gi_iframe; /* 프레임과 지역변수 배열이 제너레이터 내부에 내장됨 */
# };
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# v1=10, frame_total=10, v2=35, ip_advanced=True


def main() -> None:
    # Step 1: next(gen)으로 첫 번째 yield에서 멈춘 뒤 gen.gi_frame.f_lasti와 f_locals['total']을 읽습니다.
    # Step 2: gen.send(25)로 값을 주입해 재개한 뒤 두 번째 산출값(35)과 f_lasti 전진 여부를 반환합니다.
    pass


if __name__ == "__main__":
    main()
