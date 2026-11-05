# ==============================================================================
# @file: 초보자를-위한-파이썬-200제-01_본문_실습_010_파이썬의_변수명_규칙은_C나_C_등_다른_언어에서_사용되는_변수명_test.py
# @path: practice/초보자를-위한-파이썬-200제/01_본문_실습/010_파이썬의_변수명_규칙은_C나_C_등_다른_언어에서_사용되는_변수명/test.py
# @book: 《초보자를 위한 파이썬 200제》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
