# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-03_디스크립터와_프레임_제너레이터_002_generator_frame_suspension_and_resume_test.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/03_디스크립터와_프레임_제너레이터/002_generator_frame_suspension_and_resume/test.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
