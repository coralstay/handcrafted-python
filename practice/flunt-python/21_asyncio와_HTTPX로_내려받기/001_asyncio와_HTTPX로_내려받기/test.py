# ==============================================================================
# @file: flunt-python-21_asyncio와_HTTPX로_내려받기_001_asyncio와_HTTPX로_내려받기_test.py
# @path: practice/flunt-python/21_asyncio와_HTTPX로_내려받기/001_asyncio와_HTTPX로_내려받기/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
