# ---
# title: handcrafted.sampling
# description: 층화·단순 비복원 무작위 표본 추출 및 PDF 렌더링·매니페스트 관리 엔진
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] swiftc 동시 컴파일 경합과 비원자 JSON 저장(EC-22), 빈 도서목록 ZeroDivisionError·
#   경로 탭/개행 인젝션·손상 매니페스트 묵살(EC-34)을 수정하고, 도서명 충돌(Book→SampledPdfBook)과
#   장대·다인자 함수를 Parameter Object로 정리한다.
#   참고: 마틴 파울러 『리팩터링 2판』(Introduce Parameter Object / Extract Function),
#   스티브 맥코넬 『Code Complete 2』(루틴 길이 ≤65줄·파라미터 ≤7개·중첩 ≤3단),
#   CWE-362/CWE-377 (https://cwe.mitre.org/data/definitions/362.html).
# [동작] 도서 표본틀 생성, Hamilton 비례 배분, 파일 락 기반 원자 바이너리 빌드·렌더링,
#   1·2단계 및 다라운드 비복원 층화 표본 추출과 Fail-Closed 매니페스트 관리를 수행한다.
# [확인] scripts/tests/test_handcrafted.py, test_scenarios.py, test_advanced_quality.py(Stateful/EC-34) 통과.
# [한계] PDF 페이지 계수 및 렌더링은 macOS PDFKit(swift/swiftc) 환경에 의존한다.

