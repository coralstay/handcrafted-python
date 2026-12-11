#!/usr/bin/env python3
"""외부 라이브러리 및 오픈소스 색인 생성 CLI (handcrafted-cpp generate_external_libs_index.py 대응).

사용법:
    ./scripts/generate_external_libs_index.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# scripts/ 를 sys.path에 추가
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted.extlibs import write_index  # noqa: E402
from handcrafted.paths import Layout  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="외부 라이브러리 및 오픈소스 색인 생성 도구")
    parser.add_argument("--root", type=Path, default=None, help="프로젝트 루트 (기본: HANDCRAFTED_ROOT 또는 scripts/ 상위)")
    args = parser.parse_args(argv)
    layout = Layout.resolve(args.root)
    print("[*] 외부 라이브러리 및 소스 색인 분석 중...")
    path, refs = write_index(layout)
    print(f"[+] 색인 생성 완료 ({len(refs)}개 모듈): {layout.rel(path)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
