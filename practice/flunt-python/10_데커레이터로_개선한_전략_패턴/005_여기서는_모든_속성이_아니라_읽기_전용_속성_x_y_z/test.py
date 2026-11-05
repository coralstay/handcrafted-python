# ==============================================================================
# @file: flunt-python-10_데커레이터로_개선한_전략_패턴_005_여기서는_모든_속성이_아니라_읽기_전용_속성_x_y_z_test.py
# @path: practice/flunt-python/10_데커레이터로_개선한_전략_패턴/005_여기서는_모든_속성이_아니라_읽기_전용_속성_x_y_z/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
