# ==============================================================================
# @file: Doing-Data-Science-01_본문_실습_001_한_장에서_다룰_수_있는_내용에는_한계가_있다_test.py
# @path: practice/Doing-Data-Science/01_본문_실습/001_한_장에서_다룰_수_있는_내용에는_한계가_있다/test.py
# @book: 《Doing Data Science》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
