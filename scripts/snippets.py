#!/usr/bin/env python3
"""프로젝트 내 핵심 코드 스니펫([[snippet]] / @snippet) 검색·검증·추출기 (hc snippets)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

from handcrafted.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["snippets", *sys.argv[1:]]))
