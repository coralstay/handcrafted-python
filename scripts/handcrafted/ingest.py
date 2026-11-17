"""원문 수집 및 고성능 PDF OCR 파이프라인 (macOS Apple Vision + PDFKit).

기능:
    1. 고성능 네이티브 바이너리(ocr_pdf) 자동 빌드 및 병렬 실행
    2. 다중 모드 지원: auto (디지털 텍스트 우선 + Vision OCR 폴백), ocr (전체 Vision OCR), text (디지털 텍스트만)
    3. 전자책 워터마크 및 DRM 노이즈 자동 정제 (clean_ocr_text)
    4. 예제 코드 블록 자동 식별 및 라인 번호 접두어(1: , 2: ) 제거
    5. OCR 페이지 전문 검색 (search_ocr): 검색어 위치의 페이지 및 줄 번호 추출 -> new_content 연동
    6. 통합 마크다운 내보내기 (export_markdown): 페이지 앵커 및 목차 포함
    7. PDF 목차(TOC) 자동 추출
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from handcrafted.paths import Layout

SWIFT_SOURCE = "ocr_pdf.swift"
BUILD_DIR = ".build"
OCR_DIR = ".ocr"

# 반복 워터마크 및 전자책 DRM 노이즈 정규식 (ingest.py / benchmark.py / copyrisk.py 공통 SSOT)
WATERMARK_RE = re.compile(
    r"(?:"
    r"^\s*===\s*PAGE\s+\d+[^\n]*===\s*$|"
    r"^\s*(?:1080|691|Bcel|Ecod|Eee|rel|KYOB[O0G6L!]*|62년)\s*$|"
    r"[ \t]{3,}(?:1080|691|6221|83731)\s*$|"
    r"(?:[8mI(cCkK]?\s*Y\s*[O0Qo]\s*[B8R]\s*[O06GcdebL!o0]*|cvoBo\w*|KYOD\w*|KiroBo|KroBo|K1080|1080\s*년\s*E|[cCeE][B8E][oO0][cCeEkl0drA]+|\bEook\b|역\.\s*300\w*|일보한\d*기)(?:[\s:&._,-]*[eEcC]?[B8b]?[oO0]{0,2}[kKaldtn0-9]*)?|"
    r"[*:)(\s]*\b(?:62210583731|[013568]?2210[356]\d*|6221\d{1,7}|\d*05[68]37\d*|\d*58373[17]|83731|13731|22731)\b:?|"
    r"\b(?:(?:20\d{2}|16|26)[.,]\d{2}[.,]\d{1,2}|(?:16|26)[.,]0912|2609[.,]\d{2}|26[.,]09|09[.,]1[12]|3,\.20|2077-92-12)\b[)/]?"
    r")",
    re.IGNORECASE | re.MULTILINE,
)

_WATERMARK_PATTERNS = [WATERMARK_RE]

# 페이지 상·하단 러닝 헤더/푸터(쪽번호·장/부 제목) 판별 정규식
RUNNING_HEADER_RE = re.compile(
    r"^(?:"
    r"\d{1,4}|"
    r"\d{1,4}\s+(?:PART\b|CHAPTER\b|\d+\s*[장부편절]|\||\S.*)|"
    r".*(?:PART\s*\d+|제\s*\d+\s*회\s*[^\n]*모의고사|제\s*\d+\s*회\s*복원문제|\d+\s*장[_\s]|\d+\s*단계\s+|\d+\.\d+\s+)\S.*\s+\d{1,4}|"
    r"(?:PART\s*\d+|\d+\s*[장부편절]|부록\s*[A-Z]|\bPart\s+\d+)\b.*"
    r")$",
    re.IGNORECASE,
)


def is_running_header_or_footer(line: str, idx: int, total_lines: int) -> bool:
    """페이지 첫 2줄 또는 마지막 2줄에 위치한 전형적인 쪽번호·러닝 헤더/푸터인지 판별한다."""
    if idx > 1 and idx < total_lines - 2:
        return False
    stripped = line.strip()
    if not stripped or len(stripped) > 65:
        return False
    return bool(RUNNING_HEADER_RE.match(stripped))


_GOLD_CODE_CACHE: dict[str, list[str]] = {}


def load_book_gold_codes(layout: Layout, book_name: str) -> list[str]:
    """도서별 동봉 소스코드(contents/<book>/code/) 또는 검증된 참조 코드(content_data/<book>/)를 로드한다."""
    if book_name in _GOLD_CODE_CACHE:
        return _GOLD_CODE_CACHE[book_name]
    codes: list[str] = []
    book_dir = layout.contents / book_name
    if book_dir.is_dir():
        for py_file in sorted(book_dir.rglob("*.py")):
            try:
                code_text = py_file.read_text(encoding="utf-8", errors="ignore").strip()
                if code_text:
                    codes.append(code_text)
            except OSError:
                continue
    data_dir = layout.content_data / book_name
    if data_dir.is_dir():
        from handcrafted.loader import data_modules, load_raw_items

        data_files = data_modules(data_dir)
        if len(data_files) <= 20:
            for data_file in data_files:
                try:
                    for raw in load_raw_items(data_file):
                        if isinstance(raw, dict) and isinstance(raw.get("target_code"), str):
                            code_text = raw["target_code"].strip()
                            if code_text:
                                codes.append(code_text)
                except Exception:
                    continue
    _GOLD_CODE_CACHE[book_name] = codes
    return codes


# 교재 코드 라인 번호 패턴 (예: "1: def ...", " 02:    if ...", 공백 구분 행 번호 "1 from ...") 및 원문자 콜아웃(❶~❿, ①~⑳)
# 코드의 들여쓰기 공백을 파괴하지 않기 위해 구분자 뒤 공백은 최대 1개까지만 제거
_CODE_LINE_NUM_RE = re.compile(r"^\s*(?:l|\d{1,3})\s*:[ \t]?")
_CODE_SPACE_LINE_NUM_RE = re.compile(r"^\s*\d{1,3}(?:[ \t]|$)")
_CODE_KEYWORD_LINE_NUM_RE = re.compile(
    r"^\s*\d{1,3}[ \t]+(?=(?:from|import|def|class|return|if|elif|else|for|while|try|except|with|async|await|print|#)\b)"
)
_CODE_CALLOUT_RE = re.compile(r"[ \t]*[\u2460-\u2473\u2776-\u2793\u3251-\u32bf]+\s*$")


class OcrError(RuntimeError):
    """OCR 도구를 빌드하거나 실행할 수 없을 때 발생한다."""


@dataclass
class OcrSearchResult:
    page: int
    line: int
    matched_text: str
    context_lines: list[str] = field(default_factory=list)

    def card(self) -> str:
        context_block = "\n".join(f"    {ctx_line}" for ctx_line in self.context_lines)
        return f"📍 [p.{self.page} L{self.line}] {self.matched_text}\n{context_block}"


@dataclass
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

    @property
    def percentage(self) -> int:
        if self.total_pages == 0:
            return 0
        return int((self.extracted_pages * 100) / self.total_pages)


def ocr_binary(layout: Layout) -> Path:
    """ocr_pdf.swift 를 필요할 때만(소스가 더 새로우면) swiftc -O 로 빌드하고 실행 파일 경로를 반환한다."""
    source = layout.scripts / SWIFT_SOURCE
    binary = layout.scripts / BUILD_DIR / "ocr_pdf"
    if not source.is_file():
        raise OcrError(f"{layout.rel(source)} 가 없습니다.")
    if binary.is_file() and binary.stat().st_mtime >= source.stat().st_mtime:
        return binary

    swiftc = shutil.which("swiftc")
    if swiftc is None:
        raise OcrError("swiftc를 찾을 수 없습니다 (macOS Xcode Command Line Tools 필요).")

    binary.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([swiftc, "-O", str(source), "-o", str(binary)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise OcrError(f"ocr_pdf.swift 빌드 실패:\n{proc.stderr.strip()}")
    return binary


def ocr_output_dir(layout: Layout, rel: PurePosixPath, pdf: Path) -> Path:
    """contents/<도서>/.ocr/<PDF명>/ 디렉토리 경로."""
    return layout.contents.joinpath(*rel.parts, OCR_DIR, pdf.stem)


def resolve_book_pdf(layout: Layout, book_query: str) -> tuple[PurePosixPath, Path]:
    """도서 이름이나 경로를 받아 (도서 rel, PDF 경로)를 찾아 반환한다 (macOS NFD/NFC 호환)."""
    import unicodedata

    def _nfc(text: str) -> str:
        return unicodedata.normalize("NFC", text)

    normalized_query = _nfc(book_query.strip().strip("/"))
    for prefix in ("contents/", "content_data/", "practice/"):
        normalized_query = normalized_query.removeprefix(prefix)

    # 1. contents/<normalized_query>/*.pdf
    book_dir = layout.contents / normalized_query
    if book_dir.is_dir():
        pdfs = sorted(book_dir.glob("*.pdf"))
        if pdfs:
            return PurePosixPath(_nfc(normalized_query)), pdfs[0]

    # 2. contents/ 바로 아래 놓인 <normalized_query>.pdf 또는 <normalized_query>
    flat_pdf = layout.contents / f"{normalized_query}.pdf"
    if flat_pdf.is_file():
        return PurePosixPath(_nfc(normalized_query)), flat_pdf

    # 3. 부분 검색 (NFC 정규화 비교)
    for candidate in sorted(layout.contents.glob("*.pdf")):
        cand_stem_nfc = _nfc(candidate.stem)
        if normalized_query.lower() in cand_stem_nfc.lower():
            return PurePosixPath(cand_stem_nfc), candidate

    for subdir in sorted(entry for entry in layout.contents.iterdir() if entry.is_dir()):
        subdir_nfc = _nfc(subdir.name)
        if normalized_query.lower() in subdir_nfc.lower():
            pdfs = sorted(subdir.glob("*.pdf"))
            if pdfs:
                return PurePosixPath(subdir_nfc), pdfs[0]

    raise OcrError(f"'{book_query}'에 해당하는 PDF를 contents/ 에서 찾을 수 없습니다.")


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
    """도서 PDF를 고속 OCR 처리하고 결과 디렉토리를 반환한다."""
    book_rel, pdf_path = resolve_book_pdf(layout, book_query)
    binary = ocr_binary(layout)
    out_dir = ocr_output_dir(layout, book_rel, pdf_path)

    cmd_args = [str(binary), str(pdf_path), str(out_dir), "--mode", mode]
    if start is not None:
        cmd_args += ["--start", str(start)]
    if end is not None:
        cmd_args += ["--end", str(end)]
    if force:
        cmd_args.append("--force")
    if scale != 2.5:
        cmd_args += ["--scale", str(scale)]
    if workers is not None:
        cmd_args += ["--workers", str(workers)]

    proc = subprocess.run(cmd_args)
    if proc.returncode != 0:
        raise OcrError(f"OCR 실행 실패: {layout.rel(pdf_path)}")
    return out_dir


def clean_ocr_text(raw_text: str) -> str:
    """OCR 결과에서 DRM 워터마크, 날짜 스탬프, 이상 기호를 정제한다."""
    text = raw_text
    for pattern in _WATERMARK_PATTERNS:
        text = pattern.sub("", text)

    # 비표준 따옴표를 표준 아스키 따옴표로 정규화
    text = text.replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"')
    text = text.replace("`", "'")

    # 연속된 빈 줄 압축
    lines = [line.rstrip() for line in text.splitlines()]
    cleaned_lines: list[str] = []
    prev_blank = False
    for line in lines:
        if not line:
            if not prev_blank:
                cleaned_lines.append("")
                prev_blank = True
        else:
            cleaned_lines.append(line)
            prev_blank = False

    return "\n".join(cleaned_lines).strip()


def strip_code_line_numbers(code: str) -> str:
    """교재 본문의 '1: def ...', '1 from ...' 같은 행 번호 접두어와 코드 줄 끝 원문자 콜아웃(❶~❿)을 제거한다."""
    raw_lines = code.splitlines()
    non_empty = [line for line in raw_lines if line.strip()]
    has_space_numbered_block = (
        len(non_empty) >= 2
        and bool(re.match(r"^\s*0?1[ \t]+\S", non_empty[0]))
        and sum(1 for line in non_empty if _CODE_SPACE_LINE_NUM_RE.match(line)) >= max(2, int(len(non_empty) * 0.7))
    )
    cleaned_lines = []
    for line in raw_lines:
        stripped = _CODE_LINE_NUM_RE.sub("", line)
        if has_space_numbered_block:
            stripped = _CODE_SPACE_LINE_NUM_RE.sub("", stripped)
        else:
            stripped = _CODE_KEYWORD_LINE_NUM_RE.sub("", stripped)
        stripped = _CODE_CALLOUT_RE.sub("", stripped)
        cleaned_lines.append(stripped)
    return "\n".join(cleaned_lines)


_LEGACY_OCR_TXT_RE = re.compile(r"^page_0*(\d+)\.txt$")
_NEW_OCR_TXT_RE = re.compile(r"^page_0*(\d+)\.ocr\.txt$")
_VLM_PLAIN_TXT_RE = re.compile(r"^page_0*(\d+)\.vlm\.txt$")
_VLM_FAILED_TXT_RE = re.compile(r"^page_0*(\d+)\.vlm\.failed\.txt$")
_MD_PAGE_RE = re.compile(r"^page_0*(\d+)\.md$")
_MD_FAILED_RE = re.compile(r"^page_0*(\d+)\.failed\.md$")


def resolve_ocr_text_path(out_dir: Path, page_number: int) -> Path | None:
    """광학 OCR 입력 파일 경로를 `page_NNNN.ocr.txt` 우선 -> 구형 `page_NNNN.txt` 폴백으로 해석한다."""
    new_path = out_dir / f"page_{page_number:04d}.ocr.txt"
    if new_path.is_file() and new_path.stat().st_size > 0:
        return new_path
    legacy_path = out_dir / f"page_{page_number:04d}.txt"
    if legacy_path.is_file() and legacy_path.stat().st_size > 0:
        return legacy_path
    return None


def _resolve_page_files(out_dir: Path) -> list[tuple[int, Path]]:
    """우선순위: `page_NNNN.md` > `page_NNNN.vlm.txt` > `page_NNNN.ocr.txt` > `page_NNNN.txt`.

    `*.failed.md` 또는 `*.vlm.failed.txt`로 격리된 페이지는 정식 산출물이 없으면 하위 폴백도 차단한다.
    """
    files_by_page: dict[int, Path] = {}
    quarantined_pages: set[int] = set()
    all_files = sorted(out_dir.iterdir()) if out_dir.is_dir() else []

    for path in all_files:
        m = _MD_FAILED_RE.match(path.name) or _VLM_FAILED_TXT_RE.match(path.name)
        if m:
            quarantined_pages.add(int(m.group(1)))

    # 계층 1-A: 광학 OCR (구형 .txt -> 신규 .ocr.txt 순으로 덮어씀)
    for pattern in (_LEGACY_OCR_TXT_RE, _NEW_OCR_TXT_RE):
        for path in all_files:
            m = pattern.match(path.name)
            if m and path.stat().st_size > 0:
                pno = int(m.group(1))
                if pno not in quarantined_pages:
                    files_by_page[pno] = path

    # 계층 1-B: 검증 완료된 VLM 순수 평문 정본 (.vlm.txt)
    for path in all_files:
        m = _VLM_PLAIN_TXT_RE.match(path.name)
        if m and path.stat().st_size > 0:
            pno = int(m.group(1))
            if pno not in quarantined_pages:
                files_by_page[pno] = path

    # 계층 2: 최종 구조화 마크다운 (.md)
    for path in all_files:
        m = _MD_PAGE_RE.match(path.name)
        if m and path.stat().st_size > 0:
            pno = int(m.group(1))
            quarantined_pages.discard(pno)
            files_by_page[pno] = path

    return sorted(files_by_page.items())


def search_ocr(
    layout: Layout,
    book_query: str,
    keyword: str,
    *,
    case_sensitive: bool = False,
    context: int = 2,
    max_results: int = 50,
) -> list[OcrSearchResult]:
    """OCR/VLM 완료된 페이지 파일(`page_NNNN.md` 우선, `page_NNNN.txt` 폴백)을 전수 검색하여 페이지 및 줄 번호를 반환한다."""
    book_rel, pdf_path = resolve_book_pdf(layout, book_query)
    out_dir = ocr_output_dir(layout, book_rel, pdf_path)
    if not out_dir.is_dir():
        raise OcrError(f"OCR 결과가 없습니다 ({layout.rel(out_dir)}). 먼저 scripts/ocr.py extract 를 실행하세요.")

    results: list[OcrSearchResult] = []
    page_files = _resolve_page_files(out_dir)
    query = keyword if case_sensitive else keyword.lower()

    for page_num, page_file in page_files:
        raw_lines = page_file.read_text(encoding="utf-8", errors="replace").splitlines()

        for idx, line in enumerate(raw_lines, 1):
            check_line = line if case_sensitive else line.lower()
            if query in check_line:
                ctx_start = max(0, idx - 1 - context)
                ctx_end = min(len(raw_lines), idx + context)
                context_slice = raw_lines[ctx_start:ctx_end]
                results.append(
                    OcrSearchResult(
                        page=page_num,
                        line=idx,
                        matched_text=line.strip(),
                        context_lines=context_slice,
                    )
                )
                if len(results) >= max_results:
                    return results

    return results


def export_markdown(layout: Layout, book_query: str, out_file: Path | None = None) -> Path:
    """추출된 전체 페이지(`page_NNNN.md` 우선, `page_NNNN.txt` 폴백)를 목차 및 앵커가 포함된 마크다운 문서로 내보낸다."""
    book_rel, pdf_path = resolve_book_pdf(layout, book_query)
    out_dir = ocr_output_dir(layout, book_rel, pdf_path)
    page_files = _resolve_page_files(out_dir)
    if not page_files:
        raise OcrError(f"추출된 페이지가 없습니다: {layout.rel(out_dir)}")

    target_md = out_file or (out_dir.parent / f"{pdf_path.stem}_FULL.md")

    chunks = [f"# 《{pdf_path.stem}》 원문 OCR 텍스트\n\n"]

    toc_file = out_dir / "toc.json"
    if toc_file.is_file():
        try:
            toc_data = json.loads(toc_file.read_text(encoding="utf-8"))
            chunks.append("## 목차 (Table of Contents)\n\n")
            for item in toc_data:
                indent = "  " * max(0, item.get("level", 1) - 1)
                chunks.append(f"{indent}- [{item['title']}](#page-{item['page']}) (p. {item['page']})\n")
            chunks.append("\n---\n\n")
        except Exception:
            pass

    for page_num, page_file in page_files:
        raw_text = page_file.read_text(encoding="utf-8", errors="replace")
        text = raw_text.strip() if page_file.suffix == ".md" else clean_ocr_text(raw_text)

        chunks.append(f'<a id="page-{page_num}"></a>\n')
        chunks.append(f"## Page {page_num}\n\n")
        chunks.append(f"{text}\n\n---\n\n")

    target_md.write_text("".join(chunks), encoding="utf-8")
    return target_md


def ocr_status(layout: Layout, book_query: str | None = None) -> list[OcrBookStatus]:
    """도서별 OCR 및 VLM 검증 진행 현황을 집계한다."""
    results: list[OcrBookStatus] = []

    # 전체 PDF 탐색
    all_pdfs = sorted(layout.contents.rglob("*.pdf"))
    for pdf_path in all_pdfs:
        if "/sample/" in pdf_path.as_posix() or "/.ocr/" in pdf_path.as_posix():
            continue
        book_rel = (
            PurePosixPath(*pdf_path.relative_to(layout.contents).parent.parts)
            if pdf_path.parent != layout.contents
            else PurePosixPath(pdf_path.stem)
        )
        if book_query and book_query.lower() not in f"{book_rel} {pdf_path.name}".lower():
            continue

        out_dir = ocr_output_dir(layout, book_rel, pdf_path)
        resolved = _resolve_page_files(out_dir) if out_dir.is_dir() else []
        pages_done = len(resolved)
        verified_vlm = (
            sum(1 for f in out_dir.iterdir() if _VLM_PLAIN_TXT_RE.match(f.name) and f.stat().st_size > 0)
            if out_dir.is_dir()
            else 0
        )
        verified_md = (
            sum(1 for f in out_dir.iterdir() if _MD_PAGE_RE.match(f.name) and f.stat().st_size > 0)
            if out_dir.is_dir()
            else 0
        )
        quarantined = (
            sum(1 for f in out_dir.iterdir() if _MD_FAILED_RE.match(f.name) or _VLM_FAILED_TXT_RE.match(f.name))
            if out_dir.is_dir()
            else 0
        )
        has_toc = (out_dir / "toc.json").is_file() if out_dir.is_dir() else False

        total_pages = max((page_num for page_num, _ in resolved), default=pages_done)

        results.append(
            OcrBookStatus(
                book_rel=str(book_rel),
                pdf_name=pdf_path.name,
                total_pages=total_pages,
                extracted_pages=pages_done,
                has_toc=has_toc,
                ocr_dir=out_dir,
                verified_vlm_pages=verified_vlm,
                verified_md_pages=verified_md,
                quarantined_pages=quarantined,
            )
        )

    return results
