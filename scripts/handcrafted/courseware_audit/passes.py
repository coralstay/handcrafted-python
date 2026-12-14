# ---
# title: handcrafted.courseware_audit.passes
# description: 20회차 코스웨어 감사 패스 레지스트리 및 메타데이터 정제 규칙
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 289줄 거대 분기문(_apply_pass_to_record)을 1~20회차 개별 패스 핸들러와 레지스트리 딕셔너리로 분해해
#   개방-폐쇄 원칙(OCP)과 함수 크기·중첩 한도를 달성하고, _pass_16의 원시 문자열(r"...") 손상·
#   expected_output 임의 덮어쓰기를 tokenize 기반 비원시 리터럴 정밀 수리로 차단하며,
#   제목·절제목 목차 점선 정규식의 이차 역추적(CWE-1333 ReDoS)을 선형 O(N) 스캐너로 제거한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.10 (Replace Conditional with Polymorphism / Extract Function),
#   로버트 C. 마틴 『클린 소프트웨어』 Ch.9 (OCP), 스티브 맥코넬 『Code Complete 2』 §8·§11.7,
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』 Ch.2 (직교성 · 원천 데이터 무훼손 · 성능 복잡도),
#   MITRE CWE-1333, OWASP ASVS v5.0, PEP 701 (https://peps.python.org/pep-0701/).
# [동작] 제목·절제목 정제, 주의사항/단계 합성 헬퍼 및 1~20회차 감사 규칙 레지스트리를 제공하며,
#   apply_pass_to_record()로 단일 레코드에 지정 회차 규칙을 적용한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py 및 피트니스(≤65줄·≤7파라미터·≤3중첩) 통과.
# [한계] 패스 19·20은 디스크 상태 비교를 포함하므로 다중 레코드 모듈의 일괄 저장은 engine.py에서 수행한다.

"""20회차 코스웨어 감사 패스 레지스트리 및 메타데이터 정제 규칙."""

from __future__ import annotations

import copy
import io
import re
import tokenize
from collections.abc import Callable

from handcrafted import exercises, ingest
from handcrafted.courseware_audit.models import (
    CALL_DEF_RE,
    CURATED_TRACKS,
    FAKE_GLOSS_FORMULA_RE,
    FIXED_POINT_SUBPASSES,
    MECHANICAL_STUB_RE,
    NONDETERMINISTIC_CODE_RE,
    NONDETERMINISTIC_OUT_RE,
    AuditPass,
    AuditPassContext,
    CorpusLookup,
    PageContext,
    UnitRecord,
)
from handcrafted.courseware_audit.verifier import detect_syntax_warning, exec_verify_cached
from handcrafted.courseware_audit.writer import is_disk_readme_synced, sync_practice_files

PassHandler = Callable[[UnitRecord, AuditPassContext, int], bool | None]

_DOMAIN_BOOKS_BY_PASS: dict[AuditPass, frozenset[str]] = {
    AuditPass.ALGO_BOOKS: frozenset({"95가지-파이썬-알고리즘-인터뷰", "쓰면서-익히는-알고리즘과-자료구조"}),
    AuditPass.PYTHON_CORE_BOOKS: frozenset({"flunt-python", "초보자를-위한-파이썬-200제"}),
    AuditPass.DEEP_LEARNING_BOOKS: frozenset({"Deep-Learning-from-scratch", "Deep-Learning-from-Scratch-3"}),
    AuditPass.ML_STATS_BOOKS: frozenset({
        "파이썬-머신러닝-완벽가이드",
        "파이썬-한권으로-끝내기-ADP-빅분기-실기대비",
        "통계와-머신러닝-파이썬-코드북",
        "빅데이터분석기사-실기-파이썬",
        "Doing-Data-Science",
    }),
    AuditPass.ADP_LLM_BOOKS: frozenset({"ADP-필기-데이터-분석-전문가", "LLM을-활용한-실전-AI-애플리케이션-개발"}),
}
_BROKEN_TITLE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"https?://\S*$"),
    re.compile(r"문단\s*\d+\s*$"),
    re.compile(r"\[(?:식|그림|표|예제)\s*\d+\s*$"),
    re.compile(r"(?:유의수준|검정통계량|평균|버전|파이썬)\s*\d+\s*$"),
)
_BROKEN_TITLE_PREFIXES = ("|", "$$", "}", "{", "//", "/*", "$ ")
_TOC_DOT_CHARS = frozenset("·.…•")


