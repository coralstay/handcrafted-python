# ==============================================================================
# @file: 파이썬-머신러닝-완벽가이드-01_본문_실습_001_입니다_특정_경우에는_개발자가_직접_만든_코드보다_정확도가_더_떨_test.py
# @path: practice/파이썬-머신러닝-완벽가이드/01_본문_실습/001_입니다_특정_경우에는_개발자가_직접_만든_코드보다_정확도가_더_떨/test.py
# @book: 《파이썬 머신러닝 완벽가이드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
