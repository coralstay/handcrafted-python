# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-06_파이썬_생태계_표준_아키텍처_003_python_c_api_and_buffer_protocol_pep3118_test_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/06_파이썬_생태계_표준_아키텍처/003_python_c_api_and_buffer_protocol_pep3118/test_main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [6장. 현대 파이썬 생태계 표준 (PEP 517/621 패키징 · asyncio · C-ABI)]
# 003. PEP 3118 버퍼 프로토콜(memoryview Zero-Copy)과 네이티브 C/Rust 생태계 연동 (p.268 L1)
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
def test_mutate_via_zero_copy_memoryview():
    mod = load_main()
    updated, item_sz = mod.mutate_via_zero_copy_memoryview()
    assert updated == b"CPYTHON_FAS"
    assert item_sz == 1


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