def _strip_trailing_toc_dots(text: str) -> str:
    """목차 점선과 끝 페이지 번호를 역방향 단일 패스 O(N)으로 제거한다 (CWE-1333 ReDoS 방어)."""
    trimmed = text.rstrip()
    cursor = len(trimmed)
    while cursor > 0 and trimmed[cursor - 1].isdigit():
        cursor -= 1
    while cursor > 0 and trimmed[cursor - 1].isspace():
        cursor -= 1
    dot_end = cursor
    while cursor > 0 and trimmed[cursor - 1] in _TOC_DOT_CHARS:
        cursor -= 1
    if dot_end - cursor >= 3:
        return trimmed[:cursor].strip()
    return trimmed.strip()


def _strip_trailing_slash_page(text: str) -> str:
    trimmed = text.rstrip()
    cursor = len(trimmed)
    while cursor > 0 and trimmed[cursor - 1].isdigit():
        cursor -= 1
    if cursor == len(trimmed):
        return trimmed
    while cursor > 0 and trimmed[cursor - 1].isspace():
        cursor -= 1
    if cursor > 0 and trimmed[cursor - 1] == "/":
        return trimmed[: cursor - 1].strip()
    return trimmed


def _strip_title_decorations(text: str) -> str:
    without_dots = _strip_trailing_toc_dots(text)
    return re.sub(r"^[▶▷■□◆◇●○]+\s*", "", without_dots).strip()


def _extract_first_concept_clause(concept: str) -> str | None:
    in_code_fence = False
    for raw_line in concept.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            in_code_fence = not in_code_fence
            continue
        if in_code_fence or not stripped or stripped.startswith(("- **원문 핵심 문단", "|")):
            continue
        cleaned = re.sub(r"^[-*#>+▶▷■□◆◇●○\s]+", "", stripped).strip()
        cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
        cleaned = re.sub(r"\s*https?://\S+", "", cleaned).strip()
        if len(cleaned) >= 4 and not cleaned.startswith("```"):
            clause = re.split(r"(?<!\d)[.?!。](?!\d)|(?:\s+-\s+)", cleaned)[0].strip()
            return clause if 4 <= len(clause) <= 50 else cleaned[:44].rstrip()
    return None


def _title_needs_replacement(stripped_body: str) -> bool:
    if len(stripped_body) < 3 or "```" in stripped_body or stripped_body.startswith(_BROKEN_TITLE_PREFIXES):
        return True
    return any(pattern.search(stripped_body) for pattern in _BROKEN_TITLE_PATTERNS)


def _select_title_fallback(concept: str, page_context: PageContext | None, page_no: int) -> str:
    candidate = _extract_first_concept_clause(concept)
    if candidate is not None:
        return candidate
    if page_context is not None and page_context.headings:
        return page_context.headings[0][:46]
    if page_context is not None and page_context.first_prose:
        clause = re.split(r"(?<!\d)[.?!。](?!\d)", page_context.first_prose)[0].strip()
        if len(clause) >= 4:
            return clause[:44].rstrip()
    return f"원서 p.{page_no} 핵심 개념과 구현"


def derive_clean_title(
    raw_title: str,
    num_str: str,
    concept: str,
    page_context: PageContext | None,
    page_no: int,
) -> str:
    """깨진 제목(코드펜스·목차 점선·절단 문장 등)을 원문 첫 구절 또는 헤딩으로 복원한다."""
    normalized = " ".join(str(raw_title).splitlines()).strip()
    num_clean = str(num_str).strip()
    prefix = f"{num_clean}. " if num_clean else ""
    body = re.sub(r"^\d+\.\s*", "", normalized).strip()
    stripped_body = _strip_title_decorations(body)

    if not _title_needs_replacement(stripped_body):
        if stripped_body == body:
            return normalized
        return f"{prefix}{stripped_body}" if prefix and not stripped_body.startswith(prefix) else stripped_body

    chosen = _select_title_fallback(concept, page_context, page_no)
    cleaned_chosen = re.sub(r"^\d+\.\s*", "", _strip_title_decorations(chosen)).strip()
    return f"{prefix}{cleaned_chosen}" if prefix else cleaned_chosen


