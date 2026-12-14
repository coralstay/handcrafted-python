# ---
# title: handcrafted.cli
# description: scripts/hc 통합 CLI 디스패처, SIGPIPE 안전 진입점 및 PEP 562 지연 재노출
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 580줄 God CLI(cli.py)를 역할별 비순환 명령 패키지로 분해하고, sample/snippets 파서 계약과 디스패치를 단일화해
#   도달불가 핸들러와 --root '' 검증 순서 불일치를 제거하며, test 하위 명령의 pytest extra_args 전달,
#   문자열 sys.modules 조회 제거(domain.errors 다형성 분류), PEP 562 __dir__ 구현 및 cmd_ocr_* 노출을 완성한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.6·Ch.11 (Split Phase / Replace Function with Command),
#   Neal Ford 『Building Evolutionary Architectures』 (FF-03 · FF-04 · FF-06),
#   PEP 562 (https://peps.python.org/pep-0562/), POSIX.1-2024 XBD §12.2, clig.dev (https://clig.dev/).
# [동작] handcrafted.cli.parsers.build_parser() 단일 파서 계약으로 모든 하위 명령을 해석하고,
#   통합 다형성 예외·SIGINT·SIGPIPE 보호 하에 지연 로드 핸들러를 디스패치한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_scenarios.py,
#   test_reliability_pbt.py, test_advanced_quality.py 전수 통과.
# [한계] doctree snippets 연동은 외부 doctree CLI 설치 환경에 의존한다.

"""`scripts/hc` 통합 명령행 진입점 패키지."""

from __future__ import annotations

import importlib
import sys
from typing import Any

from handcrafted.atomic import EXIT_INTERRUPTED, run_with_clean_sigpipe
from handcrafted.cli.common import CLI_VERSION, classify_cli_error, extract_root_args
from handcrafted.cli.parsers import build_parser

_ZERO_OPERAND_COMMANDS = frozenset({"books", "frontmatter", "extlibs", "help", "sync"})

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "HELP_CHEATSHEET": ("handcrafted.cli.docs_cmds", "HELP_CHEATSHEET"),
    "cmd_audit": ("handcrafted.cli.sync_cmds", "handle_audit"),
    "cmd_books": ("handcrafted.cli.catalog_cmds", "handle_books"),
    "cmd_doc": ("handcrafted.cli.docs_cmds", "handle_doc"),
    "cmd_extlibs": ("handcrafted.cli.catalog_cmds", "handle_extlibs"),
    "cmd_frontmatter": ("handcrafted.cli.sync_cmds", "handle_frontmatter"),
    "cmd_generate": ("handcrafted.cli.practice_cmds", "handle_generate"),
    "cmd_help": ("handcrafted.cli.docs_cmds", "handle_help"),
    "cmd_locate": ("handcrafted.cli.catalog_cmds", "handle_locate"),
    "cmd_new": ("handcrafted.cli.catalog_cmds", "handle_new"),
    "cmd_ocr": ("handcrafted.cli.pipeline_cmds", "handle_ocr"),
    "cmd_ocr_export": ("handcrafted.cli.pipeline_cmds", "handle_ocr_export"),
    "cmd_ocr_extract": ("handcrafted.cli.pipeline_cmds", "handle_ocr_extract"),
    "cmd_ocr_search": ("handcrafted.cli.pipeline_cmds", "handle_ocr_search"),
    "cmd_ocr_status": ("handcrafted.cli.pipeline_cmds", "handle_ocr_status"),
    "cmd_ocr_toc": ("handcrafted.cli.pipeline_cmds", "handle_ocr_toc"),
    "cmd_parse": ("handcrafted.cli.pipeline_cmds", "handle_parse"),
    "cmd_sync": ("handcrafted.cli.sync_cmds", "handle_sync"),
    "cmd_validate": ("handcrafted.cli.practice_cmds", "handle_validate"),
    "cmd_vlm": ("handcrafted.cli.pipeline_cmds", "handle_vlm"),
    "handle_audit": ("handcrafted.cli.sync_cmds", "handle_audit"),
    "handle_books": ("handcrafted.cli.catalog_cmds", "handle_books"),
    "handle_doc": ("handcrafted.cli.docs_cmds", "handle_doc"),
    "handle_extlibs": ("handcrafted.cli.catalog_cmds", "handle_extlibs"),
    "handle_frontmatter": ("handcrafted.cli.sync_cmds", "handle_frontmatter"),
    "handle_generate": ("handcrafted.cli.practice_cmds", "handle_generate"),
    "handle_help": ("handcrafted.cli.docs_cmds", "handle_help"),
    "handle_locate": ("handcrafted.cli.catalog_cmds", "handle_locate"),
    "handle_new": ("handcrafted.cli.catalog_cmds", "handle_new"),
    "handle_ocr": ("handcrafted.cli.pipeline_cmds", "handle_ocr"),
    "handle_ocr_export": ("handcrafted.cli.pipeline_cmds", "handle_ocr_export"),
    "handle_ocr_extract": ("handcrafted.cli.pipeline_cmds", "handle_ocr_extract"),
    "handle_ocr_search": ("handcrafted.cli.pipeline_cmds", "handle_ocr_search"),
    "handle_ocr_status": ("handcrafted.cli.pipeline_cmds", "handle_ocr_status"),
    "handle_ocr_toc": ("handcrafted.cli.pipeline_cmds", "handle_ocr_toc"),
    "handle_parse": ("handcrafted.cli.pipeline_cmds", "handle_parse"),
    "handle_sync": ("handcrafted.cli.sync_cmds", "handle_sync"),
    "handle_validate": ("handcrafted.cli.practice_cmds", "handle_validate"),
    "handle_vlm": ("handcrafted.cli.pipeline_cmds", "handle_vlm"),
}


