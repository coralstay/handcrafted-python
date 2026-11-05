# ==============================================================================
# @file: flunt-python-05_주요_기능_006_dataclass로_어노테이트된_클래스_살펴보기_test.py
# @path: practice/flunt-python/05_주요_기능/006_dataclass로_어노테이트된_클래스_살펴보기/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
