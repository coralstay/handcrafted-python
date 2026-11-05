# ==============================================================================
# @file: flunt-python-10_데커레이터로_개선한_전략_패턴_003_그러나_포맷_명시자를_사용하면_object_test.py
# @path: practice/flunt-python/10_데커레이터로_개선한_전략_패턴/003_그러나_포맷_명시자를_사용하면_object/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
