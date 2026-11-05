# ==============================================================================
# @file: 쓰면서-익히는-알고리즘과-자료구조-01_본문_실습_003_Python_Shell_3_test.py
# @path: practice/쓰면서-익히는-알고리즘과-자료구조/01_본문_실습/003_Python_Shell_3/test.py
# @book: 《쓰면서 익히는 알고리즘과 자료구조》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
