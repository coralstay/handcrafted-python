# ==============================================================================
# @file: 95가지-파이썬-알고리즘-인터뷰-04_빅오_자료형_012_fruits_라는_리스트를_출력하면_당연히_리스트_형태로_출력된다_test_main.py
# @path: practice/95가지-파이썬-알고리즘-인터뷰/04_빅오_자료형/012_fruits_라는_리스트를_출력하면_당연히_리스트_형태로_출력된다/test_main.py
# @book: 《95가지 파이썬 알고리즘 인터뷰》
# ==============================================================================

# [4장. 빅오, 자료형]
# 012. `fruits`라는 리스트를 출력하면 당연히 리스트 형태로 출력된다 (p.314 L8)
# pytest 표준에 맞춰 테스트를 작성해 검증하세요 (pytest test_main.py).
import importlib.util
import pathlib
import runpy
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
def test_execution(capsys):
    load_main()
    runpy.run_path(str(HERE / "main.py"), run_name="__main__")
    captured = capsys.readouterr().out.strip()
    assert captured == 'lemon pear watermelon tomato'


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
