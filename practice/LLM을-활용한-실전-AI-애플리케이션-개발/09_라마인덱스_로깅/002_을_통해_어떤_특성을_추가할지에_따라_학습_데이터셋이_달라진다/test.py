# ==============================================================================
# @file: LLM을-활용한-실전-AI-애플리케이션-개발-09_라마인덱스_로깅_002_을_통해_어떤_특성을_추가할지에_따라_학습_데이터셋이_달라진다_test.py
# @path: practice/LLM을-활용한-실전-AI-애플리케이션-개발/09_라마인덱스_로깅/002_을_통해_어떤_특성을_추가할지에_따라_학습_데이터셋이_달라진다/test.py
# @book: 《LLM을 활용한 실전 AI 애플리케이션 개발》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
