# ==============================================================================
# @file: flunt-python-22_단계_데이터_주도_속성의_생성_004_장에서_폴_그레이엄이_내_프로그램에서_패턴이_보이면_나는_이것을__test.py
# @path: practice/flunt-python/22_단계_데이터_주도_속성의_생성/004_장에서_폴_그레이엄이_내_프로그램에서_패턴이_보이면_나는_이것을_/test.py
# @book: 《flunt python》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
