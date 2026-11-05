# ==============================================================================
# @file: flunt-python-05_주요_기능_002_3_클래스_데커레이터는_24장_클래스_메타프로그래밍_에서_메타클래_test.py
# @path: practice/flunt-python/05_주요_기능/002_3_클래스_데커레이터는_24장_클래스_메타프로그래밍_에서_메타클래/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
