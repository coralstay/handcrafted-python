# ==============================================================================
# @file: Deep-Learning-from-scratch-04_배치용_교차_엔트로피_오차_구현하기_007_그림_5_25_의_계산_그래프에서는_각_변수의_형상에_주의해서_살_test_main.py
# @path: practice/Deep-Learning-from-scratch/04_배치용_교차_엔트로피_오차_구현하기/007_그림_5_25_의_계산_그래프에서는_각_변수의_형상에_주의해서_살/test_main.py
# @book: 《Deep Learning from scratch》
# ==============================================================================

# [4장]
# 007. [그림 5-25]의 계산 그래프에서는 각 변수의 형상에 주의해서 살펴봅시다 (p.173 L1)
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
    spec.loader.exec_module(module)
    return module


# --- 추천 검증 테스트 ---
def test_evaluate_formula_terms():
    mod = load_main()
    formula_str, total = mod.evaluate_formula_terms()
    assert len(formula_str) == 10
    assert total == 3.0


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
