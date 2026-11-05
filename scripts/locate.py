#!/usr/bin/env python3
"""실습 위치 색인·키워드 검색·목차(--tree) — 구현: scripts/handcrafted/locate.py (hc locate)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

from handcrafted.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["locate", *sys.argv[1:]]))
