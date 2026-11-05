# ==============================================================================
# @file: Deep-Learning-from-scratch-02_퍼셉트론_49_002_을_출력하고_그_외에는_1을_출력합니다_test.py
# @path: practice/Deep-Learning-from-scratch/02_퍼셉트론_49/002_을_출력하고_그_외에는_1을_출력합니다/test.py
# @book: 《Deep Learning from scratch》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
