# ---
# title: handcrafted.paths
# description: 프로젝트 루트·표준 6대 디렉터리 해석, practice/ 경계 강제 및 계층적 인터프리터 탐색
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-15'
# ---
# [왜] 기존 Layout.practice_target이 practice/ 밖 절대경로·상위순회(..)·심링크 탈출을 허용했고(EC-02),
#   공백 HANDCRAFTED_ROOT, book_name 경로 순회, 음수 page/line 파일명 생성을 허용했다(EC-30).
#   참고: 마틴 파울러 『리팩터링 2판』(기본형을 객체로 바꾸기 · 함수 이름 바꾸기),
#   더스틴 보즈웰 『읽기 쉬운 코드』 §2(축약어 rel -> relative_posix),
#   톰 롱 『굳코드 배드코드』 §6, CWE-22/CWE-59.
# [동작] 도메인 Value Object(BookRelPath, SafePracticePath, PageLineRef)에 경로·명명 검증을 위임해
#   표준 6대 경로, 안전 실습 경로, 인터프리터 경로, 항목 파일명을 일관되게 해석한다.
# [확인] scripts/tests/test_handcrafted.py, test_reliability_pbt.py, test_advanced_quality.py로 검증한다.
# [한계] 하위 호환을 위해 rel() 메서드 및 ext 키워드 인자 별칭을 유지한다.

