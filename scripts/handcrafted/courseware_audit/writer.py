# ---
# title: handcrafted.courseware_audit.writer
# description: 감사 수정 레코드의 다중 항목 보존 원자 저장기 및 목차 동기화기
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 다중 항목 ITEMS 파일에 단일 레코드만 덮어써 나머지 항목을 유실시키고,
#   기존 학습자의 main.py/test_main.py 풀이를 강제 덮어쓰던 치명적 데이터 유실 버그(EC-03),
#   .py 직렬화 삼중따옴표 독스트링 비이스케이프 보간 코드 인젝션(CWE-94),
#   및 상위 디렉터리 심링크 경계 탈출 임의 파일 덮어쓰기(CWE-59 · CWE-367)를 원천 차단한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.6 (Split Phase / Extract Module),
#   톰 롱 『굳 코드 배드 코드』 §6 (파괴적 덮어쓰기 방지와 원자적 쓰기),
#   마틴 클레프만 『데이터 중심 어플리케이션 설계』 §7,
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(계약에 의한 설계 · 방어적 입력 경계),
#   로버트 C. 마틴 『클린 소프트웨어』 Ch.8 (단일 책임 원칙 SRP),
#   MITRE CWE-59/CWE-94/CWE-367, OWASP ASVS v5.0 V5.2.5/V5.3.2, NIST SP 800-218 SSDF PW.7/PW.8.
# [동작] 경계 루트 기준 전 경로 컴포넌트 심링크·*.bak·O_NOFOLLOW/O_DIRECTORY 검증 후,
#   같은 module_path의 모든 UnitRecord를 repr() 독스트링·AST 검증 기반으로 원자 직렬화하고 practice/ 목차를 안전 동기화한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py(다중 항목 보존·Pass 19·중첩 도서) 통과.
# [한계] 다중 항목 파일에 대해 flush_record_to_disk를 module_records 없이 호출하면 데이터 유실 방지를 위해 ValueError를 발생시킨다.

"""감사 수정 레코드의 다중 항목 보존 원자 저장기 및 목차 동기화기."""

from __future__ import annotations

import ast
import copy
import os
import pprint
import stat
from collections import OrderedDict
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

from handcrafted.atomic import atomic_write_text
from handcrafted.catalog import Book
from handcrafted.courseware_audit.models import (
    CURATED_TRACKS,
    READ_ONLY_MODE,
    WRITABLE_MODE,
    UnitRecord,
)
from handcrafted.domain.values import BookRelPath
from handcrafted.render import (
    render_book_index,
    render_main_stub,
    render_readme,
    render_section_index,
    render_test_forwarder,
    render_test_stub,
)
from handcrafted.schema import Item, ValidationReport, validate_items

_READ_NOFOLLOW_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
_DIR_NOFOLLOW_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)


def _has_bak_part(path: Path) -> bool:
    return any(part.casefold().endswith(".bak") for part in path.parts)


def _book_boundary_root(book_dir: Path, book_rel: PurePosixPath) -> Path:
    depth = len(book_rel.parts)
    if 1 <= depth <= len(book_dir.parents):
        return book_dir.parents[depth - 1]
    return book_dir


def _verify_parent_dir_nofollow(parent_dir: Path) -> None:
    if not parent_dir.exists():
        return
    try:
        dir_fd = os.open(str(parent_dir), _DIR_NOFOLLOW_FLAGS)
    except OSError as exc:
        raise PermissionError(f"심볼릭 링크 또는 비디렉터리 상위 경로를 거부합니다: {parent_dir}") from exc
    os.close(dir_fd)


def _assert_no_symlink_in_chain(path: Path, boundary_root: Path) -> None:
    """경계 루트부터 대상 경로까지 모든 컴포넌트의 심링크·.bak·경계 이탈을 차단한다 (CWE-59/367)."""
    if boundary_root.is_symlink():
        raise PermissionError(f"심볼릭 링크 경계 루트는 허용하지 않습니다: {boundary_root}")
    if _has_bak_part(path):
        raise PermissionError(f"격리된 .bak 경로 접근을 거부합니다: {path}")
    resolved_root = boundary_root.resolve()
    anchor, rel_parts = _resolve_relative_chain(path, boundary_root, resolved_root)
    current = anchor
    for part in rel_parts:
        if part in ("", ".", ".."):
            raise PermissionError(f"허용되지 않는 경로 세그먼트입니다: {path}")
        current = current / part
        if current.is_symlink():
            raise PermissionError(f"심볼릭 링크 경로 또는 상위 심볼릭 링크는 거부합니다: {current}")
    if not path.parent.resolve().is_relative_to(resolved_root):
        raise PermissionError(f"경계 외부 경로는 거부합니다: {path}")
    _verify_parent_dir_nofollow(path.parent)


