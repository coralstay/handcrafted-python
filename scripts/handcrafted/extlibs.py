"""외부 소스 내비게이션 색인 (handcrafted-cpp generate_external_libs_index.py 대응).

    scripts/hc extlibs

실습 코드(practice/**/*.py)와 content_data의 목표·테스트 코드가 import하는 모듈을 모아
실제 소스 위치를 찾아 프로젝트 루트의 EXTERNAL_LIBRARIES.md 로 출력한다.
    - 표준 라이브러리 / 내장 모듈 / 외부 패키지(배포판·버전) / 미설치
    - .opensource/ 아래 오픈소스 저장소 목록
cpp 버전의 external_libs/ 심볼릭 링크 디렉토리는 만들지 않는다 (6개 디렉토리 규칙).
"""

from __future__ import annotations

import ast
import importlib.metadata
import importlib.util
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from handcrafted.atomic import atomic_write_text
from handcrafted.catalog import Book, discover_books
from handcrafted.paths import Layout

OUTPUT_NAME = "README.md"
BEGIN_MARKER = "<!-- BEGIN EXTERNAL_LIBRARIES -->"
END_MARKER = "<!-- END EXTERNAL_LIBRARIES -->"
_SKIP_PARTS = {".skeleton", "__pycache__", "cases"}
KINDS = ("표준 라이브러리", "내장 모듈", "외부 패키지", "미설치")


@dataclass
class ModuleRef:
    name: str
    kind: str = ""
    origin: str = ""
    distribution: str = ""
    used_in: set[str] = field(default_factory=set)


