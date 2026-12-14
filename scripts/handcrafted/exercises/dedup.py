# ---
# title: handcrafted.exercises.dedup
# description: AST 구조 지문 기반 규칙 폴백 중복 탐지·비코딩 노이즈 판별 및 무손실 보류 격리 엔진
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-15'
# updated_date: '2026-12-15'
# ---
# [왜] 규칙 기반 폴백 합성기가 상용 도서 13권에 65개 보일러플레이트 템플릿의 숫자 변형 사본을 16,992건(93.5%)
#   양산해 학습자가 동일 코드를 반복 타이핑하게 되는 결함을 AST 구조 지문으로 정밀 탐지·격리한다.
#   참고: 마틴 파울러 『리팩터링 2판』(Duplicated Code), 톰 롱 『굳코드 배드코드』 §6,
#   Python ast 모듈 표준 문서 (https://docs.python.org/3/library/ast.html).
# [동작] 숫자·문자열 리터럴을 정규화한 AST 구조 지문(SHA-256)과 알려진 규칙 폴백 심볼 집합으로
#   원문 고유 코드와 보일러플레이트를 분리하고, 보류 대상은 content_data_pending/<도서>/로 무손실 이동한다.
# [확인] scripts/tests/test_curate_llm.py 단위·경계·무손실 격리 테스트 및 arch-fitness 통과.
# [한계] 자체 집필 트랙(*-핸드크래프티드)은 보호 대상으로 자동 제외하며, 보류 항목 재생성은 llm_synthesizer가 담당한다.

"""AST 구조 지문 기반 보일러플레이트 중복 탐지 및 무손실 격리(content_data_pending) 엔진."""

from __future__ import annotations

import ast
import collections
import hashlib
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from handcrafted.loader import parse_items_txt
from handcrafted.paths import Layout

PROTECTED_TRACK_SUFFIX = "-핸드크래프티드"

BOILERPLATE_SYMBOLS: frozenset[str] = frozenset(
    {
        "DeterministicBox",
        "ListNode",
        "Vector2D",
        "absmax_int8_quantize",
        "add_offset",
        "assign_kmeans_clusters",
        "audit_data_quality_and_mask_pii",
        "bayes_posterior",
        "bfs_shortest_hops",
        "binary_search_index",
        "chisq_stat",
        "classify_iris",
        "compare_asymptotic_costs",
        "compute_classification_table_metrics",
        "compute_dpo_reward_margin",
        "compute_entropy_and_gini",
        "compute_rmse_and_rmsle",
        "conv2d_output_shape",
        "count_calls",
        "count_feature_subsets",
        "detect_iqr_outliers_and_scale",
        "evaluate_vector_norm_and_zscore",
        "first_difference_and_stationarity",
        "fit_kmeans_and_silhouette",
        "fit_ols_regression",
        "forward_and_analytical_grad",
        "is_valid_brackets_and_rotate",
        "mul_layer_backward",
        "oneway_anova_f_stat",
        "predict_logistic_prob",
        "query_book_reference_table",
        "retrieve_rag_context",
        "reverse_linked_list",
        "run_chi2_independence_test",
        "run_nonparametric_rank_test",
        "run_oneway_anova",
        "run_r_equivalent",
        "run_two_sample_ttest",
        "sigmoid_and_derivative",
        "sin_higher_order_derivatives",
        "stable_softmax",
        "top_k_with_zip_unpack",
        "two_sample_t_stat",
        "verify_container_interface",
        "windowed_sums",
        "xor_perceptron",
    }
)

_FRONTMATTER_NOISE_RE = re.compile(
    r"(?:표지\s*설명|표지\s*동물은|지은이\s*소개|옮긴이\s*소개|감수자\s*소개|판권|저작권|"
    r"발행일|초판\s*\d+쇄|ISBN|차례|목차|찾아보기|감사의\s*글|추천사|베타리더|머리말|옮긴이의\s*말)",
    re.IGNORECASE,
)


class _StructuralNormalizer(ast.NodeTransformer):
    """숫자·문자열 리터럴을 상수 토큰으로 정규화해 숫자만 바꾼 복제 템플릿을 동일 지문으로 수렴한다."""

    def visit_Constant(self, node: ast.Constant) -> ast.AST:  # noqa: N802
        if isinstance(node.value, (int, float, complex)) and not isinstance(node.value, bool):
            return ast.copy_location(ast.Constant(value=0), node)
        if isinstance(node.value, str):
            return ast.copy_location(ast.Constant(value="STR"), node)
        return node


@dataclass(frozen=True)
class BookCurateStatus:
    """도서별 원문 고유 항목 · 중복 폴백 · 보류 항목 현황."""

    book_name: str
    active_total: int
    unique_real: int
    boilerplate_count: int
    pending_count: int
    protected: bool


@dataclass(frozen=True)
class PruneBookSummary:
    """도서별 중복 폴백 무손실 격리 결과 요약."""

    book_name: str
    kept_real: int
    moved_boilerplate: int
    moved_noise: int
    skipped_protected: bool = False


