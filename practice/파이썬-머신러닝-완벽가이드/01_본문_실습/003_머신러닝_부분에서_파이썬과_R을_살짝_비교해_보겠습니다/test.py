# ==============================================================================
# @file: 파이썬-머신러닝-완벽가이드-01_본문_실습_003_머신러닝_부분에서_파이썬과_R을_살짝_비교해_보겠습니다_test.py
# @path: practice/파이썬-머신러닝-완벽가이드/01_본문_실습/003_머신러닝_부분에서_파이썬과_R을_살짝_비교해_보겠습니다/test.py
# @book: 《파이썬 머신러닝 완벽가이드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
