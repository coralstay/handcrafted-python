<!--
==============================================================================
@file: CPython-앤-AI-툴콜링-핸드크래프티드-03_디스크립터와_프레임_제너레이터_002_generator_frame_suspension_and_resume_PITFALLS.md
@path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/03_디스크립터와_프레임_제너레이터/002_generator_frame_suspension_and_resume/PITFALLS.md
@book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
==============================================================================
-->

# 주의할 점 (Pitfalls)

- 함수의 입력 타입·반환값 계약을 명확히 유지하고 부수효과(Side Effect)로 인해 호출자의 인자가 의도치 않게 변경되지 않도록 주의합니다.
