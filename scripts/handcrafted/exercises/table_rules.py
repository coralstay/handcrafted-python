# ---
# title: handcrafted.exercises.table_rules
# description: 마크다운 표 파싱 및 도서 표 맥락 맞춤형 실습 합성 모듈
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 마크다운 표 파싱과 표 기반 실습 합성을 독립 모듈로 분리해 단일 책임 원칙(SRP)을 확보하고,
#   호스트 코드와 학습자 생성 코드 템플릿 모두의 축약 변수명(tp/fp/fn/tn/p/r/rec/val)을 명확히 개명하며,
#   알고리즘 빈 양식표 판별 정규식(`아이디어.*시간.*공간`)의 이차 역추적(CWE-1333 ReDoS)을 선형 O(N) 부분문자열 탐색으로 교체한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.6 (Extract Module / Split Phase),
#   더스틴 보즈웰·트레버 파우커 『읽기 쉬운 코드』 Ch.2~3 (모호한 약어 제거),
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(성능·알고리즘 복잡도 추정),
#   MITRE CWE-1333, OWASP ASVS v5.0, PEP 8 (https://peps.python.org/pep-0008/#naming-conventions).
# [동작] 파이프 표를 행·열 배열로 파싱한 뒤 알고리즘 빈 양식표는 None으로 위임하고,
#   혼동행렬 표는 정밀도·재현율·F1 계산으로, 일반 데이터 표는 레코드 투영 코드로 합성한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_advanced_quality.py 전수 통과.
# [한계] 셀 내부 파이프 이스케이프(\|)가 포함된 복합 GFM 표는 단순 분할로 처리한다.

"""마크다운 표 파싱 및 도서 표 맥락 맞춤형 실습 합성 모듈."""

from __future__ import annotations

import re
from collections.abc import Sequence

from handcrafted.exercises.models import ContextualExerciseSpec, ExerciseContext


def parse_markdown_table(table_markdown: str) -> list[list[str]]:
    """파이프 구분 마크다운 표를 정제된 셀 2차원 리스트로 파싱한다."""
    rows: list[list[str]] = []
    for raw_line in table_markdown.splitlines():
        stripped_line = raw_line.strip()
        if not (stripped_line.startswith("|") and stripped_line.endswith("|")):
            continue
        if re.match(r"^\|\s*[:\-| ]+\|\s*$", stripped_line):
            continue
        cells = [re.sub(r"<br\s*/?>|\*\*", " ", cell).strip() for cell in stripped_line.strip("|").split("|")]
        if any(cells):
            rows.append(cells)
    return rows


_parse_md_table = parse_markdown_table


def _deduplicate_headers(raw_header_row: list[str]) -> list[str]:
    """중복·빈 컬럼명을 고유한 헤더 이름으로 정규화한다."""
    raw_headers = [header.strip() or f"col_{index}" for index, header in enumerate(raw_header_row[:5])]
    unique_headers: list[str] = []
    seen_header_counts: dict[str, int] = {}
    for header in raw_headers:
        occurrence = seen_header_counts.get(header, 0)
        seen_header_counts[header] = occurrence + 1
        unique_headers.append(header if occurrence == 0 else f"{header}_{occurrence + 1}")
    return unique_headers


def _build_confusion_matrix_spec(page: int) -> ContextualExerciseSpec:
    true_positives = 40 + (page % 5) * 2
    false_positives = 10
    false_negatives = 5
    true_negatives = 45
    precision = round(true_positives / (true_positives + false_positives), 4)
    recall = round(true_positives / (true_positives + false_negatives), 4)
    f1_score = round(2 * precision * recall / (precision + recall), 4)
    code = (
        "def compute_classification_table_metrics(\n"
        "    true_positives: int, false_positives: int, false_negatives: int, true_negatives: int\n"
        ") -> tuple[float, float, float]:\n"
        '    """오분류표(Confusion Matrix) 빈도로부터 정밀도(Precision), 재현율(Recall), F1 점수를 계산한다."""\n'
        "    precision = true_positives / (true_positives + false_positives)\n"
        "    recall = true_positives / (true_positives + false_negatives)\n"
        "    f1_score = 2.0 * precision * recall / (precision + recall)\n"
        "    return round(precision, 4), round(recall, 4), round(f1_score, 4)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    precision, recall, f1_score = compute_classification_table_metrics("
        f"{true_positives}, {false_positives}, {false_negatives}, {true_negatives})\n"
        '    print(f"precision={precision}, recall={recall}, f1={f1_score}")\n'
    )
    expected = f"precision={precision}, recall={recall}, f1={f1_score}"
    test = (
        "def test_compute_classification_table_metrics():\n"
        "    mod = load_main()\n"
        f"    assert mod.compute_classification_table_metrics("
        f"{true_positives}, {false_positives}, {false_negatives}, {true_negatives}) == "
        f"({precision}, {recall}, {f1_score})\n"
    )
    return ContextualExerciseSpec(
        topic_tag="table_confusion_metrics",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{page}의 분류 평가표를 바탕으로 정밀도·재현율·F1 조화평균을 직접 산출합니다.",
        pitfalls=(
            "불균형 데이터셋에서는 정확도(Accuracy)만 보면 소수 클래스 탐지 실패를 놓치므로 정밀도와 재현율의 조화평균인 F1을 함께 확인해야 합니다.",
        ),
    )


