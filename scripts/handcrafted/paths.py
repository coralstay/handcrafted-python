"""프로젝트 루트와 handcrafted 표준 디렉토리 경로."""

from __future__ import annotations

import os
import re
import shutil
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

ROOT_ENV = "HANDCRAFTED_ROOT"
DEFAULT_ROOT = Path(__file__).resolve().parents[2]

_ITEM_FILE_RE = re.compile(r"^(?P<book>.+)_(?P<page>\d{3,})_(?P<line>\d{2,})\.(?:txt|py)$")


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
        """명시한 루트 → HANDCRAFTED_ROOT 환경 변수 → scripts/의 상위 디렉토리 순으로 루트를 정한다."""
        chosen = root or os.environ.get(ROOT_ENV) or DEFAULT_ROOT
        return cls(Path(chosen).resolve())

    def practice_target(self, raw: str | os.PathLike[str]) -> Path:
        """사용자가 입력한 실습 경로를 절대 경로로 바꾼다 (`practice/` 접두사 생략 허용)."""
        raw_str = os.fspath(raw)
        if not raw_str or not raw_str.strip():
            raise FileNotFoundError(f"실습 경로를 찾을 수 없습니다: {raw}")
        candidates = [Path(raw_str)]
        nfc_str = unicodedata.normalize("NFC", raw_str)
        if nfc_str != raw_str:
            candidates.append(Path(nfc_str))
        for candidate in candidates:
            if candidate.is_absolute():
                if candidate.exists():
                    return candidate.resolve()
                continue
            for base in (self.root, self.practice, Path.cwd()):
                path = base / candidate
                if path.exists():
                    return path.resolve()
        raise FileNotFoundError(f"실습 경로를 찾을 수 없습니다: {raw}")

    def rel(self, path: Path) -> str:
        """프로젝트 루트 기준 POSIX 상대 경로 문자열."""
        try:
            return path.resolve().relative_to(self.root).as_posix()
        except ValueError:
            return path.as_posix()

    # --- 도서별 계층적 인터프리터 / 도구 탐색 ---

    def find_python(self, book_name: str | None = None) -> Path:
        """도서별 격리 환경 -> 루트 가상환경 -> sys.executable 순서로 python 인터프리터를 찾는다."""
        candidates: list[Path] = []
        if book_name:
            candidates.append(self.practice / book_name / ".venv" / "bin" / "python")
            candidates.append(self.root / f".venv-{book_name}" / "bin" / "python")
        candidates.append(self.root / ".venv" / "bin" / "python")

        for candidate in candidates:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return candidate.resolve()
        return Path(sys.executable).resolve()

    def find_pytest(self, book_name: str | None = None) -> Path | None:
        """pytest 실행 파일을 계층적으로 탐색한다."""
        candidates: list[Path] = []
        if book_name:
            candidates.append(self.practice / book_name / ".venv" / "bin" / "pytest")
            candidates.append(self.root / f".venv-{book_name}" / "bin" / "pytest")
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

    # --- 파일 명명 규칙 헬퍼: <도서명>_<PPP>_<LL>.txt (중간결과물 IR) / .py (개별 생성 스크립트) ---

    @staticmethod
    def parse_item_filename(filename: str) -> tuple[str, int, int] | None:
        """'<도서명>_<페이지:3자리>_<줄:2자리>.txt|.py' 형식에서 (도서명, 페이지, 줄)을 파싱한다."""
        match = _ITEM_FILE_RE.match(filename)
        if not match:
            return None
        return match.group("book"), int(match.group("page")), int(match.group("line"))

    @staticmethod
    def make_item_filename(book_name: str, page: int, line: int, *, ext: str = ".txt") -> str:
        """도서명과 페이지, 줄 번호로 표준 파일명을 생성한다 (IR 기본 '.txt', 스크립트 '.py')."""
        suffix = ext if ext.startswith(".") else f".{ext}"
        return f"{book_name}_{page:03d}_{line:02d}{suffix}"

    def item_script_path(self, book_name: str, page: int, line: int) -> Path:
        """scripts/<도서명>/<도서명>_<PPP>_<LL>.py 경로."""
        return self.scripts / book_name / self.make_item_filename(book_name, page, line, ext=".py")

    def item_content_data_path(self, book_name: str, page: int, line: int, *, ext: str = ".txt") -> Path:
        """content_data/<도서명>/<도서명>_<PPP>_<LL>.txt (기본 IR) 또는 .py 경로."""
        return self.content_data / book_name / self.make_item_filename(book_name, page, line, ext=ext)

    def resolve_item_content_data_path(self, book_name: str, page: int, line: int) -> Path:
        """content_data 항목 경로를 `.txt` 우선 -> `.py` 하위호환 순서로 해석한다."""
        txt_path = self.item_content_data_path(book_name, page, line, ext=".txt")
        if txt_path.is_file():
            return txt_path
        py_path = self.item_content_data_path(book_name, page, line, ext=".py")
        return py_path if py_path.is_file() else txt_path
