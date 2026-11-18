# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-05_필독_PEP와_CPython_최신진화_002_pep703_nogil_biased_reference_counting_test.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/05_필독_PEP와_CPython_최신진화/002_pep703_nogil_biased_reference_counting/test.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
