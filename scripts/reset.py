#!/usr/bin/env python3
"""실습 과제(main.py / test_main.py)를 초기 스켈레톤(.skeleton/) 상태로 복원하는 리셋 도구 (hc reset)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

from handcrafted.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["reset", *sys.argv[1:]]))
