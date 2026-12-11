"""`scripts/hc` 명령행 진입점.

scripts/hc books                       도서 목록 (contents/ · content_data/ · practice/ 대응 현황)
scripts/hc new <도서> [page] [line]    새 도서 / 개별 예제 템플릿 생성
scripts/hc validate [<도서>]            content_data ITEMS 스키마 검증 (--run: 목표 코드 실행·출력 대조)
scripts/hc generate <도서>|--all        practice/ 실습 패키지 및 scripts 생성 (--force: main/test 덮어쓰기)
scripts/hc run <실습경로> [인자...]      main.py 실행
scripts/hc test <실습경로>              test_main.py / test.py 를 pytest로 실행 (장·도서 디렉토리면 하위 전체)
scripts/hc locate <경로|키워드|--tree>   실습 위치 색인·검색·목차
scripts/hc audit [<도서>] [--run-tests] practice/ 전수 감사 (구문, ruff 린트, 전체 테스트, audit_report.txt)
scripts/hc frontmatter                  practice/ 파일 @file/@path/@book 프론트매터 정규화
scripts/hc sync                         전체 파이프라인 원자적 동기화 (validate --run → generate → frontmatter → extlibs → audit)
scripts/hc ocr <도서> [--start N --end M] PDF 페이지 Vision OCR → contents/<도서>/.ocr/<도서>/page_NNNN.ocr.txt
scripts/hc vlm <도서> [--start N --end M] 2단 분리 VLM 전사(page_NNNN.vlm.txt -> page_NNNN.md) + Gate1/2 + 격리
scripts/hc parse <도서> [--start N --end M] 전사 페이지(.md/.vlm.txt/.ocr.txt) → 문단 파싱 중간결과물(content_data/*.txt) 생성
scripts/hc sample run|score [--rounds ...] 2단 분리(.ocr.txt → .vlm.txt → .md) 대응표본 실험 및 채점
scripts/hc doc <이름> | --list <키워드>  오프라인 파이썬 문서 (pydoc)
scripts/hc extlibs                      import 모듈 소스 위치 색인 → EXTERNAL_LIBRARIES.md
scripts/hc reset <실습경로>             실습 과제를 .skeleton/ 초기 상태로 복원
scripts/hc snippets [인자...]            doctree snippet 스니펫 검색·검증·내보내기
scripts/hc help                         빠른 명령어 가이드 치트시트 출력
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from handcrafted import audit as audit_mod
from handcrafted import docs, doctree_bridge, extlibs, frontmatter, ingest, runner
from handcrafted import locate as locate_mod
from handcrafted.catalog import (
    Book,
    contents_book_dirs,
    discover_books,
    find_book,
    loose_pdfs,
)
from handcrafted.generator import generate_book
from handcrafted.loader import ContentDataError
from handcrafted.newbook import book_rel_from_arg, create_book, create_item
from handcrafted.paths import Layout
from handcrafted.schema import ValidationIssue


def _select_books(layout: Layout, query: str | None, all_books: bool = True) -> list[Book]:
    if query:
        return [find_book(layout, query)]
    return discover_books(layout) if all_books else []


def cmd_books(layout: Layout, _args: argparse.Namespace) -> int:
    books = discover_books(layout)
    data_rels = {book.rel for book in books}
    print("📚 도서 목록 (contents/<도서>/ ↔ content_data/<도서>/ ↔ practice/<도서>/)")
    for book in books:
        report = book.load()
        pdf_status = "PDF ✓" if book.pdfs else "PDF ✗"
        practice_status = "practice ✓" if book.practice_dir.is_dir() else "practice ✗"
        issue_warning = f" · ⚠️ 검증 오류 {len(report.issues)}건" if report.issues else ""
        print(
            f"  • {book.rel}  {book.citation}  [{pdf_status} · 항목 {len(report.items)}개 · {practice_status}{issue_warning}]"
        )
    pending_books = [book_rel for book_rel in contents_book_dirs(layout) if book_rel not in data_rels]
    if pending_books:
        print("\n📥 PDF만 있고 content_data가 없는 도서 (scripts/hc new <도서> 로 시작)")
        print("\n".join(f"  • {book_rel}" for book_rel in pending_books))
    loose_pdf_files = loose_pdfs(layout)
    if loose_pdf_files:
        print("\n⚠️ 도서 디렉토리 없이 contents/ 바로 아래 놓인 PDF (contents/<파일명>/ 으로 옮겨야 함)")
        print("\n".join(f"  • {layout.rel(pdf_path)}" for pdf_path in loose_pdf_files))
    if not books and not pending_books and not loose_pdf_files:
        print("  (도서 없음)")
    return 0


def _print_issues(issues: list[ValidationIssue]) -> None:
    for issue in issues[:30]:
        print(f"  • {issue}")
    if len(issues) > 30:
        print(f"  ... 외 {len(issues) - 30}건")


def _run_target_code(code: str, stdin: str = "", python_exe: Path | None = None) -> tuple[int, str]:
    exe = str(python_exe) if python_exe is not None else sys.executable
    try:
        proc = subprocess.run([exe, "-c", code], input=stdin, capture_output=True, text=True, timeout=10)
    except subprocess.TimeoutExpired:
        return -1, "시간 초과 (>10s)"
    return proc.returncode, (proc.stdout if proc.returncode == 0 else proc.stderr).strip()


def _run_checks(item, python_exe: Path | None = None) -> list[ValidationIssue]:
    """목표 코드를 실행해 예상 실행 결과·예제 입출력(cases)과 대조한다."""
    runs = [
        (f"예제 {case_num}", stdin, expected_out) for case_num, (stdin, expected_out) in enumerate(item.cases, 1)
    ] or [("실행", "", item.expected_output)]
    issues: list[ValidationIssue] = []
    for label, stdin, expected in runs:
        exit_code, actual_out = _run_target_code(item.target_code, stdin, python_exe=python_exe)
        if exit_code != 0:
            last_line = actual_out.splitlines()[-1] if actual_out else exit_code
            issues.append(ValidationIssue(item.source, 0, item.title, "target_code", f"{label} 실행 실패: {last_line}"))
        elif expected and actual_out != expected.strip():
            field_name = "cases" if item.cases else "expected_output"
            issues.append(
                ValidationIssue(item.source, 0, item.title, field_name, f"{label} 결과가 예상 실행 결과와 다릅니다")
            )
    return issues


def cmd_validate(layout: Layout, args: argparse.Namespace) -> int:
    books = _select_books(layout, args.book)
    if not books:
        print("검증할 도서가 없습니다 (content_data/<도서>/*.txt 없음).")
        return 0
    total_items = total_issues = 0
    for book in books:
        report = book.load()
        issues = list(report.issues)
        if args.run:
            python_exe = layout.find_python(book.rel.name)
            for item in report.items:
                issues += _run_checks(item, python_exe=python_exe)
        total_items += len(report.items)
        total_issues += len(issues)
        print(f"{'✅' if not issues else '❌'} {book.rel}: 항목 {len(report.items)}개 · 위반 {len(issues)}건")
        _print_issues(issues)
    print(f"\n총 항목 {total_items}개 · 위반 {total_issues}건")
    return 1 if total_issues else 0


def cmd_generate(layout: Layout, args: argparse.Namespace) -> int:
    if not args.book and not args.all:
        print("생성할 도서를 지정하거나 --all 을 사용하세요.", file=sys.stderr)
        return 2
    books = discover_books(layout) if args.all else [find_book(layout, args.book)]
    status = 0
    for book in books:
        report = book.load()
        if report.issues:
            print(f"❌ {book.rel}: 검증 오류 {len(report.issues)}건 — 생성을 건너뜁니다.")
            _print_issues(report.issues)
            status = 1
            continue
        gen_stats = generate_book(book, report.items, root=layout.root, force=args.force)
        print(f"✨ {book.rel} → {layout.rel(book.practice_dir)}/ ({gen_stats.summary()})")
        if args.no_doctree:
            continue
        result = doctree_bridge.practice_backfill(book.practice_dir)
        print(f"{'🛠️' if result.ok else '❌'} doctree practice (PITFALLS.md · .skeleton/): {result.output}")
        status = status or (0 if result.ok else 1)
    return status


def cmd_new(layout: Layout, args: argparse.Namespace) -> int:
    book_rel = book_rel_from_arg(layout, args.book)
    data_dir, created_paths = create_book(
        layout,
        book_rel,
        title=args.title,
        author=args.author,
        publisher=args.publisher,
        track=args.track,
    )
    print(f"📘 도서: {layout.rel(data_dir)}/")
    for path in created_paths:
        print(f"  + {layout.rel(path)}")

    if args.page is not None and args.line is not None:
        data_file, script_file = create_item(
            layout,
            book_rel,
            page=args.page,
            line=args.line,
            num=args.num,
            section_dir=args.section_dir,
            section_title=args.section_title,
            item_title=args.title,
        )
        print(f"  + 데이터: {layout.rel(data_file)}")
        print(f"  + 스크립트: {layout.rel(script_file)}")

    args.book, args.run = str(book_rel), False
    return cmd_validate(layout, args)


def cmd_locate(layout: Layout, args: argparse.Namespace) -> int:
    if args.tree is not None:
        print(locate_mod.tree(layout, None if args.tree == "ALL" else args.tree))
        return 0
    if not args.target:
        print("경로 또는 키워드를 지정하세요 (--tree 로 목차).", file=sys.stderr)
        return 2
    try:
        resolved_target = layout.practice_target(args.target)
    except FileNotFoundError:
        resolved_target = None
    if resolved_target is not None and resolved_target.is_relative_to(layout.practice.resolve()):
        results = [locate_mod.locate_path(layout, resolved_target)]
    else:
        results = locate_mod.search(layout, args.target)
    if not results:
        print(f"일치하는 실습 항목이 없습니다: {args.target}")
        return 1
    if args.json:
        print(json.dumps([result.as_dict() for result in results], ensure_ascii=False, indent=2))
    else:
        print("\n\n".join(result.card() for result in results))
    return 0


def cmd_audit(layout: Layout, args: argparse.Namespace) -> int:
    results = audit_mod.audit_all(layout, args.book, run_tests=args.run_tests)
    report_text = audit_mod.format_audit(results)
    print(report_text)
    if args.report:
        print(f"\n📄 상세 감사 보고서: {layout.rel(audit_mod.write_report(layout, report_text))}")
    return 0 if all(result.ok for result in results) else 1


def cmd_frontmatter(layout: Layout, _args: argparse.Namespace) -> int:
    scanned, updated = frontmatter.apply_all(layout)
    print(f"✨ 프론트매터 정규화: 검사 {scanned}개 · 갱신 {updated}개 ({layout.rel(layout.practice)}/)")
    return 0


def cmd_sync(layout: Layout, args: argparse.Namespace) -> int:
    """전체 파이프라인 원자적·멱등 동기화: validate(--run) -> generate -> frontmatter -> extlibs -> audit."""
    from handcrafted.atomic import EXIT_GATE_FAIL, EXIT_OK, cleanup_stale_temps

    cleanup_stale_temps(layout.practice)
    cleanup_stale_temps(layout.content_data)

    print("==> [1/5] content_data 스키마·구문 및 참조코드 실행 검증 (validate --run)...")
    validate_args = argparse.Namespace(book=None, run=not getattr(args, "no_run", False))
    if cmd_validate(layout, validate_args) != 0:
        print("❌ [Gate Fail] content_data 검증 실패 — practice/ 오염 방지를 위해 생성을 중단합니다.", file=sys.stderr)
        return EXIT_GATE_FAIL

    print("\n==> [2/5] practice/ 실습 패키지 및 개별 스크립트 원자적 생성 (generate --all)...")
    generate_args = argparse.Namespace(book=None, all=True, force=False, no_doctree=getattr(args, "no_doctree", False))
    if cmd_generate(layout, generate_args) != 0:
        return EXIT_GATE_FAIL

    print("\n==> [3/5] 프론트매터(@file/@path/@book) 정규화 (frontmatter)...")
    cmd_frontmatter(layout, args)

    print("\n==> [4/5] 외부/표준 라이브러리 색인 갱신 (extlibs)...")
    cmd_extlibs(layout, args)

    print("\n==> [5/5] practice/ 전수 무결성 감사 (audit)...")
    audit_args = argparse.Namespace(book=None, run_tests=not getattr(args, "no_tests", False), report=True)
    if cmd_audit(layout, audit_args) != 0:
        return EXIT_GATE_FAIL

    print("\n" + locate_mod.tree(layout))
    return EXIT_OK


def cmd_ocr(layout: Layout, args: argparse.Namespace) -> int:
    book_rel, _pdf_path = ingest.resolve_book_pdf(layout, args.book)
    print(f"🔍 OCR: {book_rel}")
    out_dir = ingest.ocr_book(layout, str(book_rel), start=args.start, end=args.end, mode="ocr", force=args.force)
    ocr_files = [
        p for p in out_dir.iterdir() if ingest._NEW_OCR_TXT_RE.match(p.name) or ingest._LEGACY_OCR_TXT_RE.match(p.name)
    ]
    print(f"✨ {len(ocr_files)}개 페이지 OCR 텍스트(.ocr.txt) 추출 완료: {layout.rel(out_dir)}/")
    return 0


def cmd_vlm(layout: Layout, args: argparse.Namespace) -> int:
    from handcrafted.vlm_pipeline import transcribe_book_pages

    return transcribe_book_pages(
        layout,
        args.book,
        start=args.start,
        end=args.end,
        method=args.method,
        provider=args.provider,
        model=args.model,
        no_self_correct=getattr(args, "no_self_correct", False),
        force=args.force,
    )


def cmd_parse(layout: Layout, args: argparse.Namespace) -> int:
    from handcrafted.structurer import build_content_data_from_pages

    files_written, total_items = build_content_data_from_pages(
        layout,
        args.book,
        start=args.start or 1,
        end=args.end or 0,
        generate_practice=args.generate,
        force=args.force,
    )
    print(f"✨ 장·절·문단 파싱 완료: 모듈 {files_written}개 갱신 · 문단 실습 항목 총 {total_items}개 생성")
    if args.generate:
        print(f"✨ 학습자 실습 패키지(practice/{args.book}/.../README.md, main.py, test_main.py) 생성 완료")
    return 0


def cmd_sample(layout: Layout, args: argparse.Namespace) -> int:
    # 구형 단일패스 실험(sample_cli / exp_round0* / exp_rounds)은 `.legacy`로 비활성화되었고,
    # `hc sample`은 신규 2단 분리(.ocr.txt -> .vlm.txt -> .md) 대응표본 실험기만 호출한다.
    from handcrafted import exp_two_stage

    argv = list(args.sample_args)
    if argv and argv[0] == "--":
        argv = argv[1:]
    if not argv:
        argv = ["--help"]
    elif "--root" not in argv:
        argv = ["--root", str(layout.root), *argv]
    return exp_two_stage.main(argv)


def cmd_doc(layout: Layout, args: argparse.Namespace) -> int:
    if args.list:
        results = docs.list_topics(args.list)
        print(f"🔍 '{args.list}' 관련 토픽 {len(results)}개:")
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


def cmd_extlibs(layout: Layout, _args: argparse.Namespace) -> int:
    path, refs = extlibs.write_index(layout)
    counts = {kind: sum(1 for ref in refs.values() if ref.kind == kind) for kind in extlibs.KINDS}
    print(f"📚 {layout.rel(path)} 생성: " + " · ".join(f"{kind} {count}개" for kind, count in counts.items()))
    return 0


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
    hc vlm <도서명> [--start N --end M] --method B --model gemini-2.5-pro
    hc parse <도서명> [--start N --end M] [--generate] [--force]
    ./scripts/ocr.py status | search | export | toc

 11. 2단 분리 VLM 대응표본 실험 (상세 문서: sample/FINAL_EXPERIMENT_REPORT.md):
    hc sample run   --rounds flash_round1 [flash_round2 ...] [--workers 6] [--force]
    hc sample score --rounds flash_round1 ... flash_round5 [--write-report]
    (구형 단일패스 실험 run-all / copyrisk / round 명령은 *.py.legacy 로 비활성화됨)
======================================================================"""


