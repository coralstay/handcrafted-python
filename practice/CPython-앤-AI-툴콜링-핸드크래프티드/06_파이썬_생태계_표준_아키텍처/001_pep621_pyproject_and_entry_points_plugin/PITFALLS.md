<!--
==============================================================================
@file: CPython-앤-AI-툴콜링-핸드크래프티드-06_파이썬_생태계_표준_아키텍처_001_pep621_pyproject_and_entry_points_plugin_PITFALLS.md
@path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/06_파이썬_생태계_표준_아키텍처/001_pep621_pyproject_and_entry_points_plugin/PITFALLS.md
@book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
==============================================================================
-->

# 주의할 점 (Pitfalls)

- 함수의 입력 타입·반환값 계약을 명확히 유지하고 부수효과(Side Effect)로 인해 호출자의 인자가 의도치 않게 변경되지 않도록 주의합니다.
