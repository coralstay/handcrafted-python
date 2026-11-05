# ==============================================================================
# @file: 빅데이터분석기사-실기-파이썬-01_본문_실습_009_장_본문_실습_문단_9_test.py
# @path: practice/빅데이터분석기사-실기-파이썬/01_본문_실습/009_장_본문_실습_문단_9/test.py
# @book: 《빅데이터분석기사 실기 파이썬》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
