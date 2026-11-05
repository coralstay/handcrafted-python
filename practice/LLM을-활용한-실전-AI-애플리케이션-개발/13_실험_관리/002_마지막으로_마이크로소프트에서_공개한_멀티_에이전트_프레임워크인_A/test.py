# ==============================================================================
# @file: LLM을-활용한-실전-AI-애플리케이션-개발-13_실험_관리_002_마지막으로_마이크로소프트에서_공개한_멀티_에이전트_프레임워크인_A_test.py
# @path: practice/LLM을-활용한-실전-AI-애플리케이션-개발/13_실험_관리/002_마지막으로_마이크로소프트에서_공개한_멀티_에이전트_프레임워크인_A/test.py
# @book: 《LLM을 활용한 실전 AI 애플리케이션 개발》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
