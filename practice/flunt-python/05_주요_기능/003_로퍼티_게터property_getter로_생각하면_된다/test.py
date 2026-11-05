# ==============================================================================
# @file: flunt-python-05_주요_기능_003_로퍼티_게터property_getter로_생각하면_된다_test.py
# @path: practice/flunt-python/05_주요_기능/003_로퍼티_게터property_getter로_생각하면_된다/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
