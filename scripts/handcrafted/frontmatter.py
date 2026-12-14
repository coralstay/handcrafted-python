# ---
# title: handcrafted.frontmatter
# description: practice/ .py·.md 파일의 @file/@path/@book 프론트매터 배너 정규화(PEP 263·YAML 보존, 심링크·UTF-8 손상 방어, BookCatalog 1회 로드)
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 frontmatter.py는 (1) errors='replace'로 깨진 UTF-8 파일을 영구 손상시키고 심링크·FIFO·*.bak 격리 경로·최상위 심링크 practice/ 루트 탈출·lstat-open TOCTOU를 차단하지 못했으며(EC-11 · CWE-59 · CWE-367 · CWE-400),
#   (2) PEP 263 인코딩 선언과 Markdown YAML 프론트매터를 밀어내거나 1행이 코드·독스트링인 경우에도 2행 쿠키를 오탐해 문자열 리터럴을 훼손했고(EC-12 · PEP 263),
#   (3) _YAML_KEY_LINE_RE 중첩 수량자 역추적(CWE-1333 ReDoS) 및 setdefault 즉시 평가로 18,000+ 파일마다 discover_books를 재실행했다(EC-13).
#   참고: 루시아노 하말류 『flunt python』(딕셔너리 지연 평가), 스티브 맥코넬 『Code Complete 2』 §8·§25,
#   블라디미르 코리코프 『유닛 테스팅 단위 테스트』(멱등성 불변식), 데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』,
#   로버트 C. 마틴 『클린 소프트웨어』(방어적 경계), 톰 롱 『굳코드 배드코드』 §6,
#   OWASP ASVS v5.0 V5.3.2, PEP 263 (https://peps.python.org/pep-0263/), POSIX.1-2024 open(2) O_NOFOLLOW/O_NONBLOCK,
#   YAML 1.2 Specification, CWE-59 / CWE-367 / CWE-400 / CWE-1333, ISO/IEC 25010:2023.
# [동작] practice/ 루트 비심링크·경계 포함·*.bak 격리 가드를 강제한 뒤 BookCatalog를 1회 로드하고,
#   O_RDONLY|O_NOFOLLOW|O_NONBLOCK 단일 fd의 fstat S_ISREG로 심링크·FIFO·특수파일·TOCTOU를 차단하며,
#   선형 O(N) YAML 키 정규식과 PEP 263 헤더 보존을 적용해 단일 행 배너를 원자적(권한 보존)으로 정규화한다.
# [확인] scripts/tests/test_handcrafted.py, test_reliability_pbt.py, test_advanced_quality.py(변이·변형·페어와이즈·장애주입)로 검증한다.
# [한계] apply_all()은 하위 호환을 위해 (scanned, updated) 2-튜플을 유지하며, 상세 경고 목록은 apply_all_detailed()로 조회한다.

"""@file/@path/@book 프론트매터 배너 생성 및 일괄 정규화."""

from __future__ import annotations

import errno
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from handcrafted.atomic import atomic_write_text
from handcrafted.catalog import BookCatalog
from handcrafted.paths import Layout

RULE = "=" * 78
DEFAULT_BOOK = "handcrafted-python"
EXT_HASH = {".py"}
EXT_MD = {".md"}
EXCLUDE_DIRS = {".skeleton", "assets", "__pycache__", "cases"}

_HASH_BANNER_RE = re.compile(r"\A# =+\n(?:# @[^\n]*\n)+# =+\n\n?")
_MD_BANNER_RE = re.compile(r"\A<!--\n=+\n(?:@[^\n]*\n)+=+\n-->\n\n?")
_NEWLINE_RE = re.compile(r"[\r\n]+")
_PEP263_COOKIE_RE = re.compile(r"^[ \t\f]*#.*?coding[:=][ \t]*[-\w.]+")
_YAML_KEY_LINE_RE = re.compile(r'^(?:"[^"\n]+"[ \t]*|\'[^\'\n]+\'[ \t]*|[^#\s:\-\n][^:\n]*):(?:[ \t].*)?$')
_YAML_LIST_LINE_RE = re.compile(r"^[ \t]*-(?:[ \t]+.*)?$")
_YAML_DELIM_RE = re.compile(r"^---[ \t]*$")
_READ_NOFOLLOW_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


@dataclass
class FrontmatterResult:
    """일괄 프론트매터 정규화 통계 및 건너뛴 경고 목록."""

    scanned: int = 0
    updated: int = 0
    warnings: list[str] = field(default_factory=list)


def _clean_field(value: str) -> str:
    """프론트매터 메타데이터 값의 개행과 HTML 주석 조기 종료('-->')를 무해화한다 (EC-12)."""  # ---- 1
    single_line = _NEWLINE_RE.sub(" ", value)
    return single_line.replace("-->", "--&gt;")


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