def imported_modules(code: str) -> set[str]:
    """코드에서 절대 import 된 최상위 모듈 이름 집합 (구문 오류면 빈 집합)."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def _is_self_authored_book(book_name: str) -> bool:
    return "핸드크래프티드" in book_name


def _safe_practice_label(layout: Layout, file_path: Path) -> str:
    rel_parts = file_path.relative_to(layout.practice).parts
    if rel_parts and not _is_self_authored_book(rel_parts[0]):
        book_name = rel_parts[0]
        section_tag = rel_parts[1].split("_", 1)[0] if len(rel_parts) > 2 else ""
        return f"practice/{book_name}/{section_tag or 'sec'}/{file_path.name}"
    return layout.rel(file_path)


def _safe_content_label(book: Book, item) -> str:
    if not _is_self_authored_book(book.rel.name):
        raw_page = str(item.page or "?")
        page_label = raw_page if raw_page.startswith("p.") else f"p.{raw_page}"
        return f"content_data/{book.rel} ({page_label})"
    return f"content_data/{book.rel}/{item.source.split('/', 1)[-1]} · {item.title}"


def _code_sources(layout: Layout) -> list[tuple[str, str]]:
    """(위치 라벨, 코드) 목록: practice/ 파이썬 파일 + content_data 목표·테스트 코드."""
    sources: list[tuple[str, str]] = []
    if layout.practice.is_dir():
        for file_path in sorted(layout.practice.rglob("*.py")):
            if not _SKIP_PARTS & set(file_path.relative_to(layout.practice).parts):
                sources.append(
                    (_safe_practice_label(layout, file_path), file_path.read_text(encoding="utf-8", errors="replace"))
                )
    for book in discover_books(layout):
        for item in book.load().items:
            sources.append((_safe_content_label(book, item), item.target_code + "\n" + item.test_code))
    return sources


def _local_names(layout: Layout) -> set[str]:
    """practice/ 안의 같은 폴더 모듈(main, test, 헬퍼 파일)은 외부 모듈이 아니다."""
    if not layout.practice.is_dir():
        return {"main", "test"}
    return {file_path.stem for file_path in layout.practice.rglob("*.py")} | {"main", "test"}


def resolve(name: str, pkg_dists: dict[str, list[str]] | None = None) -> ModuleRef:
    module_ref = ModuleRef(name)
    if name in sys.builtin_module_names:
        module_ref.kind, module_ref.origin = "내장 모듈", "built-in"
        return module_ref
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError):
        spec = None
    if spec is None:
        module_ref.kind = "미설치"
        return module_ref
    locations = list(spec.submodule_search_locations or [])
    module_ref.origin = str(spec.origin or (locations[0] if locations else ""))
    if name in sys.stdlib_module_names:
        module_ref.kind = "표준 라이브러리"
        return module_ref
    module_ref.kind = "외부 패키지"
    dists_map = importlib.metadata.packages_distributions() if pkg_dists is None else pkg_dists
    distributions = sorted(dists_map.get(name, []))
    if distributions:
        try:
            module_ref.distribution = f"{distributions[0]} {importlib.metadata.version(distributions[0])}"
        except importlib.metadata.PackageNotFoundError:
            module_ref.distribution = distributions[0]
    return module_ref


def collect(layout: Layout) -> dict[str, ModuleRef]:
    usage: dict[str, set[str]] = defaultdict(set)
    local_modules = _local_names(layout)
    for label, code in _code_sources(layout):
        for module_name in imported_modules(code) - local_modules:
            usage[module_name].add(label)
    pkg_dists = importlib.metadata.packages_distributions() if usage else {}
    refs: dict[str, ModuleRef] = {}
    for module_name in sorted(usage):
        module_ref = resolve(module_name, pkg_dists=pkg_dists)
        module_ref.used_in = usage[module_name]
        refs[module_name] = module_ref
    return refs


def _link(origin: str) -> str:
    if not origin or origin == "built-in":
        return origin or "-"
    origin_path = Path(origin)
    return f"[{origin_path.name}](file://{origin_path.as_posix()})"


def render(layout: Layout, refs: dict[str, ModuleRef]) -> str:
    lines = [
        "### 외부 소스 색인 (EXTERNAL_LIBRARIES)",
        "",
        f"> `hc extlibs`가 자동 갱신합니다. Python {sys.version.split()[0]} (`{sys.executable}`)",
        "",
    ]
    for kind in KINDS:
        group = [module_ref for module_ref in refs.values() if module_ref.kind == kind]
        if not group:
            continue
        lines += [
            f"#### {kind} ({len(group)}개)",
            "",
            "| 모듈 | 소스 | 배포판 | 사용 수 | 사용 위치 |",
            "|:---|:---|:---|:---:|:---|",
        ]
        for module_ref in group:
            places = sorted(module_ref.used_in)
            shown = "<br>".join(places[:5]) + (f"<br>… 외 {len(places) - 5}곳" if len(places) > 5 else "")
            lines.append(
                f"| `{module_ref.name}` | {_link(module_ref.origin)} | {module_ref.distribution or '-'} | {len(places)} | {shown} |"
            )
        lines.append("")
    repo_dirs = (
        sorted(repo_path for repo_path in layout.opensource.iterdir() if repo_path.is_dir())
        if layout.opensource.is_dir()
        else []
    )
    lines += [f"#### 오픈소스 저장소 (`.opensource/`, {len(repo_dirs)}개)", ""]
    lines += [f"- [`{repo_path.name}`](.opensource/{repo_path.name})" for repo_path in repo_dirs] or ["- (없음)"]
    if not refs:
        lines += ["", "> import 된 모듈이 아직 없습니다."]
    return "\n".join(lines) + "\n"


def write_index(layout: Layout) -> tuple[Path, dict[str, ModuleRef]]:
    refs = collect(layout)
    path = layout.root / OUTPUT_NAME
    block = f"{BEGIN_MARKER}\n{render(layout, refs)}{END_MARKER}"
    if path.is_file():
        existing = path.read_text(encoding="utf-8", errors="replace")
        begin_idx = existing.find(BEGIN_MARKER)
        end_idx = existing.find(END_MARKER, begin_idx + len(BEGIN_MARKER)) if begin_idx >= 0 else -1
        if begin_idx >= 0 and end_idx >= 0:
            before = existing[:begin_idx]
            after = existing[end_idx + len(END_MARKER) :]
            updated = before + block + after
            if updated != existing:
                atomic_write_text(path, updated)
            return path, refs
        if existing.strip():
            updated = existing.rstrip("\n") + "\n\n" + block + "\n"
            atomic_write_text(path, updated)
            return path, refs
    atomic_write_text(path, block + "\n")
    return path, refs
