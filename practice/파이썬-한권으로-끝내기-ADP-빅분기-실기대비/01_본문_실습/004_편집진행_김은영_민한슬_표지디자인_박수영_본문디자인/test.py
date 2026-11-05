# ==============================================================================
# @file: 파이썬-한권으로-끝내기-ADP-빅분기-실기대비-01_본문_실습_004_편집진행_김은영_민한슬_표지디자인_박수영_본문디자인_test.py
# @path: practice/파이썬-한권으로-끝내기-ADP-빅분기-실기대비/01_본문_실습/004_편집진행_김은영_민한슬_표지디자인_박수영_본문디자인/test.py
# @book: 《파이썬 한권으로 끝내기 ADP 빅분기 실기대비》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
