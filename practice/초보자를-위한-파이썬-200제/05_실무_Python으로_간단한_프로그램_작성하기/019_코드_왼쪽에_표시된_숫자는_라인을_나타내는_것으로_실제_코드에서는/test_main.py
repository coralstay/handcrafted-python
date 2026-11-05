# ==============================================================================
# @file: 초보자를-위한-파이썬-200제-05_실무_Python으로_간단한_프로그램_작성하기_019_코드_왼쪽에_표시된_숫자는_라인을_나타내는_것으로_실제_코드에서는_test_main.py
# @path: practice/초보자를-위한-파이썬-200제/05_실무_Python으로_간단한_프로그램_작성하기/019_코드_왼쪽에_표시된_숫자는_라인을_나타내는_것으로_실제_코드에서는/test_main.py
# @book: 《초보자를 위한 파이썬 200제》
# ==============================================================================

# [5장. 실무 Python으로 간단한 프로그램 작성하기]
# 019. 코드 왼쪽에 표시된 숫자는 라인을 나타내는 것으로 실제 코드에서는 입력하지 않습니다 (p.28 L15)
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
    assert info["page"] == "p.28"
    assert len(info["keywords"]) == 4


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
