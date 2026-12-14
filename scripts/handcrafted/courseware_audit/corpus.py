# ---
# title: handcrafted.courseware_audit.corpus
# description: 전 도서 OCR/VLM 원문 페이지 코퍼스 색인 모듈
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 도서 OCR/VLM 코퍼스 색인 책임을 감사 엔진에서 분리하고, 중첩 도서 경로(seriesA/guide, seriesB/guide)를
#   단순 폴더명(book_dir.name) 대신 정규화 BookRelPath(as_posix)로 재귀 색인해 누락·키 충돌 및
#   심링크 경계 탈출·격리 *.bak 파일 읽기 우회(CWE-59 · CWE-22)를 원천 차단한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.7 (Replace Primitive with Object),
#   조영호 『오브젝트』 Ch.4 (도메인 값 객체 일관성), 톰 롱 『굳코드 배드코드』 §6,
#   닐 포드 외 『소프트웨어 아키텍처 The Hard Parts』 Ch.7 (공개 경계와 Connascence 축소),
#   MITRE CWE-22/CWE-59, OWASP ASVS v5.0 V5.2.5/V5.3.2, ISO/IEC 25010:2023.
# [동작] contents/ 아래 심링크·*.bak 경로를 제외한 중첩 도서의 .ocr/<폴더명> 페이지 파일을
#   O_NOFOLLOW·경계 포함 검증 후 BookRelPath 기준 PageContext 사전으로 색인한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py 및 피트니스(프라이빗 교차 접근 0건) 통과.
# [한계] 인접 페이지 문맥(get_window_text)은 페이지당 최대 2,500자로 절단해 메모리 사용을 제한한다.

"""전 도서 OCR/VLM 원문 페이지 코퍼스 색인 모듈."""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path, PurePosixPath

from handcrafted import ingest
from handcrafted.courseware_audit.models import HEADING_LINE_RE, REF_TAG_RE, PageContext
from handcrafted.domain.values import BookRelPath
from handcrafted.paths import Layout

_CHAPTER_HEADING_RE = re.compile(r"^(?:제?\s*\d+\s*[장부편]|CHAPTER|PART|\d+\.\d+)", re.I)
_READ_NOFOLLOW_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


def _is_safe_path_under(path: Path, boundary_root: Path) -> bool:
    """경계 루트부터 대상까지 심링크·*.bak·경계 이탈이 전혀 없는지 검증한다 (CWE-59/22)."""
    if boundary_root.is_symlink():
        return False
    if any(part.casefold().endswith(".bak") for part in path.parts):
        return False
    resolved_boundary = boundary_root.resolve()
    for anchor in (boundary_root, resolved_boundary):
        try:
            rel_parts = path.relative_to(anchor).parts
        except ValueError:
            continue
        current = anchor
        for part in rel_parts:
            current = current / part
            if current.is_symlink():
                return False
        resolved_target = path.resolve()
        if any(part.casefold().endswith(".bak") for part in resolved_target.parts):
            return False
        return resolved_target.is_relative_to(resolved_boundary)
    return False


def _read_page_text_nofollow(page_file: Path) -> str | None:
    """O_NOFOLLOW 단일 fd로 정규 페이지 파일의 텍스트를 읽고 심링크·특수파일은 건너뛴다."""
    try:
        file_descriptor = os.open(str(page_file), _READ_NOFOLLOW_FLAGS)
    except OSError:
        return None
    try:
        with os.fdopen(file_descriptor, "rb") as file_handle:
            if not stat.S_ISREG(os.fstat(file_handle.fileno()).st_mode):
                return None
            return file_handle.read().decode("utf-8", errors="ignore")
    except OSError:
        return None


def _extract_page_metadata(page_text: str, running_chapter: str) -> tuple[list[str], str, str]:
    """페이지 원문에서 헤딩 목록, 갱신된 활성 장 제목, 첫 본문 문장을 추출한다."""
    headings: list[str] = []
    first_prose = ""
    in_code_fence = False
    active_chapter = running_chapter

    for raw_line in page_text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            in_code_fence = not in_code_fence
            continue
        if in_code_fence or not stripped or stripped.startswith("==="):
            continue
        heading_match = HEADING_LINE_RE.match(stripped)
        if heading_match:
            active_chapter = _record_heading(heading_match, headings, active_chapter)
        elif not first_prose and not stripped.startswith(("|", "$$", "!")):
            cleaned = re.sub(r"^[>*\-\s]+", "", stripped).strip()
            if len(cleaned) >= 6 and not ingest.WATERMARK_RE.search(cleaned):
                first_prose = cleaned
    return headings, active_chapter, first_prose


