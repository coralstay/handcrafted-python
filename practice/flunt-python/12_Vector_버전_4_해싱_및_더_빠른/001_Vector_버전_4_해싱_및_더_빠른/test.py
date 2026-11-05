# ==============================================================================
# @file: flunt-python-12_Vector_버전_4_해싱_및_더_빠른_001_Vector_버전_4_해싱_및_더_빠른_test.py
# @path: practice/flunt-python/12_Vector_버전_4_해싱_및_더_빠른/001_Vector_버전_4_해싱_및_더_빠른/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
