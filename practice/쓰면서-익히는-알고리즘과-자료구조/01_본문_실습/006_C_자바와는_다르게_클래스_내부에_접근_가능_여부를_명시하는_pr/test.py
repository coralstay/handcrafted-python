# ==============================================================================
# @file: 쓰면서-익히는-알고리즘과-자료구조-01_본문_실습_006_C_자바와는_다르게_클래스_내부에_접근_가능_여부를_명시하는_pr_test.py
# @path: practice/쓰면서-익히는-알고리즘과-자료구조/01_본문_실습/006_C_자바와는_다르게_클래스_내부에_접근_가능_여부를_명시하는_pr/test.py
# @book: 《쓰면서 익히는 알고리즘과 자료구조》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
