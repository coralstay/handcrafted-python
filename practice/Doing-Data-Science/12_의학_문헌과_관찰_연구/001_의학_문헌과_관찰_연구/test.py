# ==============================================================================
# @file: Doing-Data-Science-12_의학_문헌과_관찰_연구_001_의학_문헌과_관찰_연구_test.py
# @path: practice/Doing-Data-Science/12_의학_문헌과_관찰_연구/001_의학_문헌과_관찰_연구/test.py
# @book: 《Doing Data Science》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
