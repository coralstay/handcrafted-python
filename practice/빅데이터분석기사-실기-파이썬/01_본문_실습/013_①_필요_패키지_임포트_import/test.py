# ==============================================================================
# @file: 빅데이터분석기사-실기-파이썬-01_본문_실습_013_①_필요_패키지_임포트_import_test.py
# @path: practice/빅데이터분석기사-실기-파이썬/01_본문_실습/013_①_필요_패키지_임포트_import/test.py
# @book: 《빅데이터분석기사 실기 파이썬》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
