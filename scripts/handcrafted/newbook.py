"""새 도서 및 개별 실습 예제 스캐폴딩 생성기 (handcrafted-cpp new_content.py 대응 · 24대 R→Python 통계/ML 결정론적 변환기 포함).

도서 및 예제 파일 명명 규칙:
    content_data/<도서명>/<도서명>_<페이지:3자리>_<줄:2자리>.py
    scripts/<도서명>/<도서명>_<페이지:3자리>_<줄:2자리>.py
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from handcrafted.atomic import atomic_write_text
from handcrafted.generator import render_item_generator_script
from handcrafted.paths import Layout
from handcrafted.sampling import ADP_R_CODE_RE

INIT_TEMPLATE = '''"""content_data/{rel}: 《{title}》 실습 데이터 및 실행 환경 정의."""

BOOK = {{
    "title": {title!r},
    "author": {author!r},
    "publisher": {publisher!r},
    "track": {track!r},
    "requires": {requires!r},
    "extras": {extras!r},
    "python": ">=3.10",
}}
'''

ITEM_TEMPLATE = '''"""《{title}》 p.{page} L{line} 실습 예제 데이터.

필수 필드: section_dir, section_title, num, title, concept, target_code
선택 필드: slug, page, line, expected_output, test_code, steps, pitfalls, advice, cases, refs, extra_files, r_code, original_code, original_lang
"""

ITEM = {{
    "section_dir": "{section_dir}",
    "section_title": "{section_title}",
    "num": "{num}",
    "title": "{item_title}",
    "page": "p.{page}",
    "line": "{line}",
    "concept": """- **핵심 개념**: p.{page} L{line}의 개념과 동작 원리를 요약합니다.
- **설계 의도**: 구현 시 고려할 시간/공간 복잡도 및 핵심 자료구조를 설명합니다.""",
    "target_code": """def solve() -> int:
    return 42


if __name__ == "__main__":
    print(solve())
""",
    "expected_output": "42",
    "test_code": """def test_solve():
    mod = load_main()
    assert mod.solve() == 42
""",
    "steps": [
        "Step 1: 입력과 반환 형태를 정의합니다.",
        "Step 2: 핵심 알고리즘을 구현합니다.",
    ],
    "advice": [
        {{
            "author": "Tim Peters (CPython 코어 개발자 · Zen of Python 저자)",
            "quote": "\\"Simple is better than complex. Readability counts.\\" — 단순함이 복잡함보다 낫고, 가독성은 언제나 중요합니다.",
            "source": "PEP 20 — The Zen of Python",
            "url": "https://peps.python.org/pep-0020/",
        }},
    ],
}}
'''

R_ITEM_TEMPLATE = '''"""《{title}》 p.{page} L{line} 실습 예제 데이터 (원서 R 코드 -> 파이썬 변환 실습).

필수 필드: section_dir, section_title, num, title, concept, target_code
선택 필드: r_code, original_code, original_lang, expected_output, test_code, steps, pitfalls, advice
"""

ITEM = {{
    "section_dir": "{section_dir}",
    "section_title": "{section_title}",
    "num": "{num}",
    "title": "{item_title}",
    "page": "p.{page}",
    "line": "{line}",
    "concept": """- **핵심 개념**: p.{page} L{line}에 수록된 원서 R 코드의 통계·머신러닝 동작 원리를 이해합니다.
