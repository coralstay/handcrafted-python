# ==============================================================================
# @file: Doing-Data-Science-06_표본내_표본외_그리고_인과성_001_표본내_표본외_그리고_인과성_test.py
# @path: practice/Doing-Data-Science/06_표본내_표본외_그리고_인과성/001_표본내_표본외_그리고_인과성/test.py
# @book: 《Doing Data Science》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