def _extract_py_preserved_header(normalized_text: str) -> tuple[str, str]:
    """PEP 263 1~2행 규칙에 따라 shebang 및 1·2행 인코딩 쿠키를 배너 위로 보존한다."""
    if _HASH_BANNER_RE.match(normalized_text) is not None:
        return "", normalized_text
    first_line, has_nl1, after_first = normalized_text.partition("\n")
    if first_line.startswith("#!"):
        second_line, _, after_second = after_first.partition("\n")
        if _PEP263_COOKIE_RE.match(second_line):
            return f"{first_line}\n{second_line}\n", after_second
        return f"{first_line}\n", after_first
    if _PEP263_COOKIE_RE.match(first_line):
        return f"{first_line}\n", after_first
    is_comment_or_blank = not first_line.strip() or first_line.lstrip().startswith("#")
    if has_nl1 and is_comment_or_blank:
        second_line, _, after_second = after_first.partition("\n")
        if _PEP263_COOKIE_RE.match(second_line):
            return f"{first_line}\n{second_line}\n", after_second
    return "", normalized_text


def _classify_yaml_line(line: str) -> tuple[bool, bool]:
    """YAML 프론트매터 본문 줄 유효성과 키-값 매핑 줄 여부를 판정한다."""
    if not line.strip() or line.lstrip(" \t").startswith("#") or line[0] in (" ", "\t"):
        return True, False
    if _YAML_LIST_LINE_RE.match(line):
        return True, False
    if _YAML_KEY_LINE_RE.match(line):
        return True, True
    return False, False


def _extract_md_yaml_header(normalized_text: str) -> tuple[str, str]:
    """YAML 1.2 주석·0열 시퀀스·따옴표/유니코드 키를 포함한 Markdown YAML 프론트매터를 보존한다."""
    lines = normalized_text.splitlines(keepends=True)
    if not lines or not _YAML_DELIM_RE.match(lines[0].rstrip("\n")):
        return "", normalized_text
    has_mapping_key = False
    for line_idx in range(1, len(lines)):
        bare_line = lines[line_idx].rstrip("\n")
        if _YAML_DELIM_RE.match(bare_line):
            if not has_mapping_key:
                return "", normalized_text
            yaml_block = "".join(lines[: line_idx + 1])
            if not yaml_block.endswith("\n"):
                yaml_block += "\n"
            return yaml_block, "".join(lines[line_idx + 1 :])
        valid_line, is_key_line = _classify_yaml_line(bare_line)
        if not valid_line:
            return "", normalized_text
        has_mapping_key = has_mapping_key or is_key_line
    return "", normalized_text


def _extract_preserved_header(normalized_text: str, suffix: str) -> tuple[str, str]:
    """shebang·PEP 263 인코딩 선언(.py) 또는 YAML 프론트매터(.md)를 배너 위로 보존한다 (EC-12)."""  # ---- 2
    if suffix in EXT_HASH:
        return _extract_py_preserved_header(normalized_text)
    if suffix in EXT_MD:
        return _extract_md_yaml_header(normalized_text)
    return "", normalized_text


def _strip_existing_banners(body: str, pattern: re.Pattern[str]) -> str:
    cleaned = body.lstrip("\n")
    while True:
        match = pattern.match(cleaned)
        if match is None:
            return cleaned
        cleaned = cleaned[match.end() :]
        if pattern.match(cleaned.lstrip("\n")) is not None:
            cleaned = cleaned.lstrip("\n")


def apply_banner(text: str, practice_rel: PurePosixPath, citation: str) -> str:
    """기존 프론트매터(중복·CRLF·BOM 포함)를 정규화하고 shebang/PEP 263/YAML 헤더를 보존한다."""
    normalized = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    preserved_prefix, body = _extract_preserved_header(normalized, practice_rel.suffix)
    pattern = _MD_BANNER_RE if practice_rel.suffix in EXT_MD else _HASH_BANNER_RE
    stripped_body = _strip_existing_banners(body, pattern)
    return preserved_prefix + banner(practice_rel, citation) + stripped_body


def _citation_for_catalog(catalog_repo: BookCatalog, path: Path) -> str:
    found_book = catalog_repo.book_for_practice_path(path.parent)
    return found_book[0].citation if found_book else DEFAULT_BOOK


def _read_regular_nofollow(file_path: Path) -> tuple[bytes | None, int | None, str | None]:
    """O_RDONLY|O_NOFOLLOW|O_NONBLOCK 단일 fd로 정규 파일의 내용과 권한을 원자적으로 읽는다 (CWE-59/367/400)."""  # ---- 3
    try:
        file_descriptor = os.open(str(file_path), _READ_NOFOLLOW_FLAGS)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            return None, None, f"비정규 파일 또는 심링크로 건너뜀: {file_path}"
        return None, None, f"읽기 권한 오류로 건너뜀: {file_path} ({exc})"
    try:
        with os.fdopen(file_descriptor, "rb") as file_handle:
            file_stat = os.fstat(file_handle.fileno())
            if not stat.S_ISREG(file_stat.st_mode):
                return None, None, f"비정규 파일 또는 심링크로 건너뜀: {file_path}"
            return file_handle.read(), stat.S_IMODE(file_stat.st_mode), None
    except OSError as exc:
        return None, None, f"읽기 권한 오류로 건너뜀: {file_path} ({exc})"


