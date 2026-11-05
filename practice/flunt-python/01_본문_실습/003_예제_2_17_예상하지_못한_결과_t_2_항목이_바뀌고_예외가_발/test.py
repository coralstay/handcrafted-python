# ==============================================================================
# @file: flunt-python-01_본문_실습_003_예제_2_17_예상하지_못한_결과_t_2_항목이_바뀌고_예외가_발_test.py
# @path: practice/flunt-python/01_본문_실습/003_예제_2_17_예상하지_못한_결과_t_2_항목이_바뀌고_예외가_발/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
