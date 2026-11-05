# ==============================================================================
# @file: 초보자를-위한-파이썬-200제-01_본문_실습_006_이_방법은_파일에_작성된_파이썬_코드를_한_번에_일괄적으로_실행하_test.py
# @path: practice/초보자를-위한-파이썬-200제/01_본문_실습/006_이_방법은_파일에_작성된_파이썬_코드를_한_번에_일괄적으로_실행하/test.py
# @book: 《초보자를 위한 파이썬 200제》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
