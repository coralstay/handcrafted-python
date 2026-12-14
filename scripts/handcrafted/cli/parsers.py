# ---
# title: handcrafted.cli.parsers
# description: 통합 hc 명령행 파서 조립(build_parser) 및 지연 핸들러 바인딩 단일 진실 원천
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-15'
# ---
# [왜] 파서 정의(build_parser)를 cli.common의 인트로스펙션과 cli/__init__.py 디스패처 사이에
#   비순환(ADP) 계층으로 분리해 수동 명령·옵션 테이블 복제와 지연 순환 임포트를 모두 제거하고,
#   snippets_cmds를 모듈 참조로 호출해 단위 테스트 패치 심(Link/Object Seam)을 보존한다.
#   참고: 로버트 C. 마틴 『클린 소프트웨어』 Ch.18 (ADP),
#   마이클 페더스 『레거시코드활용전략』 Ch.4 (Seams),
#   마틴 파울러 『리팩터링 2판』 Ch.6 (Split Phase / Remove Dead Code),
#   POSIX.1-2024 XBD §12.2 Guideline 10, clig.dev (https://clig.dev/).
# [동작] 모든 하위 명령(books/new/validate/generate/run/test/reset/locate/audit/frontmatter/sync/
#   ocr/vlm/parse/sample/doc/extlibs/snippets/help)을 --version 부모 파서와 func 바인딩으로 조립한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py(CLI 계약·순환 import 0건·피트니스) 통과.
# [한계] 실제 핸들러 모듈은 실행 시점에 지연 임포트된다.

"""통합 `hc` 명령행 파서 조립 모듈(비순환 SSOT)."""

from __future__ import annotations

import argparse
import importlib
from collections.abc import Callable
from typing import TYPE_CHECKING

import handcrafted.cli.snippets_cmds as snippets_cmds
from handcrafted.cli.validators import (
    CLI_VERSION,
    non_empty_root_path,
    non_negative_int,
    positive_int,
    register_vlm_subparser,
)

if TYPE_CHECKING:
    from handcrafted.paths import Layout


def _lazy_handler(module_name: str, attr_name: str) -> Callable[[Layout, argparse.Namespace], int]:
    def _invoke(layout: Layout, args: argparse.Namespace) -> int:  # ---- 1
        handler = getattr(importlib.import_module(module_name), attr_name)
        return int(handler(layout, args) or 0)

    return _invoke


def _invoke_runner_run(layout: Layout, args: argparse.Namespace) -> int:
    from handcrafted import runner

    forwarded_args = args.args[1:] if args.args and args.args[0] == "--" else args.args
    return runner.run(layout, args.target, forwarded_args)


def _invoke_runner_test(layout: Layout, args: argparse.Namespace) -> int:
    from handcrafted import runner

    raw_extra = list(getattr(args, "extra_args", []) or [])
    forwarded_args = raw_extra[1:] if raw_extra and raw_extra[0] == "--" else raw_extra
    return runner.test(layout, args.target, extra_args=forwarded_args or None)


def _invoke_runner_reset(layout: Layout, args: argparse.Namespace) -> int:
    from handcrafted import runner

    return runner.reset(layout, args.target)


def _invoke_sample(layout: Layout, args: argparse.Namespace) -> int:
    from handcrafted import exp_two_stage

    sample_args = list(getattr(args, "sample_args", []) or [])
    forwarded = sample_args if sample_args else ["--help"]
    return int(exp_two_stage.main(["--root", str(layout.root), *forwarded]) or 0)


def _invoke_snippets(layout: Layout, args: argparse.Namespace) -> int:
    snippet_argv = snippets_cmds.build_snippet_argv_from_namespace(args)
    return snippets_cmds.run_snippets_cli(layout.root, snippet_argv)


def _build_version_parent() -> argparse.ArgumentParser:
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument("--version", action="version", version=f"hc {CLI_VERSION}")
    return parent


