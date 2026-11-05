# ==============================================================================
# @file: LLM을-활용한-실전-AI-애플리케이션-개발-03_학습한_모델_업로드하기_011_하지만_그림_7_test.py
# @path: practice/LLM을-활용한-실전-AI-애플리케이션-개발/03_학습한_모델_업로드하기/011_하지만_그림_7/test.py
# @book: 《LLM을 활용한 실전 AI 애플리케이션 개발》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
