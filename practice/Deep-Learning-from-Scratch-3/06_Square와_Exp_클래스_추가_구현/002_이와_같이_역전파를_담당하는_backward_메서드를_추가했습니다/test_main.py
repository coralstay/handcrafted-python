# ==============================================================================
# @file: Deep-Learning-from-Scratch-3-06_Square와_Exp_클래스_추가_구현_002_이와_같이_역전파를_담당하는_backward_메서드를_추가했습니다_test_main.py
# @path: practice/Deep-Learning-from-Scratch-3/06_Square와_Exp_클래스_추가_구현/002_이와_같이_역전파를_담당하는_backward_메서드를_추가했습니다/test_main.py
# @book: 《Deep Learning from Scratch 3》
# ==============================================================================

# [6장]
# 002. 이와 같이 역전파를 담당하는 backward 메서드를 추가했습니다 (p.69 L18)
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
    assert len(formula_str) == 7
    assert total == 2.0


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
