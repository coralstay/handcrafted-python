# ---
# title: handcrafted.__main__
# description: python3 -m handcrafted 패키지 실행 진입점
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] `python3 -m handcrafted` 모듈 실행 방식을 통합 CLI(handcrafted.cli.main)로 연결한다.
#   참고: PEP 338 (https://peps.python.org/pep-0338/), source-header decision-1.
# [동작] handcrafted.cli.main()을 호출하고 반환 종료 코드로 프로세스를 종료한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py 및 source-header lint --strict 통과.
# [한계] 별도 인자 전처리 없이 모든 인자 파싱을 handcrafted.cli.main에 위임한다.
"""`python3 -m handcrafted` 진입점 (scripts/ 디렉토리에서 실행)."""

import sys

from handcrafted.cli import main

sys.exit(main())
