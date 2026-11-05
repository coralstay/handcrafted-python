# ==============================================================================
# @file: flunt-python-05_주요_기능_005_nt_a_nt_b_nt_c_심지어_nt_z_에_값을_할당해_test.py
# @path: practice/flunt-python/05_주요_기능/005_nt_a_nt_b_nt_c_심지어_nt_z_에_값을_할당해/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
