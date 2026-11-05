# ==============================================================================
# @file: 초보자를-위한-파이썬-200제-05_실무_Python으로_간단한_프로그램_작성하기_026_만약_파이썬_예약어를_확인하고_싶다면_파이썬_프롬프트에서_다음과__test.py
# @path: practice/초보자를-위한-파이썬-200제/05_실무_Python으로_간단한_프로그램_작성하기/026_만약_파이썬_예약어를_확인하고_싶다면_파이썬_프롬프트에서_다음과_/test.py
# @book: 《초보자를 위한 파이썬 200제》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
