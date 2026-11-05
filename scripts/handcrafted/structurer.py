"""2단계 문서 구조 파서: 전사된 페이지(`page_NNNN.md`/`.txt`) -> 챕터·장·절 및 문단 단위 중간 결과물(`content_data/<도서>/*.py`).

원서 PDF에서 전사된 페이지별 마크다운/텍스트(글, 코드, R 코드, 표, 수식, 그림, 차트, 그래프)를 읽어:
1. 챕터(Part/Chapter) · 장(Section) · 절(Subsection) 계층 구조를 파악하고,
2. 페이지 경계에서 절단된 문장·코드·표를 교차 페이지 스티칭(Cross-Page Stitching)으로 복원하며,
3. 절 내부를 의미 있는 문단(Paragraph Unit: 본문 설명 + 수식 + 표 + 도해/그래프 + 코드) 단위로 분할하고,
4. 결정론적 무손실 포함관계 검증기(`verify_content_inclusion`)로 원문 토큰·코드·R코드·표·수식·도해 보존율을 감사한 뒤,
5. 중간 결과물(`content_data/<도서>/<도서>_<PPP>_<LL>.py`) 및 학습자 실습 패키지(`practice/<도서>/<장>/<절_문단>/README.md`)를 생성한다.
"""

from __future__ import annotations

import pprint
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from handcrafted import ingest
from handcrafted.atomic import atomic_write_text
from handcrafted.benchmark import _strip_repl, code_parses, norm_compact, split_parts
from handcrafted.catalog import find_book
from handcrafted.generator import generate_book, render_item_generator_script
from handcrafted.newbook import (
    create_book,
    extract_r_code_from_text,
    translate_r_to_python,
)
from handcrafted.paths import Layout
from handcrafted.sampling import ADP_R_CODE_RE
from handcrafted.schema import slug_from_title

_CHAPTER_HEADING_RE = re.compile(
    r"^\s*(?:#{1,2}\s+)?(?:"
    r"(?:PART|CHAPTER|Chapter|장)\s*0*(\d+)[\s.:：\-]*(.*)|"
    r"제\s*0*(\d+)\s*[장부편][\s.:：\-]*(.*)|"
    r"0*(\d+)\s*장[\s.:：\-]+(.*)"
    r")$"
)
_SECTION_HEADING_RE = re.compile(
    r"^\s*(#{1,4}\s+)?(?:"
    r"0*(\d+)\.(\d+)(?:\.\d+)?[\s.:：\-]+(\S.*)|"
    r"#{1,4}\s+(\S.*)"
    r")$"
)
_FENCE_OPEN_RE = re.compile(r"^\s*```([A-Za-z0-9_+-]*)\s*$")
_FENCE_CLOSE_RE = re.compile(r"^\s*```\s*$")
_TERMINAL_PUNCT_RE = re.compile(r"[.?!。:)\]\"']$")

_FIGURE_FENCE_TAGS = ("figure", "mermaid", "chart", "graph", "graphic")
_PYTHON_FENCE_TAGS = ("", "py", "python", "python3")
_INLINE_MATH_RE = re.compile(r"(?<!\\)\$([^\$\n]{2,80}?)(?<!\\)\$")
_CONTENT_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}|[가-힣]{2,}|\d+\.\d+")


@dataclass
class ParagraphUnit:
    """절(Section) 내부에서 파싱된 단일 문단·실습 단위."""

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
        prose_text = " ".join(self.prose_lines).strip()
        return bool(prose_text or self.python_blocks or self.r_blocks or self.tables or self.formulas or self.figures)


@dataclass
class ContentInclusionReport:
    """원문 페이지 집합(D_raw) 대비 파싱된 문단 단위 집합(∪ u_k)의 결정론적 무손실 포함관계 감사 리포트."""

    passed: bool
    token_recall: float
    code_block_recall: float
    r_block_recall: float
    table_recall: float
    formula_recall: float
    figure_recall: float
    missing_tokens: list[str] = field(default_factory=list)


def _compute_bounded_recall(captured_count: int, raw_count: int) -> float:
    """원문 요소 수가 0이면 1.0, 아니면 상한 1.0으로 제한된 재현율(Recall)을 계산한다."""
    if raw_count <= 0:
        return 1.0
    return min(1.0, captured_count / raw_count)


