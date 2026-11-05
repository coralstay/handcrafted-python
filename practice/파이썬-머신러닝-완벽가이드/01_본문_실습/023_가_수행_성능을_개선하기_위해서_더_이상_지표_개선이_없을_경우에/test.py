# ==============================================================================
# @file: 파이썬-머신러닝-완벽가이드-01_본문_실습_023_가_수행_성능을_개선하기_위해서_더_이상_지표_개선이_없을_경우에_test.py
# @path: practice/파이썬-머신러닝-완벽가이드/01_본문_실습/023_가_수행_성능을_개선하기_위해서_더_이상_지표_개선이_없을_경우에/test.py
# @book: 《파이썬 머신러닝 완벽가이드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
