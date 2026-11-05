# ==============================================================================
# @file: LLM을-활용한-실전-AI-애플리케이션-개발-03_학습한_모델_업로드하기_007_LLM은_모델_파라미터가_많아_모델_전체를_학습시킬_경우_GPU__test_main.py
# @path: practice/LLM을-활용한-실전-AI-애플리케이션-개발/03_학습한_모델_업로드하기/007_LLM은_모델_파라미터가_많아_모델_전체를_학습시킬_경우_GPU_/test_main.py
# @book: 《LLM을 활용한 실전 AI 애플리케이션 개발》
# ==============================================================================

# [3장]
# 007. LLM은 모델 파라미터가 많아 모델 전체를 학습시킬 경우 GPU 메모리가 많 (p.166 L5)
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
    assert info["page"] == "p.166"
    assert len(info["keywords"]) == 4


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
