# ---
# title: handcrafted.render
# description: practice/ 실습 파일(README.md·main.py·test_main.py·test.py·목차) 템플릿 렌더러
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 render.py는 (1) 본문에 삼중 백틱(```)이 있으면 마크다운 펜스가 붕괴했고(EC-27 · CommonMark §4.5),
#   (2) test_cases()가 proc.returncode == 0을 확인하지 않아 크래시한 main.py가 통과했으며(EC-27),
#   (3) load_main()이 sys.modules[spec.name] 등록을 누락해 dataclass/pickle이 실패했다(EC-27).
#   참고: 마틴 파울러 『리팩터링 2판』(함수 추출), 루시아노 하말류 『flunt python』(임포트 프로토콜),
#   CommonMark 0.31.2 §4.5 (https://spec.commonmark.org/0.31.2/#fenced-code-blocks).
# [동작] 본문 내 최장 연속 백틱 수 + 1 길이의 동적 펜스를 생성하고,
#   안전한 load_main(sys.modules 등록)과 종료 코드 검증 포함 test_cases 템플릿을 렌더링한다.
# [확인] scripts/tests/test_handcrafted.py, test_scenarios.py, test_advanced_quality.py로 검증한다.
# [한계] 백틱 펜스만 동적 확장하며 틸드(~~~) 펜스 혼용은 생성하지 않는다.

"""practice/ 실습 파일 템플릿 (README.md · main.py · test_main.py · 장/도서 목차)."""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from handcrafted.catalog import Book
from handcrafted.frontmatter import banner
from handcrafted.masters import select_advice
from handcrafted.schema import Item

CASES_DIR = "cases"
_BACKTICK_RUN_RE = re.compile(r"`+")


def _location_suffix(item: Item) -> str:
    return f" ({item.location_badge})" if item.location_badge else ""


def _fence(text: str, lang: str = "text") -> str:
    """본문 내 최장 연속 백틱보다 긴 펜스를 동적 생성해 마크다운 붕괴를 방지한다 (CommonMark §4.5, EC-27)."""  # ---- 1
    max_ticks = max((len(match.group(0)) for match in _BACKTICK_RUN_RE.finditer(text)), default=0)
    delimiter = "`" * max(3, max_ticks + 1)
    return f"{delimiter}{lang}\n{text}\n{delimiter}\n"


def _render_readme_media_sections(item: Item) -> list[str]:
    parts: list[str] = []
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
        parts.extend(table.strip() + "\n\n" for table in item.tables)
    if item.figures:
        parts.append("## 그림 · 차트 · 그래프 (Figures & Graphs)\n")
        parts.extend(_fence(figure.strip(), "figure") + "\n" for figure in item.figures)
    return parts


def _render_readme_code_sections(book: Book, item: Item) -> list[str]:
    parts: list[str] = []
    if item.source_files:
        sources_md = ", ".join(f"`contents/{book.rel}/{source_file}`" for source_file in item.source_files)
        parts.append(f"> 목표 코드 출처: {sources_md}\n\n")
    if item.original_code:
        lang = (item.original_lang or "r").lower()
        lang_label = "R" if lang == "r" else lang.upper()
        parts.append(
            f"## 원서 원본 코드 (`{lang_label}`)\n"
            f"> 원서에 수록된 {lang_label} 코드 원문입니다. 아래의 **파이썬(Python) 해석·변환 목표 코드**와 비교하며 `main.py`에 직접 파이썬 코드를 타이핑해 보세요.\n\n"
            + _fence(item.original_code, lang)
            + "\n"
        )
        parts.append("## 따라 칠 파이썬 변환 목표 코드 (`main.py`)\n" + _fence(item.target_code, item.lang or "python"))
    else:
        parts.append("## 따라 칠 목표 코드 (`main.py`)\n" + _fence(item.target_code, item.lang or "python"))
    if item.expected_output:
        parts.append("\n## 예상 실행 결과\n" + _fence(item.expected_output))
    if item.cases:
        parts.append(f"\n## 예제 입출력 (`{CASES_DIR}/`)\n")
        for case_num, (stdin_text, stdout_text) in enumerate(item.cases, 1):
            parts.append(f"\n**예제 {case_num}** 입력\n" + _fence(stdin_text) + "출력\n" + _fence(stdout_text))
    if item.test_code:
        parts.append("\n## 추천 pytest 검증 코드 (`test_main.py`)\n" + _fence(item.test_code, "python"))
    return parts


def _render_readme_footer_sections(book: Book, item: Item, target_dir: str) -> list[str]:
    parts: list[str] = []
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
    return parts


def render_readme(book: Book, item: Item, practice_rel: PurePosixPath) -> str:
    """학습자용 README.md 문서를 렌더링한다."""
    target_dir = f"practice/{practice_rel.parent.as_posix()}"
    header_parts = [
        banner(practice_rel, book.citation),
        f"# {item.title}{_location_suffix(item)}\n\n",
        f"> **도서**: {book.citation}  \n> **장**: {item.section_title}\n\n",
    ]
    return "".join(
        header_parts
        + _render_readme_media_sections(item)
        + _render_readme_code_sections(book, item)
        + _render_readme_footer_sections(book, item, target_dir)
    )


def render_main_stub(book: Book, item: Item, practice_rel: PurePosixPath) -> str:
    """학습자가 직접 타이핑할 초기 main.py 스켈레톤을 렌더링한다."""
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


_LOAD_MAIN = (  # ---- 2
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
    "    sys.modules[spec.name] = module\n"
    "    spec.loader.exec_module(module)\n"
    "    return module\n"
)

_CASES_TEST_BLOCK = (  # ---- 3
    "def test_cases() -> None:\n"
    '    """cases/NN.in 을 표준 입력으로 main.py를 실행해 종료 코드와 cases/NN.out 을 비교한다."""\n'
    '    cases = sorted((HERE / "cases").glob("*.in"))\n'
    "    for case_in in cases:\n"
    "        proc = subprocess.run(\n"
    '            [sys.executable, str(HERE / "main.py")],\n'
    '            input=case_in.read_text(encoding="utf-8"),\n'
    "            capture_output=True, text=True, cwd=HERE, timeout=10,\n"
    "        )\n"
    "        assert proc.returncode == 0, proc.stderr\n"
    '        expected = case_in.with_suffix(".out").read_text(encoding="utf-8")\n'
    "        assert proc.stdout.strip() == expected.strip(), proc.stderr\n\n"
)

_TEST_MAIN_FOOTER = (
    '\nif __name__ == "__main__":\n'
    "    if pytest is not None:\n"
    "        sys.exit(pytest.main([__file__]))\n"
    "    else:\n"
    "        for name, func in list(globals().items()):\n"
    '            if name.startswith("test_") and callable(func):\n'
    "                func()\n"
    '        print("OK")\n'
)


def _prepare_test_imports(item: Item) -> tuple[list[str], str]:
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
    return imports, cleaned_test_code


def render_test_stub(book: Book, item: Item, practice_rel: PurePosixPath) -> str:
    """항목별 pytest/단독 실행 겸용 test_main.py를 렌더링한다."""
    imports, cleaned_test_code = _prepare_test_imports(item)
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
        body.append(_CASES_TEST_BLOCK)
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
    body.append(_TEST_MAIN_FOOTER)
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


# ======== 노트 ========
# 1 CommonMark §4.5 동적 코드 펜스 길이
#   설명: 코드/docstring 내부에 ```가 포함돼도 마크다운 블록이 조기 닫히지 않도록 최장 백틱 길이 + 1로 감싼다.
#   관련: https://spec.commonmark.org/0.31.2/#fenced-code-blocks, scripts/tests/test_advanced_quality.py
#   개념: CommonMark Fenced Code Blocks
# 2 sys.modules 사전 등록
#   설명: exec_module 전에 sys.modules[spec.name]을 등록해야 from __future__ import annotations + @dataclass가 정상 동작한다.
#   관련: 『전문가를 위한 파이썬』 Ch.24 임포트 프로토콜, https://peps.python.org/pep-0563/
#   개념: Python 임포트 프로토콜
# 3 cases 테스트 종료 코드 검증
#   설명: 정답 출력 직후 예외 종료(returncode=1)하는 코드가 거짓 통과하지 않도록 returncode == 0을 선행 단언한다.
#   관련: scripts/tests/test_reliability_pbt.py, 『Code Complete 2』 §8.2
#   개념: 완전한 사후조건 단언
