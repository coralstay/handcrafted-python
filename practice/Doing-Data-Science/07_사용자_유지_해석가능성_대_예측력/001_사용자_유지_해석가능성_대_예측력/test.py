# ==============================================================================
# @file: Doing-Data-Science-07_사용자_유지_해석가능성_대_예측력_001_사용자_유지_해석가능성_대_예측력_test.py
# @path: practice/Doing-Data-Science/07_사용자_유지_해석가능성_대_예측력/001_사용자_유지_해석가능성_대_예측력/test.py
# @book: 《Doing Data Science》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
