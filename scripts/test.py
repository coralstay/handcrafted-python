#!/usr/bin/env python3
"""실습 항목의 test_main.py / test.py 실행 (장·도서 디렉토리면 하위 전체) — 구현: scripts/handcrafted/runner.py (hc test)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

from handcrafted.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["test", *sys.argv[1:]]))
