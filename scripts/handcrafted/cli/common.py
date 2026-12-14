# ---
# title: handcrafted.cli.common
# description: CLI 공통 검증기 재노출 및 파서 인트로스펙션 기반 --root 인자 분리(EC-24) 유틸리티
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 580줄 God CLI(cli.py)에서 공통 검증·파싱 유틸리티를 분리하고, `--` 이후나
#   `hc run/test <target>` 이후, 또는 값-소유 옵션(--title/--list/--rounds 등)의 인자 값으로 전달된 `--root`를
#   가로채던 버그(EC-24), 수동 복제 테이블 드리프트(--rounds/--tree 누락), extract_root_args 높은 복잡도(CC=16)를 제거한다.
#   참고: POSIX.1-2024 XBD §12.2 Utility Syntax Guidelines (https://pubs.opengroup.org/onlinepubs/9799919799/),
#   clig.dev (https://clig.dev/#arguments-and-flags), 마틴 파울러 『리팩터링 2판』 Ch.6 (Extract Function · Split Phase),
#   Neal Ford 『Building Evolutionary Architectures』 (FF-03 CC ≤ 12), 스티브 맥코넬 『Code Complete 2』 §11.7.
# [동작] cli.validators 검증기를 재노출하고, cli.parsers.build_parser() 인트로스펙션 기반 단일 문법 표로
#   `--`·값-소유 옵션·`run/test <target>` 경계를 준수하며 `--root` 인자를 추출한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py(EC-24·변이·페어와이즈·피트니스) 및
#   test_handcrafted.py, test_scenarios.py 전수 통과.
# [한계] 외부 위임 CLI(scripts/ocr.py · exp_two_stage.py)의 고유 값-소유 옵션은 _DELEGATED_VALUE_OPTIONS에 함께 등록한다.

"""CLI 공통 검증기 재노출 및 파서 인트로스펙션 기반 `--root` 인자 분리 유틸리티."""

from __future__ import annotations

import argparse
import functools

from handcrafted.cli.parsers import build_parser
from handcrafted.cli.validators import (
    CLI_VERSION,
    DEFAULT_VLM_METHOD,
    DEFAULT_VLM_MODEL,
    classify_cli_error,
    non_empty_root_path,
    non_negative_int,
    positive_float,
    positive_int,
    register_vlm_subparser,
    valid_model_name,
)

# 외부 위임 CLI(scripts/ocr.py · exp_two_stage.py) 전용 값-소유 옵션
_DELEGATED_VALUE_OPTIONS = frozenset({
    "--context",
    "--mode",
    "--out",
    "--rounds",
    "--scale",
    "--workers",
})


def _collect_parser_option_kinds(
    subparser: argparse.ArgumentParser,
    required_value_options: set[str],
    optional_value_options: set[str],
) -> None:
    for action in subparser._actions:  # ---- 1
        if not action.option_strings or action.nargs == 0:
            continue
        target_set = optional_value_options if action.nargs == "?" else required_value_options
        for option_flag in action.option_strings:
            if option_flag != "--root":
                target_set.add(option_flag)


@functools.lru_cache(maxsize=1)
def _cli_grammar_tables() -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """`build_parser()`에서 하위 명령·필수값 옵션·선택값 옵션을 동적 추출해 단일 진실 원천을 유지한다."""
    parser = build_parser()
    command_names: set[str] = set()
    required_value_options: set[str] = set(_DELEGATED_VALUE_OPTIONS)
    optional_value_options: set[str] = set()
    for action in parser._actions:  # ---- 2
        if isinstance(action, argparse._SubParsersAction):
            for command_name, subparser in action.choices.items():
                command_names.add(command_name)
                _collect_parser_option_kinds(subparser, required_value_options, optional_value_options)
    return frozenset(command_names), frozenset(required_value_options), frozenset(optional_value_options)


def _should_stop_root_scan(token: str, command_seen: str | None, passthrough_target_seen: bool) -> bool:
    if token == "--" or command_seen == "snippets":
        return True
    return command_seen in ("run", "test") and passthrough_target_seen


def _consumes_option_value(
    raw_argv: list[str],
    token_index: int,
    required_value_options: frozenset[str],
    optional_value_options: frozenset[str],
) -> bool:
    if token_index + 1 >= len(raw_argv):
        return False
    token = raw_argv[token_index]
    if token in required_value_options:
        return True
    return token in optional_value_options and not raw_argv[token_index + 1].startswith("-")


def extract_root_args(raw_argv: list[str]) -> tuple[list[str], list[str]]:
    """POSIX `--`, 값-소유 옵션, `run/test <target>` 경계를 침범하지 않고 `--root` 인자만 안전하게 추출한다 (EC-24)."""
    command_names, required_value_options, optional_value_options = _cli_grammar_tables()
    root_args: list[str] = []
    remaining_args: list[str] = []
    command_seen: str | None = None
    passthrough_target_seen = False
    token_index = 0

    while token_index < len(raw_argv):
        token = raw_argv[token_index]
        if _should_stop_root_scan(token, command_seen, passthrough_target_seen):
            remaining_args.extend(raw_argv[token_index:])
            break
        if _consumes_option_value(raw_argv, token_index, required_value_options, optional_value_options):
            remaining_args.extend(raw_argv[token_index : token_index + 2])
            token_index += 2
            continue
        if token == "--root" and token_index + 1 < len(raw_argv):
            root_args = raw_argv[token_index : token_index + 2]
            token_index += 2
            continue
        if token.startswith("--root="):
            root_args = [token]
            token_index += 1
            continue
        if command_seen is None and not token.startswith("-") and token in command_names:
            command_seen = token
        elif command_seen in ("run", "test") and not token.startswith("-"):
            passthrough_target_seen = True
        remaining_args.append(token)
        token_index += 1

    return root_args, remaining_args


__all__ = [
    "CLI_VERSION",
    "DEFAULT_VLM_METHOD",
    "DEFAULT_VLM_MODEL",
    "classify_cli_error",
    "extract_root_args",
    "non_empty_root_path",
    "non_negative_int",
    "positive_float",
    "positive_int",
    "register_vlm_subparser",
    "valid_model_name",
]

# ======== 노트 ========
# 1 표준 라이브러리 argparse._actions 인트로스펙션
#   설명: Python stdlib argparse는 등록된 옵션 메타데이터 조회 공개 API를 제공하지 않아 `_actions`를 읽기 전용으로
#     순회하며, 별도 수동 옵션 표 복제 시 발생하는 드리프트(--tree/--rounds 누락)를 원천 차단한다.
#   관련: scripts/handcrafted/cli/parsers.py, https://docs.python.org/3/library/argparse.html
#   개념: 단일 진실 원천 (SSOT) · Parser Introspection
# 2 하위 파서(_SubParsersAction) 동적 수집 및 1회 캐싱
#   설명: build_parser()의 _SubParsersAction.choices를 최초 1회만 읽어 command_names와 값-소유 옵션 집합을 구성한다.
#   관련: POSIX.1-2024 XBD §12.2 Guideline 10, https://clig.dev/#arguments-and-flags
#   개념: Position-Independent Flag Boundary
