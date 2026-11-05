# ==============================================================================
# @file: ADP-필기-데이터-분석-전문가-01_본문_실습_018_나_하이퍼바이저의_기능_test.py
# @path: practice/ADP-필기-데이터-분석-전문가/01_본문_실습/018_나_하이퍼바이저의_기능/test.py
# @book: 《ADP 필기 데이터 분석 전문가》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
