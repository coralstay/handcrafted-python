#!/usr/bin/env python3
"""파이썬-한권으로-끝내기-ADP-빅분기-실기대비 p.354 L30 예제 생성 및 검증 스크립트.
Target: 파이썬-한권으로-끝내기-ADP-빅분기-실기대비_354_30.py
"""

import sys
from pathlib import Path

# scripts/ 디렉토리를 sys.path에 추가
SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from handcrafted.generator import generate_for_item_file  # noqa: E402

if __name__ == "__main__":
    generate_for_item_file(Path(__file__))
