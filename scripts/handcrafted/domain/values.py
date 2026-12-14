# ---
# title: handcrafted.domain.values
# description: 도서 경로·안전 실습 경로·페이지/줄 참조·PEP 508 패키지 요구사항 불변 Value Object
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 원시 문자열 경로·패키지 명세를 그대로 전달해 발생한 코드 인젝션(EC-01 · CWE-94), 경로 순회/심링크 탈출(EC-02 · CWE-22/59),
#   음수 페이지/줄 파일명 깨짐(EC-30), PackageRequirement 직접 생성 시 CWE-94 우회, SafePracticePath의 암묵적 Path.cwd() I/O 누출 및
#   practice 내부 심링크 은폐·*.bak 직접 실행·매달린/순환 심링크 허용, BookRelPath의 따옴표·제어문자·선행 하이픈·*.bak 허용,
#   PageLineRef.parse_filename의 경로 순회·개행 우회, Python 3.9 호환성 위반(slots=True)을 원천 차단한다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』(Domain Purity · Dependency Rule),
#   조영호 『오브젝트』(생성 시점 불변식 캡슐화), 스티브 맥코넬 『Code Complete 2』 §8(방어적 프로그래밍),
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(계약에 의한 설계 · 방어적 입력 경계),
#   마틴 파울러 『리팩터링 2판』(기본형을 객체로 바꾸기), 최범균 『도메인 주도 개발 시작하기』(Value Object),
#   톰 롱 『굳코드 배드코드』 §6, OWASP ASVS v5.0 V5.2.5/V5.3.2, NIST SP 800-218 SSDF PW.7/PW.8,
#   CWE-22/CWE-59/CWE-94, PEP 508, dev-toolchain decision-26(Python 3.9+), ISO/IEC 25010:2023.
# [동작] BookRelPath, SafePracticePath(선택적 명시 cwd 주입), PageLineRef, PackageRequirement 4종 불변 객체를 생성 시(__post_init__) 검증한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py(변이·페어와이즈·보안 회귀) 전수 통과.
# [한계] PEP 508 환경 마커(`; python_version < ...`) 평가는 수행하지 않고 배포판명·임포트명 검증에 집중한다.

