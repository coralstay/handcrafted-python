"""practice/ 실습 파일 템플릿 (README.md · main.py · test_main.py · 장/도서 목차).

handcrafted-cpp generate_*.py 의 make_readme / make_main_stub / make_test_stub 대응.
pytest 기반 표준 테스트를 생성하며, PITFALLS.md와 .skeleton/ 은 doctree practice가 채운다.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from handcrafted.catalog import Book
from handcrafted.frontmatter import banner
from handcrafted.masters import select_advice
from handcrafted.schema import Item

CASES_DIR = "cases"


def _location_suffix(item: Item) -> str:
    return f" ({item.location_badge})" if item.location_badge else ""


def _fence(text: str, lang: str = "text") -> str:
    return f"```{lang}\n{text}\n```\n"


def render_readme(book: Book, item: Item, practice_rel: PurePosixPath) -> str:
    target_dir = f"practice/{practice_rel.parent.as_posix()}"
    parts = [
        banner(practice_rel, book.citation),
        f"# {item.title}{_location_suffix(item)}\n\n",
        f"> **도서**: {book.citation}  \n> **장**: {item.section_title}\n\n",
    ]
    if item.problem:
        parts.append(f"## 문제\n{item.problem}\n\n")
    parts.append(f"## 핵심 개념 & 원리\n{item.concept}\n\n")
    if item.formulas:
        parts.append("## 수식 (Formulas)\n")
        for formula in item.formulas:
            clean_formula = formula.strip().strip("$").strip()
            parts.append(f"$${clean_formula}$$\n\n")
    if item.tables:
        parts.append("## 표 (Tables)\n")
        for table in item.tables:
            parts.append(table.strip() + "\n\n")
    if item.figures:
        parts.append("## 그림 · 차트 · 그래프 (Figures & Graphs)\n")
        for figure in item.figures:
            parts.append(_fence(figure.strip(), "figure") + "\n")
    if item.source_files:
        parts.append(
            "> 목표 코드 출처: "
            + ", ".join(f"`contents/{book.rel}/{source_file}`" for source_file in item.source_files)
            + "\n\n"
        )
    if item.original_code:
        lang = (item.original_lang or "r").lower()
        lang_label = "R" if lang == "r" else lang.upper()
        parts.append(
            f"## 원서 원본 코드 (`{lang_label}`)\n"
            f"> 원서에 수록된 {lang_label} 코드 원문입니다. 아래의 **파이썬(Python) 해석·변환 목표 코드**와 비교하며 `main.py`에 직접 파이썬 코드를 타이핑해 보세요.\n\n"
            + _fence(item.original_code, lang)
            + "\n"
        )
        parts.append("## 따라 칠 파이썬 변환 목표 코드 (`main.py`)\n" + _fence(item.target_code, "python"))
    else:
        parts.append("## 따라 칠 목표 코드 (`main.py`)\n" + _fence(item.target_code, "python"))
    if item.expected_output:
        parts.append("\n## 예상 실행 결과\n" + _fence(item.expected_output))
    if item.cases:
        parts.append(f"\n## 예제 입출력 (`{CASES_DIR}/`)\n")
        for case_num, (stdin_text, stdout_text) in enumerate(item.cases, 1):
            parts.append(f"\n**예제 {case_num}** 입력\n" + _fence(stdin_text) + "출력\n" + _fence(stdout_text))
    if item.test_code:
        parts.append("\n## 추천 pytest 검증 코드 (`test_main.py`)\n" + _fence(item.test_code, "python"))
    if item.extra_files:
        parts.append(
            "\n## 추가 작업 파일\n" + "".join(f"- `{extra_filename}`\n" for extra_filename, _ in item.extra_files)
        )
    if item.pitfalls:
        parts.append("\n## 주의할 점\n" + "".join(f"- {pitfall}\n" for pitfall in item.pitfalls))

    masters_list = select_advice(
        book_name=book.rel.name,
        title=item.title,
        concept=item.concept,
        target_code=item.target_code,
        explicit=item.advice,
    )
    if masters_list:
        parts.append("\n## 파이썬 대가들의 조언 (Words from the Masters)\n")
        for master_advice in masters_list:
            parts.append(
                f"> {master_advice.quote}\n>\n> — **{master_advice.author}**, [{master_advice.source}]({master_advice.url})\n\n"
            )

    if item.refs:
        parts.append("## 참고\n" + "".join(f"- [{title}]({url})\n" for title, url in item.refs))
    parts.append(
        "\n## 실행 · 검증 · 초기화\n```bash\n"
        f"./scripts/run.py {target_dir}\n./scripts/test.py {target_dir}\n./scripts/reset.py {target_dir}\n```\n"
    )
    return "".join(parts)


def render_main_stub(book: Book, item: Item, practice_rel: PurePosixPath) -> str:
    header = [
        f"# [{item.section_title}]",
        f"# {item.title}{_location_suffix(item)}",
        "# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.",
    ]
    if item.problem:
        header += ["#", "# --- 문제 ---", *(f"# {line}".rstrip() for line in item.problem.splitlines())]
    if item.original_code:
        lang_label = "R" if (item.original_lang or "r").lower() == "r" else item.original_lang.upper()
        header += [
            "#",
            f"# --- 원서 원본 코드 ({lang_label}) ---",
            *(f"# {line}".rstrip() for line in item.original_code.splitlines()),
            "# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)",
        ]
    if item.expected_output:
        header += [
            "#",
            "# --- 예상 실행 결과 ---",
            *(f"# {line}".rstrip() for line in item.expected_output.splitlines()),
        ]
    steps = [f"    # {step}" for step in item.steps] or ["    # README.md의 목표 코드를 보며 직접 타이핑해 보세요."]
    return (
        banner(practice_rel, book.citation)
        + "\n".join(header)
        + "\n\n\ndef main() -> None:\n"
        + "\n".join(steps)
        + '\n    pass\n\n\nif __name__ == "__main__":\n    main()\n'
    )


def test_func_name(item: Item) -> str:
    raw_name = "".join(char if char.isalnum() or char == "_" else "_" for char in f"test_{item.num}_{item.slug}")
    return raw_name if raw_name.isidentifier() else f"test_{item.num}"


_LOAD_MAIN = (
    "def _is_untouched_stub() -> bool:\n"
    '    src = (HERE / "main.py").read_text(encoding="utf-8")\n'
    '    code_lines = [line.strip() for line in src.splitlines() if line.strip() and not line.strip().startswith("#")]\n'
    '    return code_lines == ["def main() -> None:", "pass", \'if __name__ == "__main__":\', "main()"]\n\n\n'
    "def load_main():\n"
    '    """같은 폴더의 main.py를 모듈로 동적 로드한다 (미작성 스켈레톤이면 pytest.skip)."""\n'
    "    if _is_untouched_stub():\n"
    "        if pytest is not None:\n"
    '            pytest.skip("TODO: main.py에 목표 코드를 타이핑하여 실습을 완성하세요.")\n'
    '    spec = importlib.util.spec_from_file_location("kata_main", HERE / "main.py")\n'
    "    if spec is None or spec.loader is None:\n"
    '        raise ImportError("main.py를 로드할 수 없습니다.")\n'
    "    module = importlib.util.module_from_spec(spec)\n"
    "    spec.loader.exec_module(module)\n"
    "    return module\n"
)


def render_test_stub(book: Book, item: Item, practice_rel: PurePosixPath) -> str:
    imports = ["import importlib.util", "import pathlib"]
    cleaned_test_code = item.test_code.strip() if item.test_code else ""
    if "runpy." in cleaned_test_code or "import runpy" in cleaned_test_code:
        imports.append("import runpy")
        cleaned_test_code = "\n".join(
            line for line in cleaned_test_code.splitlines() if line.strip() != "import runpy"
        ).strip()
    if item.cases:
        imports.append("import subprocess")
    imports.append("import sys")

    body = [
        banner(practice_rel, book.citation),
        f"# [{item.section_title}]\n# {item.title}{_location_suffix(item)}\n",
        "# pytest 표준에 맞춰 테스트를 작성해 검증하세요 (pytest test_main.py).\n",
        "\n".join(imports) + "\n\n"
        "try:\n"
        "    import pytest\n"
        "except ImportError:\n"
        "    pytest = None\n\n"
        "HERE = pathlib.Path(__file__).resolve().parent\n\n\n",
    ]

    if item.cases:
        body.append(
            "def test_cases() -> None:\n"
            '    """cases/NN.in 을 표준 입력으로 main.py를 실행해 cases/NN.out 과 비교한다."""\n'
            '    cases = sorted((HERE / "cases").glob("*.in"))\n'
            "    for case_in in cases:\n"
            "        proc = subprocess.run(\n"
            '            [sys.executable, str(HERE / "main.py")],\n'
            '            input=case_in.read_text(encoding="utf-8"),\n'
            "            capture_output=True, text=True, cwd=HERE, timeout=10,\n"
            "        )\n"
            '        expected = case_in.with_suffix(".out").read_text(encoding="utf-8")\n'
            "        assert proc.stdout.strip() == expected.strip(), proc.stderr\n\n"
        )
    elif cleaned_test_code:
        body.append(_LOAD_MAIN + "\n\n")
        body.append(f"# --- 추천 검증 테스트 ---\n{cleaned_test_code}\n\n")
    else:
        body.append(_LOAD_MAIN + "\n\n")
        body.append(
            f"def {test_func_name(item)}() -> None:\n"
            "    load_main()\n"
            "    if pytest is not None:\n"
            '        pytest.skip("TODO: 실습 검증 코드를 직접 작성하세요.")\n'
            "    else:\n"
            '        print("TODO: 실습 검증 코드를 직접 작성하세요.")\n\n'
        )

    body.append(
        '\nif __name__ == "__main__":\n'
        "    if pytest is not None:\n"
        "        sys.exit(pytest.main([__file__]))\n"
        "    else:\n"
        "        for name, func in list(globals().items()):\n"
        '            if name.startswith("test_") and callable(func):\n'
        "                func()\n"
        '        print("OK")\n'
    )
    return "".join(body)


def render_test_forwarder(book: Book | None = None, practice_rel: PurePosixPath | None = None) -> str:
    """test.py 호출 시 test_main.py를 실행해 주는 하위 호환 브리지."""
    header_banner = banner(practice_rel, book.citation) if (book and practice_rel) else ""
    return (
        header_banner + "# Forwarder for backward compatibility with unittest / doctree practice --check\n"
        "import pathlib\n"
        "import subprocess\n"
        "import sys\n\n"
        'if __name__ == "__main__":\n'
        '    target = pathlib.Path(__file__).resolve().parent / "test_main.py"\n'
        "    sys.exit(subprocess.call([sys.executable, str(target)]))\n"
    )


def render_section_index(
    section_title: str,
    items: list[Item],
    *,
    book: Book | None = None,
    practice_rel: PurePosixPath | None = None,
) -> str:
    header_banner = banner(practice_rel, book.citation) if (book and practice_rel) else ""
    lines = [f"# {section_title}", ""]
    lines += [
        f"- [`{item.item_dir}/`](./{item.item_dir}/README.md) — {item.title}{_location_suffix(item)}" for item in items
    ]
    return header_banner + "\n".join(lines) + "\n"


def render_book_index(
    book: Book,
    sections: list[tuple[str, str, int]],
    *,
    practice_rel: PurePosixPath | None = None,
) -> str:
    index_rel = practice_rel or PurePosixPath(*book.rel.parts, "README.md")
    lines = [
        f"# {book.citation} 실습장",
        "",
        "원문 예제를 직접 타이핑하고 실행·테스트하는 실습 디렉토리입니다.",
        "",
        "## 장 목록",
        "",
    ]
    lines += [
        f"- [`{section_dir}/`](./{section_dir}/README.md) — {section_title} ({item_count}개 항목)"
        for section_dir, section_title, item_count in sections
    ]
    return banner(index_rel, book.citation) + "\n".join(lines) + "\n"
