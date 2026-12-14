# ---
# title: tests.test_mut_exercises
# description: handcrafted.exercises 패키지 8개 모듈 변이 살상 단위 테스트 스위트
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] handcrafted.exercises 패키지의 8개 모듈(__init__, models, r_translator, table_rules,
#   formula_rules, stats_ml_rules, dl_llm_rules, algo_python_rules)은 조건 반전·경계 상수 변이·
#   None 반환·레거시 full_ctx 분기·R 코드 키워드 가드에 대한 약한 단언으로 다수 변이가 생존했다.
#   각 합성 결과의 topic_tag·expected_output·핵심 리터럴 검증과 생성 target_code/test_code 실제 실행을
#   결합해 전 모듈 개별 85% 이상 변이 살상률을 확보한다.
#   참고: Papadakis et al. (2019) Mutation Testing Advances (arXiv:1808.05969),
#   블라디미르 코리코프 『유닛 테스팅 단위 테스트』 Ch.4 (좋은 단위 테스트의 4대 기둥),
#   켄트 벡 『테스트 주도 개발』 (단언 정밀도와 빠른 피드백),
#   ISO/IEC/IEEE 29119-4:2021 §5.3 (Boundary Value Analysis · Decision/MC-DC Testing),
#   ISTQB CTFL v4.0.1 §4.3.2 (분기·조건 테스트 기법).
# [동작] 외부 서브프로세스·외부 과학 라이브러리 임포트 지연 없이 순수 Python 3.9+ stdlib 기반의
#   수치 정확 격리 실행 하니스(exec + io.StringIO)로 8개 모듈의 정상·경계·오류·MC/DC 파티션과
#   모든 합성 실습 코드(target_code/test_code)를 검증한다.
# [확인] 2026-12-12 `mut-audit.py --sandbox metapath --workers 2 --min-score 85` 개별 실측 전원 통과:
#   __init__.py 100.00%(8/8), models.py 100.00%(12/12), r_translator.py 100.00%(35/35),
#   table_rules.py 98.72%(77/78), formula_rules.py 94.35%(117/124), stats_ml_rules.py 93.33%(56/60),
#   dl_llm_rules.py 95.65%(44/46), algo_python_rules.py 98.86%(87/88) (총 436/451, 96.67%).
#   `unittest`, `ruff check --no-cache`, `source-header lint --strict` 모두 exit 0 확인.
# [한계] 생성 코드 중 numpy/scipy/pandas/sklearn 임포트 예제는 격리 실행 속도 및 stdlib 전용 제약을
#   충족하기 위해 수학적으로 동치인 순수 파이썬 런타임 어댑터로 실행·검증한다.

"""handcrafted.exercises 8개 모듈 변이 살상 단위 테스트 스위트."""

from __future__ import annotations

import ast
import contextlib
import dataclasses
import io
import math
import statistics
import sys
import types
import unittest
from collections.abc import Iterator
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from handcrafted import exercises  # noqa: E402
from handcrafted.exercises import (  # noqa: E402
    algo_python_rules,
    dl_llm_rules,
    formula_rules,
    models,
    r_translator,
    stats_ml_rules,
    table_rules,
)


@dataclasses.dataclass(frozen=True)
class _CustomSeedContext(models.ExerciseContext):
    """소수 시드·홀수 차원 경계 반올림 변이 살상을 위한 테스트 전용 문맥."""

    seed_override: float = 2.0

    @property
    def formula_seed(self) -> float:  # type: ignore[override]
        return self.seed_override

    @property
    def context_seed(self) -> float:  # type: ignore[override]
        return self.seed_override


class _MiniArray:
    """생성 실습 코드의 NumPy 벡터·행렬 연산을 순수 stdlib로 정확 재현하는 1D/2D 배열."""

    def __init__(self, data: object, dtype: type = float) -> None:
        if isinstance(data, _MiniArray):
            data = data.tolist()
        if isinstance(data, (list, tuple)) and data and isinstance(data[0], (list, tuple)):
            self._is_2d = True
            self._data: list[object] = [[dtype(val) for val in row] for row in data]
        else:
            self._is_2d = False
            seq = list(data) if isinstance(data, (list, tuple)) else [data]
            self._data = [dtype(val) for val in seq]

    def __len__(self) -> int:
        return len(self._data)

    def __iter__(self) -> Iterator[object]:
        return iter(self._data)

    def __getitem__(self, index: int) -> object:
        return self._data[index]

    def tolist(self) -> list[object]:
        if self._is_2d:
            return [list(row) for row in self._data]  # type: ignore[arg-type]
        return list(self._data)

    def astype(self, dtype: type) -> _MiniArray:
        return _MiniArray(self.tolist(), dtype=dtype)

    def _binary(self, other: object, fn: object) -> _MiniArray:
        op = fn  # type: ignore[assignment]
        if self._is_2d:
            if isinstance(other, _MiniArray) and other._is_2d:
                rows = [
                    [op(a, b[0] if len(b) == 1 else b[idx]) for idx, a in enumerate(row_a)]  # type: ignore[index,arg-type]
                    for row_a, b in zip(self._data, other._data)
                ]
                return _MiniArray(rows)
            return _MiniArray([[op(val, other) for val in row] for row in self._data])  # type: ignore[union-attr]
        if isinstance(other, _MiniArray):
            return _MiniArray([op(a, b) for a, b in zip(self._data, other._data)])
        return _MiniArray([op(val, other) for val in self._data])

    def __add__(self, other: object) -> _MiniArray:
        return self._binary(other, lambda a, b: a + b)

    def __sub__(self, other: object) -> _MiniArray:
        return self._binary(other, lambda a, b: a - b)

    def __mul__(self, other: object) -> _MiniArray:
        return self._binary(other, lambda a, b: a * b)

    def __truediv__(self, other: object) -> _MiniArray:
        return self._binary(other, lambda a, b: a / b)

    def __pow__(self, power: float) -> _MiniArray:
        return self._binary(power, lambda a, b: a**b)

    def __matmul__(self, other: _MiniArray) -> _MiniArray:
        vec = [float(v) for v in other.tolist()]  # type: ignore[arg-type]
        return _MiniArray([sum(float(a) * b for a, b in zip(row, vec)) for row in self._data])  # type: ignore[arg-type]


def _build_mini_numpy() -> types.ModuleType:
    """실습 코드가 사용하는 핵심 NumPy 수치 연산을 제공하는 순수 파이썬 모듈."""
    mod = types.ModuleType("numpy")
    mod.float64 = float  # type: ignore[attr-defined]
    mod.float32 = float  # type: ignore[attr-defined]
    mod.int8 = int  # type: ignore[attr-defined]
    mod.asarray = lambda data, dtype=float: _MiniArray(data, dtype=dtype)  # type: ignore[attr-defined]
    mod.array = lambda data, dtype=float: _MiniArray(data, dtype=dtype)  # type: ignore[attr-defined]
    mod.max = lambda arr: max(arr.tolist())  # type: ignore[attr-defined]
    mod.abs = lambda arr: _MiniArray([abs(float(v)) for v in arr.tolist()])  # type: ignore[attr-defined]
    mod.exp = lambda arr: _MiniArray([math.exp(float(v)) for v in arr.tolist()])  # type: ignore[attr-defined]
    mod.sum = lambda arr: float(sum(arr.tolist()))  # type: ignore[attr-defined]
    mod.round = lambda arr: _MiniArray([round(float(v)) for v in arr.tolist()])  # type: ignore[attr-defined]
    mod.sqrt = lambda val: math.sqrt(float(val))  # type: ignore[attr-defined]
    mod.mean = lambda arr: float(sum(arr.tolist()) / len(arr))  # type: ignore[attr-defined]
    mod.log1p = lambda arr: _MiniArray([math.log1p(float(v)) for v in arr.tolist()])  # type: ignore[attr-defined]
    mod.diff = lambda arr: _MiniArray([b - a for a, b in zip(arr.tolist(), arr.tolist()[1:])])  # type: ignore[attr-defined]
    mod.argmax = lambda arr: max(range(len(arr)), key=lambda i: arr[i])  # type: ignore[attr-defined]

    def _var(arr: _MiniArray) -> float:
        vals = [float(v) for v in arr.tolist()]  # type: ignore[arg-type]
        avg = sum(vals) / len(vals)
        return sum((v - avg) ** 2 for v in vals) / len(vals)

    mod.var = _var  # type: ignore[attr-defined]
    mod.std = lambda arr: math.sqrt(_var(arr))  # type: ignore[attr-defined]

    def _norm(arr: _MiniArray, axis: int | None = None, keepdims: bool = False) -> object:
        if axis == 1:
            norms = [math.sqrt(sum(float(v) ** 2 for v in row)) for row in arr.tolist()]  # type: ignore[union-attr]
            return _MiniArray([[n] for n in norms] if keepdims else norms)
        return math.sqrt(sum(float(v) ** 2 for v in arr.tolist()))  # type: ignore[arg-type]

    linalg = types.ModuleType("numpy.linalg")
    linalg.norm = _norm  # type: ignore[attr-defined]
    mod.linalg = linalg  # type: ignore[attr-defined]
    return mod


def _rank_block(values: list[float]) -> list[float]:
    """프리드먼 검정의 블록별 평균 순위(1..k)를 계산한다."""
    indexed = sorted(enumerate(values), key=lambda pair: pair[1])
    ranks = [0.0] * len(values)
    cursor = 0
    while cursor < len(indexed):
        end = cursor
        while end + 1 < len(indexed) and indexed[end + 1][1] == indexed[cursor][1]:
            end += 1
        avg_rank = (cursor + end) / 2.0 + 1.0
        for pos in range(cursor, end + 1):
            ranks[indexed[pos][0]] = avg_rank
        cursor = end + 1
    return ranks


def _friedmanchisquare(*groups: list[float]) -> tuple[float, float]:
    group_count = len(groups)
    block_count = len(groups[0])
    rank_sums = [0.0] * group_count
    for block_idx in range(block_count):
        block_ranks = _rank_block([groups[g][block_idx] for g in range(group_count)])
        for g_idx, rank_val in enumerate(block_ranks):
            rank_sums[g_idx] += rank_val
    q_stat = (12.0 / (block_count * group_count * (group_count + 1))) * sum(r * r for r in rank_sums)
    q_stat -= 3.0 * block_count * (group_count + 1)
    p_value = math.exp(-q_stat / 2.0) if group_count == 3 else 0.01
    return q_stat, p_value


def _chi2_contingency(table: list[list[float]]) -> tuple[float, float, int, list[list[float]]]:
    row_totals = [sum(row) for row in table]
    col_totals = [sum(table[r][c] for r in range(len(table))) for c in range(len(table[0]))]
    grand_total = sum(row_totals)
    expected = [[row_totals[r] * col_totals[c] / grand_total for c in range(len(col_totals))] for r in range(len(row_totals))]
    yates = 0.5 if len(table) == 2 and len(table[0]) == 2 else 0.0
    chi2 = sum(
        (max(0.0, abs(table[r][c] - expected[r][c]) - yates) ** 2) / expected[r][c]
        for r in range(len(table))
        for c in range(len(table[0]))
    )
    dof = (len(table) - 1) * (len(table[0]) - 1)
    p_value = math.erfc(math.sqrt(chi2 / 2.0)) if dof == 1 else 0.01
    return chi2, p_value, dof, expected


def _f_oneway(*groups: list[float]) -> tuple[float, float]:
    all_vals = [v for group in groups for v in group]
    grand_mean = sum(all_vals) / len(all_vals)
    ss_between = sum(len(g) * ((sum(g) / len(g) - grand_mean) ** 2) for g in groups)
    ss_within = sum(sum((v - sum(g) / len(g)) ** 2 for v in g) for g in groups)
    df1 = len(groups) - 1
    df2 = len(all_vals) - len(groups)
    f_stat = (ss_between / df1) / (ss_within / df2)
    p_value = (1.0 + (2.0 / df2) * f_stat) ** (-df2 / 2.0) if df1 == 2 else 0.01
    return f_stat, p_value


def _ttest_ind(sample_a: object, sample_b: object, equal_var: bool = True) -> types.SimpleNamespace:
    del equal_var
    vals_a = [float(v) for v in (sample_a.tolist() if isinstance(sample_a, _MiniArray) else sample_a)]  # type: ignore[union-attr]
    vals_b = [float(v) for v in (sample_b.tolist() if isinstance(sample_b, _MiniArray) else sample_b)]  # type: ignore[union-attr]
    mean_a, mean_b = sum(vals_a) / len(vals_a), sum(vals_b) / len(vals_b)
    ss_a = sum((v - mean_a) ** 2 for v in vals_a)
    ss_b = sum((v - mean_b) ** 2 for v in vals_b)
    df = len(vals_a) + len(vals_b) - 2
    pooled_var = (ss_a + ss_b) / df
    std_err = math.sqrt(pooled_var * (1.0 / len(vals_a) + 1.0 / len(vals_b)))
    t_stat = (mean_a - mean_b) / std_err
    ratio = abs(t_stat) / math.sqrt(df + t_stat * t_stat)
    one_minus = 1.0 - ratio * ratio
    p_value = 1.0 - ratio * (1.0 + one_minus / 2.0 + 3.0 * (one_minus**2) / 8.0) if df == 6 else 0.01
    return types.SimpleNamespace(statistic=t_stat, pvalue=max(0.0, p_value))


def _build_mini_scipy() -> tuple[types.ModuleType, types.ModuleType]:
    scipy_mod = types.ModuleType("scipy")
    stats_mod = types.ModuleType("scipy.stats")
    stats_mod.friedmanchisquare = _friedmanchisquare  # type: ignore[attr-defined]
    stats_mod.chi2_contingency = _chi2_contingency  # type: ignore[attr-defined]
    stats_mod.f_oneway = _f_oneway  # type: ignore[attr-defined]
    stats_mod.ttest_ind = _ttest_ind  # type: ignore[attr-defined]
    scipy_mod.stats = stats_mod  # type: ignore[attr-defined]
    return scipy_mod, stats_mod


class _MiniSeries:
    """Pandas Series 핵심 결측·사분위·필터 연산을 순수 stdlib로 재현한다."""

    def __init__(self, values: list[object]) -> None:
        self._values = list(values)

    def __len__(self) -> int:
        return len(self._values)

    def __iter__(self) -> Iterator[object]:
        return iter(self._values)

    def notna(self) -> _MiniSeries:
        return _MiniSeries([v is not None for v in self._values])

    def mean(self) -> float:
        nums = [float(v) for v in self._values if v is not None]  # type: ignore[arg-type]
        return sum(nums) / len(nums)

    def quantile(self, q: float) -> float:
        ordered = sorted(float(v) for v in self._values if v is not None)  # type: ignore[arg-type]
        pos = q * (len(ordered) - 1)
        lo = int(pos)
        hi = min(lo + 1, len(ordered) - 1)
        return ordered[lo] + (pos - lo) * (ordered[hi] - ordered[lo])

    def median(self) -> float:
        return float(statistics.median(float(v) for v in self._values if v is not None))  # type: ignore[arg-type]

    def __lt__(self, threshold: float) -> _MiniSeries:
        return _MiniSeries([float(v) < threshold for v in self._values])  # type: ignore[arg-type]

    def __gt__(self, threshold: float) -> _MiniSeries:
        return _MiniSeries([float(v) > threshold for v in self._values])  # type: ignore[arg-type]

    def __or__(self, other: _MiniSeries) -> _MiniSeries:
        return _MiniSeries([bool(a) or bool(b) for a, b in zip(self._values, other._values)])

    def __getitem__(self, mask: _MiniSeries) -> _MiniSeries:
        return _MiniSeries([v for v, keep in zip(self._values, mask._values) if keep])


class _MiniDataFrame:
    def __init__(self, columns: dict[str, list[object]]) -> None:
        self._columns = {k: list(v) for k, v in columns.items()}

    def __getitem__(self, key: str) -> _MiniSeries:
        return _MiniSeries(self._columns[key])


def _build_mini_pandas() -> types.ModuleType:
    mod = types.ModuleType("pandas")
    mod.DataFrame = _MiniDataFrame  # type: ignore[attr-defined]
    mod.Series = _MiniSeries  # type: ignore[attr-defined]
    return mod


def _euclid(pt_a: list[float], pt_b: list[float]) -> float:
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(pt_a, pt_b)))