def pending_root(layout: Layout) -> Path:
    """보류된 폴백 IR 파일 저장 루트(`content_data_pending/`)를 반환한다."""
    return layout.root / "content_data_pending"


def ast_structural_fingerprint(code: str) -> str:
    """Python 코드의 리터럴 무관 AST 구조 SHA-256 지문(16자리 hex)을 산출한다."""
    stripped = code.strip()
    if not stripped:
        return ""
    try:
        tree = ast.parse(stripped)
        normalized = _StructuralNormalizer().visit(tree)
        dumped = ast.dump(normalized, include_attributes=False)
        return hashlib.sha256(dumped.encode("utf-8")).hexdigest()[:16]
    except SyntaxError:
        collapsed = re.sub(r"\s+", " ", stripped)
        return hashlib.sha256(collapsed.encode("utf-8")).hexdigest()[:16]


def extract_defined_symbols(code: str) -> frozenset[str]:
    """코드 최상위에 정의된 함수·비동기 함수·클래스 이름 집합을 반환한다."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return frozenset()
    names = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    return frozenset(names)


_GENERIC_HELPER_SYMBOLS: frozenset[str] = frozenset({"ListNode"})


def _executable_lines(code: str) -> list[str]:
    return [line.strip() for line in code.splitlines() if line.strip() and not line.strip().startswith("#")]


def is_boilerplate_code(code: str) -> bool:
    """정의된 최상위 심볼이 알려진 규칙 폴백 템플릿에 속하는지 판별한다."""
    strict_symbols = BOILERPLATE_SYMBOLS - _GENERIC_HELPER_SYMBOLS
    defined = extract_defined_symbols(code)
    if defined:
        if defined.issubset(BOILERPLATE_SYMBOLS):
            return True
        return bool(defined & strict_symbols)
    return any(f"def {symbol}(" in code or f"class {symbol}" in code for symbol in strict_symbols)


def _is_title_echo_output(expected: str, title_body: str) -> bool:
    if not expected or not title_body or len(expected) < 4:
        return False
    return expected == title_body or expected in title_body or title_body in expected


def is_low_quality_stub(item: dict[str, object]) -> bool:
    """제목 메아리 출력·가짜 capsys 테스트·4줄 이하 빈 껍데기 구(舊) 스텁 여부를 판별한다."""
    code = str(item.get("target_code") or "")
    test_code = str(item.get("test_code") or "")
    expected = str(item.get("expected_output") or "").strip()
    title_body = str(item.get("title") or "").lstrip("0123456789. ").strip()
    if len(_executable_lines(code)) <= 4:
        return True
    if "test_execution(capsys)" in test_code or "def test_" not in test_code:
        return True
    return _is_title_echo_output(expected, title_body)


def has_extracted_book_code(item: dict[str, object]) -> bool:
    """보류 항목이 규칙 폴백이 아닌 실제 원서 발췌 파이썬 코드(5줄 이상)를 담고 있는지 판별한다."""
    code = str(item.get("target_code") or "")
    if not code.strip() or is_boilerplate_code(code):
        return False
    return len(_executable_lines(code)) >= 5


def is_non_coding_noise(title: str, concept: str, *, has_media: bool = False) -> bool:
    """표지 설명·판권·목차·색인·초단문 등 코드 실습 부적합 비코딩 노이즈 여부를 판별한다."""
    combined = f"{title}\n{concept}"
    if _FRONTMATTER_NOISE_RE.search(combined):
        return True
    body = re.sub(r"-\s*\*\*원문 핵심 문단[^:]*:\*\*", "", concept).strip()
    return len(body) < 40 and not has_media


def _read_single_item(file_path: Path) -> dict[str, object] | None:
    try:
        items = parse_items_txt(file_path.read_text(encoding="utf-8", errors="replace"), source_path=file_path)
    except Exception:
        return None
    return items[0] if len(items) == 1 else None


def _scan_corpus_fingerprints(layout: Layout) -> tuple[collections.Counter[str], dict[str, list[tuple[Path, dict[str, object], str]]]]:
    counts: collections.Counter[str] = collections.Counter()
    by_book: dict[str, list[tuple[Path, dict[str, object], str]]] = {}
    if not layout.content_data.is_dir():
        return counts, by_book
    for book_dir in sorted(layout.content_data.iterdir()):
        if not book_dir.is_dir() or book_dir.name.startswith("."):
            continue
        entries: list[tuple[Path, dict[str, object], str]] = []
        for txt_path in sorted(book_dir.glob("*.txt")):
            item = _read_single_item(txt_path)
            if item is None:
                continue
            code = str(item.get("target_code") or "")
            fingerprint = ast_structural_fingerprint(code)
            counts[fingerprint] += 1
            entries.append((txt_path, item, fingerprint))
        by_book[book_dir.name] = entries
    return counts, by_book


def _is_protected_book(book_name: str) -> bool:
    return book_name.endswith(PROTECTED_TRACK_SUFFIX)


def _select_book_names(all_names: list[str], book_query: str | None) -> list[str]:
    if not book_query:
        return all_names
    needle = book_query.strip().lower()
    matched = [name for name in all_names if name.lower() == needle or needle in name.lower()]
    if not matched:
        raise FileNotFoundError(f"대상 도서를 찾을 수 없습니다: {book_query}")
    return matched


def _needs_curation(item: dict[str, object], fingerprint: str, counts: collections.Counter[str], min_dup_count: int) -> bool:
    code = str(item.get("target_code") or "")
    return is_boilerplate_code(code) or counts[fingerprint] >= min_dup_count or is_low_quality_stub(item)


def _count_book_boilerplate(
    entries: list[tuple[Path, dict[str, object], str]],
    counts: collections.Counter[str],
    min_dup_count: int,
) -> int:
    return sum(1 for _, item, fingerprint in entries if _needs_curation(item, fingerprint, counts, min_dup_count))


def curate_status_all(layout: Layout, book_query: str | None = None, *, min_dup_count: int = 2) -> list[BookCurateStatus]:
    """전 도서(또는 지정 도서)의 원문 고유 항목·중복 폴백·보류 항목 현황을 집계한다."""
    counts, by_book = _scan_corpus_fingerprints(layout)
    pend_root = pending_root(layout)
    pending_books = {entry.name for entry in pend_root.iterdir() if entry.is_dir()} if pend_root.is_dir() else set()
    selected = _select_book_names(sorted(set(by_book) | pending_books), book_query)
    statuses: list[BookCurateStatus] = []
    for book_name in selected:
        entries = by_book.get(book_name, [])
        protected = _is_protected_book(book_name)
        boilerplate = 0 if protected else _count_book_boilerplate(entries, counts, min_dup_count)
        pend_dir = pend_root / book_name
        pending_count = sum(1 for _ in pend_dir.glob("*.txt")) if pend_dir.is_dir() else 0
        statuses.append(
            BookCurateStatus(
                book_name=book_name,
                active_total=len(entries),
                unique_real=len(entries) - boilerplate,
                boilerplate_count=boilerplate,
                pending_count=pending_count,
                protected=protected,
            )
        )
    return statuses


def _classify_prune_reason(item: dict[str, object], fingerprint: str, counts: collections.Counter[str], min_dup_count: int) -> str:
    if not _needs_curation(item, fingerprint, counts, min_dup_count):
        return "keep"
    title = str(item.get("title") or "")
    concept = str(item.get("concept") or "")
    has_media = bool(item.get("formulas") or item.get("tables") or item.get("figures") or item.get("r_code"))
    if is_non_coding_noise(title, concept, has_media=has_media):
        return "noise"
    return "boilerplate"


def _prune_single_book(
    layout: Layout,
    book_name: str,
    entries: list[tuple[Path, dict[str, object], str]],
    counts: collections.Counter[str],
    *,
    min_dup_count: int,
    clean_practice: bool,
) -> PruneBookSummary:
    if _is_protected_book(book_name):
        return PruneBookSummary(book_name, len(entries), 0, 0, skipped_protected=True)
    kept = moved_boilerplate = moved_noise = 0
    dest_dir = pending_root(layout) / book_name
    for txt_path, item, fingerprint in entries:
        reason = _classify_prune_reason(item, fingerprint, counts, min_dup_count)
        if reason == "keep":
            kept += 1
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(txt_path), str(dest_dir / txt_path.name))
        moved_noise += int(reason == "noise")
        moved_boilerplate += int(reason == "boilerplate")
    if clean_practice and (moved_boilerplate or moved_noise):
        for stale_dir in (layout.practice / book_name, layout.scripts / book_name):
            if stale_dir.is_dir():
                shutil.rmtree(stale_dir)
    return PruneBookSummary(book_name, kept, moved_boilerplate, moved_noise)


def prune_boilerplate_books(
    layout: Layout,
    *,
    book_query: str | None = None,
    all_books: bool = False,
    min_dup_count: int = 2,
    clean_practice: bool = True,
) -> list[PruneBookSummary]:
    """규칙 폴백·중복 항목을 content_data_pending/<도서>/로 무손실 이동하고 잔여 practice/를 정리한다."""
    if not book_query and not all_books:
        raise ValueError("도서명을 지정하거나 all_books=True를 전달해야 합니다.")
    counts, by_book = _scan_corpus_fingerprints(layout)
    selected = _select_book_names(sorted(by_book), None if all_books else book_query)
    return [
        _prune_single_book(
            layout,
            book_name,
            by_book[book_name],
            counts,
            min_dup_count=min_dup_count,
            clean_practice=clean_practice,
        )
        for book_name in selected
    ]


__all__ = [
    "BOILERPLATE_SYMBOLS",
    "PROTECTED_TRACK_SUFFIX",
    "BookCurateStatus",
    "PruneBookSummary",
    "ast_structural_fingerprint",
    "curate_status_all",
    "extract_defined_symbols",
    "has_extracted_book_code",
    "is_boilerplate_code",
    "is_low_quality_stub",
    "is_non_coding_noise",
    "pending_root",
    "prune_boilerplate_books",
]
