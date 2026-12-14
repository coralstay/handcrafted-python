# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-04_AI_툴콜링과_에이전트_엔진_003_mcp_jsonrpc_and_reflexion_verifier_test_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/04_AI_툴콜링과_에이전트_엔진/003_mcp_jsonrpc_and_reflexion_verifier/test_main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [4장. 밑바닥부터 만드는 AI 툴콜링 · ReAct · MCP · Reflexion 엔진]
# 003. MCP (Model Context Protocol) JSON-RPC 2.0 서버 & Reflexion 자기교정 루프 (p.172 L1)
# pytest 표준에 맞춰 테스트를 작성해 검증하세요 (pytest test_main.py).
import importlib.util
import pathlib
import sys

try:
    import pytest
except ImportError:
    pytest = None

HERE = pathlib.Path(__file__).resolve().parent


def _is_untouched_stub() -> bool:
    src = (HERE / "main.py").read_text(encoding="utf-8")
    code_lines = [line.strip() for line in src.splitlines() if line.strip() and not line.strip().startswith("#")]
    return code_lines == ["def main() -> None:", "pass", 'if __name__ == "__main__":', "main()"]


def load_main():
    """같은 폴더의 main.py를 모듈로 동적 로드한다 (미작성 스켈레톤이면 pytest.skip)."""
    if _is_untouched_stub():
        if pytest is not None:
            pytest.skip("TODO: main.py에 목표 코드를 타이핑하여 실습을 완성하세요.")
    spec = importlib.util.spec_from_file_location("kata_main", HERE / "main.py")
    if spec is None or spec.loader is None:
        raise ImportError("main.py를 로드할 수 없습니다.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# --- 추천 검증 테스트 ---
def test_mini_mcp_server():
    mod = load_main()
    srv = mod.MiniMCPServer()
    r1 = srv.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r1["result"]["tools"][0]["name"] == "verify_python_syntax"
    r2 = srv.handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"arguments": {"code": "x = 1 +"}}})
    assert r2["result"]["passed"] is False
    r3 = srv.handle_rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"arguments": {"code": "x = 1 + 2"}}})
    assert r3["result"]["passed"] is True


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
