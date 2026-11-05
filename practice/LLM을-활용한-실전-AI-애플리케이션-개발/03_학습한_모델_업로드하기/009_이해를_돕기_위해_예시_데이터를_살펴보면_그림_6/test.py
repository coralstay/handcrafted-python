# ==============================================================================
# @file: LLM을-활용한-실전-AI-애플리케이션-개발-03_학습한_모델_업로드하기_009_이해를_돕기_위해_예시_데이터를_살펴보면_그림_6_test.py
# @path: practice/LLM을-활용한-실전-AI-애플리케이션-개발/03_학습한_모델_업로드하기/009_이해를_돕기_위해_예시_데이터를_살펴보면_그림_6/test.py
# @book: 《LLM을 활용한 실전 AI 애플리케이션 개발》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
