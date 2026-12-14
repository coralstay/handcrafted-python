# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-05_PyTorch_nn_Module_DataLoader와_학습루프_001_pytorch_nn_module_state_dict_buffers_and_hooks_test_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/05_PyTorch_nn_Module_DataLoader와_학습루프/001_pytorch_nn_module_state_dict_buffers_and_hooks/test_main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [5장. PyTorch nn.Module 내부 구조 · Hook · DataLoader · 학습 루프]
# 001. nn.Module (`_parameters` vs `_buffers`) 레지스트리와 Forward Hook 해부 (p.50 L1)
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
def test_inspect_module_registry_and_hook():
    mod = load_main()
    params, bufs, hook_shape = mod.inspect_module_registry_and_hook()
    assert params == ["scale"]
    assert bufs == ["running_mean"]
    assert hook_shape == (2, 3)


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
