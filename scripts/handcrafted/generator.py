"""content_data ITEMS → practice/ 실습 패키지 생성기 (handcrafted-cpp generate_*.py 대응).

항목마다 practice/<도서>/<section_dir>/<num>_<slug>/ 아래에 만든다.
    README.md            읽기 전용 가이드 (매번 최신 데이터로 갱신)
    main.py              학습자가 타이핑하는 메인 코드
    test_main.py         pytest 기반 검증 테스트
    test.py              doctree practice --check 및 unittest 호환 브리지
    cases/NN.in·NN.out   예제 입출력 (cases 필드, 읽기 전용, 매번 갱신)
    <extra_files>        추가 작업 파일 + .skeleton/ 원본

또한 각 예제마다 scripts/<도서명>/<도서명>_<PPP>_<LL>.py 개별 생성 스크립트를 동기화하여 유지한다.
"""

from __future__ import annotations

import re
import stat
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from handcrafted.catalog import Book, make_book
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


_CASE_FILE_RE = re.compile(r"^(?P<num>\d{2,})\.(?:in|out)$")


def write_file(path: Path, text: str, mode: int, stats: GenerateStats, root: Path) -> None:
    """내용이 바뀐 경우에만 임시 파일(.tmp) + os.replace 로 원자적 기록하고 권한을 맞춘다."""
    from handcrafted.atomic import atomic_write_text

    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = text.encode("utf-8")
    if path.is_file():
        try:
            if path.read_bytes() == encoded:
                if stat.S_IMODE(path.stat().st_mode) != mode:
                    path.chmod(mode)
                return
        except OSError:
            pass
    atomic_write_text(path, text)
    if stat.S_IMODE(path.stat().st_mode) != mode:
        path.chmod(mode)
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
    grouped: OrderedDict[tuple[str, str], list[Item]] = OrderedDict()
    for item in sorted(items, key=lambda entry: (entry.section_dir, entry.num)):
        grouped.setdefault((item.section_dir, item.section_title), []).append(item)
    return grouped


def _write_work_file(path: Path, text: str, *, force: bool, stats: GenerateStats, root: Path) -> None:
    if path.exists() and not force:
        stats.kept_work += 1
        return
    write_file(path, text, WRITABLE, stats, root)
    stats.created_work += 1


def generate_item(book: Book, item: Item, *, force: bool, stats: GenerateStats, root: Path) -> Path:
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

    for case_num, (stdin_text, stdout_text) in enumerate(item.cases, 1):
        for suffix, case_text in ((".in", stdin_text), (".out", stdout_text)):
            content = case_text if case_text.endswith("\n") or not case_text else case_text + "\n"
            write_file(item_path / CASES_DIR / f"{case_num:02d}{suffix}", content, READ_ONLY, stats, root)
    cases_dir = item_path / CASES_DIR
    if cases_dir.is_dir():
        for existing_case in sorted(cases_dir.iterdir()):
            case_match = _CASE_FILE_RE.match(existing_case.name)
            if case_match and int(case_match.group("num")) > len(item.cases):
                existing_case.chmod(WRITABLE)
                existing_case.unlink(missing_ok=True)

    for extra_filename, extra_content in item.extra_files:
        write_file(item_path / SKELETON_DIR / extra_filename, extra_content, READ_ONLY, stats, root)
        _write_work_file(item_path / extra_filename, extra_content, force=force, stats=stats, root=root)

    stats.items += 1
    return item_path


def sync_item_script(layout: Layout, book_name: str, item: Item, stats: GenerateStats) -> Path | None:
    """content_data의 항목에 대응하는 scripts/<도서명>/<도서명>_<PPP>_<LL>.py 를 동기화한다."""
    page_num = 0
    line_num = 0
    if item.page:
        digits = "".join(char for char in item.page if char.isdigit())
        page_num = int(digits) if digits else 0
    if item.line:
        digits = "".join(char for char in item.line if char.isdigit())
        line_num = int(digits) if digits else 0

    if page_num > 0:
        script_file = layout.item_script_path(book_name, page_num, line_num)
        script_code = render_item_generator_script(book_name, page_num, line_num)
        write_file(script_file, script_code, EXECUTABLE, stats, layout.root)
        return script_file
    return None


def generate_book(book: Book, items: list[Item], *, root: Path, force: bool = False) -> GenerateStats:
    """도서 하나의 모든 항목과 장·도서 목차 README, 그리고 개별 scripts를 생성한다."""
    stats = GenerateStats()
    layout = Layout.resolve(root)
    sections: list[tuple[str, str, int]] = []

    for (section_dir, section_title), section_items in _group_by_section(items).items():
        for item in section_items:
            generate_item(book, item, force=force, stats=stats, root=root)
            sync_item_script(layout, book.rel.name, item, stats)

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
    return stats


def generate_for_item_file(
    script_or_data_path: Path,
    force: bool = False,
    root: Path | None = None,
) -> GenerateStats:
    """개별 스크립트(scripts/<도서>/...) 또는 데이터(content_data/<도서>/...) 파일 실행 시 호출되어 해당 항목을 생성한다."""
    layout = Layout.resolve(root)
    target_path = script_or_data_path.resolve()

    book_name = target_path.parent.name
    filename = target_path.name

    txt_candidate = layout.content_data / book_name / Path(filename).with_suffix(".txt")
    py_candidate = layout.content_data / book_name / Path(filename).with_suffix(".py")
    data_file = (
        txt_candidate
        if txt_candidate.is_file()
        else (py_candidate if py_candidate.is_file() else layout.content_data / book_name / filename)
    )
    if not data_file.is_file():
        raise FileNotFoundError(f"대응하는 content_data 파일이 없습니다: {data_file}")

    book = make_book(layout, PurePosixPath(book_name))
    raw_items = load_raw_items(data_file)
    report = ValidationReport()
    for index, raw_item in enumerate(raw_items, 1):
        book._resolve_source_files(raw_item, f"{book_name}/{data_file.name}", index, report)
    validate_items(raw_items, f"{book_name}/{data_file.name}", report)

    if not report.ok:
        issues_str = "\n".join(str(issue) for issue in report.issues)
        raise ValueError(f"데이터 검증 오류:\n{issues_str}")

    stats = GenerateStats()

    for item in report.items:
        item_path = generate_item(book, item, force=force, stats=stats, root=layout.root)
        sync_item_script(layout, book_name, item, stats)
        print(f"[*] 생성 완료: {layout.rel(item_path)}")

    full_report = book.load()
    if full_report.ok and full_report.items:
        sections = []
        for (section_dir, section_title), section_items in _group_by_section(full_report.items).items():
            index_path = book.practice_dir / section_dir / "README.md"
            section_rel = PurePosixPath(*book.rel.parts, section_dir, "README.md")
            write_file(
                index_path,
                render_section_index(section_title, section_items, book=book, practice_rel=section_rel),
                WRITABLE,
                stats,
                layout.root,
            )
            sections.append((section_dir, section_title, len(section_items)))
        if sections:
            write_file(book.practice_dir / "README.md", render_book_index(book, sections), WRITABLE, stats, layout.root)

    print(f"[+] {stats.summary()}")
    return stats