"""프로젝트 루트와 handcrafted 표준 6대 디렉터리 경로."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from handcrafted.domain.values import BookRelPath, PageLineRef, SafePracticePath

ROOT_ENV = "HANDCRAFTED_ROOT"
DEFAULT_ROOT = Path(__file__).resolve().parents[2]


def _normalize_book_segment(book_name: str | None) -> str | None:
    if book_name is None:
        return None
    validated = BookRelPath.parse(book_name)
    if len(validated.parts) != 1:
        raise ValueError(f"단일 도서 디렉터리 이름이어야 합니다: {book_name!r}")
    return validated.name


@dataclass(frozen=True)
class Layout:
    """handcrafted 프로필 6개 표준 디렉토리 경로 묶음."""

    root: Path

    @property
    def contents(self) -> Path:
        return self.root / "contents"

    @property
    def content_data(self) -> Path:
        return self.root / "content_data"

    @property
    def practice(self) -> Path:
        return self.root / "practice"

    @property
    def scripts(self) -> Path:
        return self.root / "scripts"

    @property
    def tips(self) -> Path:
        return self.root / "tips"

    @property
    def opensource(self) -> Path:
        return self.root / ".opensource"

    @classmethod
    def resolve(cls, root: str | os.PathLike[str] | None = None) -> Layout:
        """명시한 루트 → HANDCRAFTED_ROOT 환경 변수(공백 제거) → scripts/ 상위 순으로 루트를 정한다 (EC-30)."""  # ---- 1
        explicit_root = os.fspath(root).strip() if root is not None else ""
        env_root = (os.environ.get(ROOT_ENV) or "").strip()
        chosen = explicit_root or env_root or DEFAULT_ROOT
        return cls(Path(chosen).resolve())

    def practice_target(self, raw: str | os.PathLike[str]) -> Path:
        """사용자가 입력한 실습 경로를 `practice/` 경계 내 절대 경로로 안전하게 해석한다 (EC-02)."""  # ---- 2
        return SafePracticePath.resolve_within(self.root, self.practice, raw).resolved

    def relative_posix(self, path: Path) -> str:
        """프로젝트 루트 기준 POSIX 상대 경로 문자열을 반환한다."""
        try:
            return path.resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return path.as_posix()

    def rel(self, path: Path) -> str:
        """`relative_posix`의 하위 호환 별칭."""
        return self.relative_posix(path)

    def find_python(self, book_name: str | None = None) -> Path:
        """도서별 격리 환경 → 루트 가상환경 → sys.executable 순서로 python 인터프리터를 찾는다 (EC-30)."""
        safe_book = _normalize_book_segment(book_name)
        candidates: list[Path] = []
        if safe_book:
            candidates.append(self.practice / safe_book / ".venv" / "bin" / "python")
            candidates.append(self.root / f".venv-{safe_book}" / "bin" / "python")
        candidates.append(self.root / ".venv" / "bin" / "python")

        for candidate in candidates:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                # PEP 405 가상환경 심링크(.venv/bin/python)를 역참조하면 pyvenv.cfg 탐색이 깨지므로 부모 디렉터리만 정규화한다.
                return candidate.parent.resolve() / candidate.name
        exe = Path(sys.executable)
        return exe.parent.resolve() / exe.name

    def find_pytest(self, book_name: str | None = None) -> Path | None:
        """pytest 실행 파일을 계층적으로 탐색한다."""
        safe_book = _normalize_book_segment(book_name)
        candidates: list[Path] = []
        if safe_book:
            candidates.append(self.practice / safe_book / ".venv" / "bin" / "pytest")
            candidates.append(self.root / f".venv-{safe_book}" / "bin" / "pytest")
        candidates.append(self.root / ".venv" / "bin" / "pytest")

        for candidate in candidates:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return candidate.resolve()

        which_pytest = shutil.which("pytest")
        return Path(which_pytest).resolve() if which_pytest else None

    def find_ruff(self) -> Path | None:
        """ruff 린터 실행 파일을 탐색한다."""
        root_ruff = self.root / ".venv" / "bin" / "ruff"
        if root_ruff.is_file() and os.access(root_ruff, os.X_OK):
            return root_ruff.resolve()
        which_ruff = shutil.which("ruff")
        return Path(which_ruff).resolve() if which_ruff else None

    @staticmethod
    def parse_item_filename(filename: str) -> tuple[str, int, int] | None:
        """'<도서명>_<페이지:3자리>_<줄:2자리>.txt|.py' 형식에서 (도서명, 페이지, 줄)을 파싱한다."""
        parsed = PageLineRef.parse_filename(filename)
        if parsed is None:
            return None
        book_name, page_line = parsed
        return book_name, page_line.page, page_line.line

    @staticmethod
    def make_item_filename(
        book_name: str,
        page: int,
        line: int,
        *,
        ext: str | None = None,
        extension: str = ".txt",
    ) -> str:
        """도서명과 페이지(>=1)·줄(>=0) 번호로 표준 파일명을 생성한다 (EC-30)."""
        chosen_extension = ext if ext is not None else extension
        return PageLineRef(page=page, line=line).filename(book_name, extension=chosen_extension)

    def item_script_path(self, book_name: str, page: int, line: int) -> Path:
        """scripts/<도서명>/<도서명>_<PPP>_<LL>.py 경로."""
        safe_book = _normalize_book_segment(book_name) or book_name
        return self.scripts / safe_book / self.make_item_filename(safe_book, page, line, extension=".py")

    def item_content_data_path(
        self,
        book_name: str,
        page: int,
        line: int,
        *,
        ext: str | None = None,
        extension: str = ".txt",
    ) -> Path:
        """content_data/<도서명>/<도서명>_<PPP>_<LL>.txt (기본 IR) 또는 .py 경로."""
        safe_book = _normalize_book_segment(book_name) or book_name
        chosen_extension = ext if ext is not None else extension
        return self.content_data / safe_book / self.make_item_filename(safe_book, page, line, extension=chosen_extension)

    def resolve_item_content_data_path(self, book_name: str, page: int, line: int) -> Path:
        """content_data 항목 경로를 `.txt` 우선 -> `.py` 하위호환 순서로 해석한다."""
        txt_path = self.item_content_data_path(book_name, page, line, extension=".txt")
        if txt_path.is_file():
            return txt_path
        py_path = self.item_content_data_path(book_name, page, line, extension=".py")
        return py_path if py_path.is_file() else txt_path


# ======== 노트 ========
# 1 공백 환경변수 방어
#   설명: HANDCRAFTED_ROOT="   "처럼 공백만 설정된 경우 cwd 하위 공백 폴더로 오해석하지 않고 기본 루트로 폴백한다.
#   관련: scripts/tests/test_reliability_pbt.py, 『Code Complete 2』 §8.1
#   개념: 방어적 입력 정규화
# 2 practice/ 경로 탈출 차단
#   설명: SafePracticePath에 해석을 위임해 절대경로·상위순회(..)·외부 심링크 탈출을 차단한다.
#   관련: https://cwe.mitre.org/data/definitions/22.html, https://cwe.mitre.org/data/definitions/59.html
#   개념: 경계 강제 Value Object