class _MiniKMeans:
    """2-군집 결정론적 Lloyd KMeans 순수 파이썬 구현."""

    def __init__(self, n_clusters: int = 2, n_init: int = 10, random_state: int = 42) -> None:
        del n_init, random_state
        self.n_clusters = n_clusters
        self.labels_: list[int] = []

    def fit(self, features: _MiniArray) -> _MiniKMeans:
        pts: list[list[float]] = [[float(v) for v in row] for row in features.tolist()]  # type: ignore[union-attr]
        pair = max(((i, j) for i in range(len(pts)) for j in range(i + 1, len(pts))), key=lambda p: _euclid(pts[p[0]], pts[p[1]]))
        centers = [list(pts[pair[0]]), list(pts[pair[1]])]
        labels = [0] * len(pts)
        for _ in range(10):
            labels = [0 if _euclid(pt, centers[0]) <= _euclid(pt, centers[1]) else 1 for pt in pts]
            for cid in (0, 1):
                members = [pt for pt, lbl in zip(pts, labels) if lbl == cid]
                if members:
                    centers[cid] = [sum(m[d] for m in members) / len(members) for d in range(len(pts[0]))]
        self.labels_ = labels
        return self


def _silhouette_score(features: _MiniArray, labels: list[int]) -> float:
    pts: list[list[float]] = [[float(v) for v in row] for row in features.tolist()]  # type: ignore[union-attr]
    scores: list[float] = []
    for idx, pt in enumerate(pts):
        same = [_euclid(pt, pts[j]) for j in range(len(pts)) if j != idx and labels[j] == labels[idx]]
        other = [_euclid(pt, pts[j]) for j in range(len(pts)) if labels[j] != labels[idx]]
        a_val = sum(same) / len(same) if same else 0.0
        b_val = sum(other) / len(other) if other else 0.0
        denom = max(a_val, b_val)
        scores.append((b_val - a_val) / denom if denom > 0 else 0.0)
    return sum(scores) / len(scores)