def derive_clean_section_title(raw_section: str, section_dir: str, page_context: PageContext | None) -> str:
    """목차 점선·절단 문장 등으로 오염된 장·절 제목을 정제한다."""
    cleaned = " ".join(str(raw_section).splitlines()).strip()
    cleaned = _strip_trailing_slash_page(_strip_trailing_toc_dots(cleaned))
    cleaned = re.sub(r"(\d+\s*장\.?\s*)[▶▷■□◆◇●○]+\s*", r"\1", cleaned).strip()
    cleaned = re.sub(r"^[▶▷■□◆◇●○]+\s*", "", cleaned).strip()

    chapter_match = re.match(r"^0*(\d+)_", section_dir)
    chapter_prefix = f"{int(chapter_match.group(1))}장" if chapter_match else ""
    is_fragment = len(cleaned) >= 48 or cleaned.endswith(("습", "합니", "입니", "있습", "됩니", "다."))
    is_bare_chapter = bool(re.fullmatch(r"\d+\s*장(?:\.\s*핵심\s*개념)?", cleaned))

    if (is_fragment or is_bare_chapter) and page_context and page_context.active_chapter:
        active = _strip_trailing_slash_page(_strip_trailing_toc_dots(page_context.active_chapter))
        active = re.sub(r"^[▶▷■□◆◇●○]+\s*", "", active).strip()
        if chapter_prefix and not active.startswith(chapter_prefix):
            return f"{chapter_prefix}. {active}"[:54]
        return active[:54]
    if is_fragment and chapter_prefix:
        short_slug = section_dir.split("_", 1)[1].replace("_", " ")[:28].strip() if "_" in section_dir else "핵심 개념"
        return f"{chapter_prefix}. {short_slug}"
    return cleaned


def build_canonical_section_titles(
    records: list[UnitRecord],
    corpus: CorpusLookup,
) -> dict[tuple[str, str], str]:
    """같은 (book_name, section_dir) 내 모든 문항이 단일 정규 section_title을 공유하도록 계산한다."""
    canonical: dict[tuple[str, str], str] = {}
    for record in records:
        section_key = (record.book_name, str(record.raw.get("section_dir", "")))
        if section_key in canonical:
            continue
        raw_section = str(record.raw.get("section_title", "")).strip()
        if record.book_name in CURATED_TRACKS:
            canonical[section_key] = raw_section
            continue
        page_context = corpus.get_page(record.book_name, record.page_no)
        canonical[section_key] = derive_clean_section_title(raw_section, section_key[1], page_context) or raw_section
    return canonical


def synthesize_pitfalls_for_code(target_code: str, book_name: str) -> list[str]:
    """실제 target_code의 라이브러리·구문 특성에 맞는 구체적 학습 주의사항을 도출한다."""
    rules: tuple[tuple[bool, str], ...] = (
        ("torch" in target_code, "PyTorch 역전파 시 기울기가 기본 누적(+=)되므로 학습 루프에서는 매 스텝 zero_grad() 호출과 평가 시 torch.no_grad() 적용을 확인해야 합니다."),
        ("sklearn" in target_code, "데이터 누수(Data Leakage)를 막기 위해 전처리 변환기의 fit()은 훈련 데이터에만 호출하고 검증·테스트 데이터에는 transform()만 적용해야 합니다."),
        ("scipy" in target_code or "statsmodels" in target_code, "검정통계량의 p-value는 귀무가설이 참일 때 관측치 이상의 극단값이 나올 확률이지 귀무가설 자체가 참일 확률이 아님에 유의해야 합니다."),
        ("pandas" in target_code or "pd." in target_code, "Pandas 연산은 위치가 아니라 인덱스(Index) 레이블을 기준으로 자동 정렬되므로 결측 키로 인한 NaN 발생 여부를 항상 점검해야 합니다."),
        ("numpy" in target_code or "np." in target_code, "NumPy 슬라이싱은 기본적으로 원본 메모리를 공유하는 뷰(View)를 반환하므로 원본 보존이 필요하면 .copy()를 명시해야 합니다."),
        ("알고리즘" in book_name, "빈 컬렉션이나 단일 원소 같은 경계 입력(Edge Case)에서 인덱스 범위 초과(IndexError)가 발생하지 않는지 먼저 검증해야 합니다."),
    )
    for matched, message in rules:
        if matched:
            return [message]
    return ["함수의 입력 타입·반환값 계약을 명확히 유지하고 부수효과(Side Effect)로 인해 호출자의 인자가 의도치 않게 변경되지 않도록 주의합니다."]


