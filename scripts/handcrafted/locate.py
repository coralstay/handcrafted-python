# ---
# title: handcrafted.locate
# description: practice/ 실습 경로 역색인·키워드 검색·도서/장 목차 트리 생성 모듈
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-11'
# updated_date: '2026-12-12'
# ---
# [왜] practice/ 경로에서 도서·장·항목 메타데이터를 README 정규식 추정이 아닌 원천 content_data ITEMS로부터
#   정확히 역색인하고, 키워드 검색과 전체 도서/장 생성 현황 트리를 제공한다.
#   참고: 데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』 Ch.2 (SSOT),
#   Unicode UAX #15 (https://www.unicode.org/reports/tr15/), source-header decision-1.
# [동작] locate_path()로 경로의 Location 카드를, search()로 NFC 정규화 키워드 검색을,
#   tree()로 도서·장별 생성 현황 목차 문자열을 반환한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py(LocateAuditTest),
#   test_reliability_pbt.py(search 경계·결정론 PBT) 및 source-header lint --strict 통과.
# [한계] 대량 도서 검색 시 content_data 모듈을 순차 로드하므로 매 호출마다 디스크 파싱 비용이 든다.
"""실습 위치 색인 (handcrafted-cpp locate.py 대응).

cpp 버전은 트랙별 하드코딩(TRACK_TITLES)과 README 정규식으로 장·절·페이지를 추정했다.
여기서는 경로가 속한 도서를 카탈로그에서 찾고, 원천 데이터(content_data ITEMS)에서 항목 정보를 그대로 읽는다.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path

from handcrafted.catalog import Book, book_for_practice_path, discover_books
from handcrafted.paths import Layout
from handcrafted.schema import Item

_SNIPPET_RE = re.compile(r"(?:@snippet|\[\[snippet(?:\(\"([^\"]+)\"\))?\]\])\s*([^\n]*)")


@dataclass(frozen=True)
class Location:
    book: str
    chapter: str
    item: str
    page: str
    source: str
    path: str
    snippet: str

    def card(self) -> str:
        rule = "=" * 78
        lines = [
            rule,
            f" 📍 {self.path}",
            rule,
            f" • 도서   : {self.book}",
            f" • 장     : {self.chapter}",
            f" • 항목   : {self.item}" + (f"  [원서 {self.page}]" if self.page else ""),
            f" • 데이터 : content_data/{self.source}" if self.source else " • 데이터 : -",
        ]
        if self.snippet:
            lines.append(f" • 스니펫 : {self.snippet}")
        lines += [
            "-" * 78,
            f" • 실행   : ./scripts/run.py {self.path}",
            f" • 테스트 : ./scripts/test.py {self.path}",
            rule,
        ]
        return "\n".join(lines)

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


def _snippet(item_path: Path) -> str:
    main_file = item_path / "main.py"
    if not main_file.is_file():
        return ""
    match = _SNIPPET_RE.search(main_file.read_text(encoding="utf-8", errors="ignore"))
    if not match:
        return ""
    description, symbol = match.group(1) or "", match.group(2).strip()
    return f"{symbol} ({description})" if description else symbol


def _location(layout: Layout, book: Book, item: Item) -> Location:
    item_path = book.practice_dir / item.section_dir / item.item_dir
    return Location(
        book=book.citation,
        chapter=item.section_title,
        item=item.title,
        page=item.page,
        source=f"{book.rel.as_posix()}/{item.source.split('/', 1)[-1]}",
        path=layout.rel(item_path),
        snippet=_snippet(item_path),
    )


def locate_path(layout: Layout, path: Path) -> Location:
    """practice/ 아래 파일·디렉토리 경로의 도서·장·항목 정보를 찾는다."""
    item_path = path.parent if path.is_file() else path
    found_book = book_for_practice_path(layout, item_path)
    if found_book:
        book, remaining_parts = found_book
        if len(remaining_parts) >= 2:
            for item in book.load().items:
                if (item.section_dir, item.item_dir) == remaining_parts[:2]:
                    return _location(layout, book, item)
        return Location(
            book.citation,
            remaining_parts[0] if remaining_parts else "-",
            "-",
            "",
            "",
            layout.rel(item_path),
            _snippet(item_path),
        )
    return Location("(content_data에 등록되지 않은 경로)", "-", "-", "", "", layout.rel(item_path), _snippet(item_path))


def search(layout: Layout, keyword: str, limit: int = 15) -> list[Location]:
    """도서·장·항목 제목, 개념 설명, 목표 코드에서 키워드를 찾는다."""
    if limit <= 0:
        return []
    needle = unicodedata.normalize("NFC", keyword).lower()
    results: list[Location] = []
    for book in discover_books(layout):
        for item in book.load().items:
            haystack = unicodedata.normalize(
                "NFC",
                " ".join(
                    (book.title, str(book.rel), item.section_title, item.title, item.slug, item.concept, item.target_code)
                ),
            )
            if needle in haystack.lower():
                results.append(_location(layout, book, item))
                if len(results) >= limit:
                    return results
    return results


def tree(layout: Layout, book_filter: str | None = None) -> str:
    """도서 → 장 목차와 장별 항목 수·생성 수를 출력용 문자열로 만든다."""
    lines = ["📚 handcrafted-python 도서·장 목차"]
    norm_filter = unicodedata.normalize("NFC", book_filter).lower() if book_filter else None
    for book in discover_books(layout):
        book_label = unicodedata.normalize("NFC", f"{book.rel} {book.title}").lower()
        if norm_filter and norm_filter not in book_label:
            continue
        report = book.load()
        lines.append(
            f"\n📁 {book.rel}  {book.citation}" + (f"  ⚠️ 검증 오류 {len(report.issues)}건" if report.issues else "")
        )
        sections: dict[tuple[str, str], list[Item]] = {}
        for item in report.items:
            sections.setdefault((item.section_dir, item.section_title), []).append(item)
        for (section_dir, section_title), section_items in sorted(sections.items()):
            created_count = sum(
                (book.practice_dir / section_dir / item.item_dir / "main.py").is_file() for item in section_items
            )
            lines.append(f"  └── {section_dir}  {section_title} ({created_count}/{len(section_items)}개 생성)")
    return "\n".join(lines)
