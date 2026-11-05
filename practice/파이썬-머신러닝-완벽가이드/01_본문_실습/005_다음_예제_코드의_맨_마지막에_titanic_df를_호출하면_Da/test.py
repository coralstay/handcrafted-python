# ==============================================================================
# @file: 파이썬-머신러닝-완벽가이드-01_본문_실습_005_다음_예제_코드의_맨_마지막에_titanic_df를_호출하면_Da_test.py
# @path: practice/파이썬-머신러닝-완벽가이드/01_본문_실습/005_다음_예제_코드의_맨_마지막에_titanic_df를_호출하면_Da/test.py
# @book: 《파이썬 머신러닝 완벽가이드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
