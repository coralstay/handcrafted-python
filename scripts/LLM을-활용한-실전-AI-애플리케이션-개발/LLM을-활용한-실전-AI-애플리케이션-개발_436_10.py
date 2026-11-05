#!/usr/bin/env python3
"""LLM을-활용한-실전-AI-애플리케이션-개발 p.436 L10 예제 생성 및 검증 스크립트.
Target: LLM을-활용한-실전-AI-애플리케이션-개발_436_10.py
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
