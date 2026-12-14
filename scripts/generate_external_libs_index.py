#!/usr/bin/env python3
# ---
# title: scripts.generate_external_libs_index
# description: 외부 라이브러리 소스 색인 생성 얇은 진입점 (handcrafted.cli extlibs 위임)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-04'
# updated_date: '2026-12-12'
# ---
# [왜] 중복 진입점(EC-37)을 제거하고 handcrafted.cli extlibs로 실행 규약을 일원화한다.
#   참고: 데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(DRY/SSOT).
# [동작] 전달 인자를 `hc extlibs` 명령으로 위임한다.
# [확인] scripts/tests/test_advanced_quality.py 및 CLI 실행 확인 통과.
# [한계] 색인 파싱 및 마커 병합 로직은 handcrafted.extlibs 모듈이 담당한다.
"""외부 라이브러리 색인 생성 얇은 진입점 (`hc extlibs` 위임)."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted.cli import main as hc_main  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    return hc_main(["extlibs", *raw])


if __name__ == "__main__":
    sys.exit(main())
