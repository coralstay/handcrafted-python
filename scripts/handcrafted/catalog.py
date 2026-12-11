"""도서 카탈로그: contents/ · content_data/ · practice/ 를 같은 도서 경로로 묶는다.

도서 경로(rel)는 contents/ 아래 도서 디렉토리 경로이며, 기본값은 PDF 파일명(확장자 제외)이다.
    contents/<rel>/*.pdf  ↔  content_data/<rel>/*.txt  ↔  practice/<rel>/
도서 메타데이터는 content_data/<rel>/__init__.py 의 BOOK 딕셔너리에서 읽고,
없으면 디렉토리 이름의 하이픈을 공백으로 바꿔 제목으로 쓴다.
"""

from __future__ import annotations

import subprocess
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from handcrafted.loader import (
    ContentDataError,
    data_modules,
    load_module,
    load_raw_items,
)
from handcrafted.paths import Layout
from handcrafted.schema import (
    ValidationIssue,
    ValidationReport,
    check_duplicates,
    source_label,
    validate_items,
)

_SKIP_DIRS = {"__pycache__", "assets"}


@dataclass(frozen=True)
class Book:
    """도서 하나의 경로·메타데이터 및 실행 환경 정보."""

    rel: PurePosixPath
    title: str
    author: str
    publisher: str
    data_dir: Path
    practice_dir: Path
    contents_dir: Path
    track: str = ""
    requires: tuple[str, ...] = field(default_factory=tuple)
    extras: tuple[str, ...] = field(default_factory=tuple)
    python_version: str = ""

    @property
    def citation(self) -> str:
        """프론트매터 @book 값: 《제목》(저자 저, 출판사)."""
        extra_info = ", ".join(part for part in (f"{self.author} 저" if self.author else "", self.publisher) if part)
        return f"《{self.title}》" + (f"({extra_info})" if extra_info else "")

    @property
    def pdfs(self) -> list[Path]:
        return sorted(self.contents_dir.glob("*.pdf")) if self.contents_dir.is_dir() else []

    def check_environment(self, layout: Layout) -> list[str]:
        """도서가 요구하는 패키지들이 현재 인터프리터에 설치되어 있는지 검사한다.

        누락된 패키지 이름 목록을 반환한다.
        """
        if not self.requires:
            return []
        python_exe = layout.find_python(self.rel.name)
        missing: list[str] = []
        for package_spec in self.requires:
            package_name = package_spec.split(">=")[0].split("==")[0].split("<")[0].strip()
            # 간단 import 확인
            command = [str(python_exe), "-c", f"import {package_name}"]
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode != 0:
                missing.append(package_spec)
        return missing

    def load(self) -> ValidationReport:
        """데이터 모듈을 모두 읽어 검증·정규화한 결과를 반환한다."""
        report = ValidationReport()
        for module_path in data_modules(self.data_dir):
            label = source_label(self.data_dir, module_path)
            try:
                raw_items = load_raw_items(module_path)
            except ContentDataError as error:
                report.issues.append(ValidationIssue(label, 0, "-", "import", str(error)))
                continue
            for index, raw_item in enumerate(raw_items, 1):
                self._resolve_source_files(raw_item, label, index, report)
            validate_items(raw_items, label, report)
        check_duplicates(report)
        return report

    def _resolve_source_files(self, raw: object, label: str, index: int, report: ValidationReport) -> None:
        """source_files가 있고 target_code가 없으면 contents/<도서>/ 의 동봉 소스를 읽어 target_code로 채운다."""
        if not isinstance(raw, dict) or raw.get("target_code") or not isinstance(raw.get("source_files"), list):
            return
        base_dir = self.contents_dir.resolve()
        chunks: list[str] = []
        for rel_source in raw["source_files"]:
            try:
                source_path = (base_dir / str(rel_source)).resolve()
            except (ValueError, OSError):
                title = str(raw.get("title") or f"#{index}")
                report.issues.append(
                    ValidationIssue(
                        label, index, title, "source_files", f"유효하지 않은 소스 경로입니다: {rel_source!r}"
                    )
                )
                return
            if not source_path.is_relative_to(base_dir) or not source_path.is_file():
                title = str(raw.get("title") or f"#{index}")
                report.issues.append(
                    ValidationIssue(
                        label, index, title, "source_files", f"contents/{self.rel}/{rel_source} 파일이 없습니다"
                    )
                )
                return
            source_text = source_path.read_text(encoding="utf-8", errors="replace").rstrip("\n")
            chunks.append(source_text if len(raw["source_files"]) == 1 else f"# --- {rel_source} ---\n{source_text}")
        raw["target_code"] = "\n\n".join(chunks) + "\n"


