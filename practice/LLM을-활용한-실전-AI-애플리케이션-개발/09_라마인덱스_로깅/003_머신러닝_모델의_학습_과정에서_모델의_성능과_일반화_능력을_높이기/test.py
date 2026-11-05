# ==============================================================================
# @file: LLM을-활용한-실전-AI-애플리케이션-개발-09_라마인덱스_로깅_003_머신러닝_모델의_학습_과정에서_모델의_성능과_일반화_능력을_높이기_test.py
# @path: practice/LLM을-활용한-실전-AI-애플리케이션-개발/09_라마인덱스_로깅/003_머신러닝_모델의_학습_과정에서_모델의_성능과_일반화_능력을_높이기/test.py
# @book: 《LLM을 활용한 실전 AI 애플리케이션 개발》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