def _register_practice_parsers(
    subparsers: argparse._SubParsersAction, version_parent: argparse.ArgumentParser
) -> None:
    subparsers.add_parser(
        "books", help="도서 목록과 contents/content_data/practice 대응 현황", parents=[version_parent]
    ).set_defaults(func=_lazy_handler("handcrafted.cli.catalog_cmds", "handle_books"))

    new_parser = subparsers.add_parser("new", help="새 도서 및 예제 템플릿 생성", parents=[version_parent])
    new_parser.add_argument("book", help="도서 경로 (contents/ 아래 디렉토리명 또는 PDF 경로)")
    new_parser.add_argument("page", type=positive_int, nargs="?", default=None, help="예제 시작 페이지 (>=1)")
    new_parser.add_argument("line", type=non_negative_int, nargs="?", default=None, help="예제 시작 줄 (>=0)")
    new_parser.add_argument("--title", default=None)
    new_parser.add_argument("--num", default="01", help="예제 번호 (기본: 01)")
    new_parser.add_argument("--section-dir", default="01_기초", help="장 디렉토리 이름 (기본: 01_기초)")
    new_parser.add_argument("--section-title", default="1장. 기초 실습", help="장 제목")
    new_parser.add_argument("--author", default="")
    new_parser.add_argument("--publisher", default="")
    new_parser.add_argument("--track", default="")
    new_parser.set_defaults(func=_lazy_handler("handcrafted.cli.catalog_cmds", "handle_new"))

    validate_parser = subparsers.add_parser("validate", help="content_data ITEMS 스키마 검증", parents=[version_parent])
    validate_parser.add_argument("book", nargs="?")
    validate_parser.add_argument("--run", action="store_true", help="목표 코드를 실행해 예상 실행 결과와 대조")
    validate_parser.set_defaults(func=_lazy_handler("handcrafted.cli.practice_cmds", "handle_validate"))

    generate_parser = subparsers.add_parser("generate", help="practice/ 실습 패키지 생성", parents=[version_parent])
    generate_parser.add_argument("book", nargs="?")
    generate_parser.add_argument("--all", action="store_true")
    generate_parser.add_argument("--force", action="store_true", help="기존 main.py/test_main.py도 스켈레톤으로 덮어쓰기")
    generate_parser.add_argument("--no-doctree", action="store_true", help="생성 후 doctree practice 보강을 건너뜁니다")
    generate_parser.set_defaults(func=_lazy_handler("handcrafted.cli.practice_cmds", "handle_generate"))

    run_parser = subparsers.add_parser("run", help="main.py 실행", parents=[version_parent])
    run_parser.add_argument("target")
    run_parser.add_argument("args", nargs=argparse.REMAINDER)
    run_parser.set_defaults(func=_invoke_runner_run)

    test_parser = subparsers.add_parser("test", help="pytest 실행", parents=[version_parent])
    test_parser.add_argument("target")
    test_parser.add_argument("extra_args", nargs=argparse.REMAINDER)
    test_parser.set_defaults(func=_invoke_runner_test)

    reset_parser = subparsers.add_parser("reset", help="실습 과제를 .skeleton/ 초기 상태로 복원", parents=[version_parent])
    reset_parser.add_argument("target")
    reset_parser.set_defaults(func=_invoke_runner_reset)

    locate_parser = subparsers.add_parser("locate", help="실습 위치 색인·검색·목차", parents=[version_parent])
    locate_parser.add_argument("target", nargs="?")
    locate_parser.add_argument("--tree", nargs="?", const="ALL", default=None)
    locate_parser.add_argument("--json", action="store_true")
    locate_parser.set_defaults(func=_lazy_handler("handcrafted.cli.catalog_cmds", "handle_locate"))