def cmd_help(_layout: Layout, _args: argparse.Namespace) -> int:
    print(HELP_CHEATSHEET)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hc",
        description="handcrafted-python 실습 파이프라인",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--root", type=Path, default=None, help="프로젝트 루트 (기본: scripts/ 상위)")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("books", help="도서 목록과 contents/content_data/practice 대응 현황").set_defaults(
        func=cmd_books
    )

    new_parser = subparsers.add_parser("new", help="새 도서 및 예제 템플릿 생성")
    new_parser.add_argument("book", help="도서 경로 (contents/ 아래 디렉토리명 또는 PDF 경로)")
    new_parser.add_argument("page", type=int, nargs="?", default=None, help="예제 시작 페이지")
    new_parser.add_argument("line", type=int, nargs="?", default=None, help="예제 시작 줄")
    new_parser.add_argument("--title", default=None)
    new_parser.add_argument("--num", default="01", help="예제 번호 (기본: 01)")
    new_parser.add_argument("--section-dir", default="01_기초", help="장 디렉토리 이름 (기본: 01_기초)")
    new_parser.add_argument("--section-title", default="1장. 기초 실습", help="장 제목")
    new_parser.add_argument("--author", default="")
    new_parser.add_argument("--publisher", default="")
    new_parser.add_argument("--track", default="")
    new_parser.set_defaults(func=cmd_new)

    validate_parser = subparsers.add_parser("validate", help="content_data ITEMS 스키마 검증")
    validate_parser.add_argument("book", nargs="?")
    validate_parser.add_argument("--run", action="store_true", help="목표 코드를 실행해 예상 실행 결과와 대조")
    validate_parser.set_defaults(func=cmd_validate)

    generate_parser = subparsers.add_parser("generate", help="practice/ 실습 패키지 생성")
    generate_parser.add_argument("book", nargs="?")
    generate_parser.add_argument("--all", action="store_true")
    generate_parser.add_argument(
        "--force", action="store_true", help="기존 main.py/test_main.py도 스켈레톤으로 덮어쓰기"
    )
    generate_parser.add_argument("--no-doctree", action="store_true", help="생성 후 doctree practice 보강을 건너뜁니다")
    generate_parser.set_defaults(func=cmd_generate)

    run_parser = subparsers.add_parser("run", help="main.py 실행")
    run_parser.add_argument("target")
    run_parser.add_argument("args", nargs=argparse.REMAINDER)
    run_parser.set_defaults(func=lambda layout, args: runner.run(layout, args.target, args.args))

    test_parser = subparsers.add_parser("test", help="pytest 실행")
    test_parser.add_argument("target")
    test_parser.set_defaults(func=lambda layout, args: runner.test(layout, args.target))

    reset_parser = subparsers.add_parser("reset", help="실습 과제를 .skeleton/ 초기 상태로 복원")
    reset_parser.add_argument("target")
    reset_parser.set_defaults(func=lambda layout, args: runner.reset(layout, args.target))

    locate_parser = subparsers.add_parser("locate", help="실습 위치 색인·검색·목차")
    locate_parser.add_argument("target", nargs="?")
    locate_parser.add_argument("--tree", nargs="?", const="ALL", default=None)
    locate_parser.add_argument("--json", action="store_true")
    locate_parser.set_defaults(func=cmd_locate)

    audit_parser = subparsers.add_parser("audit", help="practice/ 전수 감사")
    audit_parser.add_argument("book", nargs="?")
    audit_parser.add_argument("--run-tests", action="store_true", help="모든 테스트 실행")
    audit_parser.add_argument("--report", action="store_true", help="audit_report.txt 저장")
    audit_parser.set_defaults(func=cmd_audit)

    subparsers.add_parser("frontmatter", help="practice/ 프론트매터 정규화").set_defaults(func=cmd_frontmatter)

    sync_parser = subparsers.add_parser(
        "sync", help="전체 파이프라인 원자적·멱등 동기화 (validate→generate→frontmatter→extlibs→audit)"
    )
    sync_parser.add_argument("--no-run", action="store_true", help="validate 단계에서 참조코드 실행 생략")
    sync_parser.add_argument("--no-tests", action="store_true", help="audit 단계에서 pytest 실행 생략")
    sync_parser.add_argument("--no-doctree", action="store_true", help="doctree practice 보강 생략")
    sync_parser.set_defaults(func=cmd_sync)

    ocr_parser = subparsers.add_parser("ocr", help="PDF 페이지 Vision OCR (macOS)")
    ocr_parser.add_argument("book", help="도서 경로 (contents/ 아래 디렉토리명 또는 PDF 경로)")
    ocr_parser.add_argument("--start", type=int, default=None)
    ocr_parser.add_argument("--end", type=int, default=None)
    ocr_parser.add_argument("--force", action="store_true")
    ocr_parser.set_defaults(func=cmd_ocr)

    vlm_parser = subparsers.add_parser(
        "vlm", help="2단 분리 VLM 전처리(page_NNNN.vlm.txt, Gate 1) -> 구조화(page_NNNN.md, Gate 2 + Lexical Diff)"
    )
    vlm_parser.add_argument("book", help="도서명 또는 PDF 경로")
    vlm_parser.add_argument("--start", type=int, default=None)
    vlm_parser.add_argument("--end", type=int, default=None)
    vlm_parser.add_argument("--method", choices=["A", "B", "only", "none"], default="A")
    vlm_parser.add_argument("--provider", choices=["gemini", "vllm"], default="gemini")
    vlm_parser.add_argument("--model", default="gemini-3.8-flash")
    vlm_parser.add_argument("--no-self-correct", action="store_true")
    vlm_parser.add_argument("--force", action="store_true")
    vlm_parser.set_defaults(func=cmd_vlm)

    parse_parser = subparsers.add_parser(
        "parse",
        help="전사된 페이지(.md/.vlm.txt/.ocr.txt)를 장·절·문단 단위로 파싱해 content_data/*.txt IR 생성",
    )
    parse_parser.add_argument("book", help="도서명 또는 PDF 경로")
    parse_parser.add_argument("--start", type=int, default=1)
    parse_parser.add_argument("--end", type=int, default=0)
    parse_parser.add_argument(
        "--generate", action="store_true", help="중간 결과물 생성 직후 practice/ README.md 및 main.py까지 즉시 생성"
    )
    parse_parser.add_argument("--force", action="store_true")
    parse_parser.set_defaults(func=cmd_parse)

    sample_parser = subparsers.add_parser(
        "sample", help="2단 분리(.ocr.txt → .vlm.txt → .md) 대응표본 실험 및 채점 (run, score)"
    )
    sample_parser.add_argument(
        "sample_args", nargs=argparse.REMAINDER, help="exp_two_stage 하위 명령어(run | score) 및 인자"
    )
    sample_parser.set_defaults(func=cmd_sample)

    doc_parser = subparsers.add_parser("doc", help="오프라인 파이썬 문서 (pydoc)")
    doc_parser.add_argument("name", nargs="?")
    doc_parser.add_argument("--list", metavar="키워드", default=None)
    doc_parser.set_defaults(func=cmd_doc)

    subparsers.add_parser("extlibs", help="import 모듈 소스 위치 색인").set_defaults(func=cmd_extlibs)

    snippets_parser = subparsers.add_parser("snippets", help="핵심 코드 스니펫 검색·검증·추출 (doctree snippet 연동)")
    snippets_parser.add_argument("snippet_args", nargs=argparse.REMAINDER)
    snippets_parser.set_defaults(func=lambda layout, args: doctree_bridge.run_snippets(layout.root, args.snippet_args))

    subparsers.add_parser("help", help="빠른 명령어 가이드 치트시트 출력").set_defaults(func=cmd_help)
    return parser


