# ==============================================================================
# @file: Deep-Learning-from-Scratch-3-14_문제의_원인_004_CAUTION__앞의_예에서_a_b가_실행되면_먼저_인스턴스_a의_test.py
# @path: practice/Deep-Learning-from-Scratch-3/14_문제의_원인/004_CAUTION__앞의_예에서_a_b가_실행되면_먼저_인스턴스_a의/test.py
# @book: 《Deep Learning from Scratch 3》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