def _register_pipeline_parsers(
    subparsers: argparse._SubParsersAction, version_parent: argparse.ArgumentParser
) -> None:
    audit_parser = subparsers.add_parser("audit", help="practice/ 전수 감사", parents=[version_parent])
    audit_parser.add_argument("book", nargs="?")
    audit_parser.add_argument("--run-tests", action="store_true", help="모든 테스트 실행")
    audit_parser.add_argument("--report", action="store_true", help="audit_report.txt 저장")
    audit_parser.set_defaults(func=_lazy_handler("handcrafted.cli.sync_cmds", "handle_audit"))

    subparsers.add_parser("frontmatter", help="practice/ 프론트매터 정규화", parents=[version_parent]).set_defaults(
        func=_lazy_handler("handcrafted.cli.sync_cmds", "handle_frontmatter")
    )

    sync_parser = subparsers.add_parser("sync", help="전체 파이프라인 원자적·멱등 동기화", parents=[version_parent])
    sync_parser.add_argument("--no-run", action="store_true", help="validate 단계에서 참조코드 실행 생략")
    sync_parser.add_argument("--no-tests", action="store_true", help="audit 단계에서 pytest 실행 생략")
    sync_parser.add_argument("--no-doctree", action="store_true", help="doctree practice 보강 생략")
    sync_parser.set_defaults(func=_lazy_handler("handcrafted.cli.sync_cmds", "handle_sync"))

    ocr_parser = subparsers.add_parser("ocr", help="PDF 페이지 Vision OCR (macOS)", parents=[version_parent])
    ocr_parser.add_argument("book", help="도서 경로 (contents/ 아래 디렉토리명 또는 PDF 경로)")
    ocr_parser.add_argument("--start", type=positive_int, default=None)
    ocr_parser.add_argument("--end", type=positive_int, default=None)
    ocr_parser.add_argument("--force", action="store_true")
    ocr_parser.set_defaults(func=_lazy_handler("handcrafted.cli.pipeline_cmds", "handle_ocr"))

    register_vlm_subparser(subparsers, version_parent, _lazy_handler("handcrafted.cli.pipeline_cmds", "handle_vlm"))

    parse_parser = subparsers.add_parser(
        "parse", help="전사된 페이지(.md/.vlm.txt/.ocr.txt) -> content_data/*.txt IR 생성", parents=[version_parent]
    )
    parse_parser.add_argument("book", help="도서명 또는 PDF 경로")
    parse_parser.add_argument("--start", type=positive_int, default=1)
    parse_parser.add_argument("--end", type=non_negative_int, default=0)
    parse_parser.add_argument("--generate", action="store_true", help="IR 생성 직후 practice/ 패키지까지 즉시 생성")
    parse_parser.add_argument("--exec-capture", action="store_true", help="원문 Python 코드 블록 실행 출력 자동 캡처(명시적 opt-in)")
    parse_parser.add_argument("--force", action="store_true")
    parse_parser.set_defaults(func=_lazy_handler("handcrafted.cli.pipeline_cmds", "handle_parse"))


def _register_misc_parsers(
    subparsers: argparse._SubParsersAction, version_parent: argparse.ArgumentParser
) -> None:
    sample_parser = subparsers.add_parser(
        "sample", help="2단 분리 대응표본 실험 및 채점 (run, score)", parents=[version_parent]
    )
    sample_parser.add_argument("sample_args", nargs=argparse.REMAINDER, help="exp_two_stage 하위 명령어 및 인자")
    sample_parser.set_defaults(func=_invoke_sample)

    doc_parser = subparsers.add_parser("doc", help="오프라인 파이썬 문서 (pydoc)", parents=[version_parent])
    doc_parser.add_argument("name", nargs="?")
    doc_parser.add_argument("--list", metavar="키워드", default=None)
    doc_parser.set_defaults(func=_lazy_handler("handcrafted.cli.docs_cmds", "handle_doc"))

    subparsers.add_parser("extlibs", help="import 모듈 소스 위치 색인", parents=[version_parent]).set_defaults(
        func=_lazy_handler("handcrafted.cli.catalog_cmds", "handle_extlibs")
    )

    snippets_cmds.register_snippets_subparser(subparsers, version_parent, _invoke_snippets)

    subparsers.add_parser("help", help="빠른 명령어 가이드 치트시트 출력", parents=[version_parent]).set_defaults(
        func=_lazy_handler("handcrafted.cli.docs_cmds", "handle_help")
    )

    curate_parser = subparsers.add_parser(
        "curate",
        help="중복 폴백 현황·무손실 격리(prune)·Stage 3 LLM 합성(synthesize)",
        parents=[version_parent],
    )
    curate_sub = curate_parser.add_subparsers(dest="curate_command", required=True)
    curate_status = curate_sub.add_parser("status", help="도서별 고유 원문/중복 폴백/보류 현황")
    curate_status.add_argument("book", nargs="?", default=None)
    curate_status.set_defaults(func=_lazy_handler("handcrafted.cli.curate_cmds", "handle_curate"))

    curate_prune = curate_sub.add_parser("prune", help="규칙 폴백 중복을 content_data_pending/로 무손실 이동")
    curate_prune.add_argument("book", nargs="?", default=None)
    curate_prune.add_argument("--all", action="store_true")
    curate_prune.add_argument("--generate", action="store_true", help="정리 직후 practice/ 재생성")
    curate_prune.set_defaults(func=_lazy_handler("handcrafted.cli.curate_cmds", "handle_curate"))

    curate_synth = curate_sub.add_parser("synthesize", help="보류 항목을 LLM 4계층 게이트로 고유 실습 합성")
    curate_synth.add_argument("book")
    curate_synth.add_argument("--limit", type=int, default=15, help="최대 합성 항목 수 (기본 15)")
    curate_synth.add_argument("--provider", choices=["gemini", "vllm"], default="gemini")
    curate_synth.add_argument("--model", default=None, help="사용 모델 (기본 gemini-3.8-flash)")
    curate_synth.add_argument("--workers", type=int, default=4, help="병렬 워커 수")
    curate_synth.add_argument("--generate", action="store_true", help="승격 직후 practice/ 갱신")
    curate_synth.set_defaults(func=_lazy_handler("handcrafted.cli.curate_cmds", "handle_curate"))