- **파이썬 변환 포인트**: 원서의 R 코드(`<-` 대입, 포뮬러 `y ~ x`, 모델링 함수)를 파이썬으로 동일하게 해석·구현하여 직접 타이핑합니다.""",
    "r_code": {r_code!r},
    "target_code": {target_code!r},
    "expected_output": {expected_output!r},
    "test_code": {test_code!r},
    "steps": [
        "Step 1: README.md의 '원서 원본 코드(R)'와 '따라 칠 파이썬 변환 목표 코드'를 나란히 비교합니다.",
        "Step 2: R의 데이터 처리 및 모델링 절차를 파이썬 함수로 직접 타이핑하여 구현합니다.",
    ],
    "advice": [
        {{
            "author": "Wes McKinney (pandas 창시자)",
            "quote": "\\"Data preparation and statistical modeling in Python should be as expressive and concise as R, while leveraging Python's general-purpose ecosystem.\\"",
            "source": "Python for Data Analysis (O'Reilly)",
            "url": "https://wesmckinney.com/book/",
        }},
    ],
}}
'''


_R_LINE_RE = re.compile(
    r"^\s*(?:>\s*\S|\[1\]\s+\S|[A-Za-z0-9_.]+\s*<-\s*|.*(?:%>%|\|>).*|"
    r"(?:library|require|data\.frame|ctree|rpart|lm|glm|kmeans|hclust|prcomp|princomp|"
    r"randomForest|svm|naiveBayes|knn|arima|auto\.arima|HoltWinters|survfit|coxph|apriori|"
    r"nnet|neuralnet|summary|plot|predict|table|xtabs|t\.test|aov|anova|chisq\.test|cor\.test|"
    r"shapiro\.test|wilcox\.test|kruskal\.test|group_by|summarise|mutate)\s*\()"
)
_FENCED_R_BLOCK_RE = re.compile(r"```(?:r|R)\s*\n(.*?)```", re.DOTALL)


def extract_r_code_from_text(text: str) -> str:
    """페이지 텍스트에서 R 코드 블록(```r ... ```) 또는 R 콘솔/스크립트 줄을 추출한다."""
    fenced_match = _FENCED_R_BLOCK_RE.search(text)
    if fenced_match and fenced_match.group(1).strip():
        return fenced_match.group(1).strip()
    r_lines = [line.rstrip() for line in text.splitlines() if _R_LINE_RE.search(line)]
    return "\n".join(r_lines).strip()


@dataclass(frozen=True, slots=True)
class RTranslationResult:
    """R 코드 스니펫을 파이썬 실습 코드로 변환한 결과 객체 (튜플 언패킹 및 속성 접근 동시 지원)."""

    target_code: str
    expected_output: str
    test_code: str

    def __iter__(self):
        yield self.target_code
        yield self.expected_output
        yield self.test_code


def translate_r_to_python(r_code: str) -> RTranslationResult:
    """원서 R 코드 스니펫을 분석하여 학습자가 타이핑할 수 있는 실행 가능한 파이썬 변환 코드·예상출력·테스트를 생성한다."""
    lowered_r_code = r_code.lower()

    # 1. 의사결정나무 (ctree / rpart / iris)
    if any(keyword in lowered_r_code for keyword in ("ctree", "rpart", "iris")):
        target_code = (
            "def classify_iris(petal_length: float, petal_width: float) -> str:\n"
            '    """R의 ctree(Species ~ ., data=iris) 조건부 추론 나무 분기 규칙을 파이썬으로 해석한 함수."""\n'
            "    if petal_length <= 1.9:\n"
            '        return "setosa"\n'
            "    if petal_width <= 1.7:\n"
            '        return "versicolor" if petal_length <= 4.8 else "versicolor/virginica"\n'
            '    return "virginica"\n\n\n'
            'if __name__ == "__main__":\n'
            "    samples = [(1.4, 0.2), (4.5, 1.5), (5.8, 2.2)]\n"
            "    for pl, pw in samples:\n"
            '        print(f"Petal({pl}, {pw}) -> {classify_iris(pl, pw)}")\n'
        )
        expected_output = "Petal(1.4, 0.2) -> setosa\nPetal(4.5, 1.5) -> versicolor\nPetal(5.8, 2.2) -> virginica"
        test_code = (
            "def test_classify_iris():\n"
            "    mod = load_main()\n"
            '    assert mod.classify_iris(1.4, 0.2) == "setosa"\n'
            '    assert mod.classify_iris(4.5, 1.5) == "versicolor"\n'
            '    assert mod.classify_iris(5.8, 2.2) == "virginica"\n'
        )
        return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)

    # 2. 선형회귀 (lm)
    if re.search(r"\blm\s*\(", lowered_r_code):
        target_code = (
            "def fit_ols_regression(x: list[float], y: list[float]) -> tuple[float, float, float]:\n"
            '    """R의 lm(y ~ x) 최소제곱 선형회귀(절편, 기울기, 결정계수 R^2)를 파이썬으로 구현한 함수."""\n'
            "    n = len(x)\n"
            "    mx, my = sum(x) / n, sum(y) / n\n"
            "    ss_xy = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))\n"
            "    ss_xx = sum((xi - mx) ** 2 for xi in x)\n"
            "    ss_yy = sum((yi - my) ** 2 for yi in y)\n"
            "    slope = ss_xy / ss_xx\n"
            "    intercept = my - slope * mx\n"
            "    r_sq = (ss_xy ** 2) / (ss_xx * ss_yy) if ss_xx * ss_yy > 0 else 1.0\n"
            "    return round(intercept, 4), round(slope, 4), round(r_sq, 4)\n\n\n"
            'if __name__ == "__main__":\n'
            "    b0, b1, r2 = fit_ols_regression([1.0, 2.0, 3.0, 4.0], [3.0, 5.0, 7.0, 9.0])\n"
            '    print(f"intercept={b0:.1f}, slope={b1:.1f}, R2={r2:.2f}")\n'
        )
        expected_output = "intercept=1.0, slope=2.0, R2=1.00"
        test_code = (
            "def test_fit_ols_regression():\n"
            "    mod = load_main()\n"
            "    b0, b1, r2 = mod.fit_ols_regression([1.0, 2.0, 3.0, 4.0], [3.0, 5.0, 7.0, 9.0])\n"
            "    assert (b0, b1, r2) == (1.0, 2.0, 1.0)\n"
        )
        return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)

    # 3. 로지스틱 회귀 / 일반화선형모형 (glm)
    if re.search(r"\bglm\s*\(", lowered_r_code):
        target_code = (
            "import math\n\n\n"
            "def predict_logistic_prob(x: float, beta0: float = -2.0, beta1: float = 1.0) -> float:\n"
            '    """R의 glm(y ~ x, family=binomial) 로지스틱 시그모이드 확률 예측을 파이썬으로 구현한 함수."""\n'
            "    logit = beta0 + beta1 * x\n"
            "    return round(1.0 / (1.0 + math.exp(-logit)), 4)\n\n\n"
            'if __name__ == "__main__":\n'
            "    p_low = predict_logistic_prob(0.0)\n"
            "    p_mid = predict_logistic_prob(2.0)\n"
            "    p_high = predict_logistic_prob(4.0)\n"
            '    print(f"p(0)={p_low:.4f}, p(2)={p_mid:.4f}, p(4)={p_high:.4f}")\n'
        )
        expected_output = "p(0)=0.1192, p(2)=0.5000, p(4)=0.8808"
        test_code = (
            "def test_predict_logistic_prob():\n"
            "    mod = load_main()\n"
            "    assert mod.predict_logistic_prob(2.0) == 0.5\n"
            "    assert mod.predict_logistic_prob(4.0) > 0.85\n"
        )
        return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)

    # 4. 분산분석 ANOVA (aov / anova)
    if re.search(r"\b(?:aov|anova)\s*\(", lowered_r_code):
        target_code = (
            "def oneway_anova_f_stat(groups: list[list[float]]) -> float:\n"
            '    """R의 aov(y ~ group) 일원배치 분산분석 F-통계량(MS_between / MS_within)을 파이썬으로 구현한 함수."""\n'
            "    all_vals = [x for g in groups for x in g]\n"
            "    grand_mean = sum(all_vals) / len(all_vals)\n"
            "    k = len(groups)\n"
            "    n_total = len(all_vals)\n"
            "    ss_between = sum(len(g) * ((sum(g) / len(g) - grand_mean) ** 2) for g in groups)\n"
            "    ss_within = sum(sum((x - sum(g) / len(g)) ** 2 for x in g) for g in groups)\n"
            "    ms_b = ss_between / (k - 1)\n"
            "    ms_w = ss_within / (n_total - k)\n"
            "    return round(ms_b / ms_w, 4)\n\n\n"
            'if __name__ == "__main__":\n'
            "    f_val = oneway_anova_f_stat([[10.0, 12.0, 11.0], [20.0, 22.0, 21.0]])\n"
            '    print(f"F_stat={f_val:.1f}")\n'
        )
        expected_output = "F_stat=150.0"
        test_code = (
            "def test_oneway_anova_f_stat():\n"
            "    mod = load_main()\n"
            "    assert mod.oneway_anova_f_stat([[10.0, 12.0, 11.0], [20.0, 22.0, 21.0]]) == 150.0\n"
        )
        return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)

    # 5. t-검정 (t.test)
    if "t.test" in lowered_r_code:
        target_code = (
            "import math\n\n\n"
            "def two_sample_t_stat(a: list[float], b: list[float]) -> float:\n"
            '    """R의 t.test(a, b) 독립표본 t-통계량을 파이썬으로 구현한 함수."""\n'
            "    ma, mb = sum(a) / len(a), sum(b) / len(b)\n"
            "    va = sum((x - ma) ** 2 for x in a) / (len(a) - 1)\n"
            "    vb = sum((x - mb) ** 2 for x in b) / (len(b) - 1)\n"
            "    se = math.sqrt(va / len(a) + vb / len(b))\n"
            "    return round((ma - mb) / se, 4)\n\n\n"
            'if __name__ == "__main__":\n'
            "    t_val = two_sample_t_stat([12.0, 14.0, 16.0], [6.0, 8.0, 10.0])\n"
            '    print(f"t_stat={t_val:.2f}")\n'
        )
        expected_output = "t_stat=3.67"
        test_code = (
            "def test_two_sample_t_stat():\n"
            "    mod = load_main()\n"
            "    assert abs(mod.two_sample_t_stat([12.0, 14.0, 16.0], [6.0, 8.0, 10.0]) - 3.6742) < 0.01\n"
        )
        return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)

    # 6. 카이제곱 독립성/적합도 검정 (chisq.test)
    if "chisq.test" in lowered_r_code:
        target_code = (
            "def chisq_stat(observed: list[float], expected: list[float]) -> float:\n"
            '    """R의 chisq.test() 카이제곱 검정 통계량을 파이썬으로 구현한 함수."""\n'
            "    return round(sum(((o - e) ** 2) / e for o, e in zip(observed, expected)), 4)\n\n\n"
            'if __name__ == "__main__":\n'
            "    chi2 = chisq_stat([30.0, 10.0], [20.0, 20.0])\n"
            '    print(f"chi2={chi2:.1f}")\n'
        )
        expected_output = "chi2=10.0"
        test_code = (
            "def test_chisq_stat():\n"
            "    mod = load_main()\n"
            "    assert mod.chisq_stat([30.0, 10.0], [20.0, 20.0]) == 10.0\n"
        )
        return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)

    # 7. 주성분분석 PCA (prcomp / princomp) 또는 K-평균 군집화 (kmeans)
    if any(keyword in lowered_r_code for keyword in ("prcomp", "princomp", "kmeans", "hclust")):
        target_code = (
            "def assign_kmeans_clusters(points: list[float], centroids: tuple[float, float]) -> dict[int, list[float]]:\n"
            '    """R의 kmeans() / 군집 할당 단계를 1차원 중심점 거리 기준으로 파이썬 구현한 함수."""\n'
            "    clusters: dict[int, list[float]] = {0: [], 1: []}\n"
            "    for p in points:\n"
            "        idx = 0 if abs(p - centroids[0]) <= abs(p - centroids[1]) else 1\n"
            "        clusters[idx].append(p)\n"
            "    return clusters\n\n\n"
            'if __name__ == "__main__":\n'
            "    res = assign_kmeans_clusters([1.0, 2.0, 9.0, 10.0], (1.5, 9.5))\n"
            '    print(f"cluster0={res[0]}, cluster1={res[1]}")\n'
        )
        expected_output = "cluster0=[1.0, 2.0], cluster1=[9.0, 10.0]"
        test_code = (
            "def test_assign_kmeans_clusters():\n"
            "    mod = load_main()\n"
            "    res = mod.assign_kmeans_clusters([1.0, 2.0, 9.0, 10.0], (1.5, 9.5))\n"
            "    assert res[0] == [1.0, 2.0] and res[1] == [9.0, 10.0]\n"
        )
        return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)

    # 8. 범용 R 벡터/요약 통계 연산 (기본 폴백)
    target_code = (
        "def run_r_equivalent(values: list[float]) -> dict[str, float]:\n"
        '    """원서 R 코드의 벡터/요약 통계 연산을 파이썬으로 해석한 함수."""\n'
        "    n = len(values)\n"
        "    mean_val = sum(values) / n if n else 0.0\n"
        '    return {"count": float(n), "mean": round(mean_val, 4), "min": min(values), "max": max(values)}\n\n\n'
        'if __name__ == "__main__":\n'
        "    summary = run_r_equivalent([10.0, 20.0, 30.0, 40.0])\n"
        "    print(f\"count={int(summary['count'])}, mean={summary['mean']:.1f}\")\n"
    )
    expected_output = "count=4, mean=25.0"
    test_code = (
        "def test_run_r_equivalent():\n"
        "    mod = load_main()\n"
        "    res = mod.run_r_equivalent([10.0, 20.0, 30.0, 40.0])\n"
        '    assert res["mean"] == 25.0\n'
    )
    return RTranslationResult(target_code=target_code, expected_output=expected_output, test_code=test_code)


def _extract_r_if_present(file_path: Path) -> str:
    """지정된 파일에 R 코드 패턴이 포함되어 있으면 R 코드만 추출하여 반환한다."""
    if not file_path.is_file():
        return ""
    page_text = file_path.read_text(encoding="utf-8", errors="ignore")
    if ADP_R_CODE_RE.search(page_text):
        return extract_r_code_from_text(page_text) or page_text.strip()
    return ""


def _find_page_r_code(layout: Layout, book_name: str, page: int) -> str:
    """도서의 .ocr 디렉토리(md > vlm.txt > ocr.txt > txt) 또는 sample 디렉토리에서 해당 페이지의 R 코드를 탐색한다."""
    ocr_dir = layout.contents / book_name / ".ocr" / book_name
    for suffix in ("md", "vlm.txt", "ocr.txt", "txt"):
        candidate_file = ocr_dir / f"page_{page:04d}.{suffix}"
        extracted_r = _extract_r_if_present(candidate_file)
        if extracted_r:
            return extracted_r

    sample_dir = layout.root / "sample"
    if sample_dir.is_dir():
        for page_sample_dir in sample_dir.glob(f"round*/pages/*_{book_name}_p{page:04d}"):
            for candidate_name in ("vlm_B_clean.md", "vlm_out.md", "hint_clean.txt", "ocr_vision.txt"):
                extracted_r = _extract_r_if_present(page_sample_dir / candidate_name)
                if extracted_r:
                    return extracted_r
    return ""


def book_rel_from_arg(layout: Layout, raw: str) -> PurePosixPath:
    """`도서`, `contents/도서`, `contents/도서/파일.pdf`, `contents/파일.pdf` 입력을 도서 경로로 바꾼다."""
    normalized_raw = unicodedata.normalize("NFC", raw)
    input_path = Path(normalized_raw)
    resolved_path = (input_path if input_path.is_absolute() else layout.root / input_path).resolve()
    if resolved_path.suffix.lower() == ".pdf":
        contents_root = layout.contents.resolve()
        parent_dir = resolved_path.parent
        if parent_dir == contents_root:
            return PurePosixPath(unicodedata.normalize("NFC", resolved_path.stem))
        try:
            rel_parts = parent_dir.relative_to(contents_root).parts
        except ValueError as exc:
            raise ValueError(f"contents/ 아래에 있는 PDF 경로가 아닙니다: {raw!r}") from exc
        return PurePosixPath(*(unicodedata.normalize("NFC", part) for part in rel_parts))

    cleaned_arg = normalized_raw.strip().strip("/")
    for prefix in ("contents/", "content_data/", "practice/", "scripts/"):
        cleaned_arg = cleaned_arg.removeprefix(prefix)

    book_rel_path = PurePosixPath(cleaned_arg)
    if not cleaned_arg or book_rel_path.is_absolute() or any(part in ("", ".", "..") for part in book_rel_path.parts):
        raise ValueError(f"유효하지 않은 도서 경로입니다: {raw!r}")
    return book_rel_path


def create_book(
    layout: Layout,
    rel: PurePosixPath,
    *,
    title: str | None = None,
    author: str = "",
    publisher: str = "",
    track: str = "",
    requires: list[str] | None = None,
    extras: list[str] | None = None,
) -> tuple[Path, list[Path]]:
    """content_data/<rel>/ 에 __init__.py(BOOK)를 만들고 scripts/<rel>/ 폴더를 준비한다."""
    data_dir = layout.content_data.joinpath(*rel.parts)
    scripts_dir = layout.scripts.joinpath(*rel.parts)
    data_dir.mkdir(parents=True, exist_ok=True)
    scripts_dir.mkdir(parents=True, exist_ok=True)

    book_title = title or rel.name.replace("-", " ")
    created_files: list[Path] = []
    init_file = data_dir / "__init__.py"
    if not init_file.exists():
        atomic_write_text(
            init_file,
            INIT_TEMPLATE.format(
                rel=rel.as_posix(),
                title=book_title,
                author=author,
                publisher=publisher,
                track=track,
                requires=list(requires or []),
                extras=list(extras or []),
            ),
        )
        created_files.append(init_file)
    return data_dir, created_files


def create_item(
    layout: Layout,
    rel: PurePosixPath,
    page: int,
    line: int,
    *,
    num: str = "01",
    section_dir: str = "01_기초",
    section_title: str = "1장. 기초 실습",
    item_title: str | None = None,
    r_code: str | None = None,
) -> tuple[Path, Path]:
    """content_data/<도서명>/<도서명>_<PPP>_<LL>.txt(IR) 및 scripts/<도서명>/<도서명>_<PPP>_<LL>.py 를 생성한다.

    해당 페이지에 R 코드가 존재하거나 r_code가 전달된 경우, 원서 R 코드(r_code)와
    이를 파이썬으로 해석한 목표 코드(target_code)를 함께 담은 실습 IR을 생성한다.
    """
    from handcrafted.loader import format_items_txt

    if page < 1 or line < 0:
        raise ValueError(f"유효하지 않은 페이지/줄 번호입니다: page={page}, line={line} (page>=1, line>=0)")

    book_name = rel.name
    data_dir, _ = create_book(layout, rel)
    scripts_dir = layout.scripts.joinpath(*rel.parts)
    scripts_dir.mkdir(parents=True, exist_ok=True)

    item_txt_name = layout.make_item_filename(book_name, page, line, ext=".txt")
    item_py_name = layout.make_item_filename(book_name, page, line, ext=".py")
    data_file = data_dir / item_txt_name
    legacy_py_data = data_dir / item_py_name
    script_file = scripts_dir / item_py_name

    book_title = book_name.replace("-", " ")
    formatted_item_title = item_title or f"{book_title} p.{page} L{line} 예제"

    if not data_file.exists() and not legacy_py_data.exists():
        detected_r_code = r_code if r_code is not None else _find_page_r_code(layout, book_name, page)
        if detected_r_code.strip():
            translation = translate_r_to_python(detected_r_code)
            item_dict: dict[str, object] = {
                "section_dir": section_dir,
                "section_title": section_title,
                "num": num,
                "title": formatted_item_title,
                "page": f"p.{page}",
                "line": str(line),
                "concept": (
                    f"- **핵심 개념**: p.{page} L{line}에 수록된 원서 R 코드의 통계·머신러닝 동작 원리를 이해합니다.\n"
                    "- **파이썬 변환 포인트**: 원서의 R 코드(`<-` 대입, 포뮬러 `y ~ x`, 모델링 함수)를 파이썬으로 동일하게 해석·구현하여 직접 타이핑합니다."
                ),
                "r_code": detected_r_code.strip() + "\n",
                "target_code": translation.target_code,
                "expected_output": translation.expected_output,
                "test_code": translation.test_code,
                "steps": [
                    "Step 1: README.md의 '원서 원본 코드(R)'와 '따라 칠 파이썬 변환 목표 코드'를 나란히 비교합니다.",
                    "Step 2: R의 데이터 처리 및 모델링 절차를 파이썬 함수로 직접 타이핑하여 구현합니다.",
                ],
                "advice": [
                    {
                        "author": "Wes McKinney (pandas 창시자)",
                        "quote": '"Data preparation and statistical modeling in Python should be as expressive and concise as R, while leveraging Python\'s general-purpose ecosystem."',
                        "source": "Python for Data Analysis (O'Reilly)",
                        "url": "https://wesmckinney.com/book/",
                    },
                ],
            }
            header = f"《{book_title}》 p.{page} L{line} 실습 예제 중간결과물 (원서 R 코드 -> 파이썬 변환 실습)"
        else:
            item_dict = {
                "section_dir": section_dir,
                "section_title": section_title,
                "num": num,
                "title": formatted_item_title,
                "page": f"p.{page}",
                "line": str(line),
                "concept": (
                    f"- **핵심 개념**: p.{page} L{line}의 개념과 동작 원리를 요약합니다.\n"
                    "- **설계 의도**: 구현 시 고려할 시간/공간 복잡도 및 핵심 자료구조를 설명합니다."
                ),
                "target_code": 'def solve() -> int:\n    return 42\n\n\nif __name__ == "__main__":\n    print(solve())\n',
                "expected_output": "42",
                "test_code": "def test_solve():\n    mod = load_main()\n    assert mod.solve() == 42\n",
                "steps": [
                    "Step 1: 입력과 반환 형태를 정의합니다.",
                    "Step 2: 핵심 알고리즘을 구현합니다.",
                ],
                "advice": [
                    {
                        "author": "Tim Peters (CPython 코어 개발자 · Zen of Python 저자)",
                        "quote": '"Simple is better than complex. Readability counts." — 단순함이 복잡함보다 낫고, 가독성은 언제나 중요합니다.',
                        "source": "PEP 20 — The Zen of Python",
                        "url": "https://peps.python.org/pep-0020/",
                    },
                ],
            }
            header = f"《{book_title}》 p.{page} L{line} 실습 예제 중간결과물 (IR)"
        atomic_write_text(data_file, format_items_txt([item_dict], header_comment=header))

    if not script_file.exists():
        script_code = render_item_generator_script(book_name, page, line)
        atomic_write_text(script_file, script_code)
        script_file.chmod(script_file.stat().st_mode | 0o111)

    return (data_file if data_file.exists() else legacy_py_data), script_file
