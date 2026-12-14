# ---
# title: handcrafted.structurer
# description: Stage 3 문서 구조화 파서·R→Python 합성 어댑터(기본 정적 파싱·경로 순회 차단·handcrafted.atomic 통일)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-22'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 structurer.py는 (1) 비신뢰 VLM/OCR 전사 코드를 자동 실행해 RCE 위험(EC-04 · CWE-94)이 있었고,
#   (2) 파싱된 section_dir의 경로 순회(../..)를 검증하지 않고 파일에 썼으며(EC-04 · CWE-22),
#   (3) doctree의 atomic_write_text를 중복 임포트하고 PyYAML 미설치 환경에서 임포트 실패했다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』, 더스틴 보즈웰 『읽기 쉬운 코드』 §2~3(#23),
#   CWE-22 (https://cwe.mitre.org/data/definitions/22.html), CWE-94 (https://cwe.mitre.org/data/definitions/94.html).
# [동작] doctree_adapter로 정적 파싱을 위임하고, 코드 실행 출력 캡처는 명시적 exec_capture=True일 때만 격리 디렉터리에서 수행하며,
#   section_dir를 안전한 단일 경로 세그먼트로 검증한 뒤 handcrafted.atomic.atomic_write_text로 저장한다.
# [확인] scripts/tests/test_handcrafted.py, test_advanced_quality.py(보안·경로순회·stdlib 호환)로 검증한다.
# [한계] exec_capture=True 사용 시 호스트 Python 서브프로세스에서 실행되므로 신뢰된 코퍼스에만 활성화해야 한다.

