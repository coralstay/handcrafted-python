# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-03_Scikit_Learn_추정기_규약과_파이프라인_003_sklearn_gradient_boosting_and_permutation_importance_test_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/03_Scikit_Learn_추정기_규약과_파이프라인/003_sklearn_gradient_boosting_and_permutation_importance/test_main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [3장. Scikit-Learn 추정기 규약(BaseEstimator)과 데이터 누수 방지 파이프라인]
# 003. Gradient Boosting 잔차 적합 원리와 Permutation Importance 피처 중요도 (p.32 L1)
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
def test_train_gbr_and_rank_features():
    mod = load_main()
    top_idx, r2_val = mod.train_gbr_and_rank_features()
    assert top_idx == 0
    assert r2_val >= 0.98


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
