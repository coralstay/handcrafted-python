# ---
# title: handcrafted.generator
# description: practice/ 실습 패키지·목차·개별 스크립트 원자적 생성기(워크스페이스 락·원자적 권한·중첩 도서·페이지 범위 파싱)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 generator.py는 (1) atomic_write와 별도 chmod 사이 비원자 권한 창과 generate/reset 동시 경합(EC-09),
#   (2) 동일 section_dir에 상이한 section_title 존재 시 장 README.md 이중 덮어쓰기(EC-20),
#   (3) 'p.38-40'을 3840으로 오파싱·중첩 도서 경로 손실·읽기전용 cases/ 정리 크래시(EC-31),
#   (4) book._resolve_source_files 프라이빗 교차 접근이 존재했다.
#   참고: 마틴 클레프만 『데이터 중심 어플리케이션 설계』 §7(원자성·직렬화),
#   마틴 파울러 『리팩터링 2판』(함수 추출·캡슐화), 스티브 맥코넬 『Code Complete 2』 §8.
# [동작] workspace_lock 하에서 항목별 README/작업파일/cases/extra_files와 장·도서 목차를 fchmod 포함 원자 기록한다.
# [확인] scripts/tests/test_handcrafted.py, test_reliability_pbt.py, test_advanced_quality.py(상태머신·동시성·장애주입)로 검증한다.
# [한계] 기존 학습자 작업 파일(main.py/test_main.py)은 force=True가 아니면 보존한다.

"""content_data ITEMS → practice/ 실습 패키지 원자적 생성기."""

from __future__ import annotations

import re
import stat
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from handcrafted.atomic import atomic_write_text, workspace_lock
from handcrafted.catalog import Book, make_book
from handcrafted.domain.text_norm import casefold_nfc
from handcrafted.loader import load_raw_items
from handcrafted.paths import Layout
from handcrafted.render import (
    CASES_DIR,
    render_book_index,
    render_main_stub,
    render_readme,
    render_section_index,
    render_test_forwarder,
    render_test_stub,
)
from handcrafted.schema import Item, ValidationReport, validate_items

READ_ONLY = 0o444
WRITABLE = 0o644
EXECUTABLE = 0o755
SKELETON_DIR = ".skeleton"
WORK_FILES = ("main.py", "test_main.py", "test.py")
PRACTICE_LOCK_NAME = ".hc_practice.lock"

_CASE_FILE_RE = re.compile(r"^(?P<num>\d{2,})\.(?:in|out)$")
_FIRST_INT_RE = re.compile(r"\d+")


@dataclass
class GenerateStats:
    items: int = 0
    written: list[str] = field(default_factory=list)
    created_work: int = 0
    kept_work: int = 0

    def summary(self) -> str:
        return (
            f"항목 {self.items}개 · 갱신 파일 {len(self.written)}개 · "
            f"작업 파일 생성 {self.created_work}개 · 보존 {self.kept_work}개"
        )


def write_file(path: Path, text: str, mode: int, stats: GenerateStats, root: Path) -> None:
    """내용이 바뀐 경우에만 배타 임시 파일 + fsync + fchmod + os.replace로 원자 기록한다 (EC-09)."""  # ---- 1
    changed = atomic_write_text(path, text, mode=mode, refuse_symlink=True)
    if not changed:
        return
    try:
        stats.written.append(path.relative_to(root).as_posix())
    except ValueError:
        stats.written.append(str(path))


def render_item_generator_script(book_name: str, page: int, line: int) -> str:
    """scripts/<도서명>/<도서명>_<PPP>_<LL>.py 에 들어갈 단독 실행 스크립트 코드."""
    target_filename = f"{book_name}_{page:03d}_{line:02d}.py"
    return f"""#!/usr/bin/env python3
\"\"\"{book_name} p.{page} L{line} 예제 생성 및 검증 스크립트.
Target: {target_filename}
\"\"\"

import sys
from pathlib import Path

# scripts/ 디렉토리를 sys.path에 추가
SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from handcrafted.generator import generate_for_item_file  # noqa: E402

if __name__ == "__main__":
    generate_for_item_file(Path(__file__))
"""


def _group_by_section(items: list[Item]) -> OrderedDict[tuple[str, str], list[Item]]:
    """동일 section_dir(NFC·casefold 기준) 항목을 단일 장 목차로 통합한다 (EC-20)."""  # ---- 2
    by_folded_dir: OrderedDict[str, tuple[str, str, list[Item]]] = OrderedDict()
    for item in sorted(items, key=lambda entry: (entry.section_dir, entry.num)):
        folded_dir = casefold_nfc(item.section_dir)
        if folded_dir not in by_folded_dir:
            by_folded_dir[folded_dir] = (item.section_dir, item.section_title, [])
        by_folded_dir[folded_dir][2].append(item)
    return OrderedDict(((sec_dir, sec_title), sec_items) for sec_dir, sec_title, sec_items in by_folded_dir.values())


