"""@file/@path/@book 프론트매터 (handcrafted-cpp apply_file_frontmatter.py 대응).

생성 시점에 각 파일 맨 위에 넣고(`banner`), `hc frontmatter`로 practice/ 전체를 다시 정규화한다(`apply_all`).
doctree practice가 만든 PITFALLS.md처럼 프론트매터가 없는 파일에도 같은 배너를 붙인다.
@book 값은 cpp처럼 하드코딩하지 않고 content_data/<도서>/__init__.py 의 BOOK에서 읽는다.
"""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path, PurePosixPath

from handcrafted.catalog import book_for_practice_path
from handcrafted.paths import Layout

RULE = "=" * 78
DEFAULT_BOOK = "handcrafted-python"
EXT_HASH = {".py"}
EXT_MD = {".md"}
EXCLUDE_DIRS = {".skeleton", "assets", "__pycache__", "cases"}

_HASH_BANNER_RE = re.compile(r"\A# =+\n(?:# @[^\n]*\n)+# =+\n\n?")
_MD_BANNER_RE = re.compile(r"\A<!--\n=+\n(?:@[^\n]*\n)+=+\n-->\n\n?")
_NEWLINE_RE = re.compile(r"[\r\n]+")


def _clean_field(value: str) -> str:
    """프론트매터 메타데이터 값에서 줄바꿈 문자를 제거해 단일 행 배너 불변식을 유지한다."""
    return _NEWLINE_RE.sub(" ", value)


def file_id(practice_rel: PurePosixPath) -> str:
    """practice 기준 상대 경로 → @file 값 (예: 도서-01_장_001_항목_main.py)."""
    parts = practice_rel.parts
    return f"{parts[0]}-" + "_".join(parts[1:]) if len(parts) >= 2 else practice_rel.name


def banner(practice_rel: PurePosixPath, citation: str) -> str:
    """파일 종류에 맞는 프론트매터 문자열 (끝에 빈 줄 포함)."""
    fields = (
        f"@file: {_clean_field(file_id(practice_rel))}",
        f"@path: practice/{_clean_field(practice_rel.as_posix())}",
        f"@book: {_clean_field(citation)}",
    )
    if practice_rel.suffix in EXT_MD:
        return "<!--\n" + "\n".join((RULE, *fields, RULE)) + "\n-->\n\n"
    return "\n".join(f"# {line}" for line in (RULE, *fields, RULE)) + "\n\n"


def apply_banner(text: str, practice_rel: PurePosixPath, citation: str) -> str:
    """기존 프론트매터(중복·CRLF 포함)를 지우고 새 배너를 붙인다 (셔뱅은 맨 위에 유지)."""
    normalized = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    shebang = ""
    body = normalized
    if practice_rel.suffix in EXT_HASH and body.startswith("#!"):
        shebang, _, body = body.partition("\n")
        shebang += "\n"
    pattern = _MD_BANNER_RE if practice_rel.suffix in EXT_MD else _HASH_BANNER_RE
    body = body.lstrip("\n")
    while True:
        match = pattern.match(body)
        if match is None:
            break
        body = body[match.end() :]
        if pattern.match(body.lstrip("\n")) is not None:
            body = body.lstrip("\n")
    return shebang + banner(practice_rel, citation) + body


def _citation_for(layout: Layout, path: Path) -> str:
    found_book = book_for_practice_path(layout, path.parent)
    return found_book[0].citation if found_book else DEFAULT_BOOK


def apply_all(layout: Layout) -> tuple[int, int]:
    """practice/ 아래 .py·.md 파일의 프론트매터를 정규화한다. (검사 수, 갱신 수)를 반환한다."""
    scanned = updated = 0
    citations: dict[Path, str] = {}
    for root, dirs, files in os.walk(layout.practice):
        dirs[:] = sorted(dir_name for dir_name in dirs if dir_name not in EXCLUDE_DIRS and not dir_name.startswith("."))
        for filename in sorted(files):
            file_path = Path(root) / filename
            if file_path.suffix not in EXT_HASH | EXT_MD:
                continue
            scanned += 1
            practice_rel = PurePosixPath(*file_path.relative_to(layout.practice).parts)
            citation = citations.setdefault(file_path.parent, _citation_for(layout, file_path))
            original_text = file_path.read_bytes().decode("utf-8", errors="replace")
            updated_text = apply_banner(original_text, practice_rel, citation)
            if updated_text == original_text:
                continue
            from handcrafted.atomic import atomic_write_text

            file_mode = stat.S_IMODE(file_path.stat().st_mode)
            atomic_write_text(file_path, updated_text)
            if stat.S_IMODE(file_path.stat().st_mode) != file_mode:
                file_path.chmod(file_mode)
            updated += 1
    return scanned, updated