def _normalize_single_file(
    file_path: Path,
    practice_root: Path,
    citation: str,
    result: FrontmatterResult,
) -> None:
    """단일 파일에 대해 심링크·비정규 파일·.bak·비UTF-8·권한 오류를 안전하게 격리하며 프론트매터를 적용한다 (EC-11)."""  # ---- 4
    if any(part.casefold().endswith(".bak") for part in file_path.parts):
        result.warnings.append(f"격리된 .bak 파일 건너뜀: {file_path}")
        return
    raw_bytes, file_mode, read_warning = _read_regular_nofollow(file_path)
    if read_warning is not None or raw_bytes is None or file_mode is None:
        result.warnings.append(read_warning or f"비정규 파일 또는 심링크로 건너뜀: {file_path}")
        return
    result.scanned += 1
    try:
        original_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        result.warnings.append(f"UTF-8 디코딩 실패로 건너뜀(무손상 보존): {file_path}")
        return

    practice_rel = PurePosixPath(*file_path.relative_to(practice_root).parts)
    updated_text = apply_banner(original_text, practice_rel, citation)
    if updated_text == original_text:
        return

    try:
        atomic_write_text(file_path, updated_text, mode=file_mode, refuse_symlink=True)
        result.updated += 1
    except OSError as exc:
        result.warnings.append(f"쓰기 오류로 건너뜀: {file_path} ({exc})")


def _should_descend_dir(parent_dir: Path, dir_name: str) -> bool:
    if dir_name in EXCLUDE_DIRS or dir_name.startswith(".") or dir_name.casefold().endswith(".bak"):
        return False
    return not (parent_dir / dir_name).is_symlink()


def _is_target_frontmatter_file(file_path: Path) -> bool:
    return not file_path.name.casefold().endswith(".bak") and file_path.suffix in (EXT_HASH | EXT_MD)


def apply_all_detailed(layout: Layout) -> FrontmatterResult:
    """practice/ 아래 .py·.md 파일의 프론트매터를 정규화하고 상세 결과(경고 포함)를 반환한다."""
    result = FrontmatterResult()
    if layout.practice.is_symlink():
        result.warnings.append(f"심볼릭 링크 practice/ 루트는 거부합니다: {layout.practice}")
        return result
    if not layout.practice.is_dir():
        return result
    if not layout.practice.resolve().is_relative_to(layout.root.resolve()):
        result.warnings.append(f"프로젝트 경계 외부의 practice/ 루트는 거부합니다: {layout.practice}")
        return result

    catalog_repo = BookCatalog(layout)
    citations: dict[Path, str] = {}
    for root_str, dirs, files in os.walk(layout.practice, followlinks=False):
        root_path = Path(root_str)
        dirs[:] = sorted(dir_name for dir_name in dirs if _should_descend_dir(root_path, dir_name))
        for filename in sorted(files):
            file_path = root_path / filename
            if not _is_target_frontmatter_file(file_path):
                continue
            if root_path not in citations:
                citations[root_path] = _citation_for_catalog(catalog_repo, file_path)
            _normalize_single_file(file_path, layout.practice, citations[root_path], result)
    return result


def apply_all(layout: Layout) -> tuple[int, int]:
    """practice/ 아래 .py·.md 파일의 프론트매터를 정규화한다. (검사 수, 갱신 수)를 반환한다."""
    detailed = apply_all_detailed(layout)
    return detailed.scanned, detailed.updated


# ======== 노트 ========
# 1 HTML 주석 조기 종료 방지
#   설명: citation에 '-->'가 포함되면 마크다운 HTML 주석 배너가 조기 종료되어 재실행마다 배너가 무한 중첩된다.
#   관련: scripts/tests/test_advanced_quality.py, 『단위 테스트』 Ch.4 멱등성
#   개념: 배너 이스케이프
# 2 PEP 263 및 YAML 프론트매터 보존
#   설명: Python 인코딩 쿠키는 1~2번째 줄에만 유효(PEP 263)하고 YAML 프론트매터는 파일 첫머리에 있어야 한다.
#   관련: https://peps.python.org/pep-0263/, scripts/tests/test_advanced_quality.py
#   개념: 헤더 우선순위 불변식
# 3 FIFO 블로킹 DoS 방어 (S_ISREG)
#   설명: POSIX open(2)은 쓰기 측이 없는 FIFO(네임드 파이프)에서 영구 대기하므로 lstat S_ISREG로 정규 파일만 읽는다.
#   관련: POSIX.1-2024 open(2), https://cwe.mitre.org/data/definitions/400.html
#   개념: 방어적 파일 유형 경계
# 4 비UTF-8 및 심링크 파괴 방지
#   설명: decode('utf-8', errors='replace') 대신 엄격 디코딩으로 깨진 파일 덮어쓰기를 금지하고 심링크를 건너뛴다.
#   관련: https://cwe.mitre.org/data/definitions/59.html, scripts/tests/test_advanced_quality.py
#   개념: 무손실 장애 격리
