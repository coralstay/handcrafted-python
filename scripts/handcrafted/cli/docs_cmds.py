# ---
# title: handcrafted.cli.docs_cmds
# description: 오프라인 파이썬 문서(pydoc) 조회 및 빠른 명령어 치트시트 CLI 핸들러
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 문서 조회와 치트시트 출력 책임을 God CLI에서 분리하고, `--list ""` 공백 인자 처리와
#   표준 종료코드 규약(0=성공, 1=미발견 LookupError, 2=필수 인자 누락)을 일관되게 유지한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.6 (Extract Module),
#   로버트 C. 마틴 『클린 소프트웨어』 Ch.8 (SRP), clig.dev (https://clig.dev/#arguments-and-flags).
# [동작] pydoc 토픽 검색/조회(handle_doc: 0 성공 / 1 미발견 / 2 인자 누락)와 빠른 명령어 치트시트 출력(handle_help)을 제공한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_advanced_quality.py(SIGPIPE FI-03) 통과.
# [한계] 치트시트 내용은 정적 문자열이므로 신규 하위 명령 추가 시 수동 동기화가 필요하다.

"""오프라인 파이썬 문서 및 명령어 치트시트 CLI 핸들러."""

from __future__ import annotations

import argparse
import sys
from typing import Any

from handcrafted import docs
from handcrafted.paths import Layout

HELP_CHEATSHEET = """======================================================================
 🛠️  handcrafted-python 빠른 명령어 가이드 (파이프라인 치트시트)
======================================================================
 디렉토리 및 파일 명명 규칙:
   contents/<도서명>/<도서명>.pdf                       원본 PDF
   contents/<도서명>/.ocr/<도서명>/page_NNNN.{ocr.txt,vlm.txt,md}
   content_data/<도서명>/<도서명>_<페이지>_<줄>.txt    예제 중간결과물 IR (섹션형 텍스트)
   content_data/<도서명>/__init__.py                   도서 메타데이터 & 환경 (BOOK 정의)
   scripts/<도서명>/<도서명>_<페이지>_<줄>.py          예제 개별 생성/검증 스크립트
   practice/<도서명>/<장>/<항목>/                       main.py · test_main.py · test.py · README.md

 1. 새 도서 & 예제 스캐폴딩:
    hc new <도서명> <페이지> <줄> --title "제목"
    (./scripts/new_content.py <도서명> <페이지> <줄> --title "제목")

 2. 데이터 검증:
    hc validate [<도서명>] [--run]
    (./scripts/validate_content_data.py [<도서명>] [--run])

 3. 실습 코드 생성 (전체 또는 개별):
    hc generate --all | hc generate <도서명> [--force]
    (./scripts/generate_all.py [<도서명>] [--force])
    python3 scripts/<도서명>/<도서명>_<페이지>_<줄>.py

 4. 실습 실행 및 pytest 테스트:
    hc run <도서명>/<장>/<항목>       (./scripts/run.py practice/<도서명>/<장>/<항목>)
    hc test <도서명>/<장>/<항목>      (./scripts/test.py practice/<도서명>/<장>/<항목>)

 5. 전체 파이프라인 동기화:
    hc sync                          (./scripts/sync_all.py)

 6. 전수 감사 및 검증 (구문, ruff 린트, pytest):
    hc audit [--run-tests] [--report] (./scripts/audit_and_verify_all.py [--run-tests])

 7. 실습 초기화 (.skeleton/ 템플릿 복구):
    hc reset <도서명>/<장>/<항목>     (./scripts/reset.py practice/<도서명>/<장>/<항목>)

 8. 실습 위치 및 목차 검색:
    hc locate <키워드> | hc locate --tree (./scripts/locate.py <키워드> | --tree)

 9. 외부 라이브러리 색인 및 스니펫 관리:
    hc extlibs                       (./scripts/generate_external_libs_index.py)
    hc snippets [인자...]             (./scripts/snippets.py [인자...])

 10. 고성능 PDF OCR · VLM 정밀 전사 · 장·절·문단 파싱:
    hc ocr <도서명> [--start N --end M]
    hc vlm <도서명> [--start N --end M] --method A --model gemini-3.8-flash
    hc parse <도서명> [--start N --end M] [--generate] [--force]
    ./scripts/ocr.py status | search | export | toc

 11. 2단 분리 VLM 대응표본 실험 (상세 문서: sample/FINAL_EXPERIMENT_REPORT.md):
    hc sample run   --rounds flash_round1 [flash_round2 ...] [--workers 6] [--force]
    hc sample score --rounds flash_round1 ... flash_round5 [--write-report]
    (구형 단일패스 실험 run-all / copyrisk / round 명령은 *.py.legacy 로 비활성화됨)
======================================================================"""


def handle_doc(_layout: Layout, args: argparse.Namespace) -> int:
    """pydoc 문서/토픽을 조회한다. 종료 코드: 0=성공, 1=심볼 미발견(LookupError), 2=인자 누락."""
    if args.list is not None:  # ---- 1
        results = docs.list_topics(args.list)
        print(f"🔍 '{args.list}' 관련 토픽 {len(results)}개:")
        if results:
            print("\n".join(f"  • {name}" for name in results[:40]))
        return 0
    if not args.name:
        print("조회할 모듈·함수 이름을 입력하세요 (예: scripts/hc doc json.dumps).", file=sys.stderr)
        return 2
    try:
        print(docs.doc_topic(args.name))
        return 0
    except LookupError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1


def handle_help(_layout: Layout, _args: argparse.Namespace) -> int:
    print(HELP_CHEATSHEET)
    return 0


_LEGACY_ALIASES: dict[str, Any] = {
    "cmd_doc": handle_doc,
    "cmd_help": handle_help,
}


def __getattr__(name: str) -> Any:
    if name in _LEGACY_ALIASES:
        return _LEGACY_ALIASES[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(__all__) | set(_LEGACY_ALIASES))


__all__ = ["HELP_CHEATSHEET", "handle_doc", "handle_help"]


# ======== 노트 ========
# 1 `--list ""` 빈 키워드 명시 분기
#   설명: `if args.list:` 대신 `is not None`으로 판정해 `--list ""` 전체 토픽 조회 요청이 인자 누락(exit 2)으로 오인되지 않게 한다.
#   관련: scripts/tests/test_reliability_pbt.py, https://clig.dev/#arguments-and-flags
#   개념: Explicit None Sentinel Check