def verify_content_inclusion(
    page_texts: list[tuple[int, str]],
    units: list[ParagraphUnit],
    *,
    min_token_recall: float = 0.99,
) -> ContentInclusionReport:
    """파싱된 ParagraphUnit 목록이 원문 페이지의 본문 토큰·파이썬 코드·R 코드·표·수식·도해를 빠짐없이 포함하는지 검증한다."""
    raw_python_count = 0
    raw_r_count = 0
    raw_table_count = 0
    raw_formula_count = 0
    raw_figure_count = 0
    raw_tokens: set[str] = set()

    for _, raw_page_text in page_texts:
        is_structured = "```" in raw_page_text or "$$" in raw_page_text
        cleaned_page_text = raw_page_text.strip() if is_structured else ingest.clean_ocr_text(raw_page_text)
        if not cleaned_page_text.strip():
            continue

        page_parts = split_parts(cleaned_page_text, structured=is_structured)
        raw_python_count += len(page_parts.code)
        raw_r_count += sum(1 for language, _ in page_parts.other_code if language == "r")
        raw_table_count += len(page_parts.tables)
        raw_formula_count += len(page_parts.formulas)
        raw_figure_count += len(page_parts.figures)

        for token in _CONTENT_TOKEN_RE.findall(page_parts.text):
            if not ingest.WATERMARK_RE.search(token):
                raw_tokens.add(norm_compact(token))

    unit_python_count = sum(len(unit.python_blocks) for unit in units)
    unit_r_count = sum(len(unit.r_blocks) for unit in units)
    unit_table_count = sum(len(unit.tables) for unit in units)
    unit_formula_count = sum(len(unit.formulas) for unit in units)
    unit_figure_count = sum(len(unit.figures) for unit in units)

    unit_corpus = norm_compact(
        "\n".join(
            "\n".join(
                [unit.title, unit.section_title]
                + unit.prose_lines
                + unit.python_blocks
                + unit.r_blocks
                + unit.tables
                + unit.formulas
                + unit.figures
            )
            for unit in units
        )
    )

    missing_tokens = [token for token in sorted(raw_tokens) if token not in unit_corpus]
    token_recall = (len(raw_tokens) - len(missing_tokens)) / len(raw_tokens) if raw_tokens else 1.0
    python_block_recall = _compute_bounded_recall(unit_python_count, raw_python_count)
    r_block_recall = _compute_bounded_recall(unit_r_count, raw_r_count)
    table_recall = _compute_bounded_recall(unit_table_count, raw_table_count)
    formula_recall = _compute_bounded_recall(unit_formula_count, raw_formula_count)
    figure_recall = _compute_bounded_recall(unit_figure_count, raw_figure_count)

    passed = (
        token_recall >= min_token_recall
        and python_block_recall >= 1.0
        and r_block_recall >= 1.0
        and table_recall >= 1.0
        and formula_recall >= 1.0
        and figure_recall >= 1.0
    )
    return ContentInclusionReport(
        passed=passed,
        token_recall=round(token_recall, 4),
        code_block_recall=round(python_block_recall, 4),
        r_block_recall=round(r_block_recall, 4),
        table_recall=round(table_recall, 4),
        formula_recall=round(formula_recall, 4),
        figure_recall=round(figure_recall, 4),
        missing_tokens=missing_tokens[:20],
    )


def _clean_heading_title(raw: str) -> str:
    """마크다운 기호 및 불필요한 공백을 제거하여 깔끔한 제목 문자열로 정규화한다."""
    stripped_title = re.sub(r"^[#*\-\s]+|[#*\s]+$", "", raw).strip()
    normalized_title = re.sub(r"\s+", " ", stripped_title)[:60]
    return normalized_title or "핵심 개념"


def _derive_unit_title(prose_lines: list[str], fallback: str) -> str:
    """본문 첫 문장 또는 첫 구절에서 문단 단위의 대표 제목을 추출한다."""
    for line in prose_lines:
        cleaned_line = re.sub(r"^[#>*\-\s]+", "", line).strip()
        if len(cleaned_line) >= 4:
            first_clause = re.split(r"[.?!。]|(?:\s+-\s+)", cleaned_line)[0].strip()
            if 4 <= len(first_clause) <= 48:
                return first_clause
            return cleaned_line[:42].rstrip()
    return fallback


