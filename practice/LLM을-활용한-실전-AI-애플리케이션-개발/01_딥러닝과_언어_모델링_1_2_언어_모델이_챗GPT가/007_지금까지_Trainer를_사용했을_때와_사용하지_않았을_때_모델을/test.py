# ==============================================================================
# @file: LLM을-활용한-실전-AI-애플리케이션-개발-01_딥러닝과_언어_모델링_1_2_언어_모델이_챗GPT가_007_지금까지_Trainer를_사용했을_때와_사용하지_않았을_때_모델을_test.py
# @path: practice/LLM을-활용한-실전-AI-애플리케이션-개발/01_딥러닝과_언어_모델링_1_2_언어_모델이_챗GPT가/007_지금까지_Trainer를_사용했을_때와_사용하지_않았을_때_모델을/test.py
# @book: 《LLM을 활용한 실전 AI 애플리케이션 개발》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
