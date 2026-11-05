# ==============================================================================
# @file: 파이썬-머신러닝-완벽가이드-01_본문_실습_010_여러_개의_복합_조건도_결합해_적용할_수_있습니다_test.py
# @path: practice/파이썬-머신러닝-완벽가이드/01_본문_실습/010_여러_개의_복합_조건도_결합해_적용할_수_있습니다/test.py
# @book: 《파이썬 머신러닝 완벽가이드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
