# ==============================================================================
# @file: flunt-python-14_super_함수_009_text_Traceback_most_recent_call_last_test.py
# @path: practice/flunt-python/14_super_함수/009_text_Traceback_most_recent_call_last/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
