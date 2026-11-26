"""macOS Vision OCR, 노이즈 정제 및 키워드 검색 어댑터 (`doctree.pipeline.vision_ocr` 위임)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from doctree.pipeline.vision_ocr import (
    RUNNING_HEADER_RE,  # noqa: F401
    WATERMARK_RE,  # noqa: F401
    OcrRunOptions,
    OcrSearchOptions,
    build_ocr_binary,
    clean_ocr_text,  # noqa: F401
    is_running_header_or_footer,  # noqa: F401
    resolve_ocr_text_path,  # noqa: F401
    strip_code_line_numbers,  # noqa: F401
)
from doctree.pipeline.vision_ocr import (
    export_ocr_markdown as _dt_export_ocr_markdown,
)
from doctree.pipeline.vision_ocr import (
    get_ocr_status as _dt_get_ocr_status,
)
from doctree.pipeline.vision_ocr import (
    ocr_output_dir as _dt_ocr_output_dir,
)
from doctree.pipeline.vision_ocr import (
    resolve_book_pdf as _dt_resolve_book_pdf,
)
from doctree.pipeline.vision_ocr import (
    resolve_page_files as _resolve_page_files,  # noqa: F401
)
from doctree.pipeline.vision_ocr import (
    run_vision_ocr as _dt_run_vision_ocr,
)
from doctree.pipeline.vision_ocr import (
    search_ocr_text as _dt_search_ocr_text,
)
from doctree.runtime_env.boundary_errors import ClassificationError

from handcrafted.paths import Layout

_NEW_OCR_TXT_RE = re.compile(r"^page_0*(\d+)\.ocr\.txt$")
_LEGACY_OCR_TXT_RE = re.compile(r"^page_0*(\d+)\.txt$")


class OcrError(RuntimeError):
    """OCR 실행 및 입력 해석 실패."""


@dataclass(frozen=True)
class OcrSearchResult:
    page: int
    line: int
    matched_text: str
    context_lines: list[str] = field(default_factory=list)

    def card(self) -> str:
        """검색 결과를 콘솔 출력용 요약 카드로 포맷한다."""
        header = f"  [p.{self.page} L{self.line}] {self.matched_text}"
        if not self.context_lines:
            return header
        body = "\n".join(f"    | {ln}" for ln in self.context_lines)
        return f"{header}\n{body}"


@dataclass(frozen=True)
class OcrBookStatus:
    book_rel: str
    pdf_name: str
    total_pages: int
    extracted_pages: int
    has_toc: bool
    ocr_dir: Path
    verified_vlm_pages: int = 0
    verified_md_pages: int = 0
    quarantined_pages: int = 0


def load_book_gold_codes(layout: Layout, book_name: str) -> list[str]:
    """content_data/ 에 검증 완료된 해당 도서의 target_code 목록을 불러온다."""
    from handcrafted.catalog import discover_books
    from handcrafted.loader import load_raw_items

    codes: list[str] = []
    for book in discover_books(layout):
        if book.rel.name != book_name and book_name not in str(book.rel):
            continue
        for mod_path in book.data_dir.glob("*"):
            if mod_path.suffix not in {".txt", ".py"} or mod_path.name.startswith("_"):
                continue
            try:
                raws = load_raw_items(mod_path)
            except Exception:
                continue
            for raw in raws:
                if isinstance(raw, dict) and isinstance(raw.get("target_code"), str):
                    code = raw["target_code"].strip()
                    if len(code) >= 20:
                        codes.append(code)
    return codes


def ocr_binary(_layout: Layout | None = None) -> Path:
    """`doctree` 패키지의 `ocr_pdf.swift` 바이너리를 필요 시 빌드해 실행 경로를 반환한다."""
    try:
        return build_ocr_binary()
    except ClassificationError as exc:
        raise OcrError(str(exc)) from exc


def ocr_output_dir(layout: Layout, rel: PurePosixPath, pdf: Path) -> Path:
    """도서 OCR/VLM 전사 결과물 출력 디렉터리 경로를 반환한다."""
    return _dt_ocr_output_dir(layout.contents, str(rel), pdf)


def resolve_book_pdf(layout: Layout, book_query: str) -> tuple[PurePosixPath, Path]:
    """도서명 또는 PDF 경로 질의로 `(도서 상대경로, PDF 경로)`를 찾는다."""
    try:
        rel, pdf = _dt_resolve_book_pdf(layout.contents, book_query)
    except ClassificationError as exc:
        raise OcrError(str(exc)) from exc
    return PurePosixPath(rel), pdf


def ocr_book(
    layout: Layout,
    book_query: str,
    *,
    start: int | None = None,
    end: int | None = None,
    mode: str = "ocr",
    force: bool = False,
    scale: float = 2.5,
    workers: int | None = None,
) -> Path:
    """도서 PDF에 대해 macOS Apple Vision OCR을 실행하고 `.ocr` 디렉터리를 반환한다."""
    opts = OcrRunOptions(start=start, end=end, mode=mode, force=force, scale=scale, workers=workers)
    try:
        res = _dt_run_vision_ocr(layout.root, book_query, options=opts)
    except ClassificationError as exc:
        raise OcrError(str(exc)) from exc
    return res.ocr_dir


def search_ocr(
    layout: Layout,
    book_query: str,
    keyword: str,
    *,
    case_sensitive: bool = False,
    context: int = 2,
    max_results: int = 50,
) -> list[OcrSearchResult]:
    """우선순위(`page_NNNN.md` > `.vlm.txt` > `.ocr.txt` > `.txt`)로 키워드를 검색한다."""
    opts = OcrSearchOptions(case_sensitive=case_sensitive, context=context, max_results=max_results)
    try:
        hits = _dt_search_ocr_text(layout.root, book_query, keyword, options=opts)
    except ClassificationError as exc:
        raise OcrError(str(exc)) from exc
    return [OcrSearchResult(h.page, h.line, h.matched_text, list(h.context_lines)) for h in hits]


def export_markdown(layout: Layout, book_query: str, out_file: Path | None = None) -> Path:
    """검증된 페이지(`.md` > `.vlm.txt` > `.ocr.txt`)를 단일 마크다운 파일로 결합해 내보낸다."""
    try:
        return _dt_export_ocr_markdown(layout.root, book_query, output_file=out_file)
    except ClassificationError as exc:
        raise OcrError(str(exc)) from exc


def ocr_status(layout: Layout, book_query: str | None = None) -> list[OcrBookStatus]:
    """모든 PDF 또는 지정 도서의 OCR · 2단 VLM 추출 현황 통계를 반환한다."""
    try:
        rows = _dt_get_ocr_status(layout.root, book_query=book_query)
    except ClassificationError as exc:
        raise OcrError(str(exc)) from exc
    return [
        OcrBookStatus(
            book_rel=r.book_rel,
            pdf_name=r.pdf_path.name,
            total_pages=r.total_pages,
            extracted_pages=r.extracted_pages,
            has_toc=r.has_toc,
            ocr_dir=r.ocr_dir,
            verified_vlm_pages=r.verified_vlm_pages,
            verified_md_pages=r.verified_md_pages,
            quarantined_pages=r.quarantined_pages,
        )
        for r in rows
    ]
