# ==============================================================================
# @file: Deep-Learning-from-scratch-07_AlexNet_003_단계_test.py
# @path: practice/Deep-Learning-from-scratch/07_AlexNet/003_단계/test.py
# @book: 《Deep Learning from scratch》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
