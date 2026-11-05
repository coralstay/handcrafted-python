# ==============================================================================
# @file: 파이썬-머신러닝-완벽가이드-01_본문_실습_004_만약_새로운_주피터_노트북을_C_Users_chkwon_Data__test.py
# @path: practice/파이썬-머신러닝-완벽가이드/01_본문_실습/004_만약_새로운_주피터_노트북을_C_Users_chkwon_Data_/test.py
# @book: 《파이썬 머신러닝 완벽가이드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
