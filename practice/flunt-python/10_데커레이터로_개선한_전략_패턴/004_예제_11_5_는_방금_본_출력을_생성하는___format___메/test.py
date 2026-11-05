# ==============================================================================
# @file: flunt-python-10_데커레이터로_개선한_전략_패턴_004_예제_11_5_는_방금_본_출력을_생성하는___format___메_test.py
# @path: practice/flunt-python/10_데커레이터로_개선한_전략_패턴/004_예제_11_5_는_방금_본_출력을_생성하는___format___메/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
