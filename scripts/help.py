#!/usr/bin/env python3
"""handcrafted-python 실습 파이프라인 빠른 명령어 가이드 (hc help)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

from handcrafted.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["help", *sys.argv[1:]]))
