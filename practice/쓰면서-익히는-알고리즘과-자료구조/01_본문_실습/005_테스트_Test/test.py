# ==============================================================================
# @file: 쓰면서-익히는-알고리즘과-자료구조-01_본문_실습_005_테스트_Test_test.py
# @path: practice/쓰면서-익히는-알고리즘과-자료구조/01_본문_실습/005_테스트_Test/test.py
# @book: 《쓰면서 익히는 알고리즘과 자료구조》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
