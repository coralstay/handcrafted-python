# ==============================================================================
# @file: flunt-python-01_본문_실습_004_11_두_번째_코드와_동일한_연산을_수행하도록_t_2_test.py
# @path: practice/flunt-python/01_본문_실습/004_11_두_번째_코드와_동일한_연산을_수행하도록_t_2/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
