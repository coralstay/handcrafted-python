# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-04_AI_툴콜링과_에이전트_엔진_001_cpython_inspect_tool_schema_decorator_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/04_AI_툴콜링과_에이전트_엔진/001_cpython_inspect_tool_schema_decorator/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [4장. 밑바닥부터 만드는 AI 툴콜링 · ReAct · MCP · Reflexion 엔진]
# 001. CPython inspect.signature + __annotations__ 기반 @tool 스키마 합성기 (p.140 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 예상 실행 결과 ---
# name=calculate_perplexity, required=['avg_logprob'], result=1.65


def main() -> None:
    # Step 1: inspect.signature(fn)와 get_type_hints(fn)로 매개변수별 JSON 타입과 필수(required) 목록을 추출하는 @tool 데코레이터를 작성합니다.
    # Step 2: 기본값이 없는 인자만 required 리스트에 추가하고 fn.schema 사전을 부착합니다.
    pass


if __name__ == "__main__":
    main()