def _resolve_relative_chain(path: Path, boundary_root: Path, resolved_root: Path) -> tuple[Path, tuple[str, ...]]:
    for anchor in (boundary_root, resolved_root):
        try:
            return anchor, path.relative_to(anchor).parts
        except ValueError:
            continue
    raise PermissionError(f"허용된 경계 외부 경로입니다: {path}")


def _read_text_nofollow(file_path: Path, *, errors: str = "strict") -> str:
    """O_NOFOLLOW 단일 fd로 정규 파일의 UTF-8 텍스트를 안전하게 읽는다."""
    try:
        file_descriptor = os.open(str(file_path), _READ_NOFOLLOW_FLAGS)
    except OSError as exc:
        raise PermissionError(f"심볼릭 링크 또는 읽기 불가 파일입니다: {file_path}") from exc
    with os.fdopen(file_descriptor, "rb") as file_handle:
        if not stat.S_ISREG(os.fstat(file_handle.fileno()).st_mode):
            raise PermissionError(f"정규 파일이 아닙니다: {file_path}")
        return file_handle.read().decode("utf-8", errors=errors)


def _assert_safe_items_module(module_code: str, module_path: Path) -> None:
    """직렬화된 .py 모듈이 오직 독스트링 리터럴과 정적 ITEMS 할당만 포함하는지 AST 검증한다 (CWE-94)."""
    tree = ast.parse(module_code, filename=str(module_path))
    if len(tree.body) != 2:
        raise ValueError(f"안전하지 않은 모듈 AST 구조입니다: {module_path}")
    doc_stmt, assign_stmt = tree.body
    if not (isinstance(doc_stmt, ast.Expr) and isinstance(doc_stmt.value, ast.Constant) and isinstance(doc_stmt.value.value, str)):
        raise ValueError(f"유효한 모듈 독스트링이 아닙니다: {module_path}")
    if not (
        isinstance(assign_stmt, ast.Assign)
        and len(assign_stmt.targets) == 1
        and isinstance(assign_stmt.targets[0], ast.Name)
        and assign_stmt.targets[0].id == "ITEMS"
    ):
        raise ValueError(f"유효한 ITEMS 할당문이 아닙니다: {module_path}")
    if not isinstance(ast.literal_eval(assign_stmt.value), list):
        raise ValueError(f"ITEMS 값이 정적 리스트 리터럴이 아닙니다: {module_path}")


def _extract_items_from_assign(node: ast.Assign) -> list[dict[str, object]] | None:
    for target in node.targets:
        if not isinstance(target, ast.Name):
            continue
        if target.id == "ITEMS":
            value = ast.literal_eval(node.value)
            if isinstance(value, list):
                return value
        if target.id == "ITEM":
            value = ast.literal_eval(node.value)
            if isinstance(value, dict):
                return [value]
    return None


def fast_load_items_dict(module_path: Path, *, boundary_root: Path | None = None) -> list[dict[str, object]]:
    """content_data 모듈(.txt IR 또는 레거시 .py)에서 항목 딕셔너리 목록을 안전하게 로드한다."""
    if boundary_root is not None:
        _assert_no_symlink_in_chain(module_path, boundary_root)
    elif module_path.is_symlink() or module_path.parent.is_symlink() or _has_bak_part(module_path):
        raise PermissionError(f"심볼릭 링크 또는 격리 경로 로드를 거부합니다: {module_path}")
    source_text = _read_text_nofollow(module_path)
    if module_path.suffix.lower() == ".txt":
        from handcrafted.loader import parse_items_txt

        return parse_items_txt(source_text, source_path=module_path)
    tree = ast.parse(source_text, filename=str(module_path))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            found = _extract_items_from_assign(node)
            if found is not None:
                return found
    raise ValueError(f"ITEMS/ITEM 정의를 찾을 수 없습니다: {module_path}")


def write_if_changed(path: Path, content: str, mode: int, *, boundary_root: Path | None = None) -> bool:
    """상위 심링크·경계 이탈을 차단한 뒤 기존 파일과 내용이 다를 때 원자 갱신하고 권한(mode)을 동기화한다."""
    if boundary_root is not None:
        _assert_no_symlink_in_chain(path, boundary_root)
    elif path.is_symlink() or path.parent.is_symlink() or _has_bak_part(path):
        raise PermissionError(f"심볼릭 링크 또는 격리 경로는 덮어쓸 수 없습니다: {path}")
    return atomic_write_text(path, content, mode=mode, refuse_symlink=True)


