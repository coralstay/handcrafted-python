# ---
# title: handcrafted.catalog
# description: 도서 카탈로그 저장소(BookCatalog), 안전한 데이터 기반 패키지 검증(CWE-94 제거) 및 메타데이터 장애 격리(Bulkhead)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 catalog.py는 (1) Book.check_environment에서 `f"import {package_name}"` 문자열 보간으로 임의 코드 실행(EC-01 · CWE-94)과
#   하이픈 패키지(scikit-learn) 오탐이 발생했고, (2) 1권의 __init__.py 오류가 나머지 14권의 모든 CLI 명령을 마비시켰다(EC-14),
#   (3) Book._resolve_source_files 프라이빗 교차 접근과 O(N*B) 반복 탐색이 존재했다(EC-13).
#   참고: 마틴 파울러 『엔터프라이즈 애플리케이션 아키텍처 패턴』(Repository),
#   닐 포드 『소프트웨어 아키텍처 The Hard Parts』(Bulkhead 장애 격리),
#   스티브 맥코넬 『Code Complete 2』 §8(방어적 프로그래밍), CWE-94 (https://cwe.mitre.org/data/definitions/94.html).
# [동작] PackageRequirement로 배포판명을 사전 검증한 뒤 importlib.metadata/find_spec(또는 sys.argv 분리 서브프로세스)으로 검사하고,
#   BookCatalog가 1회 스캔 캐시와 도서별 메타데이터 오류 격리를 제공한다.
# [확인] scripts/tests/test_handcrafted.py, test_reliability_pbt.py, test_advanced_quality.py(보안·장애격리·변이)로 검증한다.
# [한계] 하위 호환을 위해 Book._resolve_source_files 별칭을 유지한다.

