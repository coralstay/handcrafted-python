# ==============================================================================
# @file: 95가지-파이썬-알고리즘-인터뷰-01_본문_실습_005_자바는_2014년에_출시된_8_버전에_이르러서야_람다_표현식을_지_test.py
# @path: practice/95가지-파이썬-알고리즘-인터뷰/01_본문_실습/005_자바는_2014년에_출시된_8_버전에_이르러서야_람다_표현식을_지/test.py
# @book: 《95가지 파이썬 알고리즘 인터뷰》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
