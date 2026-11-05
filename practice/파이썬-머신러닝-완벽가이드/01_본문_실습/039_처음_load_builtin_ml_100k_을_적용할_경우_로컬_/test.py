# ==============================================================================
# @file: 파이썬-머신러닝-완벽가이드-01_본문_실습_039_처음_load_builtin_ml_100k_을_적용할_경우_로컬__test.py
# @path: practice/파이썬-머신러닝-완벽가이드/01_본문_실습/039_처음_load_builtin_ml_100k_을_적용할_경우_로컬_/test.py
# @book: 《파이썬 머신러닝 완벽가이드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
