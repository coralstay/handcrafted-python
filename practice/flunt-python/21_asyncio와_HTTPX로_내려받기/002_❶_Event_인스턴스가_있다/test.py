# ==============================================================================
# @file: flunt-python-21_asyncio와_HTTPX로_내려받기_002_❶_Event_인스턴스가_있다_test.py
# @path: practice/flunt-python/21_asyncio와_HTTPX로_내려받기/002_❶_Event_인스턴스가_있다/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