def synthesize_concrete_steps(title: str, target_code: str, expected_output: str) -> list[str]:
    """target_code의 함수·클래스명과 임포트를 추출해 구체적 타이핑 단계를 구성한다."""
    definitions = CALL_DEF_RE.findall(target_code)
    imports = [
        line.strip()
        for line in target_code.splitlines()
        if line.strip().startswith(("import ", "from ")) and "__future__" not in line
    ]
    import_hint = f" (`{imports[0]}` 등)" if imports else ""
    if definitions:
        defined_names = ", ".join(f"`{name}`" for name in definitions[:2])
        step_one = f"Step 1: 필요한 모듈을 임포트하고{import_hint} 핵심 구현 대상인 {defined_names} 정의부를 작성합니다."
    else:
        step_one = f"Step 1: `{title[:32]}` 실습을 위한 초기 데이터와 모듈 임포트{import_hint}를 작성합니다."
    first_output = expected_output.splitlines()[0][:48] if expected_output else title[:36]
    step_two = f"Step 2: `__main__` 실행 블록에서 핵심 연산 결과를 출력해 예상 출력(`{first_output}`)과 일치하는지 검증합니다."
    return [step_one, step_two]


def _extract_unit_num(raw: dict[str, object]) -> int:
    match = re.search(r"\d+", str(raw.get("num", "1")))
    return int(match.group(0)) if match else 1


def _apply_exercise_spec(raw: dict[str, object], spec: exercises.ContextualExerciseSpec) -> None:
    raw["target_code"] = spec.target_code
    raw["expected_output"] = spec.expected_output
    raw["test_code"] = spec.test_code
    raw["problem"] = spec.problem_note
    raw["pitfalls"] = list(spec.pitfalls)


def _window_context(record: UnitRecord, context: AuditPassContext) -> str:
    return str(record.raw.get("concept", "")) + "\n" + context.corpus.get_window_text(record.book_name, record.page_no)


def _build_exercise_context(
    record: UnitRecord,
    unit_num: int,
    full_context: str,
    *,
    formulas: tuple[str, ...] = (),
    tables: tuple[str, ...] = (),
) -> exercises.ExerciseContext:
    raw = record.raw
    return exercises.ExerciseContext(
        book_name=record.book.rel.name,
        page=record.page_no,
        unit_num=unit_num,
        section_title=str(raw.get("section_title", "")),
        title=str(raw.get("title", "")),
        full_context=full_context,
        formulas=formulas,
        tables=tables,
    )


def _is_curated_record(record: UnitRecord) -> bool:
    return record.book_name in CURATED_TRACKS or record.book.rel.name in CURATED_TRACKS


def _render_execution_test(expected_output: str) -> str:
    return (
        "def test_execution(capsys):\n"
        "    load_main()\n"
        '    runpy.run_path(str(HERE / "main.py"), run_name="__main__")\n'
        "    captured = capsys.readouterr().out.strip()\n"
        f"    assert captured == {expected_output!r}\n"
    )


