# ==============================================================================
# @file: ADP-필기-데이터-분석-전문가-01_본문_실습_003_데이터_전문가_수험서의_Noblesse_test.py
# @path: practice/ADP-필기-데이터-분석-전문가/01_본문_실습/003_데이터_전문가_수험서의_Noblesse/test.py
# @book: 《ADP 필기 데이터 분석 전문가》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