def _register_golden_parser(
    subparsers: argparse._SubParsersAction, version_parent: argparse.ArgumentParser
) -> None:
    golden_handler = _lazy_handler("handcrafted.cli.golden_cmds", "handle_golden")
    golden_parser = subparsers.add_parser(
        "golden",
        help="Gate 4 변이 실측 · Gate 5 사람 승인 · golden_pack.v1.json 표준 계약 공급",
        parents=[version_parent],
    )
    golden_sub = golden_parser.add_subparsers(dest="golden_command", required=True)

    mutate_parser = golden_sub.add_parser("mutate", help="활성 항목 Gate 4 AST 변이 살해율 실측")
    mutate_parser.add_argument("book", nargs="?", default=None)
    mutate_parser.add_argument("--all", action="store_true")
    mutate_parser.add_argument("--min-score", type=float, default=80.0)
    mutate_parser.add_argument("--max-mutants", type=int, default=25)
    mutate_parser.add_argument("--workers", type=int, default=4)
    mutate_parser.add_argument("--limit-per-book", type=int, default=0)
    mutate_parser.set_defaults(func=golden_handler)

    status_parser = golden_sub.add_parser("status", help="정답지 레지스트리 상태 및 변이 점수 현황")
    status_parser.add_argument("book", nargs="?", default=None)
    status_parser.set_defaults(func=golden_handler)

    sheet_parser = golden_sub.add_parser("review-sheet", help="Gate 5 사람 검토용 마크다운 리뷰 시트 생성")
    sheet_parser.add_argument("book", nargs="?", default=None)
    sheet_parser.add_argument("--output", default=None)
    sheet_parser.set_defaults(func=golden_handler)

    approve_parser = golden_sub.add_parser("approve", help="Gate 5 사람 최종 승인 및 VERIFIED 잠금")
    approve_parser.add_argument("entry_id", nargs="?", default=None)
    approve_parser.add_argument("--all-passing", action="store_true")
    approve_parser.add_argument("--reviewer", required=True)
    approve_parser.add_argument("--min-score", type=float, default=80.0)
    approve_parser.set_defaults(func=golden_handler)

    export_parser = golden_sub.add_parser("export", help="외부 소비자용 golden_pack.v1.json 내보내기")
    export_parser.add_argument("--output", default="exports/golden_pack.v1.json")
    export_parser.add_argument("--book", default=None)
    export_parser.add_argument("--min-score", type=float, default=80.0)
    export_parser.add_argument("--negative-control", action="store_true")
    export_parser.add_argument("--max-control", type=int, default=30)
    export_parser.set_defaults(func=golden_handler)

    verify_parser = golden_sub.add_parser("verify-pack", help="golden_pack.v1.json 스키마·해시 무결성 검증")
    verify_parser.add_argument("pack_path")
    verify_parser.set_defaults(func=golden_handler)


def build_parser() -> argparse.ArgumentParser:
    """통합 `hc` 명령행 파서를 구성한다."""
    version_parent = _build_version_parent()
    parser = argparse.ArgumentParser(
        prog="hc",
        description="handcrafted-python 실습 파이프라인",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[version_parent],
    )
    parser.add_argument("--root", type=non_empty_root_path, default=None, help="프로젝트 루트 (기본: scripts/ 상위)")
    subparsers = parser.add_subparsers(dest="command", required=True)
    _register_practice_parsers(subparsers, version_parent)
    _register_pipeline_parsers(subparsers, version_parent)
    _register_misc_parsers(subparsers, version_parent)
    _register_golden_parser(subparsers, version_parent)
    return parser


__all__ = ["build_parser"]

# ======== 노트 ========
# 1 비순환 파서 조립 및 지연 핸들러 바인딩
#   설명: cli.common이 build_parser()를 인트로스펙션하므로 파서 등록 시점에 상위 명령 모듈을 정적 임포트하지 않고
#     실제 명령 실행 시점에만 importlib로 로드해 순환 import(FF-04)와 시작 지연을 방지한다.
#   관련: scripts/handcrafted/cli/common.py, 『클린 소프트웨어』 Ch.18 ADP
#   개념: Acyclic Dependencies Principle · Lazy Command Dispatch
