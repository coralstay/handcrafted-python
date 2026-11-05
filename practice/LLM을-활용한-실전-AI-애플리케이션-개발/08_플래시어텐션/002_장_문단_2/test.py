# ==============================================================================
# @file: LLM을-활용한-실전-AI-애플리케이션-개발-08_플래시어텐션_002_장_문단_2_test.py
# @path: practice/LLM을-활용한-실전-AI-애플리케이션-개발/08_플래시어텐션/002_장_문단_2/test.py
# @book: 《LLM을 활용한 실전 AI 애플리케이션 개발》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
