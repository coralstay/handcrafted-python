# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-03_Scikit_Learn_추정기_규약과_파이프라인_001_sklearn_base_estimator_and_custom_transformer_protocol_test_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/03_Scikit_Learn_추정기_규약과_파이프라인/001_sklearn_base_estimator_and_custom_transformer_protocol/test_main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [3장. Scikit-Learn 추정기 규약(BaseEstimator)과 데이터 누수 방지 파이프라인]
# 001. Scikit-Learn BaseEstimator · TransformerMixin 규약과 clone() 불변성 (p.30 L1)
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
def test_verify_custom_transformer():
    mod = load_main()
    params, clipped, unfitted = mod.verify_custom_transformer()
    assert params == {"q_low": 25.0, "q_high": 75.0}
    assert clipped == [10.0, 10.0, 20.0, 30.0, 30.0]
    assert unfitted is True


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
