# ---
# title: handcrafted.ingest
# description: macOS Vision OCR·노이즈 정제·키워드 검색 어댑터(공개 페이지 파일 목록 API 및 명확한 변수명)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-22'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 cli.py와 courseware_audit_20.py가 ingest._NEW_OCR_TXT_RE, ingest._LEGACY_OCR_TXT_RE,
#   ingest._resolve_page_files 비공개 심볼에 직접 교차 접근했고, ln/opts/res/h/r 축약어가 혼재했다(#15).
#   참고: 조영호 『오브젝트』(캡슐화), 더스틴 보즈웰 『읽기 쉬운 코드』 §2, 톰 롱 『굳코드 배드코드』 §4.
# [동작] doctree.pipeline.vision_ocr로 OCR·검색·내보내기를 위임하고 list_ocr_page_files/resolve_page_files 공개 API를 제공한다.
# [확인] scripts/tests/test_handcrafted.py, test_scenarios.py, test_advanced_quality.py 피트니스 테스트로 검증한다.
# [한계] Apple Vision OCR 실행 자체는 macOS 환경에서만 지원한다.

"""macOS Vision OCR, 노이즈 정제 및 키워드 검색 어댑터 (`doctree.pipeline.vision_ocr` 위임)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from handcrafted.adapters.doctree_adapter import load_boundary_errors, load_vision_ocr
from handcrafted.domain.errors import PreconditionError
from handcrafted.paths import Layout

_VISION_OCR = load_vision_ocr()
_BOUNDARY_ERRORS = load_boundary_errors()

RUNNING_HEADER_RE = _VISION_OCR.RUNNING_HEADER_RE
WATERMARK_RE = _VISION_OCR.WATERMARK_RE
OcrRunOptions = _VISION_OCR.OcrRunOptions
OcrSearchOptions = _VISION_OCR.OcrSearchOptions
build_ocr_binary = _VISION_OCR.build_ocr_binary
clean_ocr_text = _VISION_OCR.clean_ocr_text
is_running_header_or_footer = _VISION_OCR.is_running_header_or_footer
resolve_ocr_text_path = _VISION_OCR.resolve_ocr_text_path
resolve_page_files = _VISION_OCR.resolve_page_files
strip_code_line_numbers = _VISION_OCR.strip_code_line_numbers
_dt_export_ocr_markdown = _VISION_OCR.export_ocr_markdown
_dt_get_ocr_status = _VISION_OCR.get_ocr_status
_dt_ocr_output_dir = _VISION_OCR.ocr_output_dir
_dt_resolve_book_pdf = _VISION_OCR.resolve_book_pdf
_dt_run_vision_ocr = _VISION_OCR.run_vision_ocr
_dt_search_ocr_text = _VISION_OCR.search_ocr_text
ClassificationError = _BOUNDARY_ERRORS.ClassificationError

_NEW_OCR_TXT_RE = re.compile(r"^page_0*(\d+)\.ocr\.txt$")
_LEGACY_OCR_TXT_RE = re.compile(r"^page_0*(\d+)\.txt$")
_resolve_page_files = resolve_page_files


class OcrError(PreconditionError, RuntimeError):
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
        body = "\n".join(f"    | {context_line}" for context_line in self.context_lines)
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


def list_ocr_page_files(ocr_dir: Path) -> list[Path]:
    """OCR 출력 디렉터리에서 추출된 `.ocr.txt`/레거시 `.txt` 페이지 파일 목록을 반환한다."""  # ---- 1
    if not ocr_dir.is_dir():
        return []
    return sorted(
        entry
        for entry in ocr_dir.iterdir()
        if entry.is_file() and (_NEW_OCR_TXT_RE.match(entry.name) or _LEGACY_OCR_TXT_RE.match(entry.name))
    )


def _extract_gold_codes_from_module(module_path: Path) -> list[str]:
    from handcrafted.loader import load_raw_items

    try:
        raw_items = load_raw_items(module_path)
    except Exception:
        return []
    codes: list[str] = []
    for raw_item in raw_items:
        if isinstance(raw_item, dict) and isinstance(raw_item.get("target_code"), str):
            code = raw_item["target_code"].strip()
            if len(code) >= 20:
                codes.append(code)
    return codes


def load_book_gold_codes(layout: Layout, book_name: str) -> list[str]:
    """content_data/ 에 검증 완료된 해당 도서의 target_code 목록을 불러온다."""
    from handcrafted.catalog import discover_books

    codes: list[str] = []
    for book in discover_books(layout):
        if book.rel.name != book_name and book_name not in str(book.rel):
            continue
        for module_path in book.data_dir.glob("*"):
            if module_path.suffix not in {".txt", ".py"} or module_path.name.startswith("_"):
                continue
            codes.extend(_extract_gold_codes_from_module(module_path))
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
    options: OcrRunOptions | None = None,
    **overrides: object,
) -> Path:
    """도서 PDF에 대해 macOS Apple Vision OCR을 실행하고 `.ocr` 디렉터리를 반환한다."""
    allowed = {"start", "end", "mode", "force", "scale", "workers"}
    unknown = set(overrides) - allowed
    if unknown:
        raise TypeError(f"ocr_book() got unexpected keyword arguments: {sorted(unknown)}")
    base = options or OcrRunOptions()
    ocr_options = OcrRunOptions(
        start=overrides.get("start", base.start),
        end=overrides.get("end", base.end),
        mode=str(overrides.get("mode", base.mode)),
        force=bool(overrides.get("force", base.force)),
        scale=float(overrides.get("scale", base.scale)),
        workers=overrides.get("workers", base.workers),
    )
    try:
        ocr_result = _dt_run_vision_ocr(layout.root, book_query, options=ocr_options)
    except ClassificationError as exc:
        raise OcrError(str(exc)) from exc
    return ocr_result.ocr_dir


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
    if context < 0:
        raise OcrError(f"--context 는 0 이상이어야 합니다: {context}")
    search_options = OcrSearchOptions(case_sensitive=case_sensitive, context=context, max_results=max_results)
    try:
        hits = _dt_search_ocr_text(layout.root, book_query, keyword, options=search_options)
    except ClassificationError as exc:
        raise OcrError(str(exc)) from exc
    return [
        OcrSearchResult(search_hit.page, search_hit.line, search_hit.matched_text, list(search_hit.context_lines))
        for search_hit in hits
    ]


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
            book_rel=status_row.book_rel,
            pdf_name=status_row.pdf_path.name,
            total_pages=status_row.total_pages,
            extracted_pages=status_row.extracted_pages,
            has_toc=status_row.has_toc,
            ocr_dir=status_row.ocr_dir,
            verified_vlm_pages=status_row.verified_vlm_pages,
            verified_md_pages=status_row.verified_md_pages,
            quarantined_pages=status_row.quarantined_pages,
        )
        for status_row in rows
    ]


# ======== 노트 ========
# 1 캡슐화된 OCR 페이지 파일 조회 API
#   설명: cli.py가 _NEW_OCR_TXT_RE/_LEGACY_OCR_TXT_RE 비공개 정규식에 직접 결합하지 않도록 공개 메서드로 승격했다.
#   관련: scripts/handcrafted/cli/pipeline_cmds.py, 『오브젝트』 Ch.4 캡슐화
#   개념: 정보 은닉
