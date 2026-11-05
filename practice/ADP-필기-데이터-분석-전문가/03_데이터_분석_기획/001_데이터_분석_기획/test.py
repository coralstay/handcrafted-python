# ==============================================================================
# @file: ADP-필기-데이터-분석-전문가-03_데이터_분석_기획_001_데이터_분석_기획_test.py
# @path: practice/ADP-필기-데이터-분석-전문가/03_데이터_분석_기획/001_데이터_분석_기획/test.py
# @book: 《ADP 필기 데이터 분석 전문가》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
