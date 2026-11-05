# ==============================================================================
# @file: ADP-필기-데이터-분석-전문가-01_본문_실습_016_일단_확보된_리소스를_이용하여_할당한_후_쉽게_추가로_할당할_수__test_main.py
# @path: practice/ADP-필기-데이터-분석-전문가/01_본문_실습/016_일단_확보된_리소스를_이용하여_할당한_후_쉽게_추가로_할당할_수_/test_main.py
# @book: 《ADP 필기 데이터 분석 전문가》
# ==============================================================================

# [1장. 본문 실습]
# 016. 일단 확보된 리소스를 이용하여 할당한 후 쉽게 추가로 할당할 수 있다 (p.195 L1)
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
    assert row_count == 2


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
