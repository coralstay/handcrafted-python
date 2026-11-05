#!/usr/bin/env python3
"""practice/ 파일 프론트매터 동기화 CLI (handcrafted-cpp apply_file_frontmatter.py 대응).

practice/ 아래 모든 .py, .md 파일의 상단에 표준 @file, @path, @book 배너를 주입/갱신합니다.
"""

from __future__ import annotations

import sys
from pathlib import Path

# scripts/ 를 sys.path에 추가
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from handcrafted.frontmatter import apply_all  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402


def main() -> int:
    layout = Layout.resolve()
    print("[*] practice/ 프론트매터 일괄 동기화 시작...")
    scanned, updated = apply_all(layout)
    print(f"[+] 완료: 검사 파일 {scanned}개 · 갱신 파일 {updated}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
