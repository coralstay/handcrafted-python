#!/usr/bin/env python3
"""전체 파이프라인 원자적·멱등 동기화 스크립트 (hc sync):
[1/5] validate --run -> [2/5] generate --all -> [3/5] frontmatter -> [4/5] extlibs -> [5/5] audit --run-tests
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

from handcrafted.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["sync", *sys.argv[1:]]))
