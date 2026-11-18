# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-01_CPython_객체모델과_메모리_003_pydictobject_compact_hash_table_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/01_CPython_객체모델과_메모리/003_pydictobject_compact_hash_table/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [1장. CPython 객체 모델과 메모리 레이아웃 (Include/object.h)]
# 003. PyDictObject 컴팩트 해시 테이블(dk_indices + dk_entries) 직접 구현 (p.38 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (C) ---
# /* CPython 3.13: Include/cpython/dictobject.h & Objects/dictobject.c */
# #define DKIX_EMPTY (-1)
#
# typedef struct {
#     Py_hash_t me_hash;
#     PyObject *me_key;
#     PyObject *me_value;
# } PyDictKeyEntry;
#
# struct _dictkeysobject {
#     Py_ssize_t dk_refcnt;
#     uint8_t dk_log2_size;    /* 해시 슬롯 수 = 1 << dk_log2_size */
#     Py_ssize_t dk_nentries;  /* dk_entries에 쌓인 엔트리 개수 */
#     char dk_indices[];       /* 희소 인덱스 배열 뒤편에 dk_entries가 연속 배치됨 */
# };
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# keys=['first', 'second', 'third'], second=20


def main() -> None:
    # Step 1: dk_indices(초기값 -1)와 dk_entries(밀집 리스트)를 가진 CompactDict를 작성합니다.
    # Step 2: CPython 선형/선형합동 탐사 식 slot = (slot * 5 + 1) & mask 로 빈 슬롯 또는 일치 키를 찾습니다.
    # Step 3: 신규 키면 dk_indices[slot]에 dk_entries의 현재 길이를 기록하고 dk_entries에 (hash, key, value)를 추가합니다.
    pass


if __name__ == "__main__":
    main()
