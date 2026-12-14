# ---
# title: handcrafted.cli.snippets_cmds
# description: 핵심 코드 스니펫(hc snippets) CLI 파서 등록·사용법·버전 출력 및 결과 포맷팅 핸들러
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 doctree_bridge.py(어댑터 계층)에 혼재하던 _SNIPPETS_USAGE CLI UI 문자열과 CLI_VERSION 역방향 참조를
#   상위 CLI 계층으로 승격해 계층 역전(adapter -> cli)을 제거하고, build_parser()의 snippets 옵션 계약 및
#   POSIX `--` 옵션 종결자 보존(CWE-88 인자 인젝션 차단)을 단일화한다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』 Ch.7~8 (Dependency Rule),
#   마틴 파울러 『리팩터링 2판』 Ch.6 (Split Phase), 톰 롱 『굳코드 배드코드』 §4/§6,
#   MITRE CWE-88, OWASP ASVS v5.0, POSIX.1-2024 XBD §12.2 Guideline 10, clig.dev (https://clig.dev/#help).
# [동작] snippets 서브파서에 doctree 연동 옵션을 등록하고, 어댑터 실행 결과에 CLI 사용법·버전·줄 출력을 적용한다.
# [확인] 2026-12-12 기준 scripts/tests/test_reliability_pbt.py, test_advanced_quality.py 전수 통과.
# [한계] --list/--status/--verify/--export/--export-blog 옵션은 외부 doctree CLI 설치 환경이 필요하다.

"""핵심 코드 스니펫(`hc snippets`) CLI 핸들러 및 파서 등록 모듈."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from handcrafted.adapters import doctree_cli
from handcrafted.cli.validators import CLI_VERSION

SNIPPETS_USAGE = (
    "usage: hc snippets [-h] [--version] [키워드 | --list | --status | --verify <심볼> | --export | --export-blog]\n\n"
    "핵심 코드 스니펫([[snippet]] / @snippet) 검색·검증·추출 도구 (doctree snippet 연동)\n\n"
    "options:\n"
    "  -h, --help      도움말을 출력하고 종료합니다.\n"
    "  --version       버전 정보를 출력하고 종료합니다.\n"
    "  --list          등록된 스니펫 목록 조회 (doctree CLI 필요)\n"
    "  --status        스니펫 검증 현황 요약 (doctree CLI 필요)\n"
    "  --verify        지정 심볼 스니펫 검증 (doctree CLI 필요)\n"
    "  --export        승인된 스니펫 내보내기 (doctree CLI 필요)\n"
    "  --export-blog   블로그 형식 내보내기 (doctree CLI 필요)"
)


def register_snippets_subparser(
    subparsers: argparse._SubParsersAction,
    version_parent: argparse.ArgumentParser,
    handler: Callable[[Any, argparse.Namespace], int],
) -> argparse.ArgumentParser:
    """`hc snippets` 서브파서에 doctree 연동 옵션과 위치 인자를 단일 계약으로 등록한다."""
    snippets_parser = subparsers.add_parser(
        "snippets",
        help="핵심 코드 스니펫 검색·검증·추출 (doctree snippet 연동)",
        parents=[version_parent],
    )
    snippets_parser.add_argument("--list", action="store_true", help="등록된 스니펫 목록 조회 (doctree CLI 필요)")
    snippets_parser.add_argument("--status", action="store_true", help="스니펫 검증 현황 요약 (doctree CLI 필요)")
    snippets_parser.add_argument("--verify", default=None, help="지정 심볼 스니펫 검증 (doctree CLI 필요)")
    snippets_parser.add_argument("--reviewer", default=None, help="검증 검토자 지정 (doctree CLI 필요)")
    snippets_parser.add_argument("--path", default=None, help="대상 트랙 경로 (doctree CLI 필요)")
    snippets_parser.add_argument("--export", action="store_true", help="승인된 스니펫 내보내기 (doctree CLI 필요)")
    snippets_parser.add_argument("--export-path", default=None, help="내보내기 출력 경로 (doctree CLI 필요)")
    snippets_parser.add_argument("--export-blog", action="store_true", help="블로그 형식 내보내기 (doctree CLI 필요)")
    snippets_parser.add_argument("--export-blog-dir", default=None, help="블로그 내보내기 디렉터리 (doctree CLI 필요)")
    snippets_parser.add_argument("--include-unverified", action="store_true", help="미검증 스니펫 포함 (doctree CLI 필요)")
    snippets_parser.add_argument("snippet_args", nargs="*", help="검색 키워드")
    snippets_parser.set_defaults(func=handler)
    return snippets_parser


def build_snippet_argv_from_namespace(args: argparse.Namespace) -> list[str]:
    """파싱된 `hc snippets` Namespace를 doctree/폴백 공용 argv 리스트로 복원한다."""
    reconstructed: list[str] = []
    flag_pairs = (
        ("list", "--list"),
        ("status", "--status"),
        ("export", "--export"),
        ("export_blog", "--export-blog"),
        ("include_unverified", "--include-unverified"),
    )
    for attr_name, flag in flag_pairs:
        if getattr(args, attr_name, False):
            reconstructed.append(flag)
    value_pairs = (
        ("path", "--path"),
        ("verify", "--verify"),
        ("reviewer", "--reviewer"),
        ("export_path", "--export-path"),
        ("export_blog_dir", "--export-blog-dir"),
    )
    for attr_name, flag in value_pairs:
        option_value = getattr(args, attr_name, None)
        if option_value is not None:
            reconstructed.extend([flag, str(option_value)])
    positionals = list(getattr(args, "snippet_args", []) or [])
    if any(arg.startswith("-") for arg in positionals):  # ---- 1
        reconstructed.append("--")
    reconstructed.extend(positionals)
    return reconstructed


def run_snippets_cli(root: Path, args: list[str] | None = None) -> int:
    """CLI 계층에서 도움말·버전·오류 사용법을 포함해 스니펫 명령을 실행한다."""
    outcome = doctree_cli.execute_snippet_command(root, args)
    if outcome.wants_help:
        print(SNIPPETS_USAGE)
        return 0
    if outcome.wants_version:
        print(f"hc {CLI_VERSION}")
        return 0
    if outcome.error_message:
        suffix = f"\n{SNIPPETS_USAGE}" if outcome.returncode == 2 else ""
        print(f"{outcome.error_message}{suffix}", file=sys.stderr)
        return outcome.returncode
    for relative_path, lineno, line in outcome.matches:
        print(f"{relative_path}:{lineno}:{line}")
    return outcome.returncode


__all__ = [
    "SNIPPETS_USAGE",
    "build_snippet_argv_from_namespace",
    "register_snippets_subparser",
    "run_snippets_cli",
]

# ======== 노트 ========
# 1 하이픈 선두 검색어 POSIX `--` 구분자 보존
#   설명: 사용자가 `hc snippets -- -v`처럼 하이픈으로 시작하는 검색어를 넘기면 재구성 argv에 `--`를 삽입해
#     하위 doctree CLI 또는 오프라인 폴백이 이를 옵션으로 오인하지 않도록 보호한다.
#   관련: POSIX.1-2024 XBD §12.2 Guideline 10, scripts/handcrafted/adapters/doctree_cli.py
#   개념: POSIX Option Delimiter Preservation