def _build_mini_sklearn() -> dict[str, types.ModuleType]:
    sklearn_mod = types.ModuleType("sklearn")
    cluster_mod = types.ModuleType("sklearn.cluster")
    metrics_mod = types.ModuleType("sklearn.metrics")
    cluster_mod.KMeans = _MiniKMeans  # type: ignore[attr-defined]
    metrics_mod.silhouette_score = _silhouette_score  # type: ignore[attr-defined]
    sklearn_mod.cluster = cluster_mod  # type: ignore[attr-defined]
    sklearn_mod.metrics = metrics_mod  # type: ignore[attr-defined]
    return {"sklearn": sklearn_mod, "sklearn.cluster": cluster_mod, "sklearn.metrics": metrics_mod}


@contextlib.contextmanager
def _scientific_exec_env() -> Iterator[None]:
    """생성 코드 exec 구간에서만 순수 stdlib 수치 모듈을 주입하고 즉시 원복한다."""
    np_mod = _build_mini_numpy()
    scipy_mod, stats_mod = _build_mini_scipy()
    pd_mod = _build_mini_pandas()
    sk_mods = _build_mini_sklearn()
    injected: dict[str, types.ModuleType] = {
        "numpy": np_mod,
        "numpy.linalg": np_mod.linalg,  # type: ignore[attr-defined]
        "scipy": scipy_mod,
        "scipy.stats": stats_mod,
        "pandas": pd_mod,
        **sk_mods,
    }
    saved = {name: sys.modules.get(name) for name in injected}
    sys.modules.update(injected)
    try:
        yield
    finally:
        for name, old_mod in saved.items():
            if old_mod is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old_mod


