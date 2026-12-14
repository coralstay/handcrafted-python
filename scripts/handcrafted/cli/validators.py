# ---
# title: handcrafted.cli.validators
# description: CLI 공통 상수, argparse 수치/경로 경계 검증기, 공용 VLM 서브파서 등록 및 다형 오류 분류기
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] cli.common과 cli 파서 조립 간 순환 의존을 원천 차단(ADP)하고,
#   문자열 sys.modules 조회 대신 domain.errors 다형성 계층(PreconditionError/TransientError)으로
#   CLI 종료코드를 일관 분류하며, hc vlm과 scripts/ocr.py vlm의 서브파서 정의 및
#   --model 화이트리스트 검증(CWE-918 · RFC 3986 경로 순회/쿼리 인젝션 차단)을 단일화(SSOT)한다.
#   참고: 로버트 C. 마틴 『클린 소프트웨어』 Ch.18 (ADP · DIP),
#   마틴 파울러 『리팩터링 2판』 Ch.3 (Remove Dead Code / Remove Duplicate Code),
#   톰 롱 『굳코드 배드코드』 §6, MITRE CWE-918/CWE-22, IETF RFC 3986 §3.3/§5.2.4, OWASP ASVS v5.0 V5.3.2,
#   clig.dev (https://clig.dev/#errors), ISO/IEC/IEEE 42010:2022.
# [동작] CLI 버전·VLM 기본값, argparse 타입 검증기 5종(valid_model_name 포함), classify_cli_error,
#   register_vlm_subparser를 하위 CLI 모듈에 제공한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py(변이·피트니스·CLI 계약) 및
#   test_handcrafted.py, test_scenarios.py 전수 통과.
# [한계] `--root` 인자 선행 분리(extract_root_args)는 파서 인트로스펙션을 위해 handcrafted.cli.common에 둔다.

"""CLI 공통 상수, 경계 검증기, 공용 VLM 파서 및 다형 오류 분류 모듈."""

from __future__ import annotations

import argparse
import math
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from handcrafted.atomic import EXIT_PRECONDITION, EXIT_TRANSIENT
from handcrafted.domain.errors import PreconditionError, TransientError

CLI_VERSION = "0.1.0"
DEFAULT_VLM_METHOD = "A"
DEFAULT_VLM_MODEL = "gemini-3.8-flash"
_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@-]*(?:/[A-Za-z0-9][A-Za-z0-9._:@-]*)?$")


def non_empty_root_path(raw_value: str) -> Path:
    """비어 있거나 공백뿐인 `--root` 경로가 CWD로 오해석되지 않도록 거부한다."""
    if not raw_value.strip():
        raise argparse.ArgumentTypeError("--root 경로는 비어 있을 수 없습니다.")
    return Path(raw_value)


def positive_int(raw_value: str) -> int:
    """1 이상의 양의 정수만 허용하는 argparse 타입 검증기."""
    try:
        parsed = int(raw_value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"정수를 입력해야 합니다: {raw_value!r}") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError(f"1 이상의 양의 정수를 입력해야 합니다: {parsed}")
    return parsed


def non_negative_int(raw_value: str) -> int:
    """0 이상의 비음수 정수만 허용하는 argparse 타입 검증기."""
    try:
        parsed = int(raw_value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"정수를 입력해야 합니다: {raw_value!r}") from exc
    if parsed < 0:
        raise argparse.ArgumentTypeError(f"0 이상의 정수를 입력해야 합니다: {parsed}")
    return parsed


def positive_float(raw_value: str) -> float:
    """유한한 양의 실수만 허용하는 argparse 타입 검증기."""
    try:
        parsed = float(raw_value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"실수를 입력해야 합니다: {raw_value!r}") from exc
    if not math.isfinite(parsed) or parsed <= 0.0:
        raise argparse.ArgumentTypeError(f"0보다 큰 유한 실수를 입력해야 합니다: {raw_value!r}")
    return parsed


def valid_model_name(raw_value: str) -> str:
    """모델명의 경로 순회(`..`), 쿼리/프래그먼트(`?`/`#`), 제어문자를 차단하는 argparse 타입 검증기 (CWE-918 · RFC 3986)."""
    if not isinstance(raw_value, str) or ".." in raw_value or _MODEL_NAME_RE.fullmatch(raw_value) is None:
        raise argparse.ArgumentTypeError(f"유효하지 않은 모델명입니다: {raw_value!r}")
    return raw_value


def classify_cli_error(exc: Exception) -> tuple[int, str] | None:
    """도메인·I/O 예외를 다형성 계층(TransientError/PreconditionError) 기반으로 표준 종료 코드(2/3)로 매핑한다."""  # ---- 1
    if isinstance(exc, TransientError):
        return EXIT_TRANSIENT, f"❌ [일시적 API 오류] {exc}"
    if isinstance(exc, (PreconditionError, LookupError, ValueError, OSError)):
        return EXIT_PRECONDITION, f"❌ {exc}"
    return None


def register_vlm_subparser(
    subparsers: argparse._SubParsersAction,
    version_parent: argparse.ArgumentParser,
    handler: Callable[[Any, argparse.Namespace], int],
    *,
    help_text: str = "2단 분리 VLM 전처리 -> 구조화 + Gate1/2 + 격리",
) -> argparse.ArgumentParser:
    """`hc vlm`과 `scripts/ocr.py vlm`이 공유하는 단일 SSOT `vlm` 서브파서를 등록한다."""
    vlm_parser = subparsers.add_parser("vlm", help=help_text, parents=[version_parent])
    vlm_parser.add_argument("book", help="도서명 또는 PDF 경로")
    vlm_parser.add_argument("--start", type=positive_int, default=None, help="시작 페이지 (1-based)")
    vlm_parser.add_argument("--end", type=positive_int, default=None, help="종료 페이지 (1-based)")
    vlm_parser.add_argument("--method", choices=["A", "B", "only", "none"], default=DEFAULT_VLM_METHOD)
    vlm_parser.add_argument("--provider", choices=["gemini", "vllm"], default="gemini")
    vlm_parser.add_argument("--model", type=valid_model_name, default=DEFAULT_VLM_MODEL)
    vlm_parser.add_argument("--no-self-correct", action="store_true")
    vlm_parser.add_argument("--force", action="store_true")
    vlm_parser.set_defaults(func=handler)
    return vlm_parser


__all__ = [
    "CLI_VERSION",
    "DEFAULT_VLM_METHOD",
    "DEFAULT_VLM_MODEL",
    "classify_cli_error",
    "non_empty_root_path",
    "non_negative_int",
    "positive_float",
    "positive_int",
    "register_vlm_subparser",
    "valid_model_name",
]

# ======== 노트 ========
# 1 다형성 도메인 예외 계층 기반 CLI 종료코드 분류
#   설명: 개별 하위 모듈의 예외 클래스명을 문자열로 조회하지 않고 Layer 0 기반 클래스(TransientError/PreconditionError)로
#     일관 매핑해 EXIT_PRECONDITION(2)·EXIT_TRANSIENT(3) 계약을 보존한다.
#   관련: scripts/handcrafted/domain/errors.py, https://clig.dev/#errors
#   개념: Replace Conditional with Polymorphism · Exit Code Contract