"""도서 카탈로그 저장소: contents/ · content_data/ · practice/ 를 동일 도서 경로로 묶는다."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from handcrafted.domain.text_norm import normalize_nfc
from handcrafted.domain.values import PackageRequirement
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
_ENV_PROBE_TIMEOUT_SECONDS = 5
_SAFE_PROBE_SCRIPT = (
    "import importlib.metadata, importlib.util, json, sys\n"
    "missing = []\n"
    "for raw_pair in sys.argv[1:]:\n"
    "    dist_name, mod_name = json.loads(raw_pair)\n"
    "    found = False\n"
    "    try:\n"
    "        importlib.metadata.distribution(dist_name)\n"
    "        found = True\n"
    "    except importlib.metadata.PackageNotFoundError:\n"
    "        try:\n"
    "            found = importlib.util.find_spec(mod_name) is not None\n"
    "        except (ImportError, ValueError, OSError, AttributeError):\n"
    "            found = False\n"
    "    if not found:\n"
    "        missing.append(dist_name)\n"
    "print(json.dumps(missing))\n"
)


def _is_installed_in_current_interpreter(requirement: PackageRequirement) -> bool:
    """현재 인터프리터에서 배포판 또는 최상위 모듈 존재 여부를 코드 실행 없이 검사한다."""  # ---- 1
    try:
        importlib.metadata.distribution(requirement.dist_name)
        return True
    except importlib.metadata.PackageNotFoundError:
        pass
    try:
        return importlib.util.find_spec(requirement.import_name) is not None
    except (ImportError, ValueError, OSError, AttributeError):
        return False


def _probe_missing_in_subprocess(python_executable: Path, requirements: list[PackageRequirement]) -> set[str]:
    """다른 가상환경 인터프리터에 패키지명을 코드 보간 없이 sys.argv 데이터로 전달해 검사한다 (EC-01)."""  # ---- 2
    serialized_pairs = [json.dumps([req.dist_name, req.import_name]) for req in requirements]
    command = [str(python_executable), "-c", _SAFE_PROBE_SCRIPT, *serialized_pairs]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=_ENV_PROBE_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return {req.dist_name for req in requirements}
    if completed.returncode != 0:
        return {req.dist_name for req in requirements}
    try:
        parsed = json.loads(completed.stdout.strip() or "[]")
        return {str(name) for name in parsed} if isinstance(parsed, list) else {req.dist_name for req in requirements}
    except json.JSONDecodeError:
        return {req.dist_name for req in requirements}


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
    meta_error: str = ""

    @property
    def citation(self) -> str:
        """프론트매터 @book 값: 《제목》(저자 저, 출판사)."""
        extra_info = ", ".join(part for part in (f"{self.author} 저" if self.author else "", self.publisher) if part)
        return f"《{self.title}》" + (f"({extra_info})" if extra_info else "")

    @property
    def pdfs(self) -> list[Path]:
        return sorted(self.contents_dir.glob("*.pdf")) if self.contents_dir.is_dir() else []

    def check_environment(self, layout: Layout) -> list[str]:
        """도서가 요구하는 패키지들이 안전하게 설치되어 있는지 데이터 기반으로 검사한다 (EC-01)."""
        if not self.requires:
            return []
        missing_specs: list[str] = []
        valid_requirements: list[PackageRequirement] = []
        for raw_spec in self.requires:
            try:
                valid_requirements.append(PackageRequirement.parse(raw_spec))
            except ValueError:
                missing_specs.append(raw_spec)
        if not valid_requirements:
            return missing_specs

        python_executable = layout.find_python(self.rel.name)
        if python_executable.resolve() == Path(sys.executable).resolve():
            for req in valid_requirements:
                if not _is_installed_in_current_interpreter(req):
                    missing_specs.append(req.raw_spec)
            return missing_specs

        missing_dists = _probe_missing_in_subprocess(python_executable, valid_requirements)
        missing_specs.extend(req.raw_spec for req in valid_requirements if req.dist_name in missing_dists)
        return missing_specs

    def load(self) -> ValidationReport:
        """데이터 모듈을 모두 읽어 검증·정규화한 결과를 반환한다."""
        report = ValidationReport()
        if self.meta_error:
            report.issues.append(ValidationIssue(f"{self.data_dir.name}/__init__.py", 0, "-", "import", self.meta_error))
        for module_path in data_modules(self.data_dir):
            label = source_label(self.data_dir, module_path)
            try:
                raw_items = load_raw_items(module_path)
            except ContentDataError as error:
                report.issues.append(ValidationIssue(label, 0, "-", "import", str(error)))
                continue
            for index, raw_item in enumerate(raw_items, 1):
                self.resolve_source_files(raw_item, label, index, report)
            validate_items(raw_items, label, report)
        check_duplicates(report)
        return report

    def resolve_source_files(self, raw: object, label: str, index: int, report: ValidationReport) -> None:
        """source_files가 있고 target_code가 없으면 contents/<도서>/ 의 동봉 소스를 읽어 target_code로 채운다."""
        if not isinstance(raw, dict) or raw.get("target_code") or not isinstance(raw.get("source_files"), list):
            return
        base_dir = self.contents_dir.resolve()
        chunks: list[str] = []
        for rel_source in raw["source_files"]:
            source_path = _resolve_bundled_source(base_dir, rel_source, label, index, raw, self.rel, report)
            if source_path is None:
                return
            source_text = source_path.read_text(encoding="utf-8", errors="replace").rstrip("\n")
            chunks.append(source_text if len(raw["source_files"]) == 1 else f"# --- {rel_source} ---\n{source_text}")
        raw["target_code"] = "\n\n".join(chunks) + "\n"

    _resolve_source_files = resolve_source_files


def _resolve_bundled_source(
    base_dir: Path,
    rel_source: object,
    label: str,
    index: int,
    raw: dict,
    book_rel: PurePosixPath,
    report: ValidationReport,
) -> Path | None:
    title = str(raw.get("title") or f"#{index}")
    try:
        source_path = (base_dir / str(rel_source)).resolve()
    except (ValueError, OSError):
        report.issues.append(ValidationIssue(label, index, title, "source_files", f"유효하지 않은 소스 경로입니다: {rel_source!r}"))
        return None
    if not source_path.is_relative_to(base_dir) or not source_path.is_file():
        report.issues.append(ValidationIssue(label, index, title, "source_files", f"contents/{book_rel}/{rel_source} 파일이 없습니다"))
        return None
    return source_path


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


def make_book(layout: Layout, rel: PurePosixPath, *, isolate_meta_errors: bool = False) -> Book:
    """도서 경로로부터 Book 메타데이터 객체를 생성한다(isolate_meta_errors 시 장애 격리)."""  # ---- 3
    data_dir = layout.content_data.joinpath(*rel.parts)
    meta_error = ""
    try:
        meta = _read_meta(data_dir)
    except (ContentDataError, SyntaxError, UnicodeDecodeError, ValueError, OSError) as exc:
        if not isolate_meta_errors:
            raise
        meta = {}
        meta_error = str(exc)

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
        meta_error=meta_error,
    )


class BookCatalog:
    """1회 스캔 결과를 캐시하고 도서별 메타데이터 장애를 격리하는 카탈로그 저장소 (EC-13 · EC-14)."""  # ---- 4

    def __init__(self, layout: Layout) -> None:
        self.layout = layout
        self._books: list[Book] | None = None

    @property
    def books(self) -> list[Book]:
        if self._books is None:
            self._books = discover_books(self.layout)
        return list(self._books)

    @property
    def errors(self) -> list[tuple[PurePosixPath, str]]:
        return [(book.rel, book.meta_error) for book in self.books if book.meta_error]

    def book_for_practice_path(self, path: Path) -> tuple[Book, tuple[str, ...]] | None:
        return _match_practice_path(self.layout, path, self.books)


def discover_books(layout: Layout) -> list[Book]:
    """content_data/ 아래 도서 디렉토리를 모두 탐색한다(단일 도서 메타데이터 오류가 타 도서를 마비시키지 않음, EC-14)."""
    if not layout.content_data.is_dir():
        return []
    books: list[Book] = []
    for directory in sorted(dir_path for dir_path in layout.content_data.rglob("*") if dir_path.is_dir()):
        rel_parts = directory.relative_to(layout.content_data).parts
        if any(part.startswith(".") or part in _SKIP_DIRS for part in rel_parts):
            continue
        if data_modules(directory) or (directory / "__init__.py").is_file():
            nfc_parts = tuple(normalize_nfc(part) for part in rel_parts)
            books.append(make_book(layout, PurePosixPath(*nfc_parts), isolate_meta_errors=True))
    return books


def find_book(layout: Layout, query: str) -> Book:
    """도서 경로(rel)·디렉토리 이름·제목 일부로 도서 하나를 찾는다."""
    books = discover_books(layout)
    normalized_query = normalize_nfc(query.strip().strip("/"))
    for prefix in ("content_data/", "practice/", "contents/"):
        normalized_query = normalized_query.removeprefix(prefix)
    exact_matches = [book for book in books if str(book.rel) == normalized_query or book.rel.name == normalized_query]
    if len(exact_matches) == 1:
        return exact_matches[0]
    partial_matches = exact_matches or [
        book
        for book in books
        if normalized_query.lower() in str(book.rel).lower()
        or normalized_query.lower() in normalize_nfc(book.title).lower()
    ]
    if len(partial_matches) == 1:
        return partial_matches[0]
    if not partial_matches:
        raise LookupError(f"도서를 찾을 수 없습니다: {query} (scripts/help.py 로 사용법 확인)")
    raise LookupError(
        f"'{query}'와 일치하는 도서가 여러 권입니다: {', '.join(str(book.rel) for book in partial_matches)}"
    )


def _match_practice_path(layout: Layout, path: Path, books: list[Book]) -> tuple[Book, tuple[str, ...]] | None:
    try:
        raw_parts = path.resolve().relative_to(layout.practice.resolve()).parts
    except ValueError:
        return None
    parts = tuple(normalize_nfc(part) for part in raw_parts)
    best_book: Book | None = None
    for book in books:
        rel_depth = len(book.rel.parts)
        if parts[:rel_depth] == book.rel.parts and (best_book is None or rel_depth > len(best_book.rel.parts)):
            best_book = book
    if best_book is None:
        return None
    return best_book, parts[len(best_book.rel.parts) :]


def book_for_practice_path(layout: Layout, path: Path) -> tuple[Book, tuple[str, ...]] | None:
    """practice/ 아래 경로가 속한 도서와 도서 경로 뒤의 나머지 경로 조각을 반환한다."""
    return _match_practice_path(layout, path, discover_books(layout))


def loose_pdfs(layout: Layout) -> list[Path]:
    """도서 디렉토리 없이 contents/ 바로 아래에 놓인 PDF (규칙 위반 안내용)."""
    return sorted(layout.contents.glob("*.pdf")) if layout.contents.is_dir() else []


def contents_book_dirs(layout: Layout) -> list[PurePosixPath]:
    """PDF를 담고 있는 contents/ 하위 도서 디렉토리 경로 목록."""
    if not layout.contents.is_dir():
        return []
    book_dirs = {pdf.parent for pdf in layout.contents.rglob("*.pdf") if pdf.parent != layout.contents}
    return sorted(
        PurePosixPath(*(normalize_nfc(part) for part in book_dir.relative_to(layout.contents).parts))
        for book_dir in book_dirs
    )


# ======== 노트 ========
# 1 무실행(in-process) 패키지 존재 검사
#   설명: importlib.metadata.distribution 및 find_spec만 호출해 대상 모듈 코드 실행 없이 설치 여부를 판정한다.
#   관련: https://cwe.mitre.org/data/definitions/94.html, scripts/handcrafted/domain/values.py
#   개념: 데이터 기반 검증
# 2 인자 분리 서브프로세스 프로브
#   설명: 타 가상환경 검사 시 고정 상수 스크립트에 sys.argv로만 패키지명을 전달하고 timeout=5를 강제한다.
#   관련: https://cwe.mitre.org/data/definitions/94.html, 『Code Complete 2』 §8.1
#   개념: 코드 인젝션 원천 차단
# 3 격벽(Bulkhead) 패턴 기반 메타데이터 오류 격리
#   설명: 1권의 __init__.py 구문/인코딩 오류가 나머지 정상 도서의 탐색·생성·감사를 마비시키지 않도록 Book.meta_error에 격리한다.
#   관련: 『소프트웨어 아키텍처 The Hard Parts』 Ch.7 장애 격리, 『Release It!』 Ch.5 Bulkhead
#   개념: Bulkhead Isolation
# 4 BookCatalog 저장소 캐싱
#   설명: frontmatter.apply_all 등이 18,000+ 파일마다 discover_books를 재호출하던 O(N*B) 병목을 O(B + N)으로 축소한다.
#   관련: 『엔터프라이즈 애플리케이션 아키텍처 패턴』 Ch.10 Repository, scripts/handcrafted/frontmatter.py
#   개념: Repository 패턴