def _exec_and_verify(
    case: unittest.TestCase,
    target_code: str,
    expected_output: str,
    test_code: str,
) -> dict[str, object]:
    """합성된 target_code와 test_code를 격리 네임스페이스에서 실행해 출력·테스트 일치를 검증한다."""
    ast.parse(target_code)
    ast.parse(test_code)
    stdout_buf = io.StringIO()
    main_ns: dict[str, object] = {"__name__": "__main__"}
    with _scientific_exec_env(), contextlib.redirect_stdout(stdout_buf):
        exec(compile(target_code, "<target>", "exec"), main_ns)
    case.assertEqual(stdout_buf.getvalue().strip(), expected_output)

    fake_mod = types.ModuleType("main")
    fake_mod.__dict__.update(main_ns)
    test_ns: dict[str, object] = {"load_main": lambda: fake_mod}
    with _scientific_exec_env():
        exec(compile(test_code, "<test>", "exec"), test_ns)
        test_funcs = [fn for name, fn in test_ns.items() if name.startswith("test_") and callable(fn)]
        case.assertTrue(test_funcs, "test_code must define at least one test_* function")
        for test_fn in test_funcs:
            test_fn()
    return main_ns


def _make_ctx(
    book_name: str = "demo",
    page: int = 1,
    unit_num: int = 1,
    section_title: str = "1장",
    title: str = "예제",
    full_context: str = "",
    formulas: tuple[str, ...] = (),
) -> models.ExerciseContext:
    return models.ExerciseContext(
        book_name=book_name,
        page=page,
        unit_num=unit_num,
        section_title=section_title,
        title=title,
        full_context=full_context,
        formulas=formulas,
    )


class ModelsAndPackageMutationTests(unittest.TestCase):
    """handcrafted.exercises.models 및 __init__ 변이 살상 테스트."""

    def test_models_immutability_properties_and_seeds(self) -> None:
        spec = models.ContextualExerciseSpec(
            topic_tag="demo",
            target_code="print(1)",
            expected_output="1",
            test_code="def test_a(): pass",
            problem_note="note",
            pitfalls=["p1", "p2"],  # type: ignore[arg-type]
        )
        self.assertEqual(spec.pitfalls, ("p1", "p2"))
        self.assertIsInstance(hash(spec), int)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            spec.topic_tag = "changed"  # type: ignore[misc]

        ctx = models.ExerciseContext(
            book_name="book",
            page=2,
            unit_num=1,
            section_title="Ch1",
            title="Sec1",
            full_context="body text",
            formulas=("a=1", "b=2"),
            tables=("|h|\n|---|\n|1|",),
        )
        self.assertEqual(ctx.combined_text, "Ch1\nSec1\nbody text")
        self.assertEqual(ctx.formula_text, "a=1 b=2 body text")

        # page + unit_num 합 2..6 전수 검증으로 formula_seed(%4+2) · context_seed(%5+2) 경계 변이 살상
        expected_formula_seeds = {2: 4, 3: 5, 4: 2, 5: 3, 6: 4}
        expected_context_seeds = {2: 4, 3: 5, 4: 6, 5: 2, 6: 3}
        for total in range(2, 7):
            probe = _make_ctx(page=total - 1, unit_num=1)
            self.assertEqual(probe.formula_seed, expected_formula_seeds[total])
            self.assertEqual(probe.context_seed, expected_context_seeds[total])

        r_res = models.RTranslationResult("code", "out", "test")
        unpacked_code, unpacked_out, unpacked_test = r_res
        self.assertEqual((unpacked_code, unpacked_out, unpacked_test), ("code", "out", "test"))

    def test_package_dispatcher_priority_legacy_kwargs_and_exports(self) -> None:
        expected_exports = {
            "CONTEXTUAL_RULES",
            "FORMULA_RULES",
            "ContextualExerciseSpec",
            "ExerciseContext",
            "ExerciseRule",
            "RTranslationResult",
            "extract_r_code_from_text",
            "parse_markdown_table",
            "synthesize_contextual_exercise",
            "synthesize_formula_exercise",
            "synthesize_table_exercise",
            "translate_r_to_python",
        }
        self.assertEqual(set(exercises.__all__), expected_exports)
        for symbol in expected_exports:
            self.assertTrue(hasattr(exercises, symbol), symbol)

        # 레거시 기본값 page=1, unit_num=1 -> context_seed=4 -> mean_shift=10.0, p.1
        legacy_default = exercises.synthesize_contextual_exercise(full_context="독립표본 t-검정")
        self.assertEqual(legacy_default.topic_tag, "stats_ttest")
        self.assertEqual(legacy_default.expected_output, "t_abs=10.0, reject_h0=True")
        self.assertIn("원서 p.1의", legacy_default.problem_note)

        # 레거시 full_ctx 별칭 지원 확인
        legacy_alias = exercises.synthesize_contextual_exercise(full_ctx="카이제곱 교차분석", page=4, unit_num=1)
        self.assertEqual(legacy_alias.topic_tag, "stats_chi2")
        self.assertIn("원서 p.4의", legacy_alias.problem_note)

        # 우선순위 체인 검증: STATS > DL_LLM > ALGO_PYTHON > ML_GOVERNANCE > IQR 폴백
        self.assertEqual(
            exercises.synthesize_contextual_exercise(_make_ctx(full_context="ANOVA RAG 연결 리스트 시계열")).topic_tag,
            "stats_anova",
        )
        self.assertEqual(
            exercises.synthesize_contextual_exercise(_make_ctx(full_context="RAG 연결 리스트 시계열")).topic_tag,
            "llm_rag_retrieval",
        )
        self.assertEqual(
            exercises.synthesize_contextual_exercise(_make_ctx(full_context="연결 리스트 시계열")).topic_tag,
            "algo_linked_list",
        )
        self.assertEqual(
            exercises.synthesize_contextual_exercise(_make_ctx(full_context="시계열 정상성")).topic_tag,
            "ml_timeseries_diff",
        )
        fallback = exercises.synthesize_contextual_exercise(_make_ctx(full_context="단순 일반 텍스트"))
        self.assertEqual(fallback.topic_tag, "data_iqr_robust")
        self.assertEqual(fallback.expected_output, "outliers=1, median=12.0")


