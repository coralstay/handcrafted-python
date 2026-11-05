# ==============================================================================
# @file: 95가지-파이썬-알고리즘-인터뷰-01_본문_실습_002_어떻게_하면_파이썬을_잘_다룰_수_있을까_test.py
# @path: practice/95가지-파이썬-알고리즘-인터뷰/01_본문_실습/002_어떻게_하면_파이썬을_잘_다룰_수_있을까/test.py
# @book: 《95가지 파이썬 알고리즘 인터뷰》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
