# ==============================================================================
# @file: flunt-python-04_유니코드_대조_알고리즘을_이용한_정렬_002_GNU_리눅스_macOS_윈도우에서_테스트했고_적어도_간단한_예제_test_main.py
# @path: practice/flunt-python/04_유니코드_대조_알고리즘을_이용한_정렬/002_GNU_리눅스_macOS_윈도우에서_테스트했고_적어도_간단한_예제/test_main.py
# @book: 《flunt python》
# ==============================================================================

# [4장]
# 002. GNU/리눅스, macOS, 윈도우에서 테스트했고, 적어도 간단한 예제에서는 (p.205 L16)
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
    assert info["page"] == "p.205"
    assert len(info["keywords"]) == 4


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
