# ==============================================================================
# @file: flunt-python-04_유니코드_대조_알고리즘을_이용한_정렬_002_GNU_리눅스_macOS_윈도우에서_테스트했고_적어도_간단한_예제_test.py
# @path: practice/flunt-python/04_유니코드_대조_알고리즘을_이용한_정렬/002_GNU_리눅스_macOS_윈도우에서_테스트했고_적어도_간단한_예제/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
