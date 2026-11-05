# ==============================================================================
# @file: 초보자를-위한-파이썬-200제-05_실무_Python으로_간단한_프로그램_작성하기_047_관계_연산자는_두_개의_값을_서로_비교하여_참인지_거짓인지_판단할_test_main.py
# @path: practice/초보자를-위한-파이썬-200제/05_실무_Python으로_간단한_프로그램_작성하기/047_관계_연산자는_두_개의_값을_서로_비교하여_참인지_거짓인지_판단할/test_main.py
# @book: 《초보자를 위한 파이썬 200제》
# ==============================================================================

# [5장. 실무 Python으로 간단한 프로그램 작성하기]
# 047. 관계 연산자는 두 개의 값을 서로 비교하여 참인지 거짓인지 판단할 때 사용되 (p.64 L18)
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
def test_summarize_table():
    mod = load_main()
    cols, row_count = mod.summarize_table()
    assert len(cols) == 2
    assert row_count == 4


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
