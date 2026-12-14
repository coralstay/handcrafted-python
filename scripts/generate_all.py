#!/usr/bin/env python3
# ---
# title: scripts.generate_all
# description: 전체/개별 도서 실습 패키지 생성 얇은 진입점 (scripts.generate 위임)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-04'
# updated_date: '2026-12-12'
# ---
# [왜] generate.py와 100% 바이트 중복이던 generate_all.py(EC-37)를 Thin Shim으로
#   단순화해 단일 진실 원천(SSOT)을 보장한다.
#   참고: 데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(DRY/SSOT).
# [동작] 모든 인자를 handcrafted.cli의 generate 경로(generate.main)로 그대로 전달한다.
# [확인] scripts/tests/test_advanced_quality.py(DT-02) 통과.
# [한계] 신규 옵션 추가는 scripts/generate.py 및 scripts/handcrafted/cli/에서 관리한다.
"""전체·특정 도서 실습 패키지 생성 호환 진입점 (`scripts/generate.py` 위임)."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from generate import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
