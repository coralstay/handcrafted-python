# ==============================================================================
# @file: 초보자를-위한-파이썬-200제-01_본문_실습_017_파이썬_코드_한_라인을_주석_처리하기_위해서는_문자_으로_시작하면_test.py
# @path: practice/초보자를-위한-파이썬-200제/01_본문_실습/017_파이썬_코드_한_라인을_주석_처리하기_위해서는_문자_으로_시작하면/test.py
# @book: 《초보자를 위한 파이썬 200제》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
