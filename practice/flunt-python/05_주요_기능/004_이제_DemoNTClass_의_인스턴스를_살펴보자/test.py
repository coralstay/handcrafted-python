# ==============================================================================
# @file: flunt-python-05_주요_기능_004_이제_DemoNTClass_의_인스턴스를_살펴보자_test.py
# @path: practice/flunt-python/05_주요_기능/004_이제_DemoNTClass_의_인스턴스를_살펴보자/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
