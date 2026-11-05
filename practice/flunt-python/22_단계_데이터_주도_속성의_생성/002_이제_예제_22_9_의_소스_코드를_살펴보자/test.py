# ==============================================================================
# @file: flunt-python-22_단계_데이터_주도_속성의_생성_002_이제_예제_22_9_의_소스_코드를_살펴보자_test.py
# @path: practice/flunt-python/22_단계_데이터_주도_속성의_생성/002_이제_예제_22_9_의_소스_코드를_살펴보자/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
