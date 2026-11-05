# ==============================================================================
# @file: flunt-python-14_super_함수_012_이제_고정된_국기_집합을_내려받는_스크립트의_asyncio_버전을_test.py
# @path: practice/flunt-python/14_super_함수/012_이제_고정된_국기_집합을_내려받는_스크립트의_asyncio_버전을/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
