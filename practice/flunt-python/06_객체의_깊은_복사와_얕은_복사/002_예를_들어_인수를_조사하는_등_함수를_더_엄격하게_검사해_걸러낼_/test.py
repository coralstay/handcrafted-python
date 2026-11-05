# ==============================================================================
# @file: flunt-python-06_객체의_깊은_복사와_얕은_복사_002_예를_들어_인수를_조사하는_등_함수를_더_엄격하게_검사해_걸러낼__test.py
# @path: practice/flunt-python/06_객체의_깊은_복사와_얕은_복사/002_예를_들어_인수를_조사하는_등_함수를_더_엄격하게_검사해_걸러낼_/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
