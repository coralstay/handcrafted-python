# ---
# title: handcrafted.masters
# description: 파이썬 대가·코어 개발자·오픈소스 창시자 조언 레지스트리 및 문맥 매칭 엔진
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-04'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 select_advice의 1글자 4-튜플 언패킹(a, q, s, u)과 축약어(kw)가 필드 순서 오독 위험을 유발했다(#13).
#   참고: 루시아노 하말류 『flunt python』(명시적 언패킹), 더스틴 보즈웰 『읽기 쉬운 코드』 §3(오해 없는 이름).
# [동작] 항목에 명시된 advice를 우선 반영하고, 없으면 도서·제목·개념·코드 키워드 매칭 점수순으로 최대 limit건을 선택한다.
# [확인] scripts/tests/test_handcrafted.py, test_scenarios.py로 검증한다.
# [한계] 키워드 부분 문자열 매칭 기반이며 의미론적 임베딩 검색은 수행하지 않는다.

"""파이썬 대가·코어 개발자·핵심 오픈소스 창시자 조언 레지스트리 (원문 링크 필수).

`practice/<도서>/<장>/<항목>/README.md` 에 들어갈 '파이썬 대가들의 조언 (Words from the Masters)' 섹션을
항목별 명시적 `advice` 데이터와 코드/개념 키워드 기반 자동 매칭으로 생성한다.
모든 조언 항목은 반드시 검증 가능한 원문 링크(PEP, CPython GitHub, PyPI/pip, 저자 공식 저장소)를 포함한다.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MasterAdvice:
    """파이썬 대가·창시자·메인테이너의 조언 한 건."""

    author: str
    quote: str
    source: str
    url: str
    keywords: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# 파이썬 대가·코어 개발자·핵심 라이브러리 창시자 표준 레지스트리
# ---------------------------------------------------------------------------

MASTER_REGISTRY: tuple[MasterAdvice, ...] = (
    MasterAdvice(
        author="Tim Peters (CPython 코어 개발자 · Timsort & Zen of Python 저자)",
        quote=(
            '"Simple is better than complex. Readability counts. Explicit is better than implicit." — '
            "단순함이 복잡함보다 낫고, 가독성은 언제나 중요하며, 암시적인 마법보다 명시적인 코드가 낫습니다."
        ),
        source="PEP 20 — The Zen of Python",
        url="https://peps.python.org/pep-0020/",
        keywords=("default", "basic", "zen", "기초"),
    ),
    MasterAdvice(
        author="Guido van Rossum (Python 창시자 · BDFL)",
        quote=(
            '"Code is read much more often than it is written." — '
            "코드는 작성되는 순간보다 읽히는 순간이 훨씬 많습니다. 일관된 네이밍과 명확한 함수 경계로 미래의 독자를 배려하세요."
        ),
        source="PEP 8 — Style Guide for Python Code",
        url="https://peps.python.org/pep-0008/",
        keywords=("def ", "class ", "style", "함수", "클래스"),
    ),
    MasterAdvice(
        author="Raymond Hettinger (CPython 코어 개발자 · itertools/collections 설계자)",
        quote=(
            '"Replace index-heavy C-style loops with Pythonic iterators, enumerate(), unpacking, and built-in collections." — '
            "인덱스 변수를 직접 증감하는 C 스타일 루프 대신 enumerate, zip, 언패킹, collections/itertools 내장 도구를 활용하세요."
        ),
        source="CPython GitHub — Modules/itertoolsmodule.c",
        url="https://github.com/python/cpython/blob/main/Modules/itertoolsmodule.c",
        keywords=("for ", "range(", "enumerate", "zip(", "itertools", "collections", "deque", "Counter", "defaultdict"),
    ),
    MasterAdvice(
        author="Luciano Ramalho (《Fluent Python》 저자 · PSF Fellow)",
        quote=(
            '"Leverage the Python Data Model: implement special methods (__repr__, __len__, __getitem__, __iter__) '
            'so your objects behave like native Python types." — '
            "파이썬 데이터 모델( 특별 메서드)을 구현하면 사용자 정의 객체가 파이썬 내장 객체처럼 자연스럽고 일관되게 동작합니다."
        ),
        source="Fluent Python (2nd Ed.) Official GitHub Repository",
        url="https://github.com/fluentpython/example-code-2e",
        keywords=("__", "dataclass", "property", "flunt-python", "객체", "매직", "던더"),
    ),
    MasterAdvice(
        author="Brett Slatkin (《Effective Python》 저자 · Google Principal Engineer)",
        quote=(
            '"Use comprehensions and generator expressions for concise transformations, but switch to helper functions '
            'and yield when logic exceeds two subexpressions." — '
            "컴프리헨션과 제너레이터 식은 간결한 변환에 탁월하지만, 조건·루프가 2단계를 넘어가면 일반 함수와 yield로 분리하세요."
        ),
        source="Effective Python Official GitHub Repository",
        url="https://github.com/bslatkin/effectivepython",
        keywords=("yield", "comprehension", "컴프리헨션", "제너레이터", "lambda"),
    ),
    MasterAdvice(
        author="Travis Oliphant & NumPy Core Developers (NumPy / SciPy 창시자)",
        quote=(
            '"Push element-wise loops into compiled C kernels via ndarray vectorization and broadcasting." — '
            "파이썬 for 루프로 배열 원소를 하나씩 순회하지 말고, ndarray 벡터화와 브로드캐스팅으로 연산을 C 커널에 위임하세요."
        ),
        source="PyPI — numpy (pip install numpy) · NumPy GitHub",
        url="https://pypi.org/project/numpy/",
        keywords=("numpy", "np.", "ndarray", "array(", "linspace", "arange", "dot", "행렬", "배열"),
    ),
    MasterAdvice(
        author="Wes McKinney (pandas & Apache Arrow 창시자 · 《Python for Data Analysis》 저자)",
        quote=(
            '"Align data explicitly by index labels and prefer vectorized Series/DataFrame operations over iterrows()." — '
            "인덱스 정렬을 명시적으로 다루고, 행 단위 순회(iterrows) 대신 벡터화된 Series/DataFrame 연산과 groupby를 사용하세요."
        ),
        source="PyPI — pandas (pip install pandas) · pandas-dev GitHub",
        url="https://pypi.org/project/pandas/",
        keywords=("pandas", "pd.", "DataFrame", "Series", "read_csv", "groupby", "iloc", "loc", "데이터프레임"),
    ),
    MasterAdvice(
        author="Gaël Varoquaux, Fabian Pedregosa & scikit-learn Core Team",
        quote=(
            '"Encapsulate preprocessing and modeling inside a Pipeline so fit() is called only on training data, '
            'preventing data leakage into validation/test sets." — '
            "전처리와 모델 학습을 Pipeline으로 캡슐화하고 fit()은 오직 학습 데이터에만 호출하여 테스트 데이터 누수(Data Leakage)를 막으세요."
        ),
        source="PyPI — scikit-learn (pip install scikit-learn) · scikit-learn GitHub",
        url="https://pypi.org/project/scikit-learn/",
        keywords=(
            "sklearn",
            "scikit-learn",
            "train_test_split",
            "fit(",
            "predict(",
            "cross_val",
            "GridSearchCV",
            "머신러닝",
            "분류",
            "회귀",
        ),
    ),
    MasterAdvice(
        author="Soumith Chintala, Adam Paszke & PyTorch Core Team / François Chollet",
        quote=(
            '"Keep tensor dimensions explicit, verify gradient flow, and strictly separate training mode '
            'from evaluation (torch.no_grad())." — '
            "텐서의 형상(shape)을 항상 명시적으로 검증하고, 역전파 학습 단계와 추론(no_grad) 단계를 엄격히 분리하세요."
        ),
        source="PyPI — torch (pip install torch) · PyTorch GitHub",
        url="https://pypi.org/project/torch/",
        keywords=(
            "torch",
            "nn.",
            "backward",
            "gradient",
            "딥러닝",
            "신경망",
            "Deep-Learning",
            " 퍼셉트론",
            "오차역전파",
        ),
    ),
    MasterAdvice(
        author="Donald E. Knuth & Tim Peters (알고리즘 분석 및 CPython Timsort 설계)",
        quote=(
            '"Premature optimization is the root of all evil — establish a clear loop invariant and asymptotic '
            'time/space complexity bound first, then measure." — '
            "성급한 최적화에 앞서 루프 불변식(Invariant)과 점근적 시간·공간 복잡도를 먼저 증명하고 실측하세요."
        ),
        source="CPython GitHub — Objects/listsort.txt (Timsort Design Notes)",
        url="https://github.com/python/cpython/blob/main/Objects/listsort.txt",
        keywords=("알고리즘", "자료구조", "시간 복잡도", "재귀", "탐색", "정렬", "그래프", "동적 계획법", "트리", "힙"),
    ),
    MasterAdvice(
        author="Simon Willison, Harrison Chase & Pydantic Core Team (LLM 엔지니어링)",
        quote=(
            '"Treat LLM prompts and structured outputs as typed contracts: validate schemas deterministically '
            'and trace every token and tool call." — '
            "LLM 입출력을 타입이 부여된 스키마 계약(Pydantic)으로 다루고, 응답 구조와 토큰 비용을 결정론적으로 검증하세요."
        ),
        source="PyPI — pydantic (pip install pydantic) · Pydantic GitHub",
        url="https://pypi.org/project/pydantic/",
        keywords=("LLM", "openai", "langchain", "prompt", "embedding", "RAG", "애플리케이션", "프롬프트"),
    ),
    MasterAdvice(
        author="Brian Okken & Hynek Schlawack (《Python Testing with pytest》 저자 · pytest/attrs 메인테이너)",
        quote=(
            '"Write small, deterministic tests with plain assert statements so that any regression immediately '
            'pinpoints the broken invariant." — '
            "단순하고 결정론적인 assert 단위 테스트를 함께 작성하여, 코드가 깨졌을 때 즉시 원인이 드러나게 하세요."
        ),
        source="PyPI — pytest (pip install pytest) · pytest-dev GitHub",
        url="https://pypi.org/project/pytest/",
        keywords=("pytest", "assert", "test_"),
    ),
)


def select_advice(
    *,
    book_name: str = "",
    title: str = "",
    concept: str = "",
    target_code: str = "",
    explicit: tuple[tuple[str, str, str, str], ...] = (),
    limit: int = 2,
) -> list[MasterAdvice]:
    """항목에 명시된 advice가 있으면 우선 사용하고, 없으면 코드·개념·도서 키워드에 맞춰 대가의 조언을 자동 선택한다."""
    if explicit:
        return [
            MasterAdvice(author=author, quote=quote, source=source, url=url)
            for author, quote, source, url in explicit
        ]

    haystack = f"{book_name}\n{title}\n{concept}\n{target_code}".lower()
    scored: list[tuple[int, int, MasterAdvice]] = []
    for idx, entry in enumerate(MASTER_REGISTRY):
        hits = sum(1 for keyword in entry.keywords if keyword.lower() in haystack)
        if hits > 0:
            scored.append((hits, -idx, entry))

    scored.sort(reverse=True)
    chosen = [entry for _, _, entry in scored[:limit]]

    # 최소 2개의 조언을 보장 (기본: Tim Peters PEP 20 + Guido van Rossum PEP 8)
    for fallback in MASTER_REGISTRY[:2]:
        if len(chosen) >= limit:
            break
        if fallback not in chosen:
            chosen.append(fallback)
    return chosen