def _pass_01_titles_and_formulas(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    _ = unit_num
    raw = record.raw
    formulas = list(raw.get("formulas") or [])
    cleaned = [formula for formula in formulas if not FAKE_GLOSS_FORMULA_RE.match(str(formula).strip().strip("$"))]
    if cleaned != formulas:
        if cleaned:
            raw["formulas"] = cleaned
        else:
            raw.pop("formulas", None)
    page_context = context.corpus.get_page(record.book_name, record.page_no)
    new_title = derive_clean_title(
        str(raw.get("title", "")), str(raw.get("num", "")), str(raw.get("concept", "")), page_context, record.page_no
    )
    if new_title != raw.get("title"):
        raw["title"] = new_title


def _pass_02_section_titles(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    _ = unit_num
    raw = record.raw
    section_key = (record.book_name, str(raw.get("section_dir", "")))
    page_context = context.corpus.get_page(record.book_name, record.page_no)
    new_section = context.canonical_section_titles.get(section_key) or derive_clean_section_title(
        str(raw.get("section_title", "")), section_key[1], page_context
    )
    if new_section and new_section != raw.get("section_title"):
        raw["section_title"] = new_section


def _pass_03_problem_context(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    _ = unit_num
    raw = record.raw
    if raw.get("problem"):
        return
    page_context = context.corpus.get_page(record.book_name, record.page_no)
    section_title = str(raw.get("section_title", "핵심 개념"))
    refs_note = f" (원문 참조: {', '.join(page_context.refs[:3])})" if (page_context and page_context.refs) else ""
    raw["problem"] = (
        f"원서 `{section_title}` (p.{record.page_no}{refs_note})의 문맥과 개념을 이해하고, "
        "이에 대응하는 핵심 동작을 파이썬 코드로 직접 구현해 검증합니다."
    )


def _pass_04_formula_exercises(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    raw = record.raw
    if "def evaluate_formula_terms(" not in str(raw.get("target_code", "")):
        return
    exercise_context = _build_exercise_context(
        record,
        unit_num,
        _window_context(record, context),
        formulas=tuple(str(formula) for formula in (raw.get("formulas") or [])),
    )
    _apply_exercise_spec(raw, exercises.synthesize_formula_exercise(exercise_context))


def _pass_05_table_exercises(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    raw = record.raw
    if "def summarize_table(" not in str(raw.get("target_code", "")):
        return
    exercise_context = _build_exercise_context(
        record,
        unit_num,
        _window_context(record, context),
        tables=tuple(str(table) for table in (raw.get("tables") or [])),
    )
    spec = exercises.synthesize_table_exercise(exercise_context)
    if spec is None:
        spec = exercises.synthesize_contextual_exercise(exercise_context)
    _apply_exercise_spec(raw, spec)


def _make_domain_stub_pass(target_books: frozenset[str]) -> PassHandler:
    def _handler(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
        raw = record.raw
        if record.book_name not in target_books and record.book.rel.name not in target_books:
            return
        if "def review_paragraph_concepts(" not in str(raw.get("target_code", "")):
            return
        exercise_context = _build_exercise_context(record, unit_num, _window_context(record, context))
        _apply_exercise_spec(raw, exercises.synthesize_contextual_exercise(exercise_context))

    return _handler


def _pass_11_nondeterministic(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    raw = record.raw
    target_code = str(raw.get("target_code", ""))
    expected_output = str(raw.get("expected_output", ""))
    if not (NONDETERMINISTIC_CODE_RE.search(target_code) or NONDETERMINISTIC_OUT_RE.search(expected_output)):
        return
    concept_text = str(raw.get("concept", ""))
    if target_code.strip() and target_code.strip() not in concept_text:
        raw["concept"] = concept_text.rstrip() + f"\n\n```python\n{target_code.strip()}\n```"
    exercise_context = _build_exercise_context(record, unit_num, _window_context(record, context))
    _apply_exercise_spec(raw, exercises.synthesize_contextual_exercise(exercise_context))


def _pass_12_explicit_stats_apis(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    _ = context
    raw = record.raw
    concept_text = str(raw.get("concept", ""))
    target_code = str(raw.get("target_code", ""))
    if not re.search(r"\b(?:friedmanchisquare|chi2_contingency|f_oneway)\s*\(", concept_text):
        return
    if re.search(r"\b(?:friedmanchisquare|chi2_contingency|f_oneway)\b", target_code):
        return
    exercise_context = _build_exercise_context(record, unit_num, concept_text)
    _apply_exercise_spec(raw, exercises.synthesize_contextual_exercise(exercise_context))


def _pass_13_pitfalls(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    _ = (context, unit_num)
    if not record.raw.get("pitfalls"):
        record.raw["pitfalls"] = synthesize_pitfalls_for_code(str(record.raw.get("target_code", "")), record.book_name)


def _pass_14_concrete_steps(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    _ = (context, unit_num)
    raw = record.raw
    steps = list(raw.get("steps") or [])
    is_generic = not steps or any("원문 문단과 수식·표·도해 해설을 읽습니다" in str(step) for step in steps)
    if is_generic:
        raw["steps"] = synthesize_concrete_steps(
            str(raw.get("title", "")),
            str(raw.get("target_code", "")),
            str(raw.get("expected_output", "")),
        )


def _pass_15_stronger_tests(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    _ = (context, unit_num)
    raw = record.raw
    test_code = str(raw.get("test_code", ""))
    expected_output = str(raw.get("expected_output", "")).strip()
    if "def test_module_loads(" in test_code and expected_output:
        raw["test_code"] = _render_execution_test(expected_output)


_STR_VALID_ESCAPES = frozenset("\\'\"abfnrtvx01234567uUN\n")
_BYTES_VALID_ESCAPES = frozenset("\\'\"abfnrtvx01234567\n")
_FSTRING_START_TOKEN = getattr(tokenize, "FSTRING_START", -1)
_FSTRING_MIDDLE_TOKEN = getattr(tokenize, "FSTRING_MIDDLE", -1)
_FSTRING_END_TOKEN = getattr(tokenize, "FSTRING_END", -1)


def _escape_invalid_sequences_in_body(body: str, *, is_bytes: bool) -> str:
    """비원시 문자열 본문 내부의 잘못된 이스케이프 시퀀스만 안전하게 이중 백슬래시로 수리한다."""
    valid_escapes = _BYTES_VALID_ESCAPES if is_bytes else _STR_VALID_ESCAPES
    output_chars: list[str] = []
    char_index = 0
    length = len(body)
    while char_index < length:
        char = body[char_index]
        if char != "\\" or char_index + 1 >= length:
            output_chars.append(char)
            char_index += 1
            continue
        next_char = body[char_index + 1]
        if next_char == "\r" and char_index + 2 < length and body[char_index + 2] == "\n":
            output_chars.append(body[char_index : char_index + 3])
            char_index += 3
            continue
        output_chars.append(f"\\{next_char}" if next_char in valid_escapes else f"\\\\{next_char}")
        char_index += 2
    return "".join(output_chars)


def _fix_string_token_escapes(token_text: str) -> str:
    """단일 STRING 토큰이 비원시 리터럴인 경우에만 내부 잘못된 이스케이프를 수리한다."""
    quote_index = min((token_text.find(quote_char) for quote_char in ("'", '"') if quote_char in token_text), default=-1)
    if quote_index < 0:
        return token_text
    prefix = token_text[:quote_index]
    if "r" in prefix.lower():
        return token_text
    quote_char = token_text[quote_index]
    delimiter = quote_char * 3 if token_text[quote_index : quote_index + 3] == quote_char * 3 else quote_char
    body = token_text[quote_index + len(delimiter) : -len(delimiter)]
    fixed_body = _escape_invalid_sequences_in_body(body, is_bytes="b" in prefix.lower())
    return f"{prefix}{delimiter}{fixed_body}{delimiter}"


def _collect_escape_replacements(source: str) -> list[tuple[tuple[int, int], tuple[int, int], str]]:
    replacements: list[tuple[tuple[int, int], tuple[int, int], str]] = []
    fstring_raw_stack: list[bool] = []  # ---- 1
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        return []
    for token_info in tokens:
        if token_info.type == _FSTRING_START_TOKEN:
            fstring_raw_stack.append("r" in token_info.string.lower())
        elif token_info.type == _FSTRING_END_TOKEN and fstring_raw_stack:
            fstring_raw_stack.pop()
        elif token_info.type == _FSTRING_MIDDLE_TOKEN and fstring_raw_stack and not fstring_raw_stack[-1]:
            fixed = _escape_invalid_sequences_in_body(token_info.string, is_bytes=False)
            if fixed != token_info.string:
                replacements.append((token_info.start, token_info.end, fixed))
        elif token_info.type == tokenize.STRING:
            fixed = _fix_string_token_escapes(token_info.string)
            if fixed != token_info.string:
                replacements.append((token_info.start, token_info.end, fixed))
    return replacements


def _fix_invalid_escapes_in_code(source: str) -> str:
    """원시 문자열(r"...")·주석을 보존하고 비원시 문자열 토큰 내부의 잘못된 이스케이프만 수리한다."""
    replacements = _collect_escape_replacements(source)
    if not replacements:
        return source
    lines = source.splitlines(keepends=True)
    line_offsets = [0]
    for line in lines:
        line_offsets.append(line_offsets[-1] + len(line))
    chunks: list[str] = []
    cursor = 0
    for (start_line, start_col), (end_line, end_col), replacement in replacements:
        absolute_start = line_offsets[start_line - 1] + start_col
        absolute_end = line_offsets[end_line - 1] + end_col
        chunks.append(source[cursor:absolute_start])
        chunks.append(replacement)
        cursor = absolute_end
    chunks.append(source[cursor:])
    return "".join(chunks)


def _repair_target_code_escapes(record: UnitRecord, context: AuditPassContext) -> None:
    raw = record.raw
    target_code = str(raw.get("target_code", ""))
    _, has_escape_warning = detect_syntax_warning(target_code)
    if not has_escape_warning:
        return
    fixed_code = _fix_invalid_escapes_in_code(target_code)
    if fixed_code == target_code:
        return
    python_executable = context.python_for_book(record.book.rel.name) if context.python_for_book is not None else None
    verify_result = exec_verify_cached(fixed_code, context.exec_cache, python_executable=python_executable)
    ground_truth = str(raw.get("expected_output", "")).strip()
    output_matches = not ground_truth or verify_result.stdout == ground_truth  # ---- 2
    if not (verify_result.ok and not verify_result.has_syntax_warning and output_matches):
        return
    raw["target_code"] = fixed_code
    if not ground_truth and verify_result.stdout:
        raw["expected_output"] = verify_result.stdout
        if "test_execution" in str(raw.get("test_code", "")):
            raw["test_code"] = _render_execution_test(verify_result.stdout)


def _pass_16_hygiene_and_escapes(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    _ = unit_num
    raw = record.raw
    concept_text = str(raw.get("concept", ""))
    cleaned_concept = "\n".join(line for line in concept_text.splitlines() if not ingest.WATERMARK_RE.search(line)).strip()
    if cleaned_concept and cleaned_concept != concept_text:
        raw["concept"] = cleaned_concept
    _repair_target_code_escapes(record, context)


def _pass_17_nonempty_concept(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    _ = unit_num
    raw = record.raw
    if len(str(raw.get("concept", "")).strip()) >= 10:
        return
    page_context = context.corpus.get_page(record.book_name, record.page_no)
    fallback_prose = (
        page_context.first_prose if (page_context and page_context.first_prose) else str(raw.get("title", "핵심 개념"))
    )
    raw["concept"] = f"- **원문 핵심 문단 (p.{record.page_no})**:\n{fallback_prose}"


def _pass_18_exec_verify(record: UnitRecord, context: AuditPassContext, unit_num: int) -> None:
    raw = record.raw
    if raw.get("cases"):
        return
    target_code = str(raw.get("target_code", ""))
    expected_output = str(raw.get("expected_output", "")).strip()
    python_executable = context.python_for_book(record.book.rel.name) if context.python_for_book is not None else None
    verify_result = exec_verify_cached(target_code, context.exec_cache, python_executable=python_executable)
    if verify_result.ok and verify_result.stdout == expected_output and not MECHANICAL_STUB_RE.search(target_code):
        return
    concept_text = str(raw.get("concept", ""))
    if target_code.strip() and not MECHANICAL_STUB_RE.search(target_code) and target_code.strip() not in concept_text:
        raw["concept"] = concept_text.rstrip() + f"\n\n```python\n{target_code.strip()}\n```"
    exercise_context = _build_exercise_context(record, unit_num, _window_context(record, context))
    spec = exercises.synthesize_contextual_exercise(exercise_context)
    _apply_exercise_spec(raw, spec)
    raw["steps"] = synthesize_concrete_steps(str(raw.get("title", "")), spec.target_code, spec.expected_output)


def _pass_19_sync_readme(record: UnitRecord, context: AuditPassContext, unit_num: int) -> bool:
    _ = unit_num
    if is_disk_readme_synced(record):
        return False
    sync_practice_files(record, force_work_files=context.force_work_files)
    record.dirty_in_pass = True
    return True


def _pass_20_fixed_point(record: UnitRecord, context: AuditPassContext, unit_num: int) -> bool:
    _ = unit_num
    before_snapshot = copy.deepcopy(record.raw)
    if not _is_curated_record(record):
        for sub_pass in FIXED_POINT_SUBPASSES:
            apply_pass_to_record(sub_pass, record, context)
    changed = record.raw != before_snapshot or not is_disk_readme_synced(record)
    if changed:
        record.dirty_in_pass = True
    return changed


_PASS_HANDLERS: dict[int, tuple[PassHandler, bool]] = {
    AuditPass.TITLES_AND_FORMULAS: (_pass_01_titles_and_formulas, True),
    AuditPass.SECTION_TITLES: (_pass_02_section_titles, True),
    AuditPass.PROBLEM_CONTEXT: (_pass_03_problem_context, True),
    AuditPass.FORMULA_EXERCISES: (_pass_04_formula_exercises, True),
    AuditPass.TABLE_EXERCISES: (_pass_05_table_exercises, True),
    AuditPass.ALGO_BOOKS: (_make_domain_stub_pass(_DOMAIN_BOOKS_BY_PASS[AuditPass.ALGO_BOOKS]), True),
    AuditPass.PYTHON_CORE_BOOKS: (_make_domain_stub_pass(_DOMAIN_BOOKS_BY_PASS[AuditPass.PYTHON_CORE_BOOKS]), True),
    AuditPass.DEEP_LEARNING_BOOKS: (_make_domain_stub_pass(_DOMAIN_BOOKS_BY_PASS[AuditPass.DEEP_LEARNING_BOOKS]), True),
    AuditPass.ML_STATS_BOOKS: (_make_domain_stub_pass(_DOMAIN_BOOKS_BY_PASS[AuditPass.ML_STATS_BOOKS]), True),
    AuditPass.ADP_LLM_BOOKS: (_make_domain_stub_pass(_DOMAIN_BOOKS_BY_PASS[AuditPass.ADP_LLM_BOOKS]), True),
    AuditPass.NONDETERMINISTIC: (_pass_11_nondeterministic, True),
    AuditPass.EXPLICIT_STATS_APIS: (_pass_12_explicit_stats_apis, True),
    AuditPass.PITFALLS: (_pass_13_pitfalls, False),
    AuditPass.CONCRETE_STEPS: (_pass_14_concrete_steps, True),
    AuditPass.STRONGER_TESTS: (_pass_15_stronger_tests, True),
    AuditPass.HYGIENE_AND_ESCAPES: (_pass_16_hygiene_and_escapes, True),
    AuditPass.NONEMPTY_CONCEPT: (_pass_17_nonempty_concept, False),
    AuditPass.EXEC_VERIFY: (_pass_18_exec_verify, True),
    AuditPass.SYNC_README: (_pass_19_sync_readme, False),
    AuditPass.FIXED_POINT: (_pass_20_fixed_point, False),
}


def apply_pass_to_record(pass_num: int, record: UnitRecord, context: AuditPassContext) -> bool:
    """단일 항목에 pass_num 회차 규칙을 적용하고 변경 시 True(MODIFY), 유지 시 False(KEEP) 반환."""
    entry = _PASS_HANDLERS.get(pass_num)
    if entry is None:
        return False
    handler, skip_curated = entry
    if skip_curated and _is_curated_record(record):
        return False

    before_snapshot = copy.deepcopy(record.raw)
    explicit_result = handler(record, context, _extract_unit_num(record.raw))
    if explicit_result is not None:
        return explicit_result
    changed = record.raw != before_snapshot
    if changed:
        record.dirty_in_pass = True
    return changed


# ======== 노트 ========
# 1 PEP 701 f-string 중첩 원시 여부 추적 상태 머신
#   설명: Python 3.12+의 중첩 f-string 토큰(FSTRING_START/MIDDLE/END)은 스택으로 원시 접두어(`rf"..."`)를 추적해야
#     원시 리터럴 내부 백슬래시를 손상시키지 않고 비원시 문자열의 잘못된 이스케이프만 정확히 수리할 수 있다.
#   관련: https://peps.python.org/pep-0701/, scripts/tests/test_advanced_quality.py
#   개념: Token-Aware Escaping · Raw String Preservation
# 2 기대 출력(Ground Truth) 무훼손 수리 가드
#   설명: 이스케이프 수리 후 실제 실행 결과가 기존 expected_output과 일치할 때만 코드를 갱신해 정답지 변질을 방지한다.
#   관련: 『실용주의 프로그래머』 Ch.2, scripts/tests/test_advanced_quality.py
#   개념: Ground-Truth Preservation Invariant