def _write_work_file(path: Path, text: str, *, force: bool, stats: GenerateStats, root: Path) -> None:
    if path.exists() and not force:
        stats.kept_work += 1
        return
    write_file(path, text, WRITABLE, stats, root)
    stats.created_work += 1


def _sync_cases_dir(item_path: Path, item: Item, stats: GenerateStats, root: Path) -> None:
    """예제 입출력 파일을 생성하고 축소된 잔여 케이스 파일을 안전하게 정리한다 (EC-31)."""
    for case_num, (stdin_text, stdout_text) in enumerate(item.cases, 1):
        for suffix, case_text in ((".in", stdin_text), (".out", stdout_text)):
            content = case_text if case_text.endswith("\n") or not case_text else case_text + "\n"
            write_file(item_path / CASES_DIR / f"{case_num:02d}{suffix}", content, READ_ONLY, stats, root)

    cases_dir = item_path / CASES_DIR
    if not cases_dir.is_dir():
        return
    for existing_case in sorted(cases_dir.iterdir()):
        case_match = _CASE_FILE_RE.match(existing_case.name)
        if not case_match or int(case_match.group("num")) <= len(item.cases):
            continue
        try:
            existing_case.chmod(WRITABLE)
            existing_case.unlink(missing_ok=True)
        except PermissionError as exc:
            raise PermissionError(
                f"cases/ 디렉터리 쓰기 권한이 부족해 잔여 케이스를 정리할 수 없습니다: {cases_dir}"
            ) from exc
    if not item.cases and not any(cases_dir.iterdir()):
        cases_dir.rmdir()


def generate_item(book: Book, item: Item, *, force: bool, stats: GenerateStats, root: Path) -> Path:
    """단일 실습 항목 디렉터리와 README/작업파일/cases/extra_files를 생성한다."""
    item_path = book.practice_dir / item.section_dir / item.item_dir
    base_rel = PurePosixPath(*book.rel.parts, item.section_dir, item.item_dir)

    write_file(item_path / "README.md", render_readme(book, item, base_rel / "README.md"), READ_ONLY, stats, root)
    _write_work_file(
        item_path / "main.py", render_main_stub(book, item, base_rel / "main.py"), force=force, stats=stats, root=root
    )
    _write_work_file(
        item_path / "test_main.py",
        render_test_stub(book, item, base_rel / "test_main.py"),
        force=force,
        stats=stats,
        root=root,
    )
    _write_work_file(
        item_path / "test.py",
        render_test_forwarder(book, base_rel / "test.py"),
        force=force,
        stats=stats,
        root=root,
    )
    _sync_cases_dir(item_path, item, stats, root)

    for extra_filename, extra_content in item.extra_files:
        write_file(item_path / SKELETON_DIR / extra_filename, extra_content, READ_ONLY, stats, root)
        _write_work_file(item_path / extra_filename, extra_content, force=force, stats=stats, root=root)

    stats.items += 1
    return item_path


def _parse_first_int(raw_text: str) -> int:
    """'p.38-40' 같은 범위 표기에서 첫 번째 숫자(38)만 추출한다 (EC-31)."""  # ---- 3
    match = _FIRST_INT_RE.search(raw_text)
    return int(match.group(0)) if match else 0


def sync_item_script(layout: Layout, book_name: str, item: Item, stats: GenerateStats) -> Path | None:
    """content_data 항목에 대응하는 scripts/<도서명>/<도서명>_<PPP>_<LL>.py 를 동기화한다."""
    page_num = _parse_first_int(item.page) if item.page else 0
    line_num = _parse_first_int(item.line) if item.line else 0
    if page_num <= 0:
        return None
    script_file = layout.item_script_path(book_name, page_num, line_num)
    script_code = render_item_generator_script(book_name, page_num, line_num)
    write_file(script_file, script_code, EXECUTABLE, stats, layout.root)
    return script_file


def _write_book_indexes(book: Book, items: list[Item], stats: GenerateStats, root: Path) -> None:
    sections: list[tuple[str, str, int]] = []
    for (section_dir, section_title), section_items in _group_by_section(items).items():
        index_path = book.practice_dir / section_dir / "README.md"
        section_rel = PurePosixPath(*book.rel.parts, section_dir, "README.md")
        write_file(
            index_path,
            render_section_index(section_title, section_items, book=book, practice_rel=section_rel),
            WRITABLE,
            stats,
            root,
        )
        sections.append((section_dir, section_title, len(section_items)))
    if sections:
        write_file(book.practice_dir / "README.md", render_book_index(book, sections), WRITABLE, stats, root)


