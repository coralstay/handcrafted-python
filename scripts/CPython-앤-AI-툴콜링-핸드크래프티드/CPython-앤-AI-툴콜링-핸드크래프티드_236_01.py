#!/usr/bin/env python3
"""CPython-앤-AI-툴콜링-핸드크래프티드 p.236 L1 예제 생성 및 검증 스크립트.
Target: CPython-앤-AI-툴콜링-핸드크래프티드_236_01.py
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
