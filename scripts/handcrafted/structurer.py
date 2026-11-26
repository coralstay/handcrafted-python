"""Stage 3 문서 구조화 파서 · R→Python 도메인 합성 어댑터 (`doctree.pipeline.book_structurer` 위임).

페이지 분할, 교차 페이지 문장 스티칭, 무손실 포함관계 감사, `.txt` IR 직렬화는
`doctree.pipeline.book_structurer`와 `doctree.pipeline.section_ir`를 그대로 재사용하고,
`handcrafted-python` 특화 R→Python 변환(`newbook.translate_r_to_python`) 및 `hc generate` 연동을 유지한다.
"""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass, field

from doctree.pipeline.book_structurer import (
    ParagraphUnit as _DtParagraphUnit,
)
from doctree.pipeline.book_structurer import (
    format_unit_as_item as _dt_format_unit_as_item,
)
from doctree.pipeline.book_structurer import (
    parse_pages_into_units as _dt_parse_pages_into_units,
)
from doctree.pipeline.book_structurer import (
    verify_content_inclusion as _dt_verify_content_inclusion,
)
from doctree.pipeline.section_ir import format_items_txt
from doctree.pipeline.vision_ocr import resolve_page_files
from doctree.runtime_env.workspace_settings import atomic_write_text

from handcrafted import ingest, newbook
from handcrafted.catalog import find_book, make_book
from handcrafted.paths import Layout

_PYTHON_TAGS = frozenset({"", "python", "py", "python3", "py3", "ipython", "pycon", "default"})
_R_BLOCK_COUNT_RE = re.compile(r"```(?:r|rlang)\b[^\n]*\n(.*?)```", re.DOTALL | re.IGNORECASE)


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