def generate_book(book: Book, items: list[Item], *, root: Path, force: bool = False) -> GenerateStats:
    """도서 하나의 모든 항목과 장·도서 목차 README, 그리고 개별 scripts를 직렬화 잠금 하에 원자 생성한다."""
    stats = GenerateStats()
    layout = Layout.resolve(root)
    with workspace_lock(layout.practice / PRACTICE_LOCK_NAME):
        for (_section_dir, _section_title), section_items in _group_by_section(items).items():
            for item in section_items:
                generate_item(book, item, force=force, stats=stats, root=root)
                sync_item_script(layout, book.rel.name, item, stats)
        _write_book_indexes(book, items, stats, root)
    return stats


def _resolve_book_rel_from_item_file(layout: Layout, target_path: Path) -> PurePosixPath:
    """다단계 중첩 도서 경로(scripts/ml/book/... 또는 content_data/ml/book/...)를 온전히 보존한다 (EC-31)."""
    for base_dir in (layout.scripts.resolve(), layout.content_data.resolve()):
        if target_path.is_relative_to(base_dir):
            rel_parent = target_path.relative_to(base_dir).parent
            if rel_parent.parts:
                return PurePosixPath(*rel_parent.parts)
    return PurePosixPath(target_path.parent.name)


def generate_for_item_file(
    script_or_data_path: Path,
    force: bool = False,
    root: Path | None = None,
) -> GenerateStats:
    """개별 스크립트(scripts/<도서>/...) 또는 데이터(content_data/<도서>/...) 실행 시 해당 항목을 생성한다."""
    layout = Layout.resolve(root)
    target_path = script_or_data_path.resolve()
    book_rel = _resolve_book_rel_from_item_file(layout, target_path)
    filename = target_path.name
    data_dir = layout.content_data.joinpath(*book_rel.parts)

    txt_candidate = data_dir / Path(filename).with_suffix(".txt")
    py_candidate = data_dir / Path(filename).with_suffix(".py")
    data_file = (
        txt_candidate
        if txt_candidate.is_file()
        else (py_candidate if py_candidate.is_file() else data_dir / filename)
    )
    if not data_file.is_file():
        raise FileNotFoundError(f"대응하는 content_data 파일이 없습니다: {data_file}")

    book = make_book(layout, book_rel)
    raw_items = load_raw_items(data_file)
    report = ValidationReport()
    label = f"{book_rel.as_posix()}/{data_file.name}"
    for index, raw_item in enumerate(raw_items, 1):
        book.resolve_source_files(raw_item, label, index, report)
    validate_items(raw_items, label, report)
    if not report.ok:
        raise ValueError("데이터 검증 오류:\n" + "\n".join(str(issue) for issue in report.issues))

    stats = GenerateStats()
    with workspace_lock(layout.practice / PRACTICE_LOCK_NAME):
        for item in report.items:
            item_path = generate_item(book, item, force=force, stats=stats, root=layout.root)
            sync_item_script(layout, book_rel.name, item, stats)
            print(f"[*] 생성 완료: {layout.rel(item_path)}")
        full_report = book.load()
        if full_report.ok and full_report.items:
            _write_book_indexes(book, full_report.items, stats, layout.root)

    print(f"[+] {stats.summary()}")
    return stats


def _is_writable_dir(directory: Path) -> bool:
    try:
        return bool(directory.stat().st_mode & stat.S_IWUSR)
    except OSError:
        return False


# ======== 노트 ========
# 1 원자적 파일 생성 및 권한 설정 통합
#   설명: atomic_write_text에 mode를 직접 전달해 fchmod 후 os.replace로 권한 노출 창을 없앤다.
#   관련: scripts/handcrafted/atomic.py, 『데이터 중심 어플리케이션 설계』 Ch.7
#   개념: 원자적 상태 전이
# 2 section_dir 정규화 그룹핑
#   설명: 같은 section_dir에 제목 표기가 섞여도 단일 장 목차 README.md로 묶어 앞 항목 소실을 방지한다.
#   관련: https://www.unicode.org/reports/tr15/, scripts/tests/test_reliability_pbt.py
#   개념: 불변식 보존
# 3 페이지 범위 첫 숫자 추출
#   설명: 'p.38-40'에서 모든 숫자를 이어붙여 3840이 되던 결함을 첫 숫자 매칭(38)으로 교정한다.
#   관련: scripts/tests/test_reliability_pbt.py, 『Code Complete 2』 §8.1
#   개념: 방어적 파싱
