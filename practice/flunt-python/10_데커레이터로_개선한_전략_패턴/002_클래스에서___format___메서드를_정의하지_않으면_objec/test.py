# ==============================================================================
# @file: flunt-python-10_데커레이터로_개선한_전략_패턴_002_클래스에서___format___메서드를_정의하지_않으면_objec_test.py
# @path: practice/flunt-python/10_데커레이터로_개선한_전략_패턴/002_클래스에서___format___메서드를_정의하지_않으면_objec/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
