# ==============================================================================
# @file: 초보자를-위한-파이썬-200제-05_실무_Python으로_간단한_프로그램_작성하기_052_장_나중에_넣은_물건이_그릇_맨_위에_있을_것이므로_이_물건이_가_test_main.py
# @path: practice/초보자를-위한-파이썬-200제/05_실무_Python으로_간단한_프로그램_작성하기/052_장_나중에_넣은_물건이_그릇_맨_위에_있을_것이므로_이_물건이_가/test_main.py
# @book: 《초보자를 위한 파이썬 200제》
# ==============================================================================

# [5장. 실무 Python으로 간단한 프로그램 작성하기]
# 052. 장 나중에 넣은 물건이 그릇 맨 위에 있을 것이므로 이 물건이 가장 먼저 나오게 됩니다 (p.269 L1)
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
def test_review_paragraph_concepts():
    mod = load_main()
    info = mod.review_paragraph_concepts()
    assert info["page"] == "p.269"
    assert len(info["keywords"]) == 4


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