def record_to_item(record: UnitRecord) -> Item | None:
    """UnitRecord의 원시 딕셔너리를 검증된 Item 도메인 객체로 변환한다."""
    report = ValidationReport()
    raw_copy = copy.deepcopy(record.raw)
    record.book.resolve_source_files(raw_copy, record.module_path.name, 1, report)
    validate_items([raw_copy], record.module_path.name, report)
    return report.items[0] if report.items else None


def is_disk_readme_synced(record: UnitRecord) -> bool:
    """디스크의 practice README.md가 현재 레코드 렌더링 결과와 일치하는지 안전하게 확인한다."""
    item = record_to_item(record)
    if item is None:
        return False
    practice_root = _book_boundary_root(record.book.practice_dir, record.book.rel)
    readme_file = record.book.practice_dir / item.section_dir / item.item_dir / "README.md"
    try:
        _assert_no_symlink_in_chain(readme_file, practice_root)
        disk_text = _read_text_nofollow(readme_file, errors="ignore")
    except (PermissionError, OSError):
        return False
    base_rel = PurePosixPath(*record.book.rel.parts, item.section_dir, item.item_dir)
    expected_readme = render_readme(record.book, item, base_rel / "README.md")
    return disk_text == expected_readme


def _serialize_module_records(module_path: Path, module_records: Sequence[UnitRecord]) -> None:
    """같은 파일 소속 전체 레코드를 심링크·CWE-94 AST 검증 후 하나의 IR(.txt) 또는 .py 파일로 원자 저장한다."""
    if not module_records:
        return
    lead = module_records[0]
    if lead.book_name in CURATED_TRACKS or lead.book.rel.name in CURATED_TRACKS:
        return
    safe_book_name = BookRelPath.parse(lead.book_name).path.as_posix()
    data_root = _book_boundary_root(lead.book.data_dir, lead.book.rel)
    _assert_no_symlink_in_chain(module_path, data_root)
    raw_items = [record.raw for record in module_records]
    if module_path.suffix.lower() == ".txt":
        from handcrafted.loader import format_items_txt

        ir_text = format_items_txt(
            raw_items,
            header_comment=f"《{safe_book_name}》 p.{lead.page_no} L{lead.line_no} 장·절·문단 파싱 중간결과물 (IR)",
        )
        atomic_write_text(module_path, ir_text)
        return
    doc_literal = repr(f"《{safe_book_name}》 p.{lead.page_no} L{lead.line_no} 장·절·문단 파싱 중간 데이터.")
    formatted = pprint.pformat(raw_items, width=100, sort_dicts=False)
    module_code = f"{doc_literal}\n\nITEMS = {formatted}\n"
    _assert_safe_items_module(module_code, module_path)
    atomic_write_text(module_path, module_code)


def sync_practice_files(record: UnitRecord, *, force_work_files: bool = False) -> None:
    """단일 레코드의 practice/ 산출물만 상위 심링크·경계 검증 하에 갱신한다(학습자 작업 파일 보호)."""
    item = record_to_item(record)
    if item is None:
        return
    practice_root = _book_boundary_root(record.book.practice_dir, record.book.rel)
    is_curated = record.book_name in CURATED_TRACKS or record.book.rel.name in CURATED_TRACKS
    item_path = record.book.practice_dir / item.section_dir / item.item_dir
    _assert_no_symlink_in_chain(item_path, practice_root)
    base_rel = PurePosixPath(*record.book.rel.parts, item.section_dir, item.item_dir)

    write_if_changed(
        item_path / "README.md",
        render_readme(record.book, item, base_rel / "README.md"),
        READ_ONLY_MODE,
        boundary_root=practice_root,
    )
    if not is_curated:
        main_code = render_main_stub(record.book, item, base_rel / "main.py")
        test_code = render_test_stub(record.book, item, base_rel / "test_main.py")
        main_file = item_path / "main.py"
        test_file = item_path / "test_main.py"
        if force_work_files or not main_file.exists():
            write_if_changed(main_file, main_code, WRITABLE_MODE, boundary_root=practice_root)
        if force_work_files or not test_file.exists():
            write_if_changed(test_file, test_code, WRITABLE_MODE, boundary_root=practice_root)
        write_if_changed(item_path / ".skeleton" / "main.py", main_code, READ_ONLY_MODE, boundary_root=practice_root)
        write_if_changed(item_path / ".skeleton" / "test_main.py", test_code, READ_ONLY_MODE, boundary_root=practice_root)
        if not (item_path / "test.py").is_file():
            write_if_changed(
                item_path / "test.py",
                render_test_forwarder(record.book, base_rel / "test.py"),
                WRITABLE_MODE,
                boundary_root=practice_root,
            )
    if item.pitfalls:
        pitfalls_md = "# 주의할 점 (Pitfalls)\n\n" + "".join(f"- {pitfall}\n" for pitfall in item.pitfalls)
        write_if_changed(item_path / "PITFALLS.md", pitfalls_md, READ_ONLY_MODE, boundary_root=practice_root)