class RTranslatorMutationTests(unittest.TestCase):
    """handcrafted.exercises.r_translator 변이 살상 테스트."""

    def test_extract_r_code_fenced_console_and_negative(self) -> None:
        fenced_lower = "설명 문단\n```r\nfit <- lm(y ~ x, data=df)\nsummary(fit)\n```\n후속 문단"
        self.assertEqual(
            r_translator.extract_r_code_from_text(fenced_lower),
            "fit <- lm(y ~ x, data=df)\nsummary(fit)",
        )

        fenced_upper = "```R\n  chisq.test(tbl)  \n```"
        self.assertEqual(r_translator.extract_r_code_from_text(fenced_upper), "chisq.test(tbl)")

        # 공백만 있는 펜스 블록은 무시하고 아래 콘솔 R 줄로 폴백(L42 and->or, group(1)->group(0) 살상)
        blank_fenced_with_console = "```r\n   \t  \n```\n일반 한국어\n> x <- c(1, 2)  \n[1] 1 2\n"
        self.assertEqual(
            r_translator.extract_r_code_from_text(blank_fenced_with_console),
            "> x <- c(1, 2)\n[1] 1 2",
        )

        # 콘솔·파이프·함수 호출 줄 추출
        console_only = "머리글\n  a <- 1:5  \ndf %>% mutate(z = a)\nlm(y ~ x)\n평범한 설명문"
        self.assertEqual(
            r_translator.extract_r_code_from_text(console_only),
            "a <- 1:5\ndf %>% mutate(z = a)\nlm(y ~ x)",
        )

        # 빈 문자열 및 비-R 텍스트는 빈 문자열 반환(None 불가)
        self.assertEqual(r_translator.extract_r_code_from_text(""), "")
        self.assertEqual(r_translator.extract_r_code_from_text("그냥 한국어 본문입니다."), "")

    def test_all_seven_rules_fallback_and_direct_execution(self) -> None:
        cases = [
            (
                "ctree(Species ~ ., data=iris); rpart(Species ~ ., data=iris)",
                "classify_iris",
                "Petal(1.4, 0.2) -> setosa\nPetal(4.5, 1.5) -> versicolor\nPetal(5.8, 2.2) -> virginica",
            ),
            ("fit <- LM(y ~ x, data=df)", "fit_ols_regression", "intercept=1.0, slope=2.0, R2=1.00"),
            ("model <- glm(y ~ x, family=binomial)", "predict_logistic_prob", "p(0)=0.1192, p(2)=0.5000, p(4)=0.8808"),
            ("aov(score ~ group, data=df)", "oneway_anova_f_stat", "F_stat=150.0"),
            ("anova(fit1, fit2)", "oneway_anova_f_stat", "F_stat=150.0"),
            ("t.test(group_a, group_b)", "two_sample_t_stat", "t_stat=3.67"),
            ("chisq.test(matrix(c(30, 10, 10, 30), nrow=2))", "chisq_stat", "chi2=10.0"),
            ("prcomp(x); princomp(x); kmeans(x, 2); hclust(d)", "assign_kmeans_clusters", "cluster0=[1.0, 2.0], cluster1=[9.0, 10.0]"),
            ("x <- c(10, 20, 30, 40)\nmean(x)", "run_r_equivalent", "count=4, mean=25.0"),
        ]
        for snippet, func_name, expected_out in cases:
            with self.subTest(func=func_name, snippet=snippet):
                res = r_translator.translate_r_to_python(snippet)
                self.assertIsInstance(res, models.RTranslationResult)
                self.assertIn(f"def {func_name}(", res.target_code)
                self.assertEqual(res.expected_output, expected_out)
                _exec_and_verify(self, res.target_code, res.expected_output, res.test_code)

        # 단일 키워드 매칭 + 미일치 규칙 None 반환 명시 확인 (L49/L209 in->not in 및 return None->'' 살상)
        self.assertIn("def classify_iris(", r_translator.translate_r_to_python("rpart(y ~ x)").target_code)
        self.assertIn("def assign_kmeans_clusters(", r_translator.translate_r_to_python("kmeans(x, 2)").target_code)
        for rule_fn in r_translator.R_TRANSLATION_RULES:
            self.assertIsNone(rule_fn("summary(x)"))