def __getattr__(name: str) -> Any:
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    return getattr(importlib.import_module(module_name), attr_name)


def __dir__() -> list[str]:
    """PEP 562에 따라 정적 및 지연 공개 심볼을 모두 정렬해 노출한다."""
    return sorted(set(__all__) | set(_LAZY_EXPORTS))


def _normalize_zero_operand_delimiter(argv: list[str]) -> list[str]:
    """0-피연산자 하위 명령 끝의 단독 `--` 구분자를 POSIX Guideline 10에 맞춰 허용한다."""  # ---- 1
    if len(argv) >= 2 and argv[0] in _ZERO_OPERAND_COMMANDS and argv[-1] == "--":
        if argv.index("--") == len(argv) - 1:
            return argv[:-1]
    return argv


def _dispatch_cli(raw_argv: list[str]) -> int:
    root_args, remaining_args = extract_root_args(raw_argv)
    normalized_remaining = _normalize_zero_operand_delimiter(remaining_args)
    try:
        args = build_parser().parse_args([*root_args, *normalized_remaining])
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
    """`hc` CLI 진입점 (SIGPIPE 안전 처리 포함)."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    return run_with_clean_sigpipe(lambda: _dispatch_cli(raw_argv))


__all__ = [
    "CLI_VERSION",
    "HELP_CHEATSHEET",
    "build_parser",
    "cmd_audit",
    "cmd_books",
    "cmd_doc",
    "cmd_extlibs",
    "cmd_frontmatter",
    "cmd_generate",
    "cmd_help",
    "cmd_locate",
    "cmd_new",
    "cmd_ocr",
    "cmd_ocr_export",
    "cmd_ocr_extract",
    "cmd_ocr_search",
    "cmd_ocr_status",
    "cmd_ocr_toc",
    "cmd_parse",
    "cmd_sync",
    "cmd_validate",
    "cmd_vlm",
    "main",
]

# ======== 노트 ========
# 1 POSIX Guideline 10 0-피연산자 `--` 구분자 정규화
#   설명: Python argparse는 위치 인자가 없는 서브파서 뒤의 단독 `--`를 거부할 수 있어
#     0-피연산자 명령 말미의 단독 `--`만 정규화해 POSIX XBD §12.2 계약을 일관되게 준수한다.
#   관련: https://pubs.opengroup.org/onlinepubs/9799919799/, scripts/tests/test_advanced_quality.py
#   개념: POSIX Utility Syntax Guideline 10