"""Stage 3 문서 구조화 파서 · R→Python 도메인 합성 어댑터."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from handcrafted import ingest, newbook
from handcrafted.adapters.doctree_adapter import load_book_structurer, load_section_ir, load_vision_ocr
from handcrafted.atomic import atomic_write_text
from handcrafted.catalog import find_book, make_book
from handcrafted.paths import Layout

format_items_txt = load_section_ir().format_items_txt
resolve_page_files = load_vision_ocr().resolve_page_files

_PYTHON_TAGS = frozenset({"", "python", "py", "python3", "py3", "ipython", "pycon", "default"})
_R_BLOCK_COUNT_RE = re.compile(r"```(?:r|rlang)\b[^\n]*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_UNSAFE_SECTION_CHARS = ("/", "\\", "\x00", "\n", "\r")


@dataclass
class ParagraphUnit:
    """장 · 절 · 문단(예제) 단위 추출 중간 구조체."""

    page: int
    line: int
    chapter_num: int
    section_dir: str
    section_title: str
    unit_num: int
    title: str
    prose_lines: list[str] = field(default_factory=list)
    formulas: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    figures: list[str] = field(default_factory=list)
    python_blocks: list[str] = field(default_factory=list)
    r_blocks: list[str] = field(default_factory=list)

    @property
    def has_content(self) -> bool:
        return bool(
            self.prose_lines
            or self.formulas
            or self.tables
            or self.figures
            or self.python_blocks
            or self.r_blocks
        )


@dataclass(frozen=True)
class ContentInclusionReport:
    """전사 원문과 파싱된 `ParagraphUnit` 간 무손실 포함관계 감사 리포트."""

    passed: bool
    token_recall: float
    code_block_recall: float
    r_block_recall: float
    table_recall: float
    formula_recall: float
    figure_recall: float
    missing_tokens: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SynthesizedUnitCode:
    r_code: str
    target_code: str
    expected_output: str
    test_code: str


def _validate_section_dir(section_dir: str) -> str:
    """section_dir가 content_data/<도서>/ 밖으로 탈출할 수 없는 안전한 단일 세그먼트인지 검증한다 (EC-04)."""  # ---- 1
    cleaned = section_dir.strip()
    if (
        not cleaned
        or cleaned in (".", "..")
        or cleaned.startswith(".")
        or any(bad_char in cleaned for bad_char in _UNSAFE_SECTION_CHARS)
    ):
        raise ValueError(f"안전하지 않은 section_dir 경로입니다: {section_dir!r}")
    return cleaned


def _to_doctree_unit(unit: ParagraphUnit):
    book_structurer = load_book_structurer()
    code_blocks: list[tuple[str, str]] = [("python", py_code) for py_code in unit.python_blocks]
    code_blocks.extend(("r", r_code) for r_code in unit.r_blocks)
    return book_structurer.ParagraphUnit(
        page=unit.page,
        line=unit.line,
        chapter_num=unit.chapter_num,
        section_dir=unit.section_dir,
        section_title=unit.section_title,
        unit_num=unit.unit_num,
        title=unit.title,
        prose_lines=list(unit.prose_lines),
        formulas=list(unit.formulas),
        tables=list(unit.tables),
        figures=list(unit.figures),
        code_blocks=code_blocks,
    )


def parse_pages_into_units(
    page_texts: list[tuple[int, str]],
    *,
    max_prose_chars: int = 650,
    cross_page_stitch: bool = True,
) -> list[ParagraphUnit]:
    """페이지 텍스트를 장·절·문단 단위로 파싱한다 (`doctree.pipeline.book_structurer` 위임)."""
    book_structurer = load_book_structurer()
    doctree_units = book_structurer.parse_pages_into_units(
        page_texts,
        target_lang="python",
        max_prose_chars=max_prose_chars,
        cross_page_stitch=cross_page_stitch,
    )
    parsed_units: list[ParagraphUnit] = []
    for doctree_unit in doctree_units:
        py_blocks = [code for lang, code in doctree_unit.code_blocks if lang.lower() in _PYTHON_TAGS]
        r_blocks = [code for lang, code in doctree_unit.code_blocks if lang.lower() in {"r", "rlang"}]
        parsed_units.append(
            ParagraphUnit(
                page=doctree_unit.page,
                line=doctree_unit.line,
                chapter_num=doctree_unit.chapter_num,
                section_dir=doctree_unit.section_dir,
                section_title=doctree_unit.section_title,
                unit_num=doctree_unit.unit_num,
                title=doctree_unit.title,
                prose_lines=list(doctree_unit.prose_lines),
                formulas=list(doctree_unit.formulas),
                tables=list(doctree_unit.tables),
                figures=list(doctree_unit.figures),
                python_blocks=py_blocks,
                r_blocks=r_blocks,
            )
        )
    return parsed_units


def verify_content_inclusion(
    page_texts: list[tuple[int, str]],
    units: list[ParagraphUnit],
    *,
    min_token_recall: float = 0.99,
) -> ContentInclusionReport:
    """전사 원문과 파싱 유닛 간 무손실 포함관계(`token_recall`, 구조체 재현율)를 감사한다."""
    book_structurer = load_book_structurer()
    doctree_report = book_structurer.verify_content_inclusion(
        page_texts,
        [_to_doctree_unit(unit) for unit in units],
        min_token_recall=min_token_recall,
    )
    raw_r_block_count = sum(len(_R_BLOCK_COUNT_RE.findall(page_text)) for _, page_text in page_texts)
    captured_r_block_count = sum(len(unit.r_blocks) for unit in units)
    r_recall = 1.0 if raw_r_block_count == 0 else min(1.0, round(captured_r_block_count / raw_r_block_count, 4))
    return ContentInclusionReport(
        passed=doctree_report.passed and r_recall >= 1.0,
        token_recall=doctree_report.token_recall,
        code_block_recall=doctree_report.code_block_recall,
        r_block_recall=r_recall,
        table_recall=doctree_report.table_recall,
        formula_recall=doctree_report.formula_recall,
        figure_recall=doctree_report.figure_recall,
        missing_tokens=list(doctree_report.missing_tokens),
    )


def _try_capture_output(code: str) -> str:
    """격리된 임시 작업 디렉터리에서 타임아웃(5s) 제한으로 출력만 캡처한다."""  # ---- 2
    try:
        with tempfile.TemporaryDirectory(prefix="hc_parse_cap_") as sandbox_dir:
            completed = subprocess.run(
                [sys.executable, "-c", code],
                cwd=sandbox_dir,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=5,
            )
    except Exception:
        return ""
    return completed.stdout.strip() if completed.returncode == 0 else ""


def _synthesize_target_code(unit: ParagraphUnit, *, exec_capture: bool = False) -> SynthesizedUnitCode:
    """단위 문단의 Python/R 코드·표·수식으로부터 학습용 코드 및 검증 테스트를 합성한다."""
    if unit.r_blocks and not unit.python_blocks:
        r_code = "\n\n".join(unit.r_blocks).strip()
        py_code, expected_output, test_code = newbook.translate_r_to_python(r_code)
        return SynthesizedUnitCode(r_code=r_code, target_code=py_code, expected_output=expected_output, test_code=test_code)

    book_structurer = load_book_structurer()
    item = book_structurer.format_unit_as_item(_to_doctree_unit(unit), target_lang="python")
    target_code = str(item.get("target_code") or "")
    expected_output = str(item.get("expected_output") or "")
    if exec_capture and unit.python_blocks and not expected_output:
        expected_output = _try_capture_output(target_code)
    return SynthesizedUnitCode(
        r_code=str(item.get("r_code") or ""),
        target_code=target_code,
        expected_output=expected_output,
        test_code=str(item.get("test_code") or ""),
    )


def _format_unit_as_item_dict(unit: ParagraphUnit, *, exec_capture: bool = False) -> dict[str, object]:
    """`ParagraphUnit`을 `content_data/*.txt` IR 딕셔너리로 변환한다."""
    book_structurer = load_book_structurer()
    item: dict[str, object] = dict(book_structurer.format_unit_as_item(_to_doctree_unit(unit), target_lang="python"))
    synth = _synthesize_target_code(unit, exec_capture=exec_capture)
    item["target_code"] = synth.target_code
    item["test_code"] = synth.test_code
    if synth.expected_output:
        item["expected_output"] = synth.expected_output
    if synth.r_code:
        item["r_code"] = synth.r_code
        item["original_code"] = synth.r_code
        item["original_lang"] = "r"
    return item


def _write_section_ir_files(
    out_dir: Path,
    rel_path: object,
    grouped: dict[str, list[dict[str, object]]],
    *,
    force: bool,
) -> int:
    resolved_out_dir = out_dir.resolve()
    files_written = 0
    for section_dir, section_items in grouped.items():
        safe_section = _validate_section_dir(section_dir)
        target = (out_dir / f"{safe_section}.txt").resolve()
        if not target.is_relative_to(resolved_out_dir):
            raise ValueError(f"section_dir 출력 경로가 도서 디렉터리 범위를 벗어났습니다: {section_dir!r}")
        if target.exists() and not force:
            continue
        atomic_write_text(target, format_items_txt(section_items, header_comment=f"{rel_path} · {safe_section}"))
        files_written += 1
    return files_written


def build_content_data_from_pages(
    layout: Layout,
    book_query: str,
    *,
    start: int = 1,
    end: int = 0,
    generate_practice: bool = False,
    force: bool = False,
    exec_capture: bool = False,
) -> tuple[int, int]:
    """전사된 `.ocr/<도서>/` 페이지를 정적 파싱해 `content_data/<도서>/*.txt` IR로 구조화한다 (EC-04)."""
    rel_path, pdf_path = ingest.resolve_book_pdf(layout, book_query)
    ocr_dir = ingest.ocr_output_dir(layout, rel_path, pdf_path)
    if not ocr_dir.is_dir():
        raise FileNotFoundError(f"OCR 결과 디렉터리를 찾을 수 없습니다: {ocr_dir}")

    page_files = resolve_page_files(ocr_dir)
    selected = [
        (page_number, page_file_path.read_text(encoding="utf-8", errors="ignore"))
        for page_number, page_file_path in page_files
        if page_number >= start and (end <= 0 or page_number <= end)
    ]
    if not selected:
        return 0, 0

    units = parse_pages_into_units(selected, cross_page_stitch=True)
    report = verify_content_inclusion(selected, units)
    if not report.passed:
        print(
            f"⚠️ 무손실 포함관계 경고 ({rel_path}): token_recall={report.token_recall:.3f}, "
            f"missing={report.missing_tokens[:5]}",
            file=sys.stderr,
        )

    out_dir = layout.content_data.joinpath(*rel_path.parts)
    out_dir.mkdir(parents=True, exist_ok=True)
    grouped: dict[str, list[dict[str, object]]] = {}
    for unit in units:
        grouped.setdefault(unit.section_dir, []).append(_format_unit_as_item_dict(unit, exec_capture=exec_capture))

    files_written = _write_section_ir_files(out_dir, rel_path, grouped, force=force)

    init_file = out_dir / "__init__.py"
    if not init_file.exists():
        atomic_write_text(init_file, f'BOOK = {{"title": {rel_path.name.replace("-", " ")!r}, "track": "python"}}\n')

    if generate_practice:
        from handcrafted.generator import generate_book

        book_obj = find_book(layout, str(rel_path)) if init_file.exists() else make_book(layout, rel_path)
        generate_book(book_obj, book_obj.load().items, root=layout.root, force=force)

    return files_written, len(units)


# ======== 노트 ========
# 1 section_dir 경로 순회 차단
#   설명: 전사 문서의 헤딩에서 파싱된 section_dir에 '..'이나 '/'가 섞여도 content_data/<도서>/ 밖 쓰기를 차단한다.
#   관련: https://cwe.mitre.org/data/definitions/22.html, scripts/tests/test_advanced_quality.py
#   개념: CWE-22 Path Traversal 방어
# 2 비신뢰 코드 자동 실행 차단 (기본 정적 파싱)
#   설명: 기본값 exec_capture=False로 비신뢰 전사 코드의 임의 실행을 막고, 명시적 opt-in 시에만 임시 디렉터리에서 실행한다.
#   관련: https://cwe.mitre.org/data/definitions/94.html, scripts/tests/test_advanced_quality.py
#   개념: Fail-Safe Defaults