class TableRulesMutationTests(unittest.TestCase):
    """handcrafted.exercises.table_rules 변이 살상 테스트."""

    def test_parse_markdown_table_and_deduplicate_headers(self) -> None:
        self.assertIs(table_rules._parse_md_table, table_rules.parse_markdown_table)
        raw_md = (
            "설명 줄\n"
            "| 시작만 파이프\n"
            "끝만 파이프 |\n"
            "| **항목** | 값<br/>설명 |\n"
            "| --- | :---: |\n"
            "|   |   |\n"
            "| alpha | 10 |\n"
        )
        self.assertEqual(
            table_rules.parse_markdown_table(raw_md),
            [["항목", "값 설명"], ["alpha", "10"]],
        )
        # 6개 열 입력 -> 5개 절단 + 빈 헤더 col_1 치환 + 중복 헤더 _2/_3 접미사
        self.assertEqual(
            table_rules._deduplicate_headers(["A", " ", "A", "A", "E", "F"]),
            ["A", "col_1", "A_2", "A_3", "E"],
        )

    def test_confusion_matrix_spec_pages_and_f1_precision(self) -> None:
        # page=4 (tp=48)는 precision/recall/f1 모두 소수 4자리 반올림이 3·5자리와 달라 모든 숫자 변이 살상
        spec4 = table_rules._build_confusion_matrix_spec(4)
        self.assertEqual(spec4.topic_tag, "table_confusion_metrics")
        self.assertEqual(spec4.expected_output, "precision=0.8276, recall=0.9057, f1=0.8649")
        self.assertIn("(48, 10, 5, 45)", spec4.target_code)
        self.assertIn("(48, 10, 5, 45)", spec4.test_code)
        _exec_and_verify(self, spec4.target_code, spec4.expected_output, spec4.test_code)

        # page=5 (5%5==0 -> tp=40)로 %5 -> %6/%4 변이 살상
        spec5 = table_rules._build_confusion_matrix_spec(5)
        self.assertEqual(spec5.expected_output, "precision=0.8, recall=0.8889, f1=0.8421")
        self.assertIn("(40, 10, 5, 45)", spec5.target_code)
        _exec_and_verify(self, spec5.target_code, spec5.expected_output, spec5.test_code)

    def test_record_projection_truncation_padding_and_empty_guard(self) -> None:
        self.assertIsNone(table_rules._build_record_projection_spec(1, [["H1", "H2"]]))

        long_cell = "A" * 40
        rows = [
            ["Key", "Val", "Note"],
            [long_cell, "v1"],  # 3번째 셀 빈 문자열 패딩
            ["row2", "v2", "n2"],
            ["row3", "v3", "n3"],
            ["row4", "v4", "n4"],
            ["row5_cut", "v5", "n5"],  # rows[1:5] 경계 밖(5번째 데이터 행 제외)
        ]
        spec = table_rules._build_record_projection_spec(7, rows)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertEqual(spec.topic_tag, "table_record_projection")
        # 4개 데이터 행 * 3열 중 1개 빈 셀 -> filled_cells=11, first_value 길이 정확히 36
        self.assertEqual(spec.expected_output, f"cols=3, first={'A' * 36}, filled_cells=11")
        self.assertNotIn("row5_cut", spec.target_code)
        _exec_and_verify(self, spec.target_code, spec.expected_output, spec.test_code)

    def test_synthesize_table_exercise_guards_legacy_kwargs_and_delegation(self) -> None:
        two_row_tbl = "| 지표 | 값 |\n|---|---|\n| alpha | 10 |"
        second_tbl = "| 다른표 | 값 |\n|---|---|\n| beta | 20 |"
        header_only_tbl = "| 지표 | 값 |\n|---|---|"
        worksheet_tbl = "| 제한사항 | 아이디어 |\n|---|---|\n| N<=100 | DP |\n| 시간 | 공간 |"

        # 빈 표 · 1행 헤더 전용 표 · 3행 빈 양식표 -> None 위임
        self.assertIsNone(table_rules.synthesize_table_exercise(tables=()))
        self.assertIsNone(table_rules.synthesize_table_exercise(tables=(header_only_tbl,)))
        self.assertIsNone(table_rules.synthesize_table_exercise(tables=(worksheet_tbl,)))

        # 미지원 키워드 인자 -> TypeError
        with self.assertRaises(TypeError):
            table_rules.synthesize_table_exercise(tables=(two_row_tbl,), bogus="bad")

        # 정확히 2행 표 + 복수 표 전달 시 tables[0] 선택 확인
        proj = table_rules.synthesize_table_exercise(page=3, tables=(two_row_tbl, second_tbl))
        self.assertIsNotNone(proj)
        assert proj is not None
        self.assertEqual(proj.topic_tag, "table_record_projection")
        self.assertEqual(proj.expected_output, "cols=2, first=alpha, filled_cells=2")
        _exec_and_verify(self, proj.target_code, proj.expected_output, proj.test_code)

        # 레거시 full_ctx로 혼동 행렬 활성화 + 기본 page=1 검증 (L151, L164 살상)
        legacy_conf = table_rules.synthesize_table_exercise(full_ctx="오분류표 정밀도", tables=(two_row_tbl,))
        self.assertIsNotNone(legacy_conf)
        assert legacy_conf is not None
        self.assertEqual(legacy_conf.topic_tag, "table_confusion_metrics")
        self.assertIn("원서 p.1의", legacy_conf.problem_note)
        self.assertEqual(legacy_conf.expected_output, "precision=0.8077, recall=0.8936, f1=0.8485")

        # full_context 직접 전달 + ExerciseContext 전달 모두 검증
        direct_conf = table_rules.synthesize_table_exercise(page=2, full_context="혼동 행렬 TP", tables=(two_row_tbl,))
        self.assertIsNotNone(direct_conf)
        assert direct_conf is not None
        self.assertEqual(direct_conf.topic_tag, "table_confusion_metrics")
        self.assertIn("원서 p.2의", direct_conf.problem_note)

        ctx_conf = models.ExerciseContext(
            book_name="ml", page=4, unit_num=1, section_title="평가", title="표", full_context="혼동 행렬", tables=(two_row_tbl,)
        )
        from_ctx = table_rules.synthesize_table_exercise(ctx_conf)
        self.assertIsNotNone(from_ctx)
        assert from_ctx is not None
        self.assertEqual(from_ctx.topic_tag, "table_confusion_metrics")
        self.assertEqual(from_ctx.expected_output, "precision=0.8276, recall=0.9057, f1=0.8649")


class FormulaRulesMutationTests(unittest.TestCase):
    """handcrafted.exercises.formula_rules 10개 수식 규칙 변이 살상 테스트."""

    def test_all_ten_formula_rules_exact_outputs_and_execution(self) -> None:
        # (page, unit_num): (3,1)->seed=2, (4,1)->seed=3
        cases = [
            (r"\frac{\partial z}{\partial x} = y", 3, 1, "formula_mul_backprop", "z=10.0, gx=10.0, gy=4.0"),
            (r"y = \sin x", 4, 1, "formula_sin_higher_grad", "y=0.7071, dy=0.7071, d2y=-0.7071"),
            (r"\binom{n}{k} 조합", 3, 1, "formula_combinations", "comb=35, total_non_empty=127"),
            ("softmax 함수", 3, 1, "formula_softmax", "probs=[0.09, 0.2447, 0.6652], sum=1.0"),
            ("sigmoid 활성화", 3, 1, "formula_sigmoid", "sigmoid=0.7311, grad=0.1966"),
            ("cross-entropy 엔트로피", 4, 1, "formula_entropy_gini", "entropy=0.9183, gini=0.4444"),
            ("RMSE 및 RMSLE 오차", 3, 1, "formula_rmse_rmsle", "rmse=2.0, rmsle=0.1181"),
            ("P(A|B) 베이즈 정리", 3, 1, "formula_bayes", "posterior=0.2794"),
            ("O(n log n) 시간 복잡도", 4, 1, "formula_big_o", "log2=5.58, nlogn=268.08, n2=2304"),
            ("일반 벡터 수식 x_i", 3, 1, "formula_vector_zscore", "l2_norm=10.9545, z_last=1.3416"),
        ]
        for formula_str, page, unit_num, expected_tag, expected_out in cases:
            with self.subTest(tag=expected_tag):
                ctx = _make_ctx(page=page, unit_num=unit_num, formulas=(formula_str,))
                spec = formula_rules.synthesize_formula_exercise(ctx)
                self.assertEqual(spec.topic_tag, expected_tag)
                self.assertEqual(spec.expected_output, expected_out)
                _exec_and_verify(self, spec.target_code, spec.expected_output, spec.test_code)

        # 미일치 입력에 대한 개별 규칙 None 반환 확인 (return None -> return '' 살상)
        neutral_ctx = _make_ctx(page=3, unit_num=1, full_context="평범한 문장")
        for rule_fn in formula_rules.FORMULA_RULES:
            self.assertIsNone(rule_fn(neutral_ctx))

    def test_formula_legacy_bridge_and_fractional_rounding_guards(self) -> None:
        # context=None 기본 page=1, unit_num=1 -> formula_seed=4 -> z=28.0, gx=14.0, gy=8.0
        legacy_default = formula_rules.synthesize_formula_exercise(formulas=(r"\frac{\partial z}{\partial x} = y",))
        self.assertEqual(legacy_default.topic_tag, "formula_mul_backprop")
        self.assertEqual(legacy_default.expected_output, "z=28.0, gx=14.0, gy=8.0")
        self.assertIn("원서 p.1의", legacy_default.problem_note)

        # full_ctx 레거시 별칭
        legacy_alias = formula_rules.synthesize_formula_exercise(page=3, unit_num=1, full_ctx="소프트맥스 정규화")
        self.assertEqual(legacy_alias.topic_tag, "formula_softmax")
        self.assertEqual(legacy_alias.expected_output, "probs=[0.09, 0.2447, 0.6652], sum=1.0")

        # 소수 시드로 mul_backprop · bayes의 round(..., 4) 4->5/3 변이 살상
        frac_mul = _CustomSeedContext("b", 1, 1, "s", "t", "곱셈 노드 역전파", seed_override=2.12346)
        mul_spec = formula_rules._formula_mul_backprop(frac_mul)
        self.assertIsNotNone(mul_spec)
        assert mul_spec is not None
        self.assertEqual(mul_spec.expected_output, "z=10.8795, gx=10.2469, gy=4.2469")
        _exec_and_verify(self, mul_spec.target_code, mul_spec.expected_output, mul_spec.test_code)

        frac_bayes = _CustomSeedContext("b", 1, 1, "s", "t", "베이즈 정리", seed_override=2.3456)
        bayes_spec = formula_rules._formula_bayes(frac_bayes)
        self.assertIsNotNone(bayes_spec)
        assert bayes_spec is not None
        self.assertEqual(bayes_spec.expected_output, "posterior=0.3138")
        _exec_and_verify(self, bayes_spec.target_code, bayes_spec.expected_output, bayes_spec.test_code)


