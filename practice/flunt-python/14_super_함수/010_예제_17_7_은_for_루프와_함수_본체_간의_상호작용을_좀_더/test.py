# ==============================================================================
# @file: flunt-python-14_super_함수_010_예제_17_7_은_for_루프와_함수_본체_간의_상호작용을_좀_더_test.py
# @path: practice/flunt-python/14_super_함수/010_예제_17_7_은_for_루프와_함수_본체_간의_상호작용을_좀_더/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
