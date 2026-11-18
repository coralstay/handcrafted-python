# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-01_CPython_객체모델과_메모리_001_pyobject_refcnt_and_type_pointer_test.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/01_CPython_객체모델과_메모리/001_pyobject_refcnt_and_type_pointer/test.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