"""도메인 불변 Value Object 모음 (Layer 0, Ce = 0)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from handcrafted.domain.text_norm import normalize_nfc

_ITEM_FILE_RE = re.compile(r"^(?P<book>.+)_(?P<page>\d{3,})_(?P<line>\d{2,})\.(?:txt|py)$")
_PEP508_SPEC_RE = re.compile(
    r"^\s*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"(?:\[[A-Za-z0-9._,\s-]+\])?"
    r"(?:\s*(?:===|==|!=|<=|>=|~=|<|>)\s*[A-Za-z0-9.*+_!-]+(?:\s*,\s*(?:===|==|!=|<=|>=|~=|<|>)\s*[A-Za-z0-9.*+_!-]+)*)?"
    r"\s*$"
)
_IMPORT_NAME_OVERRIDES: dict[str, str] = {
    "scikit-learn": "sklearn",
    "pillow": "PIL",
    "pyyaml": "yaml",
    "beautifulsoup4": "bs4",
    "opencv-python": "cv2",
    "python-dateutil": "dateutil",
}
_FORBIDDEN_SEGMENT_CHARS = frozenset({"\\", '"', "'", "\x7f", "\x85", "\u2028", "\u2029"})
_EXTENSION_ALLOWLIST_RE = re.compile(r"\.?[A-Za-z0-9]+")
_DIST_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_IMPORT_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _has_forbidden_segment_char(text: str) -> bool:
    return any(ord(char) < 0x20 or char in _FORBIDDEN_SEGMENT_CHARS for char in text)


def _has_bak_segment(path: Path) -> bool:
    return any(part.casefold().endswith(".bak") for part in path.parts)


def _has_symlink_component(base_dir: Path, rel_parts: tuple[str, ...]) -> bool:
    current = base_dir
    for part in rel_parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _validate_single_segment(segment: str, *, label: str) -> str:
    cleaned = normalize_nfc(segment.strip())
    if not cleaned or cleaned in (".", "..") or cleaned.startswith((".", "-")):
        raise ValueError(f"유효하지 않은 {label}입니다: {segment!r}")
    if cleaned.casefold().endswith(".bak"):
        raise ValueError(f"격리된 .bak 세그먼트는 허용되지 않는 {label}입니다: {segment!r}")
    if "/" in cleaned or _has_forbidden_segment_char(cleaned):
        raise ValueError(f"허용되지 않는 문자가 포함된 {label}입니다: {segment!r}")
    return cleaned


@dataclass(frozen=True)
class BookRelPath:
    """`content_data/`·`practice/`·`contents/` 기준 안전한 도서 상대 경로 Value Object."""  # ---- 1

    path: PurePosixPath

    def __post_init__(self) -> None:
        if not self.path.parts or self.path.is_absolute():
            raise ValueError(f"도서 경로는 비어 있지 않은 상대 경로여야 합니다: {self.path!r}")
        normalized_parts = tuple(_validate_single_segment(part, label="도서 경로 세그먼트") for part in self.path.parts)
        object.__setattr__(self, "path", PurePosixPath(*normalized_parts))

    @classmethod
    def parse(cls, raw_value: str | PurePosixPath) -> BookRelPath:
        """문자열이나 PurePosixPath에서 안전한 BookRelPath를 생성한다."""
        raw_text = raw_value.as_posix() if isinstance(raw_value, PurePosixPath) else str(raw_value)
        if _has_forbidden_segment_char(raw_text):
            raise ValueError(f"도서 경로에 허용되지 않는 문자가 포함되어 있습니다: {raw_value!r}")
        trimmed = raw_text.strip(" ")
        if not trimmed or trimmed.startswith("/"):
            raise ValueError(f"도서 경로는 비어 있지 않은 상대 경로여야 합니다: {raw_value!r}")
        cleaned = normalize_nfc(trimmed.rstrip("/"))
        if not cleaned:
            raise ValueError(f"유효하지 않은 도서 경로입니다: {raw_value!r}")
        validated_parts = tuple(
            _validate_single_segment(segment, label="도서 경로 세그먼트") for segment in cleaned.split("/")
        )
        return cls(PurePosixPath(*validated_parts))

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def parts(self) -> tuple[str, ...]:
        return self.path.parts


@dataclass(frozen=True)
class SafePracticePath:
    """`practice/` 루트 내부 포함 및 심링크 탈출 차단을 보증하는 Value Object (CWE-22 · CWE-59)."""  # ---- 2

    resolved: Path
    practice_root: Path

    def __post_init__(self) -> None:
        if self.practice_root.is_symlink() or self.resolved.is_symlink():
            raise ValueError(f"심볼릭 링크 실습 경로는 허용하지 않습니다: {self.resolved}")
        if _has_bak_segment(self.resolved):
            raise ValueError(f"격리된 .bak 경로는 허용하지 않습니다: {self.resolved}")
        resolved_root = self.practice_root.resolve()
        try:
            resolved_target = self.resolved.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ValueError(f"유효하지 않은 실습 경로입니다: {self.resolved}") from exc
        if not resolved_target.is_relative_to(resolved_root) or _has_bak_segment(resolved_target):
            raise ValueError(f"실습 경로가 practice/ 경계를 벗어났습니다: {self.resolved}")
        object.__setattr__(self, "practice_root", resolved_root)
        object.__setattr__(self, "resolved", resolved_target)

    @classmethod
    def resolve_within(
        cls,
        project_root: Path,
        practice_root: Path,
        raw_target: str | os.PathLike[str],
        *,
        cwd: Path | None = None,
    ) -> SafePracticePath:
        """사용자 입력 경로를 project_root/practice_root(및 명시적 cwd) 기준으로 해석하되 심링크·.bak·경계 탈출을 차단한다."""
        raw_text = os.fspath(raw_target)
        if not raw_text or not raw_text.strip() or "\x00" in raw_text:
            raise FileNotFoundError(f"실습 경로를 찾을 수 없습니다: {raw_target}")
        if practice_root.is_symlink():
            raise ValueError(f"practice/ 루트가 심볼릭 링크입니다: {practice_root}")

        resolved_practice = practice_root.resolve()
        candidates = [Path(raw_text)]
        normalized_text = normalize_nfc(raw_text)
        if normalized_text != raw_text:
            candidates.append(Path(normalized_text))

        saw_escaped_path = False
        for candidate in candidates:
            found, escaped = _probe_practice_candidate(
                candidate,
                project_root,
                resolved_practice,
                cwd=cwd,
            )
            if found is not None:
                return cls(resolved=found, practice_root=resolved_practice)
            saw_escaped_path = saw_escaped_path or escaped

        if saw_escaped_path:
            raise ValueError(f"실습 경로가 practice/ 경계를 벗어났거나 허용되지 않는 심링크/.bak입니다: {raw_target}")
        raise FileNotFoundError(f"실습 경로를 찾을 수 없습니다: {raw_target}")


def _resolve_strict_within(probe_path: Path, resolved_practice: Path) -> tuple[Path | None, bool]:
    """실존 대상만 strict=True로 해석하며 매달린/순환 심링크와 경계 외·.bak 대상을 거부한다."""
    try:
        resolved = probe_path.resolve(strict=True)
    except FileNotFoundError:
        return None, False
    except (OSError, RuntimeError):
        return None, True
    if not resolved.is_relative_to(resolved_practice) or _has_bak_segment(resolved):
        return None, True
    return resolved, False


def _probe_absolute_candidate(
    candidate: Path,
    project_root: Path,
    resolved_practice: Path,
) -> tuple[Path | None, bool]:
    if _has_bak_segment(candidate):
        return None, True
    for anchor in (project_root / "practice", resolved_practice):
        try:
            rel_parts = candidate.relative_to(anchor).parts
        except ValueError:
            continue
        if ".." in rel_parts or _has_symlink_component(anchor, rel_parts):
            return None, True
        return _resolve_strict_within(candidate, resolved_practice)
    return None, True


def _probe_practice_candidate(
    candidate: Path,
    project_root: Path,
    resolved_practice: Path,
    *,
    cwd: Path | None = None,
) -> tuple[Path | None, bool]:
    """단일 후보 경로가 practice/ 내부의 비심링크·비.bak 실존 대상인지 확인한다(암묵적 Path.cwd() 조회 금지)."""
    if candidate.is_absolute():
        return _probe_absolute_candidate(candidate, project_root, resolved_practice)
    if _has_bak_segment(candidate):
        return None, True

    has_parent_ref = ".." in candidate.parts
    escaped = False
    search_bases = (project_root, resolved_practice) if cwd is None else (project_root, resolved_practice, cwd)
    for base_dir in search_bases:
        if _has_symlink_component(base_dir, candidate.parts):
            escaped = True
            continue
        probe_path = base_dir / candidate
        if not os.path.lexists(probe_path):
            continue
        resolved, failed = _resolve_strict_within(probe_path, resolved_practice)
        if resolved is not None:
            return resolved, False
        if has_parent_ref or base_dir == resolved_practice or (failed and _has_bak_segment(probe_path)):
            escaped = True
    return None, escaped


@dataclass(frozen=True)
class PageLineRef:
    """원서 페이지(>=1) 및 줄 번호(>=0) 불변 Value Object (EC-30)."""

    page: int
    line: int

    def __post_init__(self) -> None:
        if isinstance(self.page, bool) or isinstance(self.line, bool) or self.page < 1 or self.line < 0:
            raise ValueError(f"유효하지 않은 페이지/줄 번호입니다: page={self.page}, line={self.line} (page>=1, line>=0)")

    def filename(self, book_name: str, *, extension: str = ".txt") -> str:
        """표준 `<도서명>_<PPP>_<LL><확장자>` 파일명을 생성한다."""
        safe_book = _validate_single_segment(book_name, label="도서명")
        if not isinstance(extension, str) or _EXTENSION_ALLOWLIST_RE.fullmatch(extension) is None:
            raise ValueError(f"유효하지 않은 파일 확장자입니다: {extension!r}")
        suffix = extension if extension.startswith(".") else f".{extension}"
        return f"{safe_book}_{self.page:03d}_{self.line:02d}{suffix}"

    @classmethod
    def parse_filename(cls, filename: str) -> tuple[str, PageLineRef] | None:
        """표준 파일명에서 `(도서명, PageLineRef)`를 파싱한다."""
        match = _ITEM_FILE_RE.fullmatch(filename)
        if not match:
            return None
        try:
            safe_book = _validate_single_segment(match.group("book"), label="도서명")
        except ValueError:
            return None
        page_num = int(match.group("page"))
        line_num = int(match.group("line"))
        if page_num < 1 or line_num < 0:
            return None
        return safe_book, cls(page=page_num, line=line_num)


@dataclass(frozen=True)
class PackageRequirement:
    """PEP 508 배포판 요구사항 파서 및 코드 인젝션 방지 Value Object (EC-01 · CWE-94)."""  # ---- 3

    raw_spec: str
    dist_name: str
    import_name: str

    def __post_init__(self) -> None:
        if not isinstance(self.raw_spec, str) or _PEP508_SPEC_RE.fullmatch(self.raw_spec) is None:
            raise ValueError(f"허용되지 않는 문자가 포함된 패키지 명세입니다: {self.raw_spec!r}")
        if not isinstance(self.dist_name, str) or _DIST_NAME_RE.fullmatch(self.dist_name) is None:
            raise ValueError(f"유효하지 않은 배포판 이름입니다: {self.dist_name!r}")
        if not isinstance(self.import_name, str) or _IMPORT_NAME_RE.fullmatch(self.import_name) is None:
            raise ValueError(f"유효하지 않은 파이썬 임포트 식별자입니다: {self.import_name!r}")
        object.__setattr__(self, "raw_spec", self.raw_spec.strip())

    @classmethod
    def parse(cls, raw_spec: str) -> PackageRequirement:
        """PEP 508 명세를 검증해 배포판명과 최상위 파이썬 임포트명을 추출한다."""
        if not isinstance(raw_spec, str) or not raw_spec.strip():
            raise ValueError(f"유효하지 않은 패키지 명세입니다: {raw_spec!r}")
        match = _PEP508_SPEC_RE.fullmatch(raw_spec)
        if match is None:
            raise ValueError(f"허용되지 않는 문자가 포함된 패키지 명세입니다: {raw_spec!r}")
        dist_name = match.group("name")
        lowered = dist_name.lower()
        import_name = _IMPORT_NAME_OVERRIDES.get(lowered, dist_name.replace("-", "_").split(".", 1)[0])
        return cls(raw_spec=raw_spec.strip(), dist_name=dist_name, import_name=import_name)


# ======== 노트 ========
# 1 기본형을 Value Object로 치환
#   설명: 경로 세그먼트의 '/', '..', NUL 검증을 생성자에 캡슐화해 모든 하위 서비스의 중복 검증을 없앤다.
#   관련: 『리팩터링 2판』 Ch.7 Replace Primitive with Object, 『도메인 주도 개발 시작하기』 Ch.1
#   개념: Value Object
# 2 CWE-22 / CWE-59 경계 강제
#   설명: 상대 경로 순회(..)나 심링크 우회로 practice/ 외부 파일을 reset/run 대상으로 삼는 공격을 차단한다.
#   관련: https://cwe.mitre.org/data/definitions/22.html, https://cwe.mitre.org/data/definitions/59.html
#   개념: 신뢰 경계 (Trust Boundary)
# 3 CWE-94 코드 인젝션 원천 차단
#   설명: PEP 508 배포판명 화이트리스트 정규식으로 셸/파이썬 메타문자를 사전 거부하고 하이픈 패키지를 정규화한다.
#   관련: https://cwe.mitre.org/data/definitions/94.html, https://peps.python.org/pep-0508/
#   개념: 데이터 기반 검증 (Data-Driven Validation)
