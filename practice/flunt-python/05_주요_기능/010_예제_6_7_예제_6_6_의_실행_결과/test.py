# ==============================================================================
# @file: flunt-python-05_주요_기능_010_예제_6_7_예제_6_6_의_실행_결과_test.py
# @path: practice/flunt-python/05_주요_기능/010_예제_6_7_예제_6_6_의_실행_결과/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
