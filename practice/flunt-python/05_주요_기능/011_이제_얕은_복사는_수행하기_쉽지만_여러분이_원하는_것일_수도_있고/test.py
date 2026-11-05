# ==============================================================================
# @file: flunt-python-05_주요_기능_011_이제_얕은_복사는_수행하기_쉽지만_여러분이_원하는_것일_수도_있고_test.py
# @path: practice/flunt-python/05_주요_기능/011_이제_얕은_복사는_수행하기_쉽지만_여러분이_원하는_것일_수도_있고/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