def _build_record_projection_spec(page: int, rows: list[list[str]]) -> ContextualExerciseSpec | None:
    headers = _deduplicate_headers(rows[0])
    column_count = len(headers)
    clean_rows: list[list[str]] = []
    for row in rows[1:5]:
        padded = (row + [""] * column_count)[:column_count]
        clean_rows.append([cell[:36] for cell in padded])
    if not clean_rows:
        return None

    first_key = headers[0]
    first_value = clean_rows[0][0]
    non_empty_cells = sum(1 for row in clean_rows for cell in row if cell.strip())
    code = (
        "def query_book_reference_table() -> tuple[list[str], str, int]:\n"
        '    """원문 표 데이터를 딕셔너리 레코드 리스트로 변환하고 첫 행 대표 키값과 유효 셀 개수를 집계한다."""\n'
        f"    headers = {headers!r}\n"
        f"    rows = {clean_rows!r}\n"
        "    records = [dict(zip(headers, row)) for row in rows]\n"
        "    filled_cells = sum(1 for record in records for cell_value in record.values() if cell_value.strip())\n"
        f"    return headers, records[0][{first_key!r}], filled_cells\n\n\n"
        'if __name__ == "__main__":\n'
        "    columns, top_entry, filled_cells = query_book_reference_table()\n"
        '    print(f"cols={len(columns)}, first={top_entry}, filled_cells={filled_cells}")\n'
    )
    expected = f"cols={len(headers)}, first={first_value}, filled_cells={non_empty_cells}"
    test = (
        "def test_query_book_reference_table():\n"
        "    mod = load_main()\n"
        "    columns, top_entry, filled_cells = mod.query_book_reference_table()\n"
        f"    assert columns == {headers!r}\n"
        f"    assert top_entry == {first_value!r}\n"
        f"    assert filled_cells == {non_empty_cells}\n"
    )
    return ContextualExerciseSpec(
        topic_tag="table_record_projection",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{page}에 수록된 비교·요약 표를 `dict(zip(headers, row))` 레코드 구조로 변환해 핵심 항목을 검증합니다.",
        pitfalls=(
            "zip(headers, row) 변환 시 행마다 열 개수가 다르면 짧은 쪽 기준으로 잘리므로 전처리 시 열 개수를 먼저 정규화해야 합니다.",
        ),
    )


def _has_ordered_terms(text: str, terms: tuple[str, ...]) -> bool:
    """지정 용어들이 텍스트 내에서 순서대로 등장하는지 선형 O(N)으로 판별한다 (CWE-1333 ReDoS 방어)."""
    cursor = 0
    for term in terms:
        found = text.find(term, cursor)
        if found < 0:
            return False
        cursor = found + len(term)
    return True


def _is_blank_algo_worksheet(rows: list[list[str]], flat_table_text: str) -> bool:
    return (
        len(rows) < 2
        or _has_ordered_terms(flat_table_text, ("제한사항", "아이디어"))
        or _has_ordered_terms(flat_table_text, ("아이디어", "시간", "공간"))
    )


def synthesize_table_exercise(
    context: ExerciseContext | None = None,
    *,
    page: int = 1,
    full_context: str = "",
    tables: Sequence[str] = (),
    **legacy_kwargs: str | None,  # ---- 1
) -> ContextualExerciseSpec | None:
    """표 문단을 분석해 빈 양식표는 None으로 위임하고 실제 데이터 표는 구조화 분석 실습으로 합성한다."""
    if legacy_kwargs:
        unknown = set(legacy_kwargs) - {"full_ctx"}
        if unknown:
            raise TypeError(f"synthesize_table_exercise() got unexpected keyword arguments: {sorted(unknown)}")
    legacy_context = legacy_kwargs.get("full_ctx")
    effective_page = context.page if context is not None else page
    effective_context = (
        context.full_context if context is not None else (legacy_context if legacy_context is not None else full_context)
    )
    effective_tables = context.tables if context is not None else tuple(tables)
    rows = parse_markdown_table(effective_tables[0]) if effective_tables else []
    flat_table_text = " ".join(" ".join(row) for row in rows)
    if _is_blank_algo_worksheet(rows, flat_table_text):  # ---- 2
        return None
    if re.search(r"정밀도|재현율|민감도|특이도|TP|FP|FN|혼동\s*행렬|오분류표", effective_context + " " + flat_table_text, re.I):
        return _build_confusion_matrix_spec(effective_page)
    return _build_record_projection_spec(effective_page, rows)


# ======== 노트 ========
# 1 하위 호환 키워드 별칭(full_ctx)
#   설명: 기존 context_exercises.synthesize_table_exercise(..., full_ctx=...) 호출자와의 호환을 위해 deprecated 별칭을 유지한다.
#   관련: scripts/handcrafted/context_exercises.py, 『레거시코드활용전략』 Ch.4
#   개념: Backward-Compatible Deprecated Alias
# 2 알고리즘 빈 양식표 위임 가드
#   설명: 제한사항·아이디어·시간/공간 복잡도만 나열된 빈 워크시트 표는 표 투영 대신 문맥 기반 실습 합성기로 위임한다.
#   관련: scripts/handcrafted/courseware_audit/passes.py
#   개념: Guard Clause · Delegation