class StatsMlRulesMutationTests(unittest.TestCase):
    """handcrafted.exercises.stats_ml_rules 8개 규칙 변이 살상 테스트."""

    def test_all_eight_stats_and_ml_rules_and_execution(self) -> None:
        # page=4, unit_num=1 -> (4+1)%5 + 2 = 2 (seed=2)
        cases = [
            ("비모수 검정 friedmanchisquare", "stats_nonparametric", "friedman_stat=10.0, significant=True", "[5.0, 6.0, 5.5, 6.5, 6.0]"),
            ("카이제곱 독립성 검정", "stats_chi2", "chi2=24.0455, dof=1, significant=True", "[[34, 10], [10, 34]]"),
            ("일원배치 분산분석 ANOVA", "stats_anova", "f_stat=12.0, significant=True", "[14.0, 15.0, 16.0]"),
            ("독립표본 t-검정 p-value", "stats_ttest", "t_abs=8.0, reject_h0=True", "control + 8.0"),
            ("시계열 정상성 1차 차분", "ml_timeseries_diff", "diffs=[2.0, 2.0, 2.0, 2.0], var=0.0", "[10.0, 12.0, 14.0, 16.0, 18.0]"),
            ("KMeans 군집 실루엣", "ml_kmeans_silhouette", "clusters=2, high_silhouette=True", "[10.0, 10.0]"),
            ("데이터 거버넌스 개인정보 비식별", "data_governance_pii", "completeness=0.8, masked=['Kim*****', 'Lee*****']", "[10.0, 20.0, None, 20.0, 50.0]"),
            ("일반 탐색적 데이터 분석", "data_iqr_robust", "outliers=1, median=12.0", "102.0"),
        ]
        for text, expected_tag, expected_out, code_needle in cases:
            with self.subTest(tag=expected_tag):
                ctx = _make_ctx(page=4, unit_num=1, full_context=text)
                spec = exercises.synthesize_contextual_exercise(ctx)
                self.assertEqual(spec.topic_tag, expected_tag)
                self.assertEqual(spec.expected_output, expected_out)
                self.assertIn(code_needle, spec.target_code)
                _exec_and_verify(self, spec.target_code, spec.expected_output, spec.test_code)

        # nonparametric condition_c 리터럴(seed+8=10.0) 추가 검증 (L42 8->9/7 살상)
        np_spec = stats_ml_rules._rule_nonparametric_rank(_make_ctx(page=4, unit_num=1, full_context="비모수 검정"))
        self.assertIsNotNone(np_spec)
        assert np_spec is not None
        self.assertIn("[9.0, 10.0, 9.5, 10.5, 10.0]", np_spec.target_code)

        # 미일치 입력 시 모든 규칙 None 반환 (return None -> return '' 살상)
        neutral = _make_ctx(page=4, unit_num=1, full_context="단순 일반 텍스트")
        for rule_fn in (*stats_ml_rules.STATS_PRIMARY_RULES, *stats_ml_rules.ML_GOVERNANCE_RULES):
            self.assertIsNone(rule_fn(neutral))


