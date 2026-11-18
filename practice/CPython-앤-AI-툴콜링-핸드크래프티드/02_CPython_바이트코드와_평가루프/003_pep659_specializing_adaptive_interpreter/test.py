# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-02_CPython_바이트코드와_평가루프_003_pep659_specializing_adaptive_interpreter_test.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/02_CPython_바이트코드와_평가루프/003_pep659_specializing_adaptive_interpreter/test.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
