# ==============================================================================
# @file: flunt-python-14_super_함수_004_믹스인으로서의_ABC_test.py
# @path: practice/flunt-python/14_super_함수/004_믹스인으로서의_ABC/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
