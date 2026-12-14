# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-05_필독_PEP와_CPython_최신진화_002_pep703_nogil_biased_reference_counting_test_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/05_필독_PEP와_CPython_최신진화/002_pep703_nogil_biased_reference_counting/test_main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [5장. 필독 핵심 PEP & CPython 최신 진화 (GC · PEP 703 · PEP 544)]
# 002. PEP 703 Free-Threaded CPython (No-GIL)과 편향 참조 카운팅(Biased Refcounting) (p.204 L1)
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
def test_biased_ref_object():
    mod = load_main()
    obj = mod.BiasedRefObject(owner_tid=1)
    assert obj.incref(1) == "fast_local"
    assert obj.incref(2) == "atomic_shared"
    assert obj.decref(1) == 2
    assert obj.decref(2) == 1
    assert obj.decref(1) == 0


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