def _try_exec_python(code: str) -> tuple[bool, str]:
    """주어진 파이썬 코드가 독립 실행 가능하고 결정론적(Deterministic) 출력을 내는지 확인한다."""
    if not code.strip() or not code_parses(code, allow_fragment=False):
        return False, ""
    if re.search(r"\b(?:input\s*\(|plt\.show\s*\(|time\.sleep\s*\(|urllib|requests\.|socket\.)", code):
        return False, ""
    try:
        proc1 = subprocess.run(
            [sys.executable, "-c", code],
            input="",
            capture_output=True,
            text=True,
            timeout=3,
        )
    except Exception:
        return False, ""
    if proc1.returncode != 0:
        return False, ""
    out1 = proc1.stdout.strip()
    if re.search(r"0x[0-9a-fA-F]{6,}", out1):
        return False, ""
    if re.search(r"\b(?:random|time|datetime|uuid|urandom|randn|randint)\b", code):
        try:
            proc2 = subprocess.run(
                [sys.executable, "-c", code],
                input="",
                capture_output=True,
                text=True,
                timeout=3,
            )
            if proc2.returncode != 0 or proc2.stdout.strip() != out1:
                return False, ""
        except Exception:
            return False, ""
    return True, out1


def _parse_table_cells(table_md: str) -> list[list[str]]:
    """마크다운 표 문자열에서 구분선을 제외한 행·열 셀 텍스트 목록을 파싱한다."""
    rows: list[list[str]] = []
    for raw_line in table_md.splitlines():
        stripped_line = raw_line.strip()
        if not (stripped_line.startswith("|") and stripped_line.endswith("|")):
            continue
        if re.match(r"^\|\s*[:\-| ]+\|\s*$", stripped_line):
            continue
        cells = [cell.strip() for cell in stripped_line.strip("|").split("|")]
        if any(cells):
            rows.append(cells)
    return rows


@dataclass(frozen=True, slots=True)
class SynthesizedUnitCode:
    """문단 단위(ParagraphUnit)로부터 합성된 실습 목표 코드 및 자동 채점 테스트 코드 묶음."""

    r_code: str
    target_code: str
    expected_output: str
    test_code: str

    def __iter__(self):
        yield self.r_code
        yield self.target_code
        yield self.expected_output
        yield self.test_code


