#!/usr/bin/env python3
# ---
# title: scripts.new_content
# description: 새 도서 및 실습 예제 스캐폴딩 얇은 진입점 (handcrafted.cli new 위임)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-04'
# updated_date: '2026-12-12'
# ---
# [왜] 중복 스캐폴딩 로직(EC-37)을 제거하고 `hc new` 단일 진입점으로 통합하면서
#   기존 page=1/line=1 기본값 호환성, 양수 경계 검증(EC-36), --version·SIGPIPE·POSIX `--` 및 하이픈 --root/옵션 값 안전 전달(CWE-88)을 보장한다.
#   참고: 데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(DRY/SSOT), MITRE CWE-88, NIST SP 800-218 SSDF PW.7,
#   POSIX.1-2024 XBD 12.2 Guideline 10 / SIGPIPE, clig.dev (Arguments/Version/Signals).
# [동작] 인자를 파싱해 page/line 기본값(1, 1)을 채운 뒤 `hc new`로 위임한다.
# [확인] scripts/tests/test_handcrafted.py 및 test_advanced_quality.py 통과.
# [한계] 도서 메타데이터만 생성하려면 `scripts/hc new <도서>`를 사용한다.
"""새 도서 및 개별 실습 예제 스캐폴딩 얇은 진입점 (`hc new` 위임)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted.atomic import run_with_clean_sigpipe  # noqa: E402
from handcrafted.cli import main as hc_main  # noqa: E402
from handcrafted.cli.common import CLI_VERSION, non_empty_root_path, non_negative_int, positive_int  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    def _run() -> int:
        parser = argparse.ArgumentParser(description="새 실습 예제 및 도서 템플릿 생성 도구")
        parser.add_argument("--version", action="version", version=f"%(prog)s {CLI_VERSION}")
        parser.add_argument("--root", type=non_empty_root_path, default=None, help="프로젝트 루트")
        parser.add_argument("book", help="도서명 또는 contents/ 내 도서 경로")
        parser.add_argument("page", type=positive_int, nargs="?", default=1, help="시작 페이지 번호 (기본: 1)")
        parser.add_argument("line", type=non_negative_int, nargs="?", default=1, help="시작 줄 번호 (기본: 1)")
        parser.add_argument("--title", default=None, help="예제 제목")
        parser.add_argument("--num", default="01", help="예제 번호 (기본: 01)")
        parser.add_argument("--section-dir", default="01_기초", help="장 디렉토리 이름 (기본: 01_기초)")
        parser.add_argument("--section-title", default="1장. 기초 실습", help="장 제목")
        parser.add_argument("--author", default="", help="도서 저자")
        parser.add_argument("--publisher", default="", help="도서 출판사")
        parser.add_argument("--track", default="", help="도서 트랙")
        args = parser.parse_args(argv)

        forwarded: list[str] = []
        if args.root is not None:
            forwarded.append(f"--root={args.root}")
        forwarded.extend([
            "new",
            f"--num={args.num}",
            f"--section-dir={args.section_dir}",
            f"--section-title={args.section_title}",
            f"--author={args.author}",
            f"--publisher={args.publisher}",
            f"--track={args.track}",
        ])
        if args.title is not None:
            forwarded.append(f"--title={args.title}")
        forwarded.extend(["--", args.book, str(args.page), str(args.line)])
        return hc_main(forwarded)

    return run_with_clean_sigpipe(_run)


if __name__ == "__main__":
    sys.exit(main())