def _to_dt_unit(unit: ParagraphUnit) -> _DtParagraphUnit:
    code_blocks: list[tuple[str, str]] = [("python", c) for c in unit.python_blocks]
    code_blocks.extend(("r", r) for r in unit.r_blocks)
    return _DtParagraphUnit(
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
    dt_units = _dt_parse_pages_into_units(
        page_texts,
        target_lang="python",
        max_prose_chars=max_prose_chars,
        cross_page_stitch=cross_page_stitch,
    )
    out: list[ParagraphUnit] = []
    for u in dt_units:
        py_blocks = [code for lang, code in u.code_blocks if lang.lower() in _PYTHON_TAGS]
        r_blocks = [code for lang, code in u.code_blocks if lang.lower() in {"r", "rlang"}]
        out.append(
            ParagraphUnit(
                page=u.page,
                line=u.line,
                chapter_num=u.chapter_num,
                section_dir=u.section_dir,
                section_title=u.section_title,
                unit_num=u.unit_num,
                title=u.title,
                prose_lines=list(u.prose_lines),
                formulas=list(u.formulas),
                tables=list(u.tables),
                figures=list(u.figures),
                python_blocks=py_blocks,
                r_blocks=r_blocks,
            )
        )
    return out


def verify_content_inclusion(
    page_texts: list[tuple[int, str]],
    units: list[ParagraphUnit],
    *,
    min_token_recall: float = 0.99,
) -> ContentInclusionReport:
    """전사 원문과 파싱 유닛 간 무손실 포함관계(`token_recall`, 구조체 재현율)를 감사한다."""
    dt_rep = _dt_verify_content_inclusion(
        page_texts,
        [_to_dt_unit(u) for u in units],
        min_token_recall=min_token_recall,
    )
    raw_r = sum(len(_R_BLOCK_COUNT_RE.findall(txt)) for _, txt in page_texts)
    cap_r = sum(len(u.r_blocks) for u in units)
    r_recall = 1.0 if raw_r == 0 else min(1.0, round(cap_r / raw_r, 4))
    passed = dt_rep.passed and r_recall >= 1.0
    return ContentInclusionReport(
        passed=passed,
        token_recall=dt_rep.token_recall,
        code_block_recall=dt_rep.code_block_recall,
        r_block_recall=r_recall,
        table_recall=dt_rep.table_recall,
        formula_recall=dt_rep.formula_recall,
        figure_recall=dt_rep.figure_recall,
        missing_tokens=list(dt_rep.missing_tokens),
    )


def _try_capture_output(code: str) -> str:
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _synthesize_target_code(unit: ParagraphUnit) -> SynthesizedUnitCode:
    """단위 문단의 Python/R 코드·표·수식으로부터 학습용 코드 및 검증 테스트를 합성한다."""
    if unit.r_blocks and not unit.python_blocks:
        r_code = "\n\n".join(unit.r_blocks).strip()
        py_code, exp_out, test_code = newbook.translate_r_to_python(r_code)
        return SynthesizedUnitCode(r_code=r_code, target_code=py_code, expected_output=exp_out, test_code=test_code)

    item = _dt_format_unit_as_item(_to_dt_unit(unit), target_lang="python")
    target_code = str(item.get("target_code") or "")
    exp_out = str(item.get("expected_output") or "")
    if unit.python_blocks and not exp_out:
        exp_out = _try_capture_output(target_code)
    return SynthesizedUnitCode(
        r_code=str(item.get("r_code") or ""),
        target_code=target_code,
        expected_output=exp_out,
        test_code=str(item.get("test_code") or ""),
    )


def _format_unit_as_item_dict(unit: ParagraphUnit) -> dict[str, object]:
    """`ParagraphUnit`을 `content_data/*.txt` IR 딕셔너리로 변환한다."""
    item: dict[str, object] = dict(_dt_format_unit_as_item(_to_dt_unit(unit), target_lang="python"))
    synth = _synthesize_target_code(unit)
    item["target_code"] = synth.target_code
    item["test_code"] = synth.test_code
    if synth.expected_output:
        item["expected_output"] = synth.expected_output
    if synth.r_code:
        item["r_code"] = synth.r_code
        item["original_code"] = synth.r_code
        item["original_lang"] = "r"
    return item


def build_content_data_from_pages(
    layout: Layout,
    book_query: str,
    *,
    start: int = 1,
    end: int = 0,
    generate_practice: bool = False,
    force: bool = False,
) -> tuple[int, int]:
    """전사된 `.ocr/<도서>/` 페이지들을 `content_data/<도서>/*.txt` IR로 구조화하고 선택적으로 practice를 생성한다."""
    rel_path, pdf_path = ingest.resolve_book_pdf(layout, book_query)
    ocr_dir = ingest.ocr_output_dir(layout, rel_path, pdf_path)
    if not ocr_dir.is_dir():
        raise FileNotFoundError(f"OCR 결과 디렉터리를 찾을 수 없습니다: {ocr_dir}")

    page_files = resolve_page_files(ocr_dir)
    selected: list[tuple[int, str]] = []
    for pno, fpath in page_files:
        if pno < start or (end > 0 and pno > end):
            continue
        selected.append((pno, fpath.read_text(encoding="utf-8", errors="ignore")))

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
        grouped.setdefault(unit.section_dir, []).append(_format_unit_as_item_dict(unit))

    files_written = 0
    for sec_dir, sec_items in grouped.items():
        target = out_dir / f"{sec_dir}.txt"
        if target.exists() and not force:
            continue
        atomic_write_text(target, format_items_txt(sec_items, header_comment=f"{rel_path} · {sec_dir}"))
        files_written += 1

    init_file = out_dir / "__init__.py"
    if not init_file.exists():
        atomic_write_text(
            init_file,
            f'BOOK = {{"title": {rel_path.name.replace("-", " ")!r}, "track": "python"}}\n',
        )

    if generate_practice:
        from handcrafted.generator import generate_book

        book_obj = (
            find_book(layout, str(rel_path)) if (out_dir / "__init__.py").exists() else make_book(layout, rel_path)
        )
        generate_book(book_obj, book_obj.load().items, root=layout.root, force=force)

    return files_written, len(units)
