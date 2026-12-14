# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-01_NumPy_PyArrayObject_스트라이드와_벡터화_002_numpy_broadcasting_and_einsum_tensor_contraction_test_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/01_NumPy_PyArrayObject_스트라이드와_벡터화/002_numpy_broadcasting_and_einsum_tensor_contraction/test_main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [1장. NumPy 내부 구조(PyArrayObject)와 SciPy 선형대수·통계검정]
# 002. 브로드캐스팅(stride=0) 규칙과 np.einsum 다차원 텐서 축약 (p.11 L1)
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
def test_compute_pairwise_distance_and_einsum():
    mod = load_main()
    dist_mat, attn_shape = mod.compute_pairwise_distance_and_einsum()
    assert dist_mat[0][1] == 25.0
    assert dist_mat[0][2] == 100.0
    assert attn_shape == (2, 2, 3, 5)


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