_sync_practice_files = sync_practice_files


def flush_module_records(
    module_path: Path,
    module_records: Sequence[UnitRecord],
    *,
    dirty_records: Sequence[UnitRecord] | None = None,
    force_work_files: bool = False,
) -> None:
    """모듈 파일 전체 레코드를 무손실 원자 저장하고 변경된 항목의 practice 산출물을 동기화한다."""
    _serialize_module_records(module_path, module_records)
    targets = module_records if dirty_records is None else dirty_records
    for record in targets:
        sync_practice_files(record, force_work_files=force_work_files)


def flush_record_to_disk(
    record: UnitRecord,
    *,
    module_records: Sequence[UnitRecord] | None = None,
    force_work_files: bool = False,
) -> None:
    """단일 레코드 호환 저장 래퍼(다중 항목 파일에서 module_records 생략 시 데이터 유실 방지를 위해 예외 발생)."""
    if module_records is None:
        if record.module_path.is_file() and len(fast_load_items_dict(record.module_path)) > 1:  # ---- 1
            raise ValueError(
                f"다중 항목 모듈 파일({record.module_path})은 module_records 없이 단일 레코드로 덮어쓸 수 없습니다."
            )
        sibling_records: list[UnitRecord] = [record]
    else:
        sibling_records = list(module_records)
        if not sibling_records:
            raise ValueError("module_records는 비어 있을 수 없습니다.")
    flush_module_records(
        record.module_path,
        sibling_records,
        dirty_records=[record],
        force_work_files=force_work_files,
    )


def sync_book_and_section_indexes(books: list[Book], records_by_book: dict[str, list[UnitRecord]]) -> int:
    """각 도서 및 장의 목차 README.md를 최신 제목·절 제목에 맞춰 동기화한다."""
    updated_indexes = 0
    for book in books:
        book_key = BookRelPath.parse(book.rel).path.as_posix()
        practice_root = _book_boundary_root(book.practice_dir, book.rel)
        book_records = records_by_book.get(book_key, [])
        items = [item for record in book_records if (item := record_to_item(record)) is not None]
        grouped: OrderedDict[str, tuple[str, list[Item]]] = OrderedDict()
        for item in sorted(items, key=lambda entry: (entry.section_dir, entry.num)):
            if item.section_dir not in grouped:
                grouped[item.section_dir] = (item.section_title, [])
            grouped[item.section_dir][1].append(item)

        section_summary: list[tuple[str, str, int]] = []
        for section_dir, (section_title, section_items) in grouped.items():
            section_rel = PurePosixPath(*book.rel.parts, section_dir, "README.md")
            section_markdown = render_section_index(section_title, section_items, book=book, practice_rel=section_rel)
            if write_if_changed(
                book.practice_dir / section_dir / "README.md",
                section_markdown,
                WRITABLE_MODE,
                boundary_root=practice_root,
            ):
                updated_indexes += 1
            section_summary.append((section_dir, section_title, len(section_items)))

        book_rel = PurePosixPath(*book.rel.parts, "README.md")
        book_markdown = render_book_index(book, section_summary, practice_rel=book_rel)
        if write_if_changed(book.practice_dir / "README.md", book_markdown, WRITABLE_MODE, boundary_root=practice_root):
            updated_indexes += 1
    return updated_indexes


# ======== 노트 ========
# 1 다중 항목 모듈 절단 방지 불변식
#   설명: 한 파일에 2개 이상 항목이 들어 있는 content_data 모듈을 단일 레코드만으로 덮어쓰면 형제 항목이 영구 유실되므로
#     module_records 전체 목록이 없는 단일 flush 호출을 ValueError로 즉시 차단한다.
#   관련: scripts/tests/test_advanced_quality.py, 『굳 코드 배드 코드』 §6
#   개념: Multi-Record Atomic Flush Invariant
