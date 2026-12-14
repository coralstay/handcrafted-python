#!/usr/bin/env python3
# ---
# title: scripts.ocr
# description: 고성능 PDF OCR·VLM·원문 탐색 CLI 진입점 (handcrafted.cli.pipeline_cmds 위임 · 통합 SIGINT/오류 매핑 · PEP 562)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-04'
# updated_date: '2026-12-12'
# ---
# [왜] scripts/ocr.py와 handcrafted.cli 간의 OCR/VLM 기본값·서브파서 중복(EC-26/EC-36),
#   hc 전용 extract_root_args 사용으로 인한 search 키워드 `--root` 가로채기(CWE-88),
#   미처리 KeyboardInterrupt/OSError/ValueError Traceback 누출, PEP 562 __dir__/__all__ 누락을 제거한다.
#   참고: 마틴 파울러 『리팩터링 2판』(Remove Duplicate Code), PEP 562 (https://peps.python.org/pep-0562/),
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(SSOT), 스티브 맥코넬 『Code Complete 2』(루틴 길이 ≤65줄),
#   MITRE CWE-88, NIST SP 800-218 SSDF PW.7,
#   POSIX.1-2024 XBD 12.2 Guideline 10 / clig.dev (Position-Independent Flags / Version / Errors / Signals).
# [동작] extract, vlm(공용 register_vlm_subparser), search, status, export, toc 하위 명령을 경계 검증된 파서로 받아
#   handcrafted.cli.pipeline_cmds 핸들러에 위임하며 SIGINT(130)·사전조건(2)·일시장애(3) 종료코드를 일관 매핑한다.
# [확인] scripts/tests/test_scenarios.py 및 scripts/tests/test_advanced_quality.py 통과.
# [한계] 기존 호출자 호환을 위해 `ocr.py vlm` 기본 모델·방식도 통합 상수(A/gemini-3.8-flash)를 사용한다.
"""고성능 PDF OCR 및 원문 탐색 CLI (`scripts/ocr.py`)."""

from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from handcrafted.cli.pipeline_cmds import (
        handle_ocr_export as cmd_export,
    )
    from handcrafted.cli.pipeline_cmds import (
        handle_ocr_extract as cmd_extract,
    )
    from handcrafted.cli.pipeline_cmds import (
        handle_ocr_search as cmd_search,
    )
    from handcrafted.cli.pipeline_cmds import (
        handle_ocr_status as cmd_status,
    )
    from handcrafted.cli.pipeline_cmds import (
        handle_ocr_toc as cmd_toc,
    )
    from handcrafted.cli.pipeline_cmds import (
        handle_vlm as cmd_vlm,
    )

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
sys.dont_write_bytecode = True

from handcrafted.atomic import EXIT_INTERRUPTED, run_with_clean_sigpipe  # noqa: E402
from handcrafted.cli.common import (  # noqa: E402
    CLI_VERSION,
    classify_cli_error,
    non_empty_root_path,
    non_negative_int,
    positive_float,
    positive_int,
    register_vlm_subparser,
)

_OCR_COMMANDS = frozenset({"extract", "vlm", "search", "status", "export", "toc"})
_OCR_VALUE_OPTIONS = frozenset({
    "--start",
    "--end",
    "--mode",
    "--scale",
    "--workers",
    "--method",
    "--provider",
    "--model",
    "--context",
    "--out",
})

_LAZY_CMDS: dict[str, str] = {
    "cmd_extract": "handle_ocr_extract",
    "cmd_vlm": "handle_vlm",
    "cmd_search": "handle_ocr_search",
    "cmd_status": "handle_ocr_status",
    "cmd_export": "handle_ocr_export",
    "cmd_toc": "handle_ocr_toc",
}

__all__ = [
    "build_parser",
    "cmd_export",
    "cmd_extract",
    "cmd_search",
    "cmd_status",
    "cmd_toc",
    "cmd_vlm",
    "main",
]


def __getattr__(name: str) -> Any:
    target = _LAZY_CMDS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module("handcrafted.cli.pipeline_cmds"), target)


def __dir__() -> list[str]:
    """PEP 562에 따라 지연 명령 핸들러와 공개 진입점만 정렬해 노출한다."""
    return sorted(__all__)


def _lazy_cmd(attr_name: str) -> Callable[[Any, argparse.Namespace], int]:
    def _invoke(layout: Any, args: argparse.Namespace) -> int:
        handler = getattr(importlib.import_module("handcrafted.cli.pipeline_cmds"), attr_name)
        return int(handler(layout, args) or 0)

    return _invoke


