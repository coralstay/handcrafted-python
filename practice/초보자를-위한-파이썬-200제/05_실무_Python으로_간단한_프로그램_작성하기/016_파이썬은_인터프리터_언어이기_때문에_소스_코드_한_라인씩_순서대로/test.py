# ==============================================================================
# @file: 초보자를-위한-파이썬-200제-05_실무_Python으로_간단한_프로그램_작성하기_016_파이썬은_인터프리터_언어이기_때문에_소스_코드_한_라인씩_순서대로_test.py
# @path: practice/초보자를-위한-파이썬-200제/05_실무_Python으로_간단한_프로그램_작성하기/016_파이썬은_인터프리터_언어이기_때문에_소스_코드_한_라인씩_순서대로/test.py
# @book: 《초보자를 위한 파이썬 200제》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
