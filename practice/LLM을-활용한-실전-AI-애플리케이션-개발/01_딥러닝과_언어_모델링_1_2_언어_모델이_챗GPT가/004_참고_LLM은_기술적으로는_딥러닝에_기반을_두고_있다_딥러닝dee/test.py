# ==============================================================================
# @file: LLM을-활용한-실전-AI-애플리케이션-개발-01_딥러닝과_언어_모델링_1_2_언어_모델이_챗GPT가_004_참고_LLM은_기술적으로는_딥러닝에_기반을_두고_있다_딥러닝dee_test.py
# @path: practice/LLM을-활용한-실전-AI-애플리케이션-개발/01_딥러닝과_언어_모델링_1_2_언어_모델이_챗GPT가/004_참고_LLM은_기술적으로는_딥러닝에_기반을_두고_있다_딥러닝dee/test.py
# @book: 《LLM을 활용한 실전 AI 애플리케이션 개발》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
