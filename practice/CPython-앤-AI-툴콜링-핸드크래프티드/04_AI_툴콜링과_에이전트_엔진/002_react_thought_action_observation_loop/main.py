# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-04_AI_툴콜링과_에이전트_엔진_002_react_thought_action_observation_loop_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/04_AI_툴콜링과_에이전트_엔진/002_react_thought_action_observation_loop/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [4장. 밑바닥부터 만드는 AI 툴콜링 · ReAct · MCP · Reflexion 엔진]
# 002. ReAct (Thought → Action → Observation) 에이전트 루프 밑바닥 구현 (p.156 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 예상 실행 결과 ---
# calls=2 | 최종 정답은 50입니다.


def main() -> None:
    # Step 1: messages 리스트에 사용자 질문을 넣고 max_turns만큼 루프를 돕니다.
    # Step 2: model_step(messages) 응답에 tool_call이 있으면 tools[tool_name](**tool_args)를 실행해 role='tool' 메시지로 추가합니다.
    # Step 3: tool_call이 없으면 최종 content 문자열과 누적 도구 호출 횟수를 반환합니다.
    pass


if __name__ == "__main__":
    main()
