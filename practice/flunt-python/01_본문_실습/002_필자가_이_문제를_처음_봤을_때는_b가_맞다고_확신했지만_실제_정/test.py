# ==============================================================================
# @file: flunt-python-01_본문_실습_002_필자가_이_문제를_처음_봤을_때는_b가_맞다고_확신했지만_실제_정_test.py
# @path: practice/flunt-python/01_본문_실습/002_필자가_이_문제를_처음_봤을_때는_b가_맞다고_확신했지만_실제_정/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