def build_parser() -> argparse.ArgumentParser:
    version_parent = argparse.ArgumentParser(add_help=False)
    version_parent.add_argument("--version", action="version", version=f"ocr {CLI_VERSION}")

    parser = argparse.ArgumentParser(
        prog="ocr",
        description="handcrafted 고성능 PDF OCR 및 원문 탐색 도구",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[version_parent],
    )
    parser.add_argument("--root", type=non_empty_root_path, default=None, help="프로젝트 루트 (기본: scripts/ 상위)")
    sub = parser.add_subparsers(dest="command", required=True)

    extract_p = sub.add_parser("extract", help="PDF 페이지 OCR 및 텍스트 추출", parents=[version_parent])
    extract_p.add_argument("book", help="도서명 또는 PDF 파일명")
    extract_p.add_argument("--start", type=positive_int, default=None, help="시작 페이지 (1-based)")
    extract_p.add_argument("--end", type=positive_int, default=None, help="종료 페이지 (1-based)")
    extract_p.add_argument("--mode", choices=["auto", "ocr", "text"], default="ocr", help="추출 모드")
    extract_p.add_argument("--scale", type=positive_float, default=2.5, help="Vision OCR 렌더링 배율")
    extract_p.add_argument("--workers", type=positive_int, default=None, help="병렬 작업 스레드 수")
    extract_p.add_argument("--force", action="store_true", help="기존 추출된 페이지도 다시 덮어씀")
    extract_p.set_defaults(func=_lazy_cmd("handle_ocr_extract"))

    register_vlm_subparser(
        sub,
        version_parent,
        _lazy_cmd("handle_vlm"),
        help_text="2단 분리 VLM 정밀 전사 + Gate1/2 + 격리",
    )

    search_p = sub.add_parser("search", help="추출된 텍스트 전수 검색", parents=[version_parent])
    search_p.add_argument("book", help="도서명 또는 PDF 파일명")
    search_p.add_argument("keyword", help="검색할 키워드 또는 코드 문자열")
    search_p.add_argument("--context", type=non_negative_int, default=2, help="앞뒤 전후 문맥 줄 수")
    search_p.add_argument("--case-sensitive", action="store_true", help="대소문자 엄격 구분")
    search_p.set_defaults(func=_lazy_cmd("handle_ocr_search"))

    status_p = sub.add_parser("status", help="도서별 OCR 진행 현황", parents=[version_parent])
    status_p.add_argument("book", nargs="?", default=None, help="도서명 필터 (생략 시 전체)")
    status_p.set_defaults(func=_lazy_cmd("handle_ocr_status"))

    export_p = sub.add_parser("export", help="전체 페이지를 통합 마크다운 문서로 내보내기", parents=[version_parent])
    export_p.add_argument("book", help="도서명")
    export_p.add_argument("--out", default=None, help="출력 파일 경로")
    export_p.set_defaults(func=_lazy_cmd("handle_ocr_export"))

    toc_p = sub.add_parser("toc", help="PDF 목차(Table of Contents) 출력", parents=[version_parent])
    toc_p.add_argument("book", help="도서명")
    toc_p.set_defaults(func=_lazy_cmd("handle_ocr_toc"))
    return parser


def _extract_ocr_root_args(raw_argv: list[str]) -> tuple[list[str], list[str]]:
    """OCR 하위 명령 문법과 위치 인자 경계를 준수하며 `--root` 인자만 안전하게 추출한다 (CWE-88)."""
    root_args: list[str] = []
    remaining_args: list[str] = []
    command_seen: str | None = None
    positional_started = False
    token_index = 0

    while token_index < len(raw_argv):
        token = raw_argv[token_index]
        if token == "--" or positional_started:
            remaining_args.extend(raw_argv[token_index:])
            break
        if token in _OCR_VALUE_OPTIONS and token_index + 1 < len(raw_argv):
            remaining_args.extend(raw_argv[token_index : token_index + 2])
            token_index += 2
            continue
        if token == "--root" and token_index + 1 < len(raw_argv):
            root_args = [f"--root={raw_argv[token_index + 1]}"]
            token_index += 2
            continue
        if token.startswith("--root="):
            root_args = [token]
            token_index += 1
            continue
        if command_seen is None and not token.startswith("-") and token in _OCR_COMMANDS:
            command_seen = token
        elif command_seen is not None and not token.startswith("-"):
            positional_started = True
        remaining_args.append(token)
        token_index += 1

    return root_args, remaining_args


def _dispatch_ocr(raw_argv: list[str]) -> int:
    root_args, remaining_args = _extract_ocr_root_args(raw_argv)
    try:
        args = build_parser().parse_args([*root_args, *remaining_args])
        from handcrafted.paths import Layout

        layout = Layout.resolve(args.root)
        return int(args.func(layout, args) or 0)
    except KeyboardInterrupt:
        print("\n[!] 사용자 중단(SIGINT) 감지: 안전하게 종료합니다.", file=sys.stderr)
        return EXIT_INTERRUPTED
    except BrokenPipeError:
        raise
    except Exception as exc:
        classified = classify_cli_error(exc)
        if classified is None:
            raise
        exit_code, message = classified
        print(message, file=sys.stderr)
        return exit_code


def main(argv: list[str] | None = None) -> int:
    """`scripts/ocr.py` CLI 진입점 (SIGPIPE·SIGINT·오류 종료코드 통합 처리)."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    return run_with_clean_sigpipe(lambda: _dispatch_ocr(raw_argv))


if __name__ == "__main__":
    sys.exit(main())
