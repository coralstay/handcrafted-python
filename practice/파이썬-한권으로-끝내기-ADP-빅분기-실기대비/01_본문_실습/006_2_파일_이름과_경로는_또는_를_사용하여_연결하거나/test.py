# ==============================================================================
# @file: 파이썬-한권으로-끝내기-ADP-빅분기-실기대비-01_본문_실습_006_2_파일_이름과_경로는_또는_를_사용하여_연결하거나_test.py
# @path: practice/파이썬-한권으로-끝내기-ADP-빅분기-실기대비/01_본문_실습/006_2_파일_이름과_경로는_또는_를_사용하여_연결하거나/test.py
# @book: 《파이썬 한권으로 끝내기 ADP 빅분기 실기대비》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
