<!--
==============================================================================
@file: CPython-앤-AI-툴콜링-핸드크래프티드-05_필독_PEP와_CPython_최신진화_002_pep703_nogil_biased_reference_counting_PITFALLS.md
@path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/05_필독_PEP와_CPython_최신진화/002_pep703_nogil_biased_reference_counting/PITFALLS.md
@book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
==============================================================================
-->

# 주의할 점 (Pitfalls)

- 함수의 입력 타입·반환값 계약을 명확히 유지하고 부수효과(Side Effect)로 인해 호출자의 인자가 의도치 않게 변경되지 않도록 주의합니다.