def _synthesize_target_code(unit: ParagraphUnit) -> SynthesizedUnitCode:
    """문단 단위의 코드·R코드·수식·표·도해·본문을 바탕으로 SynthesizedUnitCode를 생성한다."""
    unit.title = " ".join(unit.title.splitlines()).strip() or "핵심 개념"
    joined_text = "\n".join(unit.prose_lines + unit.r_blocks)
    r_code = "\n\n".join(unit.r_blocks).strip()
    if not r_code and ADP_R_CODE_RE.search(joined_text):
        r_code = extract_r_code_from_text(joined_text)

    # 1. 원문 파이썬 코드 블록(또는 VLM이 변환한 파이썬 블록)이 있는 경우 우선 실행 검증
    if unit.python_blocks:
        cleaned_blocks = [
            ingest.strip_code_line_numbers(_strip_repl(block)).strip() for block in unit.python_blocks if block.strip()
        ]
        combined_python_code = "\n\n".join(block for block in cleaned_blocks if block)
        execution_succeeded, stdout_text = _try_exec_python(combined_python_code)
        if execution_succeeded and stdout_text:
            target_code = combined_python_code + "\n"
            test_code = (
                "def test_execution(capsys):\n"
                "    load_main()\n"
                '    runpy.run_path(str(HERE / "main.py"), run_name="__main__")\n'
                "    captured = capsys.readouterr().out.strip()\n"
                f"    assert captured == {stdout_text!r}\n"
            )
            return SynthesizedUnitCode(
                r_code=r_code,
                target_code=target_code,
                expected_output=stdout_text,
                test_code=test_code,
            )
        if execution_succeeded and not stdout_text:
            # 함수나 변수 정의만 있고 출력이 없는 경우 실행 확인 래퍼 추가 후 결정론적 출력 재검증
            candidate_code = combined_python_code + '\n\n\nif __name__ == "__main__":\n' + f"    print({unit.title!r})\n"
            ok_wrap, out_wrap = _try_exec_python(candidate_code)
            if ok_wrap and out_wrap == unit.title:
                expected_output = unit.title
                test_code = "def test_module_loads():\n    mod = load_main()\n    assert mod is not None\n"
                return SynthesizedUnitCode(
                    r_code=r_code,
                    target_code=candidate_code,
                    expected_output=expected_output,
                    test_code=test_code,
                )
        # 독립 실행이 불가능한 코드 조각(외부 데이터 의존 등)도 본문 해설에 원문 그대로 보존
        if combined_python_code:
            unit.prose_lines.append(f"```python\n{combined_python_code}\n```")

    # 2. R 코드가 포함된 문단인 경우: 원서 R 코드 보존 + 파이썬 해석·변환 코드 생성
    if r_code:
        target_code, expected_output, test_code = translate_r_to_python(r_code)
        ok_r, out_r = _try_exec_python(target_code)
        if ok_r and out_r == expected_output.strip():
            return SynthesizedUnitCode(
                r_code=r_code,
                target_code=target_code,
                expected_output=expected_output,
                test_code=test_code,
            )

    # 3. 표(Table)가 포함된 문단인 경우: 표 데이터를 파이썬 자료구조로 표현·집계하는 코드 생성
    if unit.tables:
        rows = _parse_table_cells(unit.tables[0])
        if len(rows) >= 2:
            headers = rows[0]
            data_rows = rows[1:5]
            target_code = (
                "def summarize_table() -> tuple[list[str], int]:\n"
                '    """원문 문단의 표(Table) 헤더와 행 데이터를 파이썬 리스트로 구조화한다."""\n'
                f"    headers = {headers!r}\n"
                f"    rows = {data_rows!r}\n"
                "    return headers, len(rows)\n\n\n"
                'if __name__ == "__main__":\n'
                "    cols, row_count = summarize_table()\n"
                '    print(f"columns={len(cols)}, rows={row_count}")\n'
            )
            expected_output = f"columns={len(headers)}, rows={len(data_rows)}"
            test_code = (
                "def test_summarize_table():\n"
                "    mod = load_main()\n"
                "    cols, row_count = mod.summarize_table()\n"
                f"    assert len(cols) == {len(headers)}\n"
                f"    assert row_count == {len(data_rows)}\n"
            )
            return SynthesizedUnitCode(
                r_code=r_code,
                target_code=target_code,
                expected_output=expected_output,
                test_code=test_code,
            )

    # 4. 수식(Formula)이 포함된 문단인 경우: 수식 표현과 핵심 변수를 검증하는 파이썬 코드 생성
    if unit.formulas:
        first_formula = unit.formulas[0].strip().strip("$").strip()
        number_terms = [float(num_str) for num_str in re.findall(r"\b\d+(?:\.\d+)?\b", first_formula)[:3]] or [1.0, 2.0]
        expected_sum = round(sum(number_terms), 4)
        target_code = (
            "def evaluate_formula_terms() -> tuple[str, float]:\n"
            '    """원문 문단의 수식 표현과 핵심 수치 항을 파이썬으로 확인한다."""\n'
            f"    latex_formula = {first_formula!r}\n"
            f"    terms = {number_terms!r}\n"
            "    return latex_formula, round(sum(terms), 4)\n\n\n"
            'if __name__ == "__main__":\n'
            "    formula_str, total = evaluate_formula_terms()\n"
            '    print(f"formula_len={len(formula_str)}, term_sum={total}")\n'
        )
        expected_output = f"formula_len={len(first_formula)}, term_sum={expected_sum}"
        test_code = (
            "def test_evaluate_formula_terms():\n"
            "    mod = load_main()\n"
            "    formula_str, total = mod.evaluate_formula_terms()\n"
            f"    assert len(formula_str) == {len(first_formula)}\n"
            f"    assert total == {expected_sum!r}\n"
        )
        return SynthesizedUnitCode(
            r_code=r_code,
            target_code=target_code,
            expected_output=expected_output,
            test_code=test_code,
        )

    # 5. 그림·차트·그래프(Figure) 또는 일반 개념 문단인 경우: 핵심 개념 키워드/데이터 요약 코드 생성
    prose_joined = " ".join(unit.prose_lines)
    keywords = list(dict.fromkeys(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}|[가-힣]{2,}", prose_joined)))[:4]
    if not keywords:
        keywords = [unit.title]
    target_code = (
        "def review_paragraph_concepts() -> dict[str, object]:\n"
        '    """원문 문단의 핵심 개념 키워드와 절 위치를 파이썬 딕셔너리로 정리한다."""\n'
        "    return {\n"
        f'        "title": {unit.title!r},\n'
        f'        "page": "p.{unit.page}",\n'
        f'        "keywords": {keywords!r},\n'
        "    }\n\n\n"
        'if __name__ == "__main__":\n'
        "    info = review_paragraph_concepts()\n"
        "    print(f\"{info['page']} | {info['title']} ({len(info['keywords'])} keywords)\")\n"
    )
    expected_output = f"p.{unit.page} | {unit.title} ({len(keywords)} keywords)"
    test_code = (
        "def test_review_paragraph_concepts():\n"
        "    mod = load_main()\n"
        "    info = mod.review_paragraph_concepts()\n"
        f'    assert info["page"] == "p.{unit.page}"\n'
        f'    assert len(info["keywords"]) == {len(keywords)}\n'
    )
    return SynthesizedUnitCode(
        r_code=r_code,
        target_code=target_code,
        expected_output=expected_output,
        test_code=test_code,
    )


def _should_stitch_across_page(current_unit: ParagraphUnit | None, next_page_text: str) -> bool:
    """이전 페이지 말미의 문단(current_unit)과 다음 페이지 첫 줄이 페이지 경계에 의해 절단된 연속 문단/코드/표인지 판별한다."""
    if current_unit is None or not current_unit.has_content:
        return False
    non_empty_lines = [line for line in next_page_text.splitlines() if line.strip()]
    if not non_empty_lines:
        return False
    first_line = non_empty_lines[0].strip()
    if _CHAPTER_HEADING_RE.match(first_line) or _SECTION_HEADING_RE.match(first_line):
        return False
    # 1. R 블록 직후 다음 페이지 첫머리에 Python 변환 블록이 이어지는 경우
    if current_unit.r_blocks and not current_unit.python_blocks and first_line.startswith("```python"):
        return True
    # 2. 이전 페이지 마지막 코드 블록이 ':' 로 끝나거나 미완성 구문이고 다음 페이지 첫 블록이 이어지는 경우
    if current_unit.python_blocks and first_line.startswith("```python"):
        last_code_block = current_unit.python_blocks[-1].rstrip()
        if last_code_block.endswith((":", "\\", ",")) or not code_parses(last_code_block, allow_fragment=False):
            return True
    # 3. 이전 페이지 마지막 본문 줄이 종결 문장부호(. ? ! 다. 등) 없이 끝났고 다음 페이지가 일반 평문으로 이어지는 경우
    if (
        current_unit.prose_lines
        and not current_unit.python_blocks
        and not current_unit.tables
        and not current_unit.figures
    ):
        last_prose_line = current_unit.prose_lines[-1].strip()
        if (
            last_prose_line
            and not _TERMINAL_PUNCT_RE.search(last_prose_line)
            and not first_line.startswith(("```", "|", "$$", "#"))
        ):
            return True
    return False


def _flush_table_buffer(table_buffer: list[str], current_unit: ParagraphUnit | None) -> None:
    """누적된 마크다운 표 버퍼를 현재 문단 단위의 표 또는 일반 본문 줄로 반영하고 비운다."""
    if not table_buffer:
        return
    if current_unit is not None:
        if len(table_buffer) >= 2:
            current_unit.tables.append("\n".join(table_buffer))
        else:
            current_unit.prose_lines.extend(table_buffer)
    table_buffer.clear()


def _append_fenced_block(current_unit: ParagraphUnit, fence_tag: str, block_content: str) -> None:
    """펜스 태그 종류(도해, R, 파이썬, 기타)에 맞추어 코드/도해 블록을 문단 단위에 추가한다."""
    if not block_content:
        return
    if fence_tag in _FIGURE_FENCE_TAGS:
        current_unit.figures.append(block_content)
    elif fence_tag == "r":
        current_unit.r_blocks.append(block_content)
    elif fence_tag in _PYTHON_FENCE_TAGS:
        current_unit.python_blocks.append(block_content)
    else:
        current_unit.prose_lines.append(f"```{fence_tag}\n{block_content}\n```")


def parse_pages_into_units(
    page_texts: list[tuple[int, str]],
    *,
    max_prose_chars: int = 650,
    cross_page_stitch: bool = True,
) -> list[ParagraphUnit]:
    """(page_no, markdown_or_txt) 목록을 읽어 챕터·장·절 및 절 내부 문단 단위(ParagraphUnit)로 분할한다."""
    units: list[ParagraphUnit] = []
    current_chapter_num = 1
    current_chapter_title = "1장. 본문 실습"
    current_section_title = "1장. 본문 실습"
    current_section_dir = "01_본문_실습"
    section_unit_sequence: dict[str, int] = {}

    def create_next_unit(page_no: int, line_no: int, title_hint: str = "") -> ParagraphUnit:
        sequence_num = section_unit_sequence.get(current_section_dir, 0) + 1
        section_unit_sequence[current_section_dir] = sequence_num
        return ParagraphUnit(
            page=page_no,
            line=max(1, line_no),
            chapter_num=current_chapter_num,
            section_dir=current_section_dir,
            section_title=current_section_title,
            unit_num=sequence_num,
            title=title_hint or f"{current_section_title} 문단 {sequence_num}",
        )

    current_unit: ParagraphUnit | None = None

    def flush_current_unit() -> None:
        nonlocal current_unit
        if current_unit is not None and current_unit.has_content:
            if not current_unit.title or current_unit.title.endswith(f"문단 {current_unit.unit_num}"):
                current_unit.title = _derive_unit_title(current_unit.prose_lines, current_unit.title)
            units.append(current_unit)
        current_unit = None

    for page_index, (page_no, raw_text) in enumerate(page_texts):
        is_structured = "```" in raw_text or "$$" in raw_text
        cleaned_text = raw_text.strip() if is_structured else ingest.clean_ocr_text(raw_text)
        if not cleaned_text.strip():
            continue

        lines = cleaned_text.splitlines()
        in_fence = False
        fence_tag = ""
        fence_buffer: list[str] = []
        table_buffer: list[str] = []
        math_buffer: list[str] = []
        in_math = False

        for line_number, raw_line in enumerate(lines, 1):
            stripped_line = raw_line.strip()

            # 1. 코드/figure 펜스 내부 처리
            fence_open_match = _FENCE_OPEN_RE.match(raw_line) if not in_fence else None
            if fence_open_match is not None:
                _flush_table_buffer(table_buffer, current_unit)
                in_fence = True
                fence_tag = (fence_open_match.group(1) or "").lower()
                fence_buffer = []
                if current_unit is None:
                    current_unit = create_next_unit(page_no, line_number)
                continue

            if in_fence:
                if _FENCE_CLOSE_RE.match(raw_line):
                    block_content = "\n".join(fence_buffer).strip()
                    if current_unit is not None:
                        _append_fenced_block(current_unit, fence_tag, block_content)
                    in_fence = False
                    fence_tag = ""
                    fence_buffer = []
                else:
                    fence_buffer.append(raw_line)
                continue

            # 2. 블록 수식($$ ... $$) 처리
            if not in_math and stripped_line.startswith("$$"):
                if current_unit is None:
                    current_unit = create_next_unit(page_no, line_number)
                if stripped_line.endswith("$$") and len(stripped_line) > 4:
                    current_unit.formulas.append(stripped_line[2:-2].strip())
                    continue
                in_math = True
                leading_math = stripped_line[2:].strip()
                math_buffer = [leading_math] if leading_math else []
                continue

            if in_math:
                if stripped_line.endswith("$$"):
                    trailing_math = stripped_line[:-2].strip()
                    if trailing_math:
                        math_buffer.append(trailing_math)
                    if current_unit is not None:
                        current_unit.formulas.append("\n".join(math_buffer).strip())
                    in_math = False
                    math_buffer = []
                else:
                    math_buffer.append(raw_line)
                continue

            # 3. 마크다운 표(| ... |) 처리
            if stripped_line.startswith("|") and stripped_line.endswith("|") and stripped_line.count("|") >= 2:
                if current_unit is None:
                    current_unit = create_next_unit(page_no, line_number)
                table_buffer.append(raw_line)
                continue
            elif table_buffer:
                _flush_table_buffer(table_buffer, current_unit)

            # 4. 챕터/장(Chapter) 및 절(Section) 헤딩 감지
            chapter_match = _CHAPTER_HEADING_RE.match(stripped_line)
            if chapter_match:
                flush_current_unit()
                chapter_num_text = (
                    chapter_match.group(1)
                    or chapter_match.group(3)
                    or chapter_match.group(5)
                    or str(current_chapter_num)
                )
                chapter_heading_text = _clean_heading_title(
                    chapter_match.group(2) or chapter_match.group(4) or chapter_match.group(6) or ""
                )
                if chapter_num_text.isdigit():
                    current_chapter_num = int(chapter_num_text)
                current_chapter_title = (
                    f"{current_chapter_num}장. {chapter_heading_text}"
                    if chapter_heading_text
                    else f"{current_chapter_num}장"
                )
                current_section_title = current_chapter_title
                chapter_slug = slug_from_title(chapter_heading_text or f"장_{current_chapter_num}")[:30]
                current_section_dir = f"{current_chapter_num:02d}_{chapter_slug}"
                current_unit = create_next_unit(page_no, line_number, chapter_heading_text or current_chapter_title)
                continue

            section_match = _SECTION_HEADING_RE.match(stripped_line)
            if section_match and len(stripped_line) <= 80:
                has_markdown_hash = bool(section_match.group(1)) or stripped_line.startswith("#")
                if section_match.group(2) and section_match.group(3):
                    chapter_num = int(section_match.group(2))
                    section_num = int(section_match.group(3))
                    section_heading_title = _clean_heading_title(section_match.group(4) or "")
                    is_numbered_section = (
                        1 <= chapter_num <= 30
                        and 1 <= section_num <= 30
                        and not stripped_line.endswith((".", "다.", "요."))
                    )
                    if has_markdown_hash or is_numbered_section:
                        full_section_heading = f"{chapter_num}.{section_num} {section_heading_title}"
                        if current_unit is not None and not current_unit.has_content:
                            current_unit.title = full_section_heading
                            current_unit.line = line_number
                        else:
                            flush_current_unit()
                            if current_chapter_num != chapter_num or current_section_dir == "01_본문_실습":
                                current_chapter_num = chapter_num
                                current_chapter_title = f"{chapter_num}장"
                                current_section_dir = f"{chapter_num:02d}_{slug_from_title(section_heading_title)[:28]}"
                                current_section_title = current_chapter_title
                            current_unit = create_next_unit(page_no, line_number, full_section_heading)
                        continue
                elif section_match.group(5):
                    section_heading_title = _clean_heading_title(section_match.group(5) or "")
                    if current_unit is not None and not current_unit.has_content:
                        current_unit.title = section_heading_title
                        current_unit.line = line_number
                    else:
                        flush_current_unit()
                        current_unit = create_next_unit(page_no, line_number, section_heading_title)
                    continue

            # 5. 빈 줄(문단 경계) 처리: 충분한 분량이나 코드/표/수식이 모였으면 문단 단위 확정
            if not stripped_line:
                if current_unit is not None:
                    prose_char_count = sum(len(line) for line in current_unit.prose_lines)
                    awaiting_python_for_r = bool(current_unit.r_blocks and not current_unit.python_blocks)
                    has_rich_elements = bool(current_unit.python_blocks or current_unit.tables or current_unit.figures)
                    should_split_paragraph = not awaiting_python_for_r and (
                        (has_rich_elements and prose_char_count >= 80) or prose_char_count >= max_prose_chars
                    )
                    if should_split_paragraph:
                        flush_current_unit()
                continue

            # 6. 일반 본문 줄 및 인라인 수식 수집
            if current_unit is None:
                current_unit = create_next_unit(page_no, line_number)
            current_unit.prose_lines.append(stripped_line)
            for inline_math_match in _INLINE_MATH_RE.finditer(stripped_line):
                formula_expr = inline_math_match.group(1).strip()
                has_math_operator = any(op in formula_expr for op in ("=", "\\", "^", "_", "+", "-", "/"))
                if has_math_operator and formula_expr not in current_unit.formulas:
                    current_unit.formulas.append(formula_expr)

        # 페이지 말미에 닫히지 않은 버퍼 반영
        _flush_table_buffer(table_buffer, current_unit)
        if in_fence and fence_buffer and current_unit is not None:
            current_unit.prose_lines.append("\n".join(fence_buffer))
        if in_math and math_buffer and current_unit is not None:
            current_unit.formulas.append("\n".join(math_buffer).strip())

        # 비구조화(.txt) 페이지에서 휴리스틱 코드블록이 감지된 경우 보충
        if (
            "```" not in raw_text
            and current_unit is not None
            and not current_unit.python_blocks
            and not current_unit.r_blocks
        ):
            unstructured_parts = split_parts(cleaned_text, structured=False)
            if ADP_R_CODE_RE.search(cleaned_text):
                extracted_r_code = extract_r_code_from_text(cleaned_text)
                if extracted_r_code:
                    current_unit.r_blocks.append(extracted_r_code)
            elif unstructured_parts.code:
                current_unit.python_blocks.extend(unstructured_parts.code)

        # 교차 페이지 스티칭(Cross-Page Stitching): 다음 페이지와 연속 문단/코드이면 flush 하지 않고 유지
        if cross_page_stitch and (page_index + 1) < len(page_texts):
            next_page_raw_text = page_texts[page_index + 1][1]
            if _should_stitch_across_page(current_unit, next_page_raw_text):
                continue
        flush_current_unit()

    flush_current_unit()
    return units


def _format_unit_as_item_dict(unit: ParagraphUnit) -> dict[str, object]:
    """ParagraphUnit을 content_data ITEMS 스키마 딕셔너리로 변환한다."""
    synthesized_code = _synthesize_target_code(unit)
    prose_body = "\n".join(unit.prose_lines).strip()
    if prose_body:
        prose_body = f"- **원문 핵심 문단 (p.{unit.page} L{unit.line})**:\n{prose_body}"
    else:
        prose_body = f"- **{unit.title}**: 원서 p.{unit.page} L{unit.line}의 핵심 내용과 실습 코드를 학습합니다."

    unit_number_str = f"{unit.unit_num:03d}"
    formatted_title = f"{unit_number_str}. {unit.title}" if not unit.title[0].isdigit() else unit.title
    steps = [
        f"Step 1: README.md의 '{unit.title}' 원문 문단과 수식·표·도해 해설을 읽습니다.",
        "Step 2: README.md의 따라 칠 목표 코드를 보며 main.py에 직접 파이썬 코드를 타이핑합니다.",
    ]
    item: dict[str, object] = {
        "section_dir": unit.section_dir,
        "section_title": unit.section_title,
        "num": unit_number_str,
        "slug": slug_from_title(unit.title)[:36],
        "title": formatted_title,
        "page": f"p.{unit.page}",
        "line": str(unit.line),
        "concept": prose_body,
        "target_code": synthesized_code.target_code,
        "expected_output": synthesized_code.expected_output,
        "test_code": synthesized_code.test_code,
        "steps": steps,
    }
    if synthesized_code.r_code:
        item["r_code"] = synthesized_code.r_code
    if unit.formulas:
        item["formulas"] = list(unit.formulas)
    if unit.tables:
        item["tables"] = list(unit.tables)
    if unit.figures:
        item["figures"] = list(unit.figures)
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
    """도서의 전사된 페이지(.md/.txt)를 챕터·장·절·문단 단위로 파싱해 content_data/<도서>/*.py 중간 결과물을 생성한다.

    반환값: (생성된 페이지 모듈 파일 수, 총 생성된 문단/실습 항목 수)
    """
    try:
        book_rel_path, pdf_path = ingest.resolve_book_pdf(layout, book_query)
        ocr_dir = ingest.ocr_output_dir(layout, book_rel_path, pdf_path)
    except Exception:
        normalized_query = book_query.strip().strip("/")
        book_rel_path = PurePosixPath(normalized_query)
        ocr_dir = layout.contents / book_rel_path / ".ocr" / book_rel_path.name

    page_files = ingest._resolve_page_files(ocr_dir) if ocr_dir.is_dir() else []
    selected_pages = [
        (page_num, page_path.read_text(encoding="utf-8", errors="ignore"))
        for page_num, page_path in page_files
        if page_num >= start and (end <= 0 or page_num <= end)
    ]
    if not selected_pages:
        raise FileNotFoundError(
            f"{layout.rel(ocr_dir)} 에 파싱할 전사 페이지(page_NNNN.md 또는 page_NNNN.txt)가 없습니다. "
            f"먼저 `hc ocr {book_query}` 또는 `hc vlm {book_query}`를 실행하세요."
        )

    book_name = book_rel_path.name
    data_dir, _ = create_book(layout, book_rel_path)
    scripts_dir = layout.scripts / book_name
    scripts_dir.mkdir(parents=True, exist_ok=True)

    if force and start <= 1 and end <= 0:
        for old_data in data_dir.glob(f"{book_name}_*.py"):
            old_data.unlink()
        for old_script in scripts_dir.glob(f"{book_name}_*.py"):
            old_script.unlink()
        practice_book_dir = layout.practice / book_name
        if generate_practice and practice_book_dir.is_dir():
            import shutil

            for child in practice_book_dir.iterdir():
                if child.is_dir():
                    shutil.rmtree(child)

    units = parse_pages_into_units(selected_pages)
    # 페이지 번호(page)별로 같은 페이지에 속한 여러 문단(ParagraphUnit)이 덮어써지지 않도록 line 번호 충돌 방지
    used_page_lines: set[tuple[int, int]] = set()
    files_written = 0
    total_items = 0

    for unit in units:
        line_no = unit.line
        while (unit.page, line_no) in used_page_lines:
            line_no += 1
        used_page_lines.add((unit.page, line_no))
        unit.line = line_no

        item_filename = layout.make_item_filename(book_name, unit.page, unit.line)
        data_file = data_dir / item_filename
        script_file = scripts_dir / item_filename
        if data_file.exists() and not force:
            total_items += 1
            continue

        items_list = [_format_unit_as_item_dict(unit)]
        formatted_items = pprint.pformat(items_list, width=100, sort_dicts=False)
        module_code = (
            f'"""《{book_name}》 p.{unit.page} L{unit.line} 장·절·문단 파싱 중간 데이터."""\n\n'
            f"ITEMS = {formatted_items}\n"
        )
        atomic_write_text(data_file, module_code)

        script_code = render_item_generator_script(book_name, unit.page, unit.line)
        atomic_write_text(script_file, script_code)
        script_file.chmod(script_file.stat().st_mode | 0o111)
        files_written += 1
        total_items += 1

    if generate_practice and total_items > 0:
        from handcrafted import doctree_bridge

        book_obj = find_book(layout, book_name)
        load_report = book_obj.load()
        if load_report.ok:
            generate_book(book_obj, load_report.items, root=layout.root, force=force)
            doctree_bridge.practice_backfill(book_obj.practice_dir)

    return files_written, total_items
