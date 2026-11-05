# ==============================================================================
# @file: Deep-Learning-from-Scratch-3-48_학습_코드_003_실행_결과_test.py
# @path: practice/Deep-Learning-from-Scratch-3/48_학습_코드/003_실행_결과/test.py
# @book: 《Deep Learning from Scratch 3》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