def _record_heading(heading_match: re.Match[str], headings: list[str], active_chapter: str) -> str:
    heading_text = re.sub(r"\s+", " ", heading_match.group(2)).strip("#* -")
    if not (2 <= len(heading_text) <= 46) or ingest.WATERMARK_RE.search(heading_text):
        return active_chapter
    headings.append(heading_text)
    if len(heading_match.group(1)) <= 2 or _CHAPTER_HEADING_RE.match(heading_text):
        return heading_text
    return active_chapter


class BookCorpusIndex:
    """도서 전체의 OCR/VLM 페이지 원문과 장·절 흐름을 메모리에 색인한다."""

    def __init__(self, layout: Layout) -> None:
        self.pages: dict[tuple[str, int], PageContext] = {}
        self._load_all(layout)

    def _load_book_pages(self, book_name: str, ocr_dir: Path, *, contents_root: Path | None = None) -> None:
        boundary = contents_root if contents_root is not None else ocr_dir
        if not _is_safe_path_under(ocr_dir, boundary):
            return
        running_chapter = ""
        page_files = [path for _, path in ingest.resolve_page_files(ocr_dir)]
        for page_file in page_files:
            if not _is_safe_path_under(page_file, boundary):
                continue
            page_match = re.search(r"page_0*(\d+)", page_file.stem)
            if not page_match:
                continue
            page_no = int(page_match.group(1))
            page_text = _read_page_text_nofollow(page_file)
            if page_text is None:
                continue
            headings, running_chapter, first_prose = _extract_page_metadata(page_text, running_chapter)
            references = list(dict.fromkeys(REF_TAG_RE.findall(page_text)))[:5]
            self.pages[(book_name, page_no)] = PageContext(
                page_no=page_no,
                raw_text=page_text,
                headings=headings,
                active_chapter=running_chapter,
                refs=references,
                first_prose=first_prose,
            )

    def _resolve_book_ocr_entry(self, contents_root: Path, ocr_root: Path) -> tuple[str, Path] | None:
        if not _is_safe_path_under(ocr_root, contents_root) or not ocr_root.is_dir():
            return None
        book_dir = ocr_root.parent
        relative_parts = book_dir.relative_to(contents_root).parts
        if not relative_parts or any(part.startswith(".") for part in relative_parts):
            return None
        ocr_dir = ocr_root / book_dir.name
        if not _is_safe_path_under(ocr_dir, contents_root) or not ocr_dir.is_dir():
            return None
        try:
            book_key = BookRelPath.parse(PurePosixPath(*relative_parts)).path.as_posix()  # ---- 1
        except ValueError:
            return None
        return book_key, ocr_dir

    def _load_all(self, layout: Layout) -> None:
        if layout.contents.is_symlink() or not layout.contents.is_dir():
            return
        seen_keys: set[str] = set()
        for ocr_root in sorted(layout.contents.rglob(".ocr")):
            resolved = self._resolve_book_ocr_entry(layout.contents, ocr_root)
            if resolved is None:
                continue
            book_key, ocr_dir = resolved
            if book_key not in seen_keys:
                seen_keys.add(book_key)
                self._load_book_pages(book_key, ocr_dir, contents_root=layout.contents)

    def get_window_text(self, book_name: str, page_no: int) -> str:
        """대상 페이지와 인접 페이지(N-1, N, N+1)의 문맥 텍스트를 합쳐 반환한다."""
        chunks: list[str] = []
        for neighbor_page in (page_no - 1, page_no, page_no + 1):
            page_context = self.pages.get((book_name, neighbor_page))
            if page_context is not None:
                chunks.append(page_context.raw_text[:2500])
        return "\n".join(chunks)

    def get_page(self, book_name: str, page_no: int) -> PageContext | None:
        """지정 도서·페이지의 PageContext를 조회한다."""
        return self.pages.get((book_name, page_no))


# ======== 노트 ========
# 1 중첩 도서 경로 정규화 색인 키
#   설명: 서로 다른 시리즈 하위 폴더에 같은 도서명이 있을 때 단순 name 대신 NFC 정규화 BookRelPath로 색인해 충돌을 막는다.
#   관련: scripts/handcrafted/domain/values.py, scripts/tests/test_advanced_quality.py
#   개념: Canonical Composite Key · Value Object