def main(argv: list[str] | None = None) -> int:
    from handcrafted.atomic import EXIT_INTERRUPTED, EXIT_PRECONDITION

    raw_argv = list(sys.argv[1:] if argv is None else argv)
    root_args: list[str] = []
    remaining_args: list[str] = []
    idx = 0
    while idx < len(raw_argv):
        if raw_argv[idx] == "--root" and idx + 1 < len(raw_argv):
            root_args = raw_argv[idx : idx + 2]
            idx += 2
        elif raw_argv[idx].startswith("--root="):
            root_args = [raw_argv[idx]]
            idx += 1
        else:
            remaining_args.append(raw_argv[idx])
            idx += 1

    if remaining_args and remaining_args[0] == "sample":
        from handcrafted import exp_two_stage

        return exp_two_stage.main([*root_args, *(remaining_args[1:] or ["--help"])])

    if remaining_args and remaining_args[0] == "snippets":
        root_dir = (
            Path(root_args[1]) if len(root_args) == 2 else (Path(root_args[0].split("=", 1)[1]) if root_args else None)
        )
        layout = Layout.resolve(root_dir)
        return doctree_bridge.run_snippets(layout.root, remaining_args[1:])

    args = build_parser().parse_args([*root_args, *remaining_args])
    layout = Layout.resolve(args.root)
    try:
        return int(args.func(layout, args) or 0)
    except KeyboardInterrupt:
        print("\n[!] 사용자 중단(SIGINT) 감지: 안전하게 종료합니다.", file=sys.stderr)
        return EXIT_INTERRUPTED
    except (LookupError, ValueError, FileNotFoundError, ContentDataError) as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return EXIT_PRECONDITION
