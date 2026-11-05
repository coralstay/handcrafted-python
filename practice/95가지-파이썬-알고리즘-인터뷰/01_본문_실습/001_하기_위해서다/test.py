# ==============================================================================
# @file: 95가지-파이썬-알고리즘-인터뷰-01_본문_실습_001_하기_위해서다_test.py
# @path: practice/95가지-파이썬-알고리즘-인터뷰/01_본문_실습/001_하기_위해서다/test.py
# @book: 《95가지 파이썬 알고리즘 인터뷰》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
