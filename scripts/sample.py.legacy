#!/usr/bin/env python3
"""무작위 표본 기반 OCR/VLM 인식률 검증 CLI 진입점 (scripts/sample.py).

실제 구현 모듈:
    - handcrafted.sample_cli : CLI 파서 및 기초 표본 명령어 (size, draw, audit, eval 등)
    - handcrafted.exp_round0 : 0라운드 파일럿 실험 (copyrisk: draw, prepare, run, score, diff)
    - handcrafted.exp_rounds : 본 실험 1~30라운드 집단순차 검정 (round, run-all)
"""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from handcrafted.exp_round0 import (  # noqa: E402
    cmd_copyrisk,
    load_round0_pages,
    round0_dir,
    run_vision_ocr_single_page,
)
from handcrafted.exp_rounds import cmd_round, cmd_run_all, round_dir  # noqa: E402
from handcrafted.sample_cli import (  # noqa: E402
    build_parser,
    cmd_audit,
    cmd_classify,
    cmd_draw,
    cmd_eval,
    cmd_gt_init,
    cmd_models,
    cmd_ocr,
    cmd_size,
    cmd_status,
    cmd_supplement,
    cmd_vlm,
    main,
)

# 하위 호환 별칭
_vision_ocr = run_vision_ocr_single_page
_round0 = round0_dir
_round_dir = round_dir

__all__ = [
    "build_parser",
    "cmd_audit",
    "cmd_classify",
    "cmd_copyrisk",
    "cmd_draw",
    "cmd_eval",
    "cmd_gt_init",
    "cmd_models",
    "cmd_ocr",
    "cmd_round",
    "cmd_run_all",
    "cmd_size",
    "cmd_status",
    "cmd_supplement",
    "cmd_vlm",
    "load_round0_pages",
    "main",
    "round0_dir",
    "round_dir",
    "run_vision_ocr_single_page",
]

if __name__ == "__main__":
    sys.exit(main())