"""무작위 표본 추출 엔진 (sample/ 디렉토리)."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import random
import re
import secrets
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from handcrafted.atomic import (
    atomic_write_json,
    atomic_write_text,
    valid_json_file,
    valid_nonempty_file,
    workspace_lock,
)
from handcrafted.domain.errors import PreconditionError
from handcrafted.domain.text_norm import (
    ADP_R_CODE_RE,
    is_adp_r_code_page,
    normalize_nfc,
)
from handcrafted.ingest import clean_ocr_text
from handcrafted.paths import Layout

# 하위 호환 별칭
_nfc = normalize_nfc

SAMPLE_DIR = "sample"
RENDER_SOURCE = "sample_render.swift"
ELEMENTS = ("text", "code", "formula", "table", "figure", "graphic", "chart", "graph")

ELEMENT_KO = {
    "text": "글",
    "code": "코드",
    "formula": "수식",
    "table": "표",
    "figure": "그림/다이어그램",
    "graphic": "그래픽/일러스트",
    "chart": "차트(막대·파이·히스토그램 등)",
    "graph": "그래프(함수·선·산점도 등)",
}

DEFAULT_CRITERIA = {
    "text_cer_max": 0.02,
    "code_cer_max": 0.02,
    "code_must_parse": True,
    "table_cell_f1_min": 0.95,
    "formula_sim_min": 0.95,
    "facts_recall_min": 0.90,
}

LABEL_TEMPLATE = {
    "verified": False,
    "verified_by": "",
    "gt_source": "",
    "elements": [],
    "facts": {"figure": [], "graphic": [], "chart": [], "graph": []},
    "notes": "",
}


class SamplingError(PreconditionError, RuntimeError):
    """표본 추출·렌더링·매니페스트 처리 중 발생하는 오류."""


@dataclass
class SampledPdfBook:
    """표본틀에 등록된 단일 PDF 도서 메타데이터."""

    name: str
    pdf: str
    pages: int
    sha256: str = ""


# 하위 호환 별칭 (기존 sampling.Book 참조 보존)
Book = SampledPdfBook


@dataclass
class SamplePage:
    """표본으로 채택된 단일 PDF 페이지 레코드."""

    sid: str
    book: str
    page: int
    phase: int = 1
    rank: int = 0
    ink: float = 0.0
    width: int = 0
    height: int = 0
    screened_elements: list[str] = field(default_factory=list)

    @property
    def dirname(self) -> str:
        return f"{self.sid}_{self.book}_p{self.page:04d}"


@dataclass(frozen=True)
class DrawOptions:
    """1단계 층화 표본 추출 옵션 매개변수 객체."""

    seed: int | None = None
    ink_min: float = 0.005
    scale: float = 2.5
    criteria: dict | None = None
    size_plan: dict | None = None
    force: bool = False


@dataclass(frozen=True)
class RoundDrawOptions:
    """라운드 단위 비복원 표본 추출 옵션 매개변수 객체."""

    label: str = ""
    sid_prefix: str = "R"
    seed: int | None = None
    exclude: set[tuple[str, int]] | None = None
    ink_min: float = 0.005
    scale: float = 2.5
    force: bool = False


@dataclass(frozen=True)
class _EligibleDrawRequest:
    """도서별 순열 순서대로 적격 페이지를 추출할 때 전달하는 요청 매개변수 객체."""

    book: SampledPdfBook
    order: Iterable[tuple[int, int]]
    need: int
    ink_min: float
    make_sid: Callable[[], str]
    phase: int
    scale: float
    log: list[dict]


def sample_root(layout: Layout) -> Path:
    return layout.root / SAMPLE_DIR


def _sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def count_pdf_pages(pdfs: list[Path]) -> dict[str, int]:
    """macOS PDFKit으로 PDF 페이지 수를 계산한다."""
    if not pdfs:
        return {}
    swift_bin = shutil.which("swift")
    if not swift_bin:
        raise SamplingError("swift 실행 파일을 찾을 수 없습니다 (Xcode Command Line Tools 필요).")
    script = (
        "import PDFKit\nimport Foundation\n"
        "for p in CommandLine.arguments.dropFirst() {\n"
        "  let n = PDFDocument(url: URL(fileURLWithPath: p))?.pageCount ?? 0\n"
        '  print("\\(n)\\t\\(p)")\n}\n'
    )
    try:
        proc = subprocess.run(
            [swift_bin, "-e", script, *map(str, pdfs)],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SamplingError(f"페이지 수 계산 실행 실패: {exc}") from exc
    if proc.returncode != 0:
        raise SamplingError(f"페이지 수 계산 실패:\n{proc.stderr.strip()}")
    counts: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        count_str, sep, pdf_path_str = line.partition("\t")
        if sep and count_str.strip().isdigit():
            counts[pdf_path_str] = int(count_str)
    return counts


_page_counts = count_pdf_pages


def build_frame(layout: Layout, *, with_hash: bool = True) -> list[SampledPdfBook]:
    """contents/의 모든 PDF를 표본틀로 구성한다."""
    pdfs = sorted(layout.contents.rglob("*.pdf"))
    pdfs = [
        pdf_path
        for pdf_path in pdfs
        if f"/{SAMPLE_DIR}/" not in pdf_path.as_posix() and "/.ocr/" not in pdf_path.as_posix()
    ]
    if not pdfs:
        raise SamplingError("contents/ 에 PDF 가 없습니다.")
    counts = count_pdf_pages(pdfs)
    books: list[SampledPdfBook] = []
    for pdf_path in pdfs:
        page_count = counts.get(str(pdf_path), 0)
        if page_count <= 0:
            continue
        file_hash = _sha256(pdf_path) if with_hash else ""
        books.append(SampledPdfBook(name=pdf_path.stem, pdf=layout.rel(pdf_path), pages=page_count, sha256=file_hash))
    return books


def allocate(
    books: list[SampledPdfBook],
    n: int,
    min_per_book: int = 1,
    *,
    prev_allocated: dict[str, int] | None = None,
    avail_pages: dict[str, int] | None = None,
) -> dict[str, int]:
    """비례 배분 + 최대 나머지(Hamilton) 방식으로 도서별 표본 수를 배분한다."""
    if n < 0:
        raise SamplingError(f"표본 크기는 음수일 수 없습니다: n={n}")
    if not books:
        if n == 0:
            return {}
        raise SamplingError(f"표본틀 도서가 비어 있어 표본 {n}쪽을 배분할 수 없습니다.")
    total_pages = sum(book.pages for book in books)
    if total_pages <= 0:
        raise SamplingError("표본틀 전체 페이지 수가 0 이하입니다.")
    capacity = {
        book.name: avail_pages[book.name] if avail_pages and book.name in avail_pages else book.pages
        for book in books
    }
    if n > sum(capacity.values()):
        raise SamplingError(f"표본 크기 {n} 가 가용 모집단 {sum(capacity.values())} 보다 큽니다.")
    prev_counts = prev_allocated or {}
    cumulative_target = sum(prev_counts.get(book.name, 0) for book in books) + n
    quotas = {
        book.name: max(0.0, cumulative_target * book.pages / total_pages - prev_counts.get(book.name, 0))
        for book in books
    }
    allocated = {book.name: min(capacity[book.name], max(min_per_book, int(quotas[book.name]))) for book in books}
    _rebalance_hamilton_allocation(books, allocated, quotas, capacity, n, min_per_book)
    return allocated


def _rebalance_hamilton_allocation(
    books: list[SampledPdfBook],
    allocated: dict[str, int],
    quotas: dict[str, float],
    capacity: dict[str, int],
    target_n: int,
    min_per_book: int,
) -> None:
    books_by_remainder = sorted(
        books,
        key=lambda book: (quotas[book.name] - allocated[book.name], book.pages),
        reverse=True,
    )
    cursor = 0
    while sum(allocated.values()) < target_n:
        book = books_by_remainder[cursor % len(books_by_remainder)]
        if allocated[book.name] < capacity[book.name]:
            allocated[book.name] += 1
        cursor += 1
    while sum(allocated.values()) > target_n:
        candidates = [book for book in books if allocated[book.name] > min(min_per_book, capacity[book.name])] or [
            book for book in books if allocated[book.name] > 0
        ]
        over_allocated = max(candidates, key=lambda book: (allocated[book.name] - quotas[book.name], book.pages))
        allocated[over_allocated.name] -= 1


def stratum_permutation(seed: int, book: SampledPdfBook) -> list[int]:
    rng = random.Random(f"{seed}:{book.name}")
    return rng.sample(range(1, book.pages + 1), book.pages)


def phase2_permutation(seed: int, books: list[SampledPdfBook]) -> list[tuple[str, int]]:
    population = [(book.name, page_num) for book in books for page_num in range(1, book.pages + 1)]
    rng = random.Random(f"{seed}:phase2")
    rng.shuffle(population)
    return population


def render_binary(layout: Layout) -> Path:
    """Swift 렌더러 바이너리를 파일 락과 임시 파일 교체를 통해 원자적으로 빌드한다."""
    source = layout.scripts / RENDER_SOURCE
    binary = layout.scripts / ".build" / "sample_render"
    if binary.is_file() and binary.stat().st_mtime >= source.stat().st_mtime:
        return binary
    swiftc = shutil.which("swiftc")
    if not swiftc:
        raise SamplingError("swiftc 를 찾을 수 없습니다 (Xcode Command Line Tools 필요).")
    binary.parent.mkdir(parents=True, exist_ok=True)
    with workspace_lock(binary.parent / ".build.lock"):
        if binary.is_file() and binary.stat().st_mtime >= source.stat().st_mtime:
            return binary
        tmp_binary = binary.parent / f".sample_render.tmp.{os.getpid()}.{threading.get_ident()}"
        try:
            proc = subprocess.run(
                [swiftc, "-O", str(source), "-o", str(tmp_binary)],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if proc.returncode != 0:
                raise SamplingError(f"{RENDER_SOURCE} 빌드 실패:\n{proc.stderr.strip()}")
            os.replace(tmp_binary, binary)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SamplingError(f"{RENDER_SOURCE} 빌드 실행 실패: {exc}") from exc
        finally:
            if tmp_binary.exists():
                tmp_binary.unlink(missing_ok=True)
    return binary


def render_pages(layout: Layout, jobs: list[tuple[Path, int, Path]], scale: float = 2.5) -> Iterator[dict]:
    """(pdf, page, out_dir) 목록을 일괄 렌더링하고 결과 JSON을 순서대로 반환한다."""
    if not jobs:
        return
    for pdf_path, page_num, out_dir in jobs:
        if any(ch in str(pdf_path) or ch in str(out_dir) for ch in ("\t", "\n", "\r", "\x00")):
            raise SamplingError(f"렌더 경로에 제어 문자(탭/개행/NUL)가 포함될 수 없습니다: {pdf_path!r}, {out_dir!r}")
        if page_num < 1:
            raise SamplingError(f"렌더 페이지 번호는 1 이상이어야 합니다: page={page_num}")
    binary = render_binary(layout)
    payload = "".join(f"{pdf_path}\t{page_num}\t{out_dir}\n" for pdf_path, page_num, out_dir in jobs)
    try:
        proc = subprocess.run(
            [str(binary), "--scale", str(scale)],
            input=payload,
            capture_output=True,
            text=True,
            timeout=300,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SamplingError(f"렌더링 실행 실패: {exc}") from exc
    if proc.returncode != 0:
        raise SamplingError(f"렌더링 실패:\n{proc.stderr.strip()}")
    for line in proc.stdout.splitlines():
        if line.strip():
            yield json.loads(line)


def manifest_path(layout: Layout) -> Path:
    return sample_root(layout) / "manifest.json"


def load_manifest(layout: Layout) -> dict:
    path = manifest_path(layout)
    if not path.is_file():
        raise SamplingError(f"{layout.rel(path)} 가 없습니다. 표본 매니페스트를 먼저 생성하세요.")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise SamplingError(f"매니페스트를 읽을 수 없습니다({layout.rel(path)}): {exc}") from exc


def save_manifest(layout: Layout, manifest: dict) -> Path:
    path = manifest_path(layout)
    atomic_write_json(path, manifest)
    return path


def manifest_pages(manifest: dict) -> list[SamplePage]:
    return [SamplePage(**page_entry) for page_entry in manifest.get("pages", [])]


def page_dir(layout: Layout, sample_page: SamplePage) -> Path:
    return sample_root(layout) / "pages" / sample_page.dirname


def _write_gold_pdf_text(book_name: str, pdf_text: str, target_dir: Path) -> None:
    if "ADP-필기" in normalize_nfc(book_name):
        return
    cleaned_pdf = clean_ocr_text(pdf_text)
    if cleaned_pdf:
        atomic_write_text(target_dir / "gold_pdf_text.txt", cleaned_pdf + "\n")


def _eligible_draw(layout: Layout, request: _EligibleDrawRequest) -> list[SamplePage]:
    chosen: list[SamplePage] = []
    ordered_pages = list(request.order)
    cursor = 0
    pdf_path = layout.root / request.book.pdf
    while len(chosen) < request.need and cursor < len(ordered_pages):
        batch = ordered_pages[cursor : cursor + (request.need - len(chosen))]
        cursor += len(batch)
        pending = [
            SamplePage(sid=request.make_sid(), book=request.book.name, page=page_num, phase=request.phase, rank=rank)
            for rank, page_num in batch
        ]
        jobs = [(pdf_path, entry.page, page_dir(layout, entry)) for entry in pending]
        for sample_page, render_result in zip(pending, render_pages(layout, jobs, request.scale)):
            _record_eligible_candidate(layout, request, sample_page, render_result, chosen)
    if len(chosen) < request.need:
        raise SamplingError(f"{request.book.name}: 적격 페이지가 부족합니다 ({len(chosen)}/{request.need}).")
    return chosen


def _record_eligible_candidate(
    layout: Layout,
    request: _EligibleDrawRequest,
    sample_page: SamplePage,
    render_result: dict,
    chosen: list[SamplePage],
) -> None:
    ink = float(render_result.get("ink", 0.0))
    target_dir = page_dir(layout, sample_page)
    if bool(render_result.get("ok")) and ink >= request.ink_min:
        sample_page.ink = round(ink, 5)
        sample_page.width = int(render_result["width"])
        sample_page.height = int(render_result["height"])
        _write_gold_pdf_text(request.book.name, str(render_result.get("text") or ""), target_dir)
        chosen.append(sample_page)
        return
    reason = render_result.get("error") or f"ink {ink:.4f} < {request.ink_min}"
    request.log.append({"book": request.book.name, "page": sample_page.page, "rank": sample_page.rank, "reason": reason})
    shutil.rmtree(target_dir, ignore_errors=True)


def _resolve_draw_options(options: DrawOptions | None, overrides: dict[str, Any]) -> DrawOptions:
    allowed = {"seed", "ink_min", "scale", "criteria", "size_plan", "force"}
    unknown = set(overrides) - allowed
    if unknown:
        raise TypeError(f"draw() got unexpected keyword arguments: {sorted(unknown)}")
    base = options or DrawOptions()
    return DrawOptions(
        seed=overrides.get("seed", base.seed),
        ink_min=float(overrides.get("ink_min", base.ink_min)),
        scale=float(overrides.get("scale", base.scale)),
        criteria=overrides.get("criteria", base.criteria),
        size_plan=overrides.get("size_plan", base.size_plan),
        force=bool(overrides.get("force", base.force)),
    )


def draw(
    layout: Layout,
    n: int,
    *,
    options: DrawOptions | None = None,
    **overrides: Any,
) -> dict:
    """층화 무작위 표본을 추출해 sample/pages/에 저장하고 manifest를 기록한다."""
    opts = _resolve_draw_options(options, overrides)
    root = sample_root(layout)
    if manifest_path(layout).is_file() and not opts.force:
        raise SamplingError("이미 manifest.json 이 있습니다. 새로 뽑으려면 --force 를 지정하세요.")
    if opts.force:
        shutil.rmtree(root / "pages", ignore_errors=True)

    seed = opts.seed if opts.seed is not None else secrets.randbits(63)
    books = build_frame(layout)
    allocation = allocate(books, n)
    counter = iter(range(1, 10**6))
    pages: list[SamplePage] = []
    replaced: list[dict] = []
    for book in books:
        draw_request = _EligibleDrawRequest(
            book=book,
            order=enumerate(stratum_permutation(seed, book)),
            need=allocation[book.name],
            ink_min=opts.ink_min,
            make_sid=lambda: f"S{next(counter):04d}",
            phase=1,
            scale=opts.scale,
            log=replaced,
        )
        pages.extend(_eligible_draw(layout, draw_request))

    manifest = {
        "schema": 1,
        "created_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "method": "stratified random sampling (proportional allocation, per-book seeded permutation)",
        "seed": seed,
        "rng": "python random.Random (Mersenne Twister), stream key f'{seed}:{book}'",
        "population": sum(book.pages for book in books),
        "n": n,
        "eligibility": {"rule": "ink ratio (luminance<200, 4px grid) >= ink_min", "ink_min": opts.ink_min, "exclude_adp_r_code": False},
        "render_scale": opts.scale,
        "criteria": opts.criteria or dict(DEFAULT_CRITERIA),
        "size_plan": opts.size_plan or {},
        "books": [asdict(book) | {"allocated": allocation[book.name]} for book in books],
        "replaced": replaced,
        "phase2": {"screened": [], "quota": {}},
        "pages": [asdict(sample_page) for sample_page in pages],
    }
    save_manifest(layout, manifest)
    for sample_page in pages:
        init_labels(layout, sample_page)
    return manifest


def _commit_screened_phase2_page(
    layout: Layout,
    book: SampledPdfBook,
    page_num: int,
    rank: int,
    render_result: dict[str, Any],
    elements: list[str],
    state: dict[str, Any],
) -> None:
    tmp_page_dir = state["tmp_root"] / f"{book.name}_p{page_num:04d}"
    sample_page = SamplePage(
        sid=f"S{state['next_id']:04d}",
        book=book.name,
        page=page_num,
        phase=2,
        rank=rank,
        ink=round(float(render_result["ink"]), 5),
        width=int(render_result["width"]),
        height=int(render_result["height"]),
        screened_elements=elements,
    )
    state["next_id"] += 1
    dest_dir = page_dir(layout, sample_page)
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(tmp_page_dir), dest_dir)
    init_labels(layout, sample_page, draft_elements=elements)
    state["manifest"]["pages"].append(asdict(sample_page))
    state["taken"].add((book.name, page_num))
    for elem in elements:
        if state["need"].get(elem, 0) > 0:
            state["need"][elem] -= 1


def _screen_single_phase2_page(
    layout: Layout,
    book: SampledPdfBook,
    page_num: int,
    rank: int,
    classify: Callable[[Path], list[str]],
    state: dict[str, Any],
) -> dict[str, Any]:
    tmp_page_dir = state["tmp_root"] / f"{book.name}_p{page_num:04d}"
    render_result = next(render_pages(layout, [(layout.root / book.pdf, page_num, tmp_page_dir)], state["scale"]))
    record: dict[str, Any] = {"book": book.name, "page": page_num, "rank": rank, "elements": [], "kept": False}
    if render_result.get("ok") and float(render_result.get("ink", 0)) >= state["ink_min"]:
        elements = [elem for elem in classify(tmp_page_dir / "page.png") if elem in ELEMENTS]
        record["elements"] = elements
        if any(state["need"].get(elem, 0) > 0 for elem in elements):
            _commit_screened_phase2_page(layout, book, page_num, rank, render_result, elements, state)
            record["kept"] = True
    else:
        record["ineligible"] = render_result.get("error") or f"ink {float(render_result.get('ink', 0)):.4f}"
    shutil.rmtree(tmp_page_dir, ignore_errors=True)
    return record


def supplement(
    layout: Layout,
    quota: dict[str, int],
    classify: Callable[[Path], list[str]],
    *,
    max_screen: int = 500,
    on_progress: Callable[[str], None] | None = None,
) -> dict:
    """phase2 순열을 따라 페이지를 분류하며 할당량이 부족한 요소를 포함한 페이지를 추가한다."""
    manifest = load_manifest(layout)
    books = {
        entry["name"]: SampledPdfBook(**{key: entry[key] for key in ("name", "pdf", "pages", "sha256")})
        for entry in manifest["books"]
    }
    pages = manifest_pages(manifest)
    counts = {element: 0 for element in ELEMENTS}
    for sample_page in pages:
        for element in read_labels(layout, sample_page).get("elements", []):
            if element in counts:
                counts[element] += 1
    need = {element: max(0, target - counts.get(element, 0)) for element, target in quota.items()}
    state: dict[str, Any] = {
        "manifest": manifest,
        "taken": {(entry.book, entry.page) for entry in pages},
        "screened_before": {(e["book"], e["page"]) for e in manifest["phase2"]["screened"]},
        "need": need,
        "ink_min": manifest["eligibility"]["ink_min"],
        "scale": manifest.get("render_scale", 2.5),
        "next_id": max((int(entry.sid[1:]) for entry in pages), default=0) + 1,
        "tmp_root": sample_root(layout) / ".screen",
    }
    screened = 0
    for rank, (book_name, page_num) in enumerate(phase2_permutation(manifest["seed"], list(books.values()))):
        if not any(need.values()) or screened >= max_screen:
            break
        if (book_name, page_num) in state["taken"] or (book_name, page_num) in state["screened_before"]:
            continue
        record = _screen_single_phase2_page(layout, books[book_name], page_num, rank, classify, state)
        screened += 1
        manifest["phase2"]["screened"].append(record)
        if on_progress:
            remaining = ", ".join(f"{elem}:{cnt}" for elem, cnt in need.items() if cnt)
            on_progress(f"[{screened}] {book_name} p.{page_num} → {record['elements']} {'KEEP' if record['kept'] else ''} | 남은 할당: {remaining or '없음'}")
        if screened % 10 == 0:
            save_manifest(layout, manifest)

    manifest["phase2"]["quota"] = quota
    save_manifest(layout, manifest)
    shutil.rmtree(state["tmp_root"], ignore_errors=True)
    return {"screened": screened, "remaining": need}


def _resolve_round_options(options: RoundDrawOptions | None, overrides: dict[str, Any]) -> RoundDrawOptions:
    allowed = {"label", "sid_prefix", "seed", "exclude", "ink_min", "scale", "force"}
    unknown = set(overrides) - allowed
    if unknown:
        raise TypeError(f"round draw got unexpected keyword arguments: {sorted(unknown)}")
    base = options or RoundDrawOptions()
    return RoundDrawOptions(
        label=str(overrides.get("label", base.label)),
        sid_prefix=str(overrides.get("sid_prefix", base.sid_prefix)),
        seed=overrides.get("seed", base.seed),
        exclude=overrides.get("exclude", base.exclude),
        ink_min=float(overrides.get("ink_min", base.ink_min)),
        scale=float(overrides.get("scale", base.scale)),
        force=bool(overrides.get("force", base.force)),
    )


def draw_simple(
    layout: Layout,
    n: int,
    out_root: Path,
    *,
    options: RoundDrawOptions | None = None,
    **overrides: Any,
) -> dict:
    """전체 모집단에서 exclude를 뺀 나머지 중 n쪽을 단순 비복원 무작위 추출한다."""
    opts = _resolve_round_options(options, overrides)
    if (out_root / "manifest.json").is_file():
        raise SamplingError(f"{layout.rel(out_root)}/manifest.json 이 이미 있습니다.")
    exclude = opts.exclude or set()
    seed = opts.seed if opts.seed is not None else secrets.randbits(63)
    books = build_frame(layout)
    books_by_name = {book.name: book for book in books}
    population = [
        (book.name, page_num)
        for book in books
        for page_num in range(1, book.pages + 1)
        if (book.name, page_num) not in exclude
    ]
    ordered = random.Random(f"{seed}:{opts.label}").sample(population, len(population))
    pages, replaced = _render_simple_batches(layout, ordered, books_by_name, n, out_root, opts)
    manifest = {
        "schema": 1,
        "label": opts.label,
        "created_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "method": "simple random sampling without replacement",
        "seed": seed,
        "rng": f"random.Random(f'{{seed}}:{opts.label}').sample(population)",
        "population": len(population),
        "excluded": len(exclude),
        "n": n,
        "eligibility": {"rule": "ink ratio (luminance<200, 4px grid) >= ink_min", "ink_min": opts.ink_min, "exclude_adp_r_code": False},
        "render_scale": opts.scale,
        "books": [asdict(book) for book in books],
        "replaced": replaced,
        "pages": [asdict(entry) for entry in pages],
    }
    atomic_write_json(out_root / "manifest.json", manifest)
    return manifest


def _render_simple_batches(
    layout: Layout,
    ordered_pages: list[tuple[str, int]],
    books_by_name: dict[str, SampledPdfBook],
    target_n: int,
    out_root: Path,
    opts: RoundDrawOptions,
) -> tuple[list[SamplePage], list[dict]]:
    pages: list[SamplePage] = []
    replaced: list[dict] = []
    tmp_root = out_root / ".tmp"
    cursor = 0
    while len(pages) < target_n and cursor < len(ordered_pages):
        batch = ordered_pages[cursor : cursor + (target_n - len(pages))]
        start_idx = cursor
        cursor += len(batch)
        jobs = [(layout.root / books_by_name[b].pdf, p, tmp_root / f"{b}_p{p:04d}") for b, p in batch]
        for offset, ((book_name, page_num), result) in enumerate(zip(batch, render_pages(layout, jobs, opts.scale))):
            tmp_page_dir = tmp_root / f"{book_name}_p{page_num:04d}"
            ink = float(result.get("ink", 0.0))
            if result.get("ok") and ink >= opts.ink_min:
                entry = SamplePage(
                    sid=f"{opts.sid_prefix}{len(pages) + 1:03d}",
                    book=book_name,
                    page=page_num,
                    rank=start_idx + offset,
                    ink=round(ink, 5),
                    width=int(result["width"]),
                    height=int(result["height"]),
                )
                dest_dir = out_root / "pages" / entry.dirname
                dest_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(tmp_page_dir), dest_dir)
                _write_gold_pdf_text(book_name, str(result.get("text") or ""), dest_dir)
                pages.append(entry)
            else:
                replaced.append({"book": book_name, "page": page_num, "rank": start_idx + offset, "reason": result.get("error") or f"ink {ink:.4f}"})
                shutil.rmtree(tmp_page_dir, ignore_errors=True)
    shutil.rmtree(tmp_root, ignore_errors=True)
    return pages, replaced


def _round_num_from_label(label: str) -> int | None:
    match = re.fullmatch(r"round(\d+)", label)
    return int(match.group(1)) if match else None


def _iter_prior_round_manifests(layout: Layout, ignore_label: str, *, skip_round0: bool = False) -> Iterator[dict]:
    root = sample_root(layout)
    if not root.is_dir():
        return
    current_round = _round_num_from_label(ignore_label)
    for manifest_file in sorted(root.glob("round*/manifest.json")):
        round_name = manifest_file.parent.name
        if (skip_round0 and round_name == "round0") or (ignore_label and round_name == ignore_label):
            continue
        manifest_round = _round_num_from_label(round_name)
        if current_round is not None and manifest_round is not None and manifest_round >= current_round:
            continue
        try:
            data = json.loads(manifest_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise SamplingError(f"손상된 이전 라운드 매니페스트로 비복원 보장을 중단합니다: {manifest_file}: {exc}") from exc
        if not isinstance(data, dict):
            raise SamplingError(f"매니페스트 JSON 최상위가 객체가 아닙니다: {manifest_file}")
        yield data


def existing_round_pages(layout: Layout, ignore_label: str = "") -> set[tuple[str, int]]:
    """이전 라운드 manifest.json에 이미 뽑힌 모든 (book, page) 집합을 Fail-Closed로 수집한다."""
    taken: set[tuple[str, int]] = set()
    for data in _iter_prior_round_manifests(layout, ignore_label):
        for entry in data.get("pages", []):
            taken.add((entry["book"], int(entry["page"])))
        for entry in data.get("replaced", []):
            taken.add((entry["book"], int(entry["page"])))
    return taken


def existing_round_allocations(layout: Layout, ignore_label: str = "") -> dict[str, int]:
    """본 실험(round1..)에서 이미 추출된 도서별 누적 페이지 수를 Fail-Closed로 집계한다."""
    counts: dict[str, int] = {}
    for data in _iter_prior_round_manifests(layout, ignore_label, skip_round0=True):
        for entry in data.get("pages", []):
            book_name = entry["book"]
            counts[book_name] = counts.get(book_name, 0) + 1
    return counts


def _try_reuse_existing_round(layout: Layout, out_root: Path, n: int, opts: RoundDrawOptions) -> dict | None:
    manifest_file = out_root / "manifest.json"
    if not manifest_file.is_file() or opts.force:
        if opts.force and out_root.is_dir():
            shutil.rmtree(out_root, ignore_errors=True)
        return None
    if valid_json_file(manifest_file):
        existing = json.loads(manifest_file.read_text(encoding="utf-8"))
        if existing.get("n") != n or (opts.seed is not None and existing.get("seed") != opts.seed):
            raise SamplingError(
                f"{layout.rel(manifest_file)} 의 기존 설정(n={existing.get('n')}, seed={existing.get('seed')})이 "
                f"요청(n={n}, seed={opts.seed})과 다릅니다 (--force 로 재추출)."
            )
        pages_ok = len(existing.get("pages", [])) == n and all(
            valid_nonempty_file(out_root / "pages" / SamplePage(**entry).dirname / "page.png", min_bytes=128)
            and valid_nonempty_file(out_root / "pages" / SamplePage(**entry).dirname / "page.pdf", min_bytes=128)
            for entry in existing.get("pages", [])
        )
        if pages_ok:
            return existing
    shutil.rmtree(out_root, ignore_errors=True)
    return None


def _draw_stratified_book_pages(
    layout: Layout,
    book: SampledPdfBook,
    need: int,
    out_root: Path,
    opts: RoundDrawOptions,
    state: dict[str, Any],
) -> None:
    remaining_pages = [p for p in range(1, book.pages + 1) if (book.name, p) not in state["exclude"]]
    ordered = random.Random(f"{state['seed']}:{opts.label}:{book.name}").sample(remaining_pages, len(remaining_pages))
    tmp_root = out_root / ".tmp"
    cursor = 0
    chosen_book = 0
    while chosen_book < need and cursor < len(ordered):
        batch = ordered[cursor : cursor + (need - chosen_book)]
        start_idx = cursor
        cursor += len(batch)
        jobs = [(layout.root / book.pdf, p, tmp_root / f"{book.name}_p{p:04d}") for p in batch]
        for offset, (page_num, result) in enumerate(zip(batch, render_pages(layout, jobs, opts.scale))):
            tmp_page_dir = tmp_root / f"{book.name}_p{page_num:04d}"
            ink = float(result.get("ink", 0.0))
            if result.get("ok") and ink >= opts.ink_min:
                entry = SamplePage(
                    sid=f"{opts.sid_prefix}{state['seq']:03d}",
                    book=book.name,
                    page=page_num,
                    rank=start_idx + offset,
                    ink=round(ink, 5),
                    width=int(result["width"]),
                    height=int(result["height"]),
                )
                state["seq"] += 1
                chosen_book += 1
                dest_dir = out_root / "pages" / entry.dirname
                dest_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(tmp_page_dir), dest_dir)
                _write_gold_pdf_text(book.name, str(result.get("text") or ""), dest_dir)
                state["pages"].append(entry)
            else:
                state["replaced"].append({"book": book.name, "page": page_num, "rank": start_idx + offset, "reason": result.get("error") or f"ink {ink:.4f}"})
                shutil.rmtree(tmp_page_dir, ignore_errors=True)
    if chosen_book < need:
        shutil.rmtree(tmp_root, ignore_errors=True)
        raise SamplingError(f"{book.name}: 적격 페이지 부족 ({chosen_book}/{need})")


def draw_stratified_round(
    layout: Layout,
    n: int,
    out_root: Path,
    *,
    options: RoundDrawOptions | None = None,
    **overrides: Any,
) -> dict:
    """도서별 비례 배분(층화) + 이전 라운드 비복원으로 n쪽을 멱등 추출한다."""
    opts = _resolve_round_options(options, overrides)
    reused = _try_reuse_existing_round(layout, out_root, n, opts)
    if reused is not None:
        return reused

    exclude = set(opts.exclude) if opts.exclude is not None else existing_round_pages(layout, ignore_label=out_root.name)
    seed = opts.seed if opts.seed is not None else secrets.randbits(63)
    books = build_frame(layout)
    avail_pages = {book.name: sum(1 for p in range(1, book.pages + 1) if (book.name, p) not in exclude) for book in books}
    prev_allocated = {} if opts.label == "round0" else existing_round_allocations(layout, ignore_label=out_root.name)
    allocation = allocate(books, n, min_per_book=1 if n >= len(books) else 0, prev_allocated=prev_allocated, avail_pages=avail_pages)

    state: dict[str, Any] = {"exclude": exclude, "seed": seed, "seq": 1, "pages": [], "replaced": []}
    for book in books:
        need = allocation.get(book.name, 0)
        if need > 0:
            _draw_stratified_book_pages(layout, book, need, out_root, opts, state)
    shutil.rmtree(out_root / ".tmp", ignore_errors=True)

    manifest = {
        "schema": 2,
        "label": opts.label,
        "created_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "method": "stratified random sampling without replacement across rounds (proportional Hamilton allocation)",
        "seed": seed,
        "rng": f"random.Random(f'{{seed}}:{opts.label}:{{book}}').sample(remaining_pages)",
        "population": sum(book.pages for book in books),
        "remaining_population": sum(avail_pages.values()),
        "excluded": len(exclude),
        "n": len(state["pages"]),
        "eligibility": {"rule": "ink ratio (luminance<200, 4px grid) >= ink_min", "ink_min": opts.ink_min},
        "render_scale": opts.scale,
        "books": [asdict(book) | {"allocated": allocation.get(book.name, 0)} for book in books],
        "replaced": state["replaced"],
        "pages": [asdict(entry) for entry in state["pages"]],
    }
    atomic_write_json(out_root / "manifest.json", manifest)
    return manifest


def labels_path(layout: Layout, sample_page: SamplePage) -> Path:
    return page_dir(layout, sample_page) / "labels.json"


def init_labels(layout: Layout, sample_page: SamplePage, draft_elements: list[str] | None = None) -> None:
    path = labels_path(layout, sample_page)
    if path.is_file():
        return
    data = json.loads(json.dumps(LABEL_TEMPLATE))
    data["elements"] = draft_elements or []
    atomic_write_json(path, data)


def read_labels(layout: Layout, sample_page: SamplePage) -> dict:
    path = labels_path(layout, sample_page)
    if not path.is_file():
        return json.loads(json.dumps(LABEL_TEMPLATE))
    return json.loads(path.read_text(encoding="utf-8"))


def write_labels(layout: Layout, sample_page: SamplePage, data: dict) -> None:
    atomic_write_json(labels_path(layout, sample_page), data)


__all__ = [
    "ADP_R_CODE_RE",
    "DEFAULT_CRITERIA",
    "ELEMENTS",
    "ELEMENT_KO",
    "LABEL_TEMPLATE",
    "RENDER_SOURCE",
    "SAMPLE_DIR",
    "Book",
    "DrawOptions",
    "RoundDrawOptions",
    "SamplePage",
    "SampledPdfBook",
    "SamplingError",
    "_nfc",
    "_page_counts",
    "allocate",
    "build_frame",
    "count_pdf_pages",
    "draw",
    "draw_simple",
    "draw_stratified_round",
    "existing_round_allocations",
    "existing_round_pages",
    "init_labels",
    "is_adp_r_code_page",
    "labels_path",
    "load_manifest",
    "manifest_pages",
    "manifest_path",
    "page_dir",
    "phase2_permutation",
    "read_labels",
    "render_binary",
    "render_pages",
    "sample_root",
    "save_manifest",
    "stratum_permutation",
    "supplement",
    "write_labels",
]
