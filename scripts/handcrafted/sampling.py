"""무작위 표본 추출 엔진 (sample/ 디렉토리).

설계 원칙
    1. **무작위성**: 사람이 페이지를 고르지 않는다. 모든 페이지는 시드 기반 의사난수 순열로만 선택된다.
    2. **사전 등록**: 시드·표본 크기·적격성 규칙·합격 기준을 평가 전에 manifest.json 에 기록한다.
       (결과를 본 뒤 기준을 바꾸면 manifest 의 변경으로 드러난다.)
    3. **재현성**: 같은 시드 + 같은 PDF(SHA-256 기록) → 언제 다시 뽑아도 같은 페이지.
    4. **층화(stratified)**: 도서별 페이지 수에 비례 배분(최대 나머지 방식, 도서당 최소 1).
       도서마다 독립 난수열 Random(f"{seed}:{도서}") 을 써서 도서 추가가 다른 도서 표본을 바꾸지 않는다.
    5. **적격성 규칙(사전 등록)**: 잉크 비율 < ink_min 인 페이지(빈 면·워터마크만 있는 면)는 부적격으로 보고
       같은 순열의 다음 페이지로 대체한다. 대체 내역은 manifest 에 모두 남는다.
    6. **2단계 보충 표본(선택)**: 그림·표·차트·그래프 등 희소 요소의 요소별 검정력을 위해
       전체 모집단의 무작위 순열 Random(f"{seed}:phase2") 을 차례로 스크리닝(VLM 분류)하여
       할당량이 부족한 요소를 포함한 페이지만 추가한다. 1단계(전체 추정)와 2단계(요소별 추정)는 분리 집계한다.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import random
import re
import secrets
import shutil
import subprocess
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path

from handcrafted.atomic import atomic_write_json, atomic_write_text, valid_json_file, valid_nonempty_file
from handcrafted.ingest import clean_ocr_text
from handcrafted.paths import Layout


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


SAMPLE_DIR = "sample"
RENDER_SOURCE = "sample_render.swift"
ELEMENTS = ("text", "code", "formula", "table", "figure", "graphic", "chart", "graph")

# ADP 도서 내 비파이썬(R 언어) 코드/콘솔 출력 페이지 판별 정규식 (사전 등록 적격성 제외 규칙)
ADP_R_CODE_RE = re.compile(
    r"(?:"
    r"<-|〈-|"
    r"(?:^|\n)\s*>\s*[A-Za-z_.][A-Za-z0-9_.]*\s*(?:<-|\(|=)|"
    r"\b(?:library|install\.packages|as\.data\.frame|data\.frame|rbind|cbind|lapply|sapply|tapply|ddply|"
    r"sqldf|dcast|ctree|rpart|randomForest|princomp|prcomp|hclust|auto\.arima|ggplot|qplot|ifelse|"
    r"rnorm|pnorm|qnorm|dnorm|t\.test|chisq\.test|cor\.test|shapiro\.test|wilcox\.test|var\.test|prop\.test)\s*\(|"
    r"Signif\.\s*codes|Multiple\s+R-squared|Adjusted\s+R-squared|Pr\(>\||"
    r"\b[A-Za-z0-9_.]+\s*<-\s*|\bc\s*\(\s*[\"'0-9]"
    r")"
)


def is_adp_r_code_page(book_name: str, text: str) -> bool:
    """ADP 도서 페이지에 R 언어 전용 코드(<- 대입, R 콘솔 프롬프트, R 전용 패키지/출력)가 포함되어 있는지 판별한다."""
    if "adp" not in book_name.lower() or not text.strip():
        return False
    return bool(ADP_R_CODE_RE.search(text))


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

# 사전 등록 합격 기준 (draw 시점에 manifest 에 고정)
DEFAULT_CRITERIA = {
    "text_cer_max": 0.02,
    "code_cer_max": 0.02,
    "code_must_parse": True,
    "table_cell_f1_min": 0.95,
    "formula_sim_min": 0.95,
    "facts_recall_min": 0.90,
}


class SamplingError(RuntimeError):
    pass


@dataclass
class Book:
    name: str
    pdf: str  # 프로젝트 루트 기준 상대 경로
    pages: int
    sha256: str = ""


@dataclass
class SamplePage:
    sid: str
    book: str
    page: int
    phase: int = 1
    rank: int = 0  # 순열에서의 위치 (0-based) — 무작위성 감사용
    ink: float = 0.0
    width: int = 0
    height: int = 0
    screened_elements: list[str] = field(default_factory=list)

    @property
    def dirname(self) -> str:
        return f"{self.sid}_{self.book}_p{self.page:04d}"


# ---------------------------------------------------------------------------
# 모집단(표본틀)
# ---------------------------------------------------------------------------


def sample_root(layout: Layout) -> Path:
    return layout.root / SAMPLE_DIR


def _sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _page_counts(pdfs: list[Path]) -> dict[str, int]:
    """PDFKit 으로 페이지 수를 센다 (스캔본도 정확)."""
    script = (
        "import PDFKit\nimport Foundation\n"
        "for p in CommandLine.arguments.dropFirst() {\n"
        "  let n = PDFDocument(url: URL(fileURLWithPath: p))?.pageCount ?? 0\n"
        '  print("\\(n)\\t\\(p)")\n}\n'
    )
    proc = subprocess.run(["swift", "-e", script, *map(str, pdfs)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise SamplingError(f"페이지 수 계산 실패:\n{proc.stderr.strip()}")
    counts: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        count_str, _, pdf_path_str = line.partition("\t")
        counts[pdf_path_str] = int(count_str)
    return counts


def build_frame(layout: Layout, *, with_hash: bool = True) -> list[Book]:
    """contents/ 의 모든 PDF 를 표본틀로 만든다 (도서명 = PDF 파일명 stem)."""
    pdfs = sorted(layout.contents.rglob("*.pdf"))
    pdfs = [
        pdf_path
        for pdf_path in pdfs
        if f"/{SAMPLE_DIR}/" not in pdf_path.as_posix() and "/.ocr/" not in pdf_path.as_posix()
    ]
    if not pdfs:
        raise SamplingError("contents/ 에 PDF 가 없습니다.")
    counts = _page_counts(pdfs)
    books: list[Book] = []
    for pdf_path in pdfs:
        page_count = counts.get(str(pdf_path), 0)
        if page_count <= 0:
            continue
        file_hash = _sha256(pdf_path) if with_hash else ""
        books.append(Book(name=pdf_path.stem, pdf=layout.rel(pdf_path), pages=page_count, sha256=file_hash))
    return books


def allocate(
    books: list[Book],
    n: int,
    min_per_book: int = 1,
    *,
    prev_allocated: dict[str, int] | None = None,
    avail_pages: dict[str, int] | None = None,
) -> dict[str, int]:
    """비례 배분 + 최대 나머지(Hamilton) 방식. 각 도서 최소 min_per_book.

    prev_allocated 가 주어지면 이전 라운드 누적 배분량을 보정하여
    누적 표본(sum(prev_allocated) + n)이 원본 도서 페이지 수(book.pages)에 정확히 비례하도록 배분한다.
    """
    total_pages = sum(book.pages for book in books)
    capacity = {
        book.name: avail_pages[book.name] if avail_pages and book.name in avail_pages else book.pages for book in books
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
    books_by_remainder = sorted(
        books,
        key=lambda book: (quotas[book.name] - allocated[book.name], book.pages),
        reverse=True,
    )
    idx = 0
    while sum(allocated.values()) < n:
        book = books_by_remainder[idx % len(books_by_remainder)]
        if allocated[book.name] < capacity[book.name]:
            allocated[book.name] += 1
        idx += 1
    while sum(allocated.values()) > n:  # min_per_book 때문에 초과하면 목표 대비 초과분이 큰 도서부터 회수
        candidates = [book for book in books if allocated[book.name] > min(min_per_book, capacity[book.name])] or [
            book for book in books if allocated[book.name] > 0
        ]
        over_allocated_book = max(
            candidates,
            key=lambda book: (allocated[book.name] - quotas[book.name], book.pages),
        )
        allocated[over_allocated_book.name] -= 1
    return allocated


def stratum_permutation(seed: int, book: Book) -> list[int]:
    rng = random.Random(f"{seed}:{book.name}")
    return rng.sample(range(1, book.pages + 1), book.pages)


def phase2_permutation(seed: int, books: list[Book]) -> list[tuple[str, int]]:
    population = [(book.name, page_num) for book in books for page_num in range(1, book.pages + 1)]
    rng = random.Random(f"{seed}:phase2")
    rng.shuffle(population)
    return population


# ---------------------------------------------------------------------------
# 렌더링
# ---------------------------------------------------------------------------


def render_binary(layout: Layout) -> Path:
    source = layout.scripts / RENDER_SOURCE
    binary = layout.scripts / ".build" / "sample_render"
    if binary.is_file() and binary.stat().st_mtime >= source.stat().st_mtime:
        return binary
    swiftc = shutil.which("swiftc")
    if not swiftc:
        raise SamplingError("swiftc 를 찾을 수 없습니다 (Xcode Command Line Tools 필요).")
    binary.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([swiftc, "-O", str(source), "-o", str(binary)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise SamplingError(f"{RENDER_SOURCE} 빌드 실패:\n{proc.stderr.strip()}")
    return binary


def render_pages(layout: Layout, jobs: list[tuple[Path, int, Path]], scale: float = 2.5) -> Iterator[dict]:
    """(pdf, page, out_dir) 목록을 한 프로세스에서 일괄 렌더링하고 결과 JSON 을 순서대로 돌려준다."""
    if not jobs:
        return
    binary = render_binary(layout)
    payload = "".join(f"{pdf_path}\t{page_num}\t{out_dir}\n" for pdf_path, page_num, out_dir in jobs)
    proc = subprocess.run([str(binary), "--scale", str(scale)], input=payload, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SamplingError(f"렌더링 실패:\n{proc.stderr.strip()}")
    for line in proc.stdout.splitlines():
        if line.strip():
            yield json.loads(line)


# ---------------------------------------------------------------------------
# manifest
# ---------------------------------------------------------------------------


def manifest_path(layout: Layout) -> Path:
    return sample_root(layout) / "manifest.json"


def load_manifest(layout: Layout) -> dict:
    path = manifest_path(layout)
    if not path.is_file():
        raise SamplingError(f"{layout.rel(path)} 가 없습니다. 표본 매니페스트를 먼저 생성하세요(구형 scripts/sample.py 는 .legacy 로 비활성화됨).")
    return json.loads(path.read_text(encoding="utf-8"))


def save_manifest(layout: Layout, manifest: dict) -> Path:
    path = manifest_path(layout)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def manifest_pages(manifest: dict) -> list[SamplePage]:
    return [SamplePage(**page_entry) for page_entry in manifest.get("pages", [])]


def page_dir(layout: Layout, sp: SamplePage) -> Path:
    return sample_root(layout) / "pages" / sp.dirname


def _write_gold_pdf_text(book_name: str, pdf_text: str, target_dir: Path) -> None:
    if "ADP-필기" in _nfc(book_name):
        return
    cleaned_pdf = clean_ocr_text(pdf_text)
    if cleaned_pdf:
        atomic_write_text(target_dir / "gold_pdf_text.txt", cleaned_pdf + "\n")


# ---------------------------------------------------------------------------
# 1단계: 층화 무작위 추출
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _EligibleDrawRequest:
    """도서별 순열 순서대로 적격 페이지를 추출할 때 전달하는 요청 매개변수 묶음."""

    book: Book
    order: Iterable[tuple[int, int]]
    need: int
    ink_min: float
    make_sid: Callable[[], str]
    phase: int
    scale: float
    log: list[dict]


def _eligible_draw(
    layout: Layout,
    request: _EligibleDrawRequest,
) -> list[SamplePage]:
    """순열 순서대로 적격 페이지를 need 개 찾을 때까지 렌더링한다 (부적격 → 다음 순번으로 대체)."""
    chosen: list[SamplePage] = []
    ordered_pages = list(request.order)
    cursor = 0
    pdf_path = layout.root / request.book.pdf
    while len(chosen) < request.need and cursor < len(ordered_pages):
        batch = ordered_pages[cursor : cursor + (request.need - len(chosen))]
        cursor += len(batch)
        pending_pages = [
            SamplePage(sid=request.make_sid(), book=request.book.name, page=page_num, phase=request.phase, rank=rank)
            for rank, page_num in batch
        ]
        jobs = [(pdf_path, sample_page.page, page_dir(layout, sample_page)) for sample_page in pending_pages]
        for sample_page, render_result in zip(pending_pages, render_pages(layout, jobs, request.scale), strict=True):
            is_ok = bool(render_result.get("ok"))
            ink = float(render_result.get("ink", 0.0))
            pdf_text = str(render_result.get("text") or "")
            target_dir = page_dir(layout, sample_page)
            if is_ok and ink >= request.ink_min:
                sample_page.ink = round(ink, 5)
                sample_page.width = int(render_result["width"])
                sample_page.height = int(render_result["height"])
                _write_gold_pdf_text(request.book.name, pdf_text, target_dir)
                chosen.append(sample_page)
            else:
                reason = render_result.get("error") or f"ink {ink:.4f} < {request.ink_min}"
                request.log.append(
                    {"book": request.book.name, "page": sample_page.page, "rank": sample_page.rank, "reason": reason}
                )
                shutil.rmtree(target_dir, ignore_errors=True)
    if len(chosen) < request.need:
        raise SamplingError(f"{request.book.name}: 적격 페이지가 부족합니다 ({len(chosen)}/{request.need}).")
    return chosen


def draw(
    layout: Layout,
    n: int,
    *,
    seed: int | None = None,
    ink_min: float = 0.005,
    scale: float = 2.5,
    criteria: dict | None = None,
    size_plan: dict | None = None,
    force: bool = False,
) -> dict:
    """층화 무작위 표본을 뽑아 sample/pages/ 에 추출하고 manifest 를 기록한다."""
    root = sample_root(layout)
    if manifest_path(layout).is_file() and not force:
        raise SamplingError(
            "이미 manifest.json 이 있습니다. 같은 표본을 유지하려면 그대로 쓰고, "
            "새로 뽑으려면 --force (기존 pages/ 삭제) 를 지정하세요."
        )
    if force:
        shutil.rmtree(root / "pages", ignore_errors=True)

    seed = seed if seed is not None else secrets.randbits(63)
    books = build_frame(layout)
    allocation = allocate(books, n)
    counter = iter(range(1, 10**6))

    def make_sid() -> str:
        return f"S{next(counter):04d}"

    pages: list[SamplePage] = []
    replaced: list[dict] = []
    for book in books:
        permutation = stratum_permutation(seed, book)
        draw_request = _EligibleDrawRequest(
            book=book,
            order=enumerate(permutation),
            need=allocation[book.name],
            ink_min=ink_min,
            make_sid=make_sid,
            phase=1,
            scale=scale,
            log=replaced,
        )
        pages += _eligible_draw(layout, draw_request)

    manifest = {
        "schema": 1,
        "created_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "method": "stratified random sampling (proportional allocation, per-book seeded permutation)",
        "seed": seed,
        "rng": "python random.Random (Mersenne Twister), stream key f'{seed}:{book}'",
        "population": sum(book.pages for book in books),
        "n": n,
        "eligibility": {
            "rule": "ink ratio (luminance<200, 4px grid) >= ink_min",
            "ink_min": ink_min,
            "exclude_adp_r_code": False,
        },
        "render_scale": scale,
        "criteria": criteria or dict(DEFAULT_CRITERIA),
        "size_plan": size_plan or {},
        "books": [asdict(book) | {"allocated": allocation[book.name]} for book in books],
        "replaced": replaced,
        "phase2": {"screened": [], "quota": {}},
        "pages": [asdict(sample_page) for sample_page in pages],
    }
    save_manifest(layout, manifest)
    for sample_page in pages:
        init_labels(layout, sample_page)
    return manifest


# ---------------------------------------------------------------------------
# 2단계: 희소 요소 보충 표본
# ---------------------------------------------------------------------------


def supplement(
    layout: Layout,
    quota: dict[str, int],
    classify: Callable[[Path], list[str]],
    *,
    max_screen: int = 500,
    on_progress: Callable[[str], None] | None = None,
) -> dict:
    """phase2 순열을 따라 페이지를 분류하며 할당량이 부족한 요소를 포함한 페이지를 추가한다.

    현재 요소별 개수는 labels.json(사람 검증 또는 VLM 초안)의 elements 로 센다.
    """
    manifest = load_manifest(layout)
    books = {
        book_entry["name"]: Book(**{key: book_entry[key] for key in ("name", "pdf", "pages", "sha256")})
        for book_entry in manifest["books"]
    }
    pages = manifest_pages(manifest)
    taken = {(sample_page.book, sample_page.page) for sample_page in pages}
    screened_before = {
        (screened_entry["book"], screened_entry["page"]) for screened_entry in manifest["phase2"]["screened"]
    }

    counts = {element: 0 for element in ELEMENTS}
    for sample_page in pages:
        for element in read_labels(layout, sample_page).get("elements", []):
            if element in counts:
                counts[element] += 1
    need = {element: max(0, target_quota - counts.get(element, 0)) for element, target_quota in quota.items()}

    seed = manifest["seed"]
    ink_min = manifest["eligibility"]["ink_min"]
    scale = manifest.get("render_scale", 2.5)
    next_id = max((int(sample_page.sid[1:]) for sample_page in pages), default=0) + 1
    screened = 0
    tmp_root = sample_root(layout) / ".screen"

    for rank, (book_name, page_num) in enumerate(phase2_permutation(seed, list(books.values()))):
        if not any(need.values()) or screened >= max_screen:
            break
        if (book_name, page_num) in taken or (book_name, page_num) in screened_before:
            continue
        book = books[book_name]
        tmp_page_dir = tmp_root / f"{book_name}_p{page_num:04d}"
        render_result = next(render_pages(layout, [(layout.root / book.pdf, page_num, tmp_page_dir)], scale))
        screened += 1
        record = {"book": book_name, "page": page_num, "rank": rank, "elements": [], "kept": False}
        if render_result.get("ok") and float(render_result.get("ink", 0)) >= ink_min:
            elements = [element for element in classify(tmp_page_dir / "page.png") if element in ELEMENTS]
            record["elements"] = elements
            useful = [element for element in elements if need.get(element, 0) > 0]
            if useful:
                sample_page = SamplePage(
                    sid=f"S{next_id:04d}",
                    book=book_name,
                    page=page_num,
                    phase=2,
                    rank=rank,
                    ink=round(float(render_result["ink"]), 5),
                    width=int(render_result["width"]),
                    height=int(render_result["height"]),
                    screened_elements=elements,
                )
                next_id += 1
                dest_dir = page_dir(layout, sample_page)
                dest_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(tmp_page_dir), dest_dir)
                init_labels(layout, sample_page, draft_elements=elements)
                manifest["pages"].append(asdict(sample_page))
                taken.add((book_name, page_num))
                record["kept"] = True
                for element in elements:
                    if element in need and need[element] > 0:
                        need[element] -= 1
        else:
            record["ineligible"] = render_result.get("error") or f"ink {float(render_result.get('ink', 0)):.4f}"
        shutil.rmtree(tmp_page_dir, ignore_errors=True)
        manifest["phase2"]["screened"].append(record)
        if on_progress:
            remaining = ", ".join(
                f"{element}:{remaining_count}" for element, remaining_count in need.items() if remaining_count
            )
            on_progress(
                f"[{screened}] {book_name} p.{page_num} → {record['elements']} {'KEEP' if record['kept'] else ''} | 남은 할당: {remaining or '없음'}"
            )
        if screened % 10 == 0:
            save_manifest(layout, manifest)

    manifest["phase2"]["quota"] = quota
    save_manifest(layout, manifest)
    shutil.rmtree(tmp_root, ignore_errors=True)
    return {"screened": screened, "remaining": need}


# ---------------------------------------------------------------------------
# 단순 무작위 추출 (라운드용, 비복원)
# ---------------------------------------------------------------------------


def draw_simple(
    layout: Layout,
    n: int,
    out_root: Path,
    *,
    label: str,
    sid_prefix: str,
    seed: int | None = None,
    exclude: set[tuple[str, int]] | None = None,
    ink_min: float = 0.005,
    scale: float = 2.5,
) -> dict:
    """전체 모집단에서 exclude 를 뺀 나머지 중 n 쪽을 단순 무작위(비복원)로 뽑는다.

    순열 = Random(f"{seed}:{label}") 로 섞은 모집단. 앞에서부터 적격 페이지를 채택하고
    부적격(잉크 < ink_min)은 다음 순번으로 대체한다. 결과는 out_root/manifest.json 에 기록.
    """
    if (out_root / "manifest.json").is_file():
        raise SamplingError(f"{layout.rel(out_root)}/manifest.json 이 이미 있습니다.")
    exclude = exclude or set()
    seed = seed if seed is not None else secrets.randbits(63)
    books = build_frame(layout)
    books_by_name = {book.name: book for book in books}
    population = [
        (book.name, page_num)
        for book in books
        for page_num in range(1, book.pages + 1)
        if (book.name, page_num) not in exclude
    ]
    ordered_pages = random.Random(f"{seed}:{label}").sample(population, len(population))

    pages: list[SamplePage] = []
    replaced: list[dict] = []
    tmp_root = out_root / ".tmp"
    cursor = 0
    while len(pages) < n and cursor < len(ordered_pages):
        batch = ordered_pages[cursor : cursor + (n - len(pages))]
        start_idx = cursor
        cursor += len(batch)
        jobs = [
            (layout.root / books_by_name[book_name].pdf, page_num, tmp_root / f"{book_name}_p{page_num:04d}")
            for book_name, page_num in batch
        ]
        for offset, ((book_name, page_num), render_result) in enumerate(
            zip(batch, render_pages(layout, jobs, scale), strict=True)
        ):
            tmp_page_dir = tmp_root / f"{book_name}_p{page_num:04d}"
            ink = float(render_result.get("ink", 0.0))
            pdf_text = str(render_result.get("text") or "")
            if render_result.get("ok") and ink >= ink_min:
                sample_page = SamplePage(
                    sid=f"{sid_prefix}{len(pages) + 1:03d}",
                    book=book_name,
                    page=page_num,
                    rank=start_idx + offset,
                    ink=round(ink, 5),
                    width=int(render_result["width"]),
                    height=int(render_result["height"]),
                )
                dest_dir = out_root / "pages" / sample_page.dirname
                dest_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(tmp_page_dir), dest_dir)
                _write_gold_pdf_text(book_name, pdf_text, dest_dir)
                pages.append(sample_page)
            else:
                reason = render_result.get("error") or f"ink {ink:.4f}"
                replaced.append({"book": book_name, "page": page_num, "rank": start_idx + offset, "reason": reason})
                shutil.rmtree(tmp_page_dir, ignore_errors=True)
    shutil.rmtree(tmp_root, ignore_errors=True)

    manifest = {
        "schema": 1,
        "label": label,
        "created_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "method": "simple random sampling without replacement",
        "seed": seed,
        "rng": f"random.Random(f'{{seed}}:{label}').sample(population)",
        "population": len(population),
        "excluded": len(exclude),
        "n": n,
        "eligibility": {
            "rule": "ink ratio (luminance<200, 4px grid) >= ink_min",
            "ink_min": ink_min,
            "exclude_adp_r_code": False,
        },
        "render_scale": scale,
        "books": [asdict(book) for book in books],
        "replaced": replaced,
        "pages": [asdict(sample_page) for sample_page in pages],
    }
    atomic_write_json(out_root / "manifest.json", manifest)
    return manifest


def _round_num_from_label(label: str) -> int | None:
    match = re.fullmatch(r"round(\d+)", label)
    return int(match.group(1)) if match else None


def existing_round_pages(layout: Layout, ignore_label: str = "") -> set[tuple[str, int]]:
    """sample/round*/manifest.json 에 이미 뽑힌 모든 (book, page) 집합을 반환한다 (비복원 보장용)."""
    root = sample_root(layout)
    taken: set[tuple[str, int]] = set()
    if not root.is_dir():
        return taken
    current_round = _round_num_from_label(ignore_label)
    for manifest_file in sorted(root.glob("round*/manifest.json")):
        round_dir_name = manifest_file.parent.name
        if ignore_label and round_dir_name == ignore_label:
            continue
        manifest_round = _round_num_from_label(round_dir_name)
        if current_round is not None and manifest_round is not None and manifest_round >= current_round:
            continue
        try:
            data = json.loads(manifest_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        for page_entry in data.get("pages", []):
            taken.add((page_entry["book"], int(page_entry["page"])))
        for replaced_entry in data.get("replaced", []):
            taken.add((replaced_entry["book"], int(replaced_entry["page"])))
    return taken


def existing_round_allocations(layout: Layout, ignore_label: str = "") -> dict[str, int]:
    """본 실험(round1..30)에서 이미 추출된 도서별 누적 페이지 수를 반환한다 (round0 파일럿은 제외)."""
    root = sample_root(layout)
    counts: dict[str, int] = {}
    if not root.is_dir():
        return counts
    current_round = _round_num_from_label(ignore_label)
    for manifest_file in sorted(root.glob("round*/manifest.json")):
        round_dir_name = manifest_file.parent.name
        if round_dir_name == "round0" or (ignore_label and round_dir_name == ignore_label):
            continue
        manifest_round = _round_num_from_label(round_dir_name)
        if current_round is not None and manifest_round is not None and manifest_round >= current_round:
            continue
        try:
            data = json.loads(manifest_file.read_text(encoding="utf-8"))
        except Exception:
            continue
        for page_entry in data.get("pages", []):
            book_name = page_entry["book"]
            counts[book_name] = counts.get(book_name, 0) + 1
    return counts


def draw_stratified_round(
    layout: Layout,
    n: int,
    out_root: Path,
    *,
    label: str,
    sid_prefix: str,
    seed: int | None = None,
    exclude: set[tuple[str, int]] | None = None,
    ink_min: float = 0.005,
    scale: float = 2.5,
    force: bool = False,
) -> dict:
    """13권 도서별 비례 배분(층화) + 이전 라운드 비복원으로 n 쪽을 추출한다 (멱등성 보장)."""
    manifest_file = out_root / "manifest.json"
    if manifest_file.is_file() and not force:
        if valid_json_file(manifest_file):
            existing = json.loads(manifest_file.read_text(encoding="utf-8"))
            if existing.get("n") != n or (seed is not None and existing.get("seed") != seed):
                raise SamplingError(
                    f"{layout.rel(manifest_file)} 의 기존 설정(n={existing.get('n')}, seed={existing.get('seed')})이 "
                    f"요청(n={n}, seed={seed})과 다릅니다 (--force 로 재추출)."
                )
            pages_ok = len(existing.get("pages", [])) == n and all(
                valid_nonempty_file(out_root / "pages" / SamplePage(**page_entry).dirname / "page.png", min_bytes=128)
                and valid_nonempty_file(
                    out_root / "pages" / SamplePage(**page_entry).dirname / "page.pdf", min_bytes=128
                )
                for page_entry in existing.get("pages", [])
            )
            if pages_ok:
                return existing
        # 손상되었거나 이전 실행이 중단되어 페이지 파일이 누락된 경우 초기화 후 재추출
        shutil.rmtree(out_root, ignore_errors=True)
    elif force and out_root.is_dir():
        shutil.rmtree(out_root, ignore_errors=True)

    exclude = set(exclude) if exclude is not None else existing_round_pages(layout, ignore_label=out_root.name)
    seed = seed if seed is not None else secrets.randbits(63)
    books = build_frame(layout)
    avail_pages = {
        book.name: sum(1 for page_num in range(1, book.pages + 1) if (book.name, page_num) not in exclude)
        for book in books
    }
    prev_allocated = {} if label == "round0" else existing_round_allocations(layout, ignore_label=out_root.name)
    allocation = allocate(
        books,
        n,
        min_per_book=1 if n >= len(books) else 0,
        prev_allocated=prev_allocated,
        avail_pages=avail_pages,
    )

    pages: list[SamplePage] = []
    replaced: list[dict] = []
    tmp_root = out_root / ".tmp"
    seq = 1

    for book in books:
        need = allocation.get(book.name, 0)
        if need <= 0:
            continue
        remaining_pages = [page_num for page_num in range(1, book.pages + 1) if (book.name, page_num) not in exclude]
        ordered_pages = random.Random(f"{seed}:{label}:{book.name}").sample(remaining_pages, len(remaining_pages))
        cursor = 0
        chosen_book = 0
        while chosen_book < need and cursor < len(ordered_pages):
            batch = ordered_pages[cursor : cursor + (need - chosen_book)]
            start_idx = cursor
            cursor += len(batch)
            jobs = [(layout.root / book.pdf, page_num, tmp_root / f"{book.name}_p{page_num:04d}") for page_num in batch]
            for offset, (page_num, render_result) in enumerate(
                zip(batch, render_pages(layout, jobs, scale), strict=True)
            ):
                tmp_page_dir = tmp_root / f"{book.name}_p{page_num:04d}"
                ink = float(render_result.get("ink", 0.0))
                pdf_text = str(render_result.get("text") or "")
                if render_result.get("ok") and ink >= ink_min:
                    sample_page = SamplePage(
                        sid=f"{sid_prefix}{seq:03d}",
                        book=book.name,
                        page=page_num,
                        rank=start_idx + offset,
                        ink=round(ink, 5),
                        width=int(render_result["width"]),
                        height=int(render_result["height"]),
                    )
                    seq += 1
                    chosen_book += 1
                    dest_dir = out_root / "pages" / sample_page.dirname
                    dest_dir.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(tmp_page_dir), dest_dir)
                    _write_gold_pdf_text(book.name, pdf_text, dest_dir)
                    pages.append(sample_page)
                else:
                    reason = render_result.get("error") or f"ink {ink:.4f}"
                    replaced.append(
                        {
                            "book": book.name,
                            "page": page_num,
                            "rank": start_idx + offset,
                            "reason": reason,
                        }
                    )
                    shutil.rmtree(tmp_page_dir, ignore_errors=True)
        if chosen_book < need:
            shutil.rmtree(tmp_root, ignore_errors=True)
            raise SamplingError(f"{book.name}: 적격 페이지 부족 ({chosen_book}/{need})")

    shutil.rmtree(tmp_root, ignore_errors=True)
    manifest = {
        "schema": 2,
        "label": label,
        "created_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "method": "stratified random sampling without replacement across rounds (proportional Hamilton allocation)",
        "seed": seed,
        "rng": f"random.Random(f'{{seed}}:{label}:{{book}}').sample(remaining_pages)",
        "population": sum(book.pages for book in books),
        "remaining_population": sum(avail_pages.values()),
        "excluded": len(exclude),
        "n": len(pages),
        "eligibility": {
            "rule": "ink ratio (luminance<200, 4px grid) >= ink_min",
            "ink_min": ink_min,
        },
        "render_scale": scale,
        "books": [asdict(book) | {"allocated": allocation.get(book.name, 0)} for book in books],
        "replaced": replaced,
        "pages": [asdict(sample_page) for sample_page in pages],
    }
    atomic_write_json(out_root / "manifest.json", manifest)
    return manifest


# ---------------------------------------------------------------------------
# 라벨 (사람 검증 GT 메타데이터)
# ---------------------------------------------------------------------------

LABEL_TEMPLATE = {
    "verified": False,
    "verified_by": "",
    "gt_source": "",
    "elements": [],
    "facts": {"figure": [], "graphic": [], "chart": [], "graph": []},
    "notes": "",
}


def labels_path(layout: Layout, sp: SamplePage) -> Path:
    return page_dir(layout, sp) / "labels.json"


def init_labels(layout: Layout, sp: SamplePage, draft_elements: list[str] | None = None) -> None:
    path = labels_path(layout, sp)
    if path.is_file():
        return
    data = json.loads(json.dumps(LABEL_TEMPLATE))
    data["elements"] = draft_elements or []
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_labels(layout: Layout, sp: SamplePage) -> dict:
    path = labels_path(layout, sp)
    if not path.is_file():
        return json.loads(json.dumps(LABEL_TEMPLATE))
    return json.loads(path.read_text(encoding="utf-8"))


def write_labels(layout: Layout, sp: SamplePage, data: dict) -> None:
    labels_path(layout, sp).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