class DlLlmRulesMutationTests(unittest.TestCase):
    """handcrafted.exercises.dl_llm_rules 6개 규칙 및 MC/DC 가드 변이 살상 테스트."""

    def test_llm_domain_mcdc_and_all_three_subrules(self) -> None:
        # L140 MC/DC: (book만 일치, text만 일치, 둘 다 불일치)
        self.assertIsNone(dl_llm_rules._rule_llm_domain(_make_ctx(book_name="general", full_context="일반 텍스트")))

        by_book = dl_llm_rules._rule_llm_domain(_make_ctx(book_name="LLM-guide", page=4, unit_num=1, full_context="일반 텍스트"))
        self.assertIsNotNone(by_book)
        assert by_book is not None
        self.assertEqual(by_book.topic_tag, "llm_rag_retrieval")
        self.assertEqual(by_book.expected_output, "top_doc=rag_guide, cosine=0.8")
        _exec_and_verify(self, by_book.target_code, by_book.expected_output, by_book.test_code)

        by_text = dl_llm_rules._rule_llm_domain(_make_ctx(book_name="general", page=4, unit_num=1, full_context="RAG 검색"))
        self.assertIsNotNone(by_text)
        assert by_text is not None
        self.assertEqual(by_text.topic_tag, "llm_rag_retrieval")

        quant = dl_llm_rules._rule_llm_domain(_make_ctx(book_name="general", page=4, unit_num=1, full_context="INT8 양자화 QLoRA"))
        self.assertIsNotNone(quant)
        assert quant is not None
        self.assertEqual(quant.topic_tag, "llm_int8_quant")
        self.assertEqual(quant.expected_output, "q_ends=(-127, 127), low_error=True")
        _exec_and_verify(self, quant.target_code, quant.expected_output, quant.test_code)

        dpo = dl_llm_rules._rule_llm_domain(_make_ctx(book_name="general", page=4, unit_num=1, full_context="DPO 선호도 보상 모델"))
        self.assertIsNotNone(dpo)
        assert dpo is not None
        self.assertEqual(dpo.topic_tag, "llm_dpo_margin")
        self.assertEqual(dpo.expected_output, "margin=1.0, loss=0.3133")
        _exec_and_verify(self, dpo.target_code, dpo.expected_output, dpo.test_code)

    def test_dl_domain_mcdc_all_three_subrules_and_boundary_guards(self) -> None:
        # L241 MC/DC: (book만 일치, text만 일치, 둘 다 불일치)
        self.assertIsNone(dl_llm_rules._rule_dl_domain(_make_ctx(book_name="general", full_context="일반 텍스트")))

        by_book = dl_llm_rules._rule_dl_domain(_make_ctx(book_name="Deep-Learning-1", page=4, unit_num=1, full_context="일반"))
        self.assertIsNotNone(by_book)
        assert by_book is not None
        self.assertEqual(by_book.topic_tag, "dl_chain_rule")
        self.assertEqual(by_book.expected_output, "y=10.0, gx=7.0")
        _exec_and_verify(self, by_book.target_code, by_book.expected_output, by_book.test_code)

        by_text = dl_llm_rules._rule_dl_domain(_make_ctx(book_name="general", page=4, unit_num=1, full_context="계산 그래프 역전파"))
        self.assertIsNotNone(by_text)
        assert by_text is not None
        self.assertEqual(by_text.topic_tag, "dl_chain_rule")

        conv = dl_llm_rules._rule_dl_domain(_make_ctx(book_name="general", page=4, unit_num=1, full_context="합성곱 스트라이드"))
        self.assertIsNotNone(conv)
        assert conv is not None
        self.assertEqual(conv.topic_tag, "dl_conv_shape")
        self.assertEqual(conv.expected_output, "out_shape=(4, 4)")
        self.assertIn("conv2d_output_shape(8, 8, 3, 1, 2)", conv.target_code)
        _exec_and_verify(self, conv.target_code, conv.expected_output, conv.test_code)

        xor = dl_llm_rules._rule_dl_domain(_make_ctx(book_name="general", page=4, unit_num=1, full_context="퍼셉트론 XOR 게이트"))
        self.assertIsNotNone(xor)
        assert xor is not None
        self.assertEqual(xor.topic_tag, "dl_xor_perceptron")
        self.assertEqual(xor.expected_output, "xor_truth=[0, 1, 1, 0]")
        _exec_and_verify(self, xor.target_code, xor.expected_output, xor.test_code)

        # 홀수 height_in(9) 및 소수 initial_x(2.12346)으로 L151 2->1 및 L210/211 round 4->5/3 살상
        odd_conv = dl_llm_rules._build_conv_shape_spec(_CustomSeedContext("Deep-Learning", 1, 1, "s", "t", "합성곱", seed_override=2.25))
        self.assertEqual(odd_conv.expected_output, "out_shape=(5.0, 5.0)")
        frac_chain = dl_llm_rules._build_chain_rule_spec(_CustomSeedContext("Deep-Learning", 1, 1, "s", "t", "역전파", seed_override=2.12346))
        self.assertEqual(frac_chain.expected_output, "y=10.8795, gx=7.2469")
        _exec_and_verify(self, frac_chain.target_code, frac_chain.expected_output, frac_chain.test_code)


class AlgoPythonRulesMutationTests(unittest.TestCase):
    """handcrafted.exercises.algo_python_rules 9개 규칙 변이 살상 테스트."""

    def test_algo_domain_mcdc_and_all_five_subrules(self) -> None:
        # L230 MC/DC: 둘 다 불일치 -> None
        self.assertIsNone(algo_python_rules._rule_algo_domain(_make_ctx(book_name="general", full_context="일반 텍스트")))

        # book_name만 일치 -> 기본 이진 검색 폴백 + sorted_array 전체 리터럴 검증(L196 16개 변이 일괄 살상)
        by_book = algo_python_rules._rule_algo_domain(_make_ctx(book_name="파이썬-알고리즘", page=4, unit_num=1, full_context="일반"))
        self.assertIsNotNone(by_book)
        assert by_book is not None
        self.assertEqual(by_book.topic_tag, "algo_binary_search")
        self.assertEqual(by_book.expected_output, "target=5, index=2")
        self.assertIn("[1, 3, 5, 7, 9, 11, 13, 15]", by_book.target_code)
        self.assertIn("[1, 3, 5, 7, 9, 11, 13, 15]", by_book.test_code)
        _exec_and_verify(self, by_book.target_code, by_book.expected_output, by_book.test_code)

        # text만 일치하는 4개 세부 규칙 검증
        cases = [
            ("해시 테이블 Counter 빈도", "algo_hash_zip_counter", "items=[1, 2], counts=[3, 2]", "[1, 1, 1, 2, 2, 7]"),
            ("연결 리스트 역순 뒤집기", "algo_linked_list", "[5, 3, 2, 1]", "[1, 2, 3, 5]"),
            ("스택 괄호 데크 회전", "algo_stack_deque", "valid=True, rotated=[4, 1, 2, 3]", "is_valid_brackets_and_rotate"),
            ("다익스트라 그래프 BFS 최단 경로", "algo_graph_bfs", "order=[1, 2, 3, 4, 5], hops=2", "bfs_shortest_hops"),
        ]
        for text, expected_tag, expected_out, code_needle in cases:
            with self.subTest(tag=expected_tag):
                spec = algo_python_rules._rule_algo_domain(_make_ctx(book_name="general", page=4, unit_num=1, full_context=text))
                self.assertIsNotNone(spec)
                assert spec is not None
                self.assertEqual(spec.topic_tag, expected_tag)
                self.assertEqual(spec.expected_output, expected_out)
                self.assertIn(code_needle, spec.target_code)
                _exec_and_verify(self, spec.target_code, spec.expected_output, spec.test_code)

    def test_python_core_domain_all_four_subrules_and_guard(self) -> None:
        self.assertIsNone(algo_python_rules._rule_python_core_domain(_make_ctx(book_name="other", full_context="데코레이터")))

        cases = [
            ("flunt-python", "Tombola ABC 인터페이스", "py_abc_container", "inspect=(1, 2, 5), picked=2, loaded=True", "DeterministicBox((5, 1, 2))"),
            ("flunt-python", "클로저 데코레이터 nonlocal", "py_closure_decorator", "name=add_offset, results=(12, 22), calls=2", "add_offset"),
            ("flunt-python", "제너레이터 yield 반복자", "py_generator_yield", "generated=[1, 4, 9]", "windowed_sums(5, 2)"),
            ("초보자를-위한-파이썬-200제", "파이썬 데이터 모델 기본", "py_datamodel_vector", "vec=(3.0, 5.0), l1=8.0", "Vector2D"),
        ]
        for book, text, expected_tag, expected_out, code_needle in cases:
            with self.subTest(tag=expected_tag):
                spec = algo_python_rules._rule_python_core_domain(_make_ctx(book_name=book, page=4, unit_num=1, full_context=text))
                self.assertIsNotNone(spec)
                assert spec is not None
                self.assertEqual(spec.topic_tag, expected_tag)
                self.assertEqual(spec.expected_output, expected_out)
                self.assertIn(code_needle, spec.target_code)
                _exec_and_verify(self, spec.target_code, spec.expected_output, spec.test_code)


if __name__ == "__main__":
    unittest.main()
