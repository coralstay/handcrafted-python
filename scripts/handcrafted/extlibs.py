# ---
# title: handcrafted.extlibs
# description: import 모듈 소스 위치 색인 생성기(항목 로컬 스코프 제외, 심링크·권한 오류 격리, 마커 복구, URL 인코딩)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 extlibs.py는 (1) practice/ 어느 한 책에 json.py가 있으면 전체 색인에서 표준 json이 누락됐고(EC-21),
#   (2) 심링크 추종 및 PermissionError 크래시·단일 BEGIN 마커 시 블록 중복 오염이 발생했으며(EC-21 · CWE-59),
#   (3) 독스트링이 EXTERNAL_LIBRARIES.md로 오기되고 file:// 링크 공백/괄호가 깨졌으며(EC-40),
#   (4) ast.parse RecursionError를 미포착했다(EC-19).
#   참고: 마틴 파울러 『리팩터링 2판』(범위 캡슐화), 더스틴 보즈웰 『읽기 쉬운 코드』(주석-코드 일치),
#   CWE-59 (https://cwe.mitre.org/data/definitions/59.html).
# [동작] 항목 디렉터리 로컬 모듈만 제외해 import 모듈을 수집·분류하고, README.md 마커 블록을 안전하고 멱등하게 갱신한다.
# [확인] scripts/tests/test_handcrafted.py, test_reliability_pbt.py, test_advanced_quality.py(권한거부·심링크·마커)로 검증한다.
# [한계] 동적 __import__/importlib.import_module 문자열 호출은 정적 AST 분석 범위 밖이다.

"""외부·표준 라이브러리 소스 내비게이션 색인 생성기 (`README.md` 마커 블록 갱신)."""

from __future__ import annotations

import ast
import importlib.metadata
import importlib.util
import os
import sys
import urllib.parse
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
    """코드에서 절대 import 된 최상위 모듈 이름 집합 (구문·깊이 오류면 빈 집합, EC-19)."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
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


def _local_stems_for_dir(directory: Path) -> set[str]:
    """단일 항목 디렉터리 내부의 로컬 .py 모듈 스템만 수집한다 (전역 섀도잉 방지, EC-21)."""  # ---- 1
    stems = {"main", "test"}
    try:
        for sibling in directory.iterdir():
            if not sibling.is_symlink() and sibling.suffix == ".py" and sibling.is_file():
                stems.add(sibling.stem)
    except OSError:
        pass
    return stems


def _collect_dir_py_sources(
    layout: Layout, root_path: Path, files: list[str], sources: list[tuple[str, str, set[str]]]
) -> None:
    local_stems = _local_stems_for_dir(root_path)
    for filename in sorted(files):
        if not filename.endswith(".py"):
            continue
        file_path = root_path / filename
        if file_path.is_symlink():
            continue
        try:
            code_text = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        sources.append((_safe_practice_label(layout, file_path), code_text, local_stems))


def _code_sources(layout: Layout) -> list[tuple[str, str, set[str]]]:
    """(위치 라벨, 코드, 해당 항목 로컬 모듈 집합) 목록을 안전하게 수집한다 (EC-21)."""
    sources: list[tuple[str, str, set[str]]] = []
    if layout.practice.is_dir():
        for root_str, dirs, files in os.walk(layout.practice, followlinks=False):
            dirs[:] = sorted(name for name in dirs if name not in _SKIP_PARTS and not name.startswith("."))
            _collect_dir_py_sources(layout, Path(root_str), files, sources)

    for book in discover_books(layout):
        for item in book.load().items:
            sources.append((_safe_content_label(book, item), item.target_code + "\n" + item.test_code, {"main", "test"}))
    return sources


def resolve(name: str, pkg_dists: dict[str, list[str]] | None = None) -> ModuleRef:
    module_ref = ModuleRef(name)
    if name in sys.builtin_module_names:
        module_ref.kind, module_ref.origin = "내장 모듈", "built-in"
        return module_ref
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError, OSError, AttributeError):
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
    for label, code, local_modules in _code_sources(layout):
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
    """로컬 파일 경로의 공백·괄호를 퍼센트 인코딩해 깨지지 않는 마크다운 링크를 생성한다 (EC-40)."""  # ---- 2
    if not origin or origin == "built-in":
        return origin or "-"
    origin_path = Path(origin)
    encoded_posix = urllib.parse.quote(origin_path.as_posix(), safe="/:")
    return f"[{origin_path.name}](file://{encoded_posix})"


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


def _splice_marker_block(existing: str, block: str) -> str:
    """마지막 정상 BEGIN..END 마커 쌍을 교체하거나 불균형 시 본문을 보존하며 안전하게 추가한다 (EC-21)."""  # ---- 3
    last_begin = existing.rfind(BEGIN_MARKER)
    matching_end = existing.find(END_MARKER, last_begin + len(BEGIN_MARKER)) if last_begin >= 0 else -1
    if last_begin >= 0 and matching_end >= 0:
        return existing[:last_begin] + block + existing[matching_end + len(END_MARKER) :]
    if existing.strip():
        return existing.rstrip("\n") + "\n\n" + block + "\n"
    return block + "\n"


def write_index(layout: Layout) -> tuple[Path, dict[str, ModuleRef]]:
    """`README.md` 내 외부 소스 색인 마커 블록을 원자적·멱등하게 갱신한다."""
    refs = collect(layout)
    path = layout.root / OUTPUT_NAME
    block = f"{BEGIN_MARKER}\n{render(layout, refs)}{END_MARKER}"
    if path.is_file():
        existing = path.read_text(encoding="utf-8", errors="replace")
        updated = _splice_marker_block(existing, block)
        if updated != existing:
            atomic_write_text(path, updated)
        return path, refs
    atomic_write_text(path, block + "\n")
    return path, refs


# ======== 노트 ========
# 1 항목 디렉터리 단위 로컬 모듈 제외
#   설명: 어느 한 실습 항목의 보조 파일(예: json.py)이 전체 프로젝트의 표준 라이브러리 색인을 가리지 않도록 디렉터리 단위로 한정한다.
#   관련: scripts/tests/test_reliability_pbt.py, 『리팩터링 2판』 Ch.6 범위 캡슐화
#   개념: 스코프 격리
# 2 Markdown file:// 링크 URL 인코딩
#   설명: 경로에 공백이나 괄호가 포함될 때 Markdown 링크가 깨지지 않도록 urllib.parse.quote로 인코딩한다.
#   관련: https://datatracker.ietf.org/doc/html/rfc3986, scripts/tests/test_reliability_pbt.py
#   개념: RFC 3986 퍼센트 인코딩
# 3 불균형/역전 마커 멱등 복구
#   설명: 마지막 BEGIN..END 쌍을 기준으로 갱신해 역전 마커 본문을 보존하면서도 2회차 실행 시 블록 중복을 방지한다.
#   관련: scripts/tests/test_reliability_pbt.py, 『단위 테스트』 Ch.4 멱등성
#   개념: 멱등 마커 스플라이싱
