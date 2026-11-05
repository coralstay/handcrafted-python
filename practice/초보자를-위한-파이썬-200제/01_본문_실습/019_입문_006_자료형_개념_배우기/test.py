# ==============================================================================
# @file: 초보자를-위한-파이썬-200제-01_본문_실습_019_입문_006_자료형_개념_배우기_test.py
# @path: practice/초보자를-위한-파이썬-200제/01_본문_실습/019_입문_006_자료형_개념_배우기/test.py
# @book: 《초보자를 위한 파이썬 200제》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