def _read_meta(data_dir: Path) -> dict[str, object]:
    init_file = data_dir / "__init__.py"
    if not init_file.is_file():
        return {}
    meta = getattr(load_module(init_file), "BOOK", None)
    if meta is None:
        return {}
    if not isinstance(meta, dict):
        raise ContentDataError(f"{init_file}: BOOK은 dict여야 합니다")
    return dict(meta)


def make_book(layout: Layout, rel: PurePosixPath) -> Book:
    data_dir = layout.content_data.joinpath(*rel.parts)
    meta = _read_meta(data_dir)

    raw_requires = meta.get("requires") or ()
    requires = tuple(raw_requires) if isinstance(raw_requires, (list, tuple)) else (str(raw_requires),)

    raw_extras = meta.get("extras") or ()
    extras = tuple(raw_extras) if isinstance(raw_extras, (list, tuple)) else (str(raw_extras),)

    return Book(
        rel=rel,
        title=str(meta.get("title") or rel.name.replace("-", " ")),
        author=str(meta.get("author") or ""),
        publisher=str(meta.get("publisher") or ""),
        data_dir=data_dir,
        practice_dir=layout.practice.joinpath(*rel.parts),
        contents_dir=layout.contents.joinpath(*rel.parts),
        track=str(meta.get("track") or ""),
        requires=requires,
        extras=extras,
        python_version=str(meta.get("python") or meta.get("python_version") or ""),
    )


def discover_books(layout: Layout) -> list[Book]:
    """content_data/ 아래에서 데이터 파일(*.txt/*.py)이나 __init__.py를 가진 도서 디렉토리를 모두 찾는다."""
    if not layout.content_data.is_dir():
        return []
    books: list[Book] = []
    for directory in sorted(dir_path for dir_path in layout.content_data.rglob("*") if dir_path.is_dir()):
        rel_parts = directory.relative_to(layout.content_data).parts
        if any(part.startswith(".") or part in _SKIP_DIRS for part in rel_parts):
            continue
        # data module이 있거나 __init__.py에 BOOK 정의가 있는 경우
        if data_modules(directory) or (directory / "__init__.py").is_file():
            nfc_parts = tuple(unicodedata.normalize("NFC", part) for part in rel_parts)
            books.append(make_book(layout, PurePosixPath(*nfc_parts)))
    return books


def find_book(layout: Layout, query: str) -> Book:
    """도서 경로(rel)·디렉토리 이름·제목 일부로 도서 하나를 찾는다."""
    books = discover_books(layout)
    normalized_query = unicodedata.normalize("NFC", query.strip().strip("/"))
    for prefix in ("content_data/", "practice/", "contents/"):
        normalized_query = normalized_query.removeprefix(prefix)
    exact_matches = [book for book in books if str(book.rel) == normalized_query or book.rel.name == normalized_query]
    if len(exact_matches) == 1:
        return exact_matches[0]
    partial_matches = exact_matches or [
        book
        for book in books
        if normalized_query.lower() in str(book.rel).lower()
        or normalized_query.lower() in unicodedata.normalize("NFC", book.title).lower()
    ]
    if len(partial_matches) == 1:
        return partial_matches[0]
    if not partial_matches:
        raise LookupError(f"도서를 찾을 수 없습니다: {query} (scripts/help.py 로 사용법 확인)")
    raise LookupError(
        f"'{query}'와 일치하는 도서가 여러 권입니다: {', '.join(str(book.rel) for book in partial_matches)}"
    )


def book_for_practice_path(layout: Layout, path: Path) -> tuple[Book, tuple[str, ...]] | None:
    """practice/ 아래 경로가 속한 도서와, 도서 경로 뒤의 나머지 경로 조각을 반환한다."""
    try:
        raw_parts = path.resolve().relative_to(layout.practice.resolve()).parts
    except ValueError:
        return None
    parts = tuple(unicodedata.normalize("NFC", part) for part in raw_parts)
    best_book: Book | None = None
    for book in discover_books(layout):
        rel_depth = len(book.rel.parts)
        if parts[:rel_depth] == book.rel.parts and (best_book is None or rel_depth > len(best_book.rel.parts)):
            best_book = book
    if best_book is None:
        return None
    return best_book, parts[len(best_book.rel.parts) :]


def loose_pdfs(layout: Layout) -> list[Path]:
    """도서 디렉토리 없이 contents/ 바로 아래에 놓인 PDF (규칙 위반 안내용)."""
    return sorted(layout.contents.glob("*.pdf")) if layout.contents.is_dir() else []


def contents_book_dirs(layout: Layout) -> list[PurePosixPath]:
    """PDF를 담고 있는 contents/ 하위 도서 디렉토리 경로 목록."""
    if not layout.contents.is_dir():
        return []
    book_dirs = {pdf.parent for pdf in layout.contents.rglob("*.pdf") if pdf.parent != layout.contents}
    return sorted(
        PurePosixPath(*(unicodedata.normalize("NFC", part) for part in book_dir.relative_to(layout.contents).parts))
        for book_dir in book_dirs
    )
