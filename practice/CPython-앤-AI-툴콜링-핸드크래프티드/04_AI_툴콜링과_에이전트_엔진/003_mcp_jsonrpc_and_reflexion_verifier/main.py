# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-04_AI_툴콜링과_에이전트_엔진_003_mcp_jsonrpc_and_reflexion_verifier_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/04_AI_툴콜링과_에이전트_엔진/003_mcp_jsonrpc_and_reflexion_verifier/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [4장. 밑바닥부터 만드는 AI 툴콜링 · ReAct · MCP · Reflexion 엔진]
# 003. MCP (Model Context Protocol) JSON-RPC 2.0 서버 & Reflexion 자기교정 루프 (p.172 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 예상 실행 결과 ---
# tools=1, pass1=False, pass2=True


def main() -> None:
    # Step 1: method == 'tools/list' 일 때 등록된 도구 메타데이터 목록을 JSON-RPC 2.0 포맷으로 반환합니다.
    # Step 2: method == 'tools/call' 일 때 ast.parse(code)로 파이썬 코드 구문을 검사해 passed 여부와 SyntaxError 피드백(Reflexion용)을 반환합니다.
    pass


if __name__ == "__main__":
    main()
