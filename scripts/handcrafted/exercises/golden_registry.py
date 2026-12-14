# ---
# title: handcrafted.exercises.golden_registry
# description: Gate 5 검증 정답지 상태 머신(PENDING_REVIEW/VERIFIED/OUTDATED), 변조 감지 및 리뷰 시트 생성기
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-15'
# updated_date: '2026-12-15'
# ---
# [왜] Gate 4 변이 테스트 통과 항목이 사람 최종 승인(Gate 5) 없이 무인으로 외부 환류 계층에 흘러가는 것을
#   차단하고, 승인 이후 코드·테스트가 1줄이라도 변경되면 SHA-256 해시 불일치로 자동 OUTDATED 강등한다.
#   참고: 마틴 파울러 『리팩터링 2판』, 톰 롱 『굳코드 배드코드』 §4(Fail-Fast),
#   doctree snippet_registry.py 상태 모델 (PENDING_REVIEW / VERIFIED / OUTDATED).
# [동작] 도서별 활성 항목에 Gate 4 변이 테스트를 병렬 실행해 golden_registry.json에 원자 기록하고,
#   변조 감지(sync_registry_drift), 사람 승인(approve_golden_entries), 마크다운 리뷰 시트를 제공한다.
# [확인] scripts/tests/test_golden_producer.py 상태 전이·변조 감지·승인 거부 테스트 및 arch-fitness 통과.
# [한계] 변이 실측에는 공용 mut-audit.py와 로컬 pytest 가상환경이 필요하다.

"""Gate 5 검증 정답지 레지스트리 상태 머신 및 변조 감지 엔진."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from handcrafted.atomic import atomic_write_json
from handcrafted.exercises.mutation_gate import verify_candidate_mutation
from handcrafted.loader import parse_items_txt
from handcrafted.paths import Layout

REGISTRY_FILENAME = "golden_registry.json"
STATUS_PENDING = "PENDING_REVIEW"
STATUS_VERIFIED = "VERIFIED"
STATUS_OUTDATED = "OUTDATED"
DEFAULT_MIN_MUTATION_SCORE = 80.0


def _to_str_tuple(raw_values: Any) -> tuple[str, ...]:
    return tuple(str(entry) for entry in raw_values) if isinstance(raw_values, list) else ()


@dataclass(frozen=True)
class GoldenRegistryEntry:
    """단일 정답지 항목의 변이 실측·해시 잠금·사람 승인 레코드."""

    entry_id: str
    track: str
    source_file: str
    title: str
    section_title: str
    page: str
    code_sha256: str
    mutation_score: float
    killed_mutants: int
    total_mutants: int
    surviving_summary: tuple[str, ...]
    status: str = STATUS_PENDING
    reviewer: str = ""
    verified_at: str = ""
    tags: tuple[str, ...] = ()
    citations: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "track": self.track,
            "source_file": self.source_file,
            "title": self.title,
            "section_title": self.section_title,
            "page": self.page,
            "code_sha256": self.code_sha256,
            "mutation_score": self.mutation_score,
            "killed_mutants": self.killed_mutants,
            "total_mutants": self.total_mutants,
            "surviving_summary": list(self.surviving_summary),
            "status": self.status,
            "reviewer": self.reviewer,
            "verified_at": self.verified_at,
            "tags": list(self.tags),
            "citations": list(self.citations),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> GoldenRegistryEntry:
        return cls(
            entry_id=str(payload["entry_id"]),
            track=str(payload["track"]),
            source_file=str(payload["source_file"]),
            title=str(payload.get("title") or ""),
            section_title=str(payload.get("section_title") or ""),
            page=str(payload.get("page") or ""),
            code_sha256=str(payload["code_sha256"]),
            mutation_score=float(payload.get("mutation_score", 0.0)),
            killed_mutants=int(payload.get("killed_mutants", 0)),
            total_mutants=int(payload.get("total_mutants", 0)),
            surviving_summary=_to_str_tuple(payload.get("surviving_summary")),
            status=str(payload.get("status") or STATUS_PENDING),
            reviewer=str(payload.get("reviewer") or ""),
            verified_at=str(payload.get("verified_at") or ""),
            tags=_to_str_tuple(payload.get("tags")),
            citations=_to_str_tuple(payload.get("citations")),
        )


def registry_path(layout: Layout) -> Path:
    """워크스페이스 루트의 golden_registry.json 경로를 반환한다."""
    return layout.root / REGISTRY_FILENAME


def compute_item_sha256(target_code: str, test_code: str) -> str:
    """정규화된 target_code와 test_code 결합 본문의 SHA-256 16진 해시를 계산한다."""
    normalized = f"{target_code.strip()}\n---\n{test_code.strip()}\n"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def load_golden_registry(layout: Layout) -> dict[str, GoldenRegistryEntry]:
    """golden_registry.json에서 항목 사전을 로드한다(없으면 빈 사전)."""
    path = registry_path(layout)
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = raw.get("entries") if isinstance(raw, dict) else {}
    if not isinstance(entries, dict):
        return {}
    return {key: GoldenRegistryEntry.from_dict(value) for key, value in entries.items() if isinstance(value, dict)}


def save_golden_registry(layout: Layout, entries: dict[str, GoldenRegistryEntry]) -> Path:
    """정답지 레지스트리를 golden_registry.json에 원자 저장한다."""
    path = registry_path(layout)
    payload = {
        "schema_version": 1,
        "updated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "entries": {key: entries[key].to_dict() for key in sorted(entries)},
    }
    atomic_write_json(path, payload)
    return path


def load_single_content_item(file_path: Path) -> dict[str, object] | None:
    """content_data 단일 .txt 파일에서 첫 번째 연습 항목을 파싱한다."""
    if not file_path.is_file():
        return None
    try:
        items = parse_items_txt(file_path.read_text(encoding="utf-8", errors="replace"), source_path=file_path)
    except Exception:
        return None
    return items[0] if len(items) == 1 else None


def sync_registry_drift(layout: Layout) -> dict[str, GoldenRegistryEntry]:
    """등록된 모든 항목의 라이브 해시를 대조해 변경·삭제된 VERIFIED 항목을 OUTDATED로 강등한다."""
    entries = load_golden_registry(layout)
    changed = False
    updated: dict[str, GoldenRegistryEntry] = {}
    for entry_id, record in entries.items():
        live_item = load_single_content_item(layout.content_data / record.source_file)
        live_hash = (
            compute_item_sha256(str(live_item.get("target_code") or ""), str(live_item.get("test_code") or ""))
            if live_item is not None
            else ""
        )
        if live_hash != record.code_sha256 and record.status == STATUS_VERIFIED:
            updated[entry_id] = GoldenRegistryEntry(
                **{**record.to_dict(), "status": STATUS_OUTDATED, "surviving_summary": record.surviving_summary, "tags": record.tags, "citations": record.citations}
            )
            changed = True
        else:
            updated[entry_id] = record
    if changed:
        save_golden_registry(layout, updated)
    return updated


def _select_target_tracks(layout: Layout, book_query: str | None, all_books: bool) -> list[str]:
    if not layout.content_data.is_dir():
        return []
    available = [
        directory.name
        for directory in sorted(layout.content_data.iterdir())
        if directory.is_dir() and not directory.name.startswith(".") and any(directory.glob("*.txt"))
    ]
    if all_books or not book_query:
        return available
    needle = book_query.strip().lower()
    matched = [name for name in available if needle == name.lower() or needle in name.lower()]
    if not matched:
        raise FileNotFoundError(f"변이 검증 대상 도서를 찾을 수 없습니다: {book_query}")
    return matched


def _collect_track_files(book_dir: Path, limit_per_book: int) -> list[Path]:
    files = sorted(book_dir.glob("*.txt"))
    if limit_per_book <= 0 or len(files) <= limit_per_book:
        return files
    stride = len(files) / limit_per_book
    return [files[int(index * stride)] for index in range(limit_per_book)]


def _resolve_verified_state(
    existing: GoldenRegistryEntry | None,
    code_hash: str,
    score: float,
    min_score: float,
) -> tuple[str, str, str]:
    if existing is None or existing.status != STATUS_VERIFIED:
        return STATUS_PENDING, "", ""
    if existing.code_sha256 == code_hash and score >= min_score:
        return STATUS_VERIFIED, existing.reviewer, existing.verified_at
    return STATUS_OUTDATED, "", ""


def _evaluate_single_entry(
    layout: Layout,
    track: str,
    txt_path: Path,
    existing: GoldenRegistryEntry | None,
    *,
    min_score: float,
    max_mutants: int,
) -> GoldenRegistryEntry | None:
    item = load_single_content_item(txt_path)
    if item is None:
        return None
    target_code = str(item.get("target_code") or "").strip()
    test_code = str(item.get("test_code") or "").strip()
    if not target_code or not test_code:
        return None
    code_hash = compute_item_sha256(target_code, test_code)
    result = verify_candidate_mutation(
        target_code, test_code, layout.find_python(track), layout=layout, min_score=min_score, max_mutants=max_mutants,
    )
    status, reviewer, verified_at = _resolve_verified_state(existing, code_hash, result.mutation_score, min_score)
    page = str(item.get("page") or "")
    citations = (f"{track} {page}".strip(),) if page else (track,)
    return GoldenRegistryEntry(
        entry_id=f"{track}/{txt_path.stem}",
        track=track,
        source_file=f"{track}/{txt_path.name}",
        title=str(item.get("title") or txt_path.stem),
        section_title=str(item.get("section_title") or ""),
        page=page,
        code_sha256=code_hash,
        mutation_score=result.mutation_score,
        killed_mutants=result.killed,
        total_mutants=result.total,
        surviving_summary=result.surviving_summary,
        status=status,
        reviewer=reviewer,
        verified_at=verified_at,
        tags=(track,),
        citations=citations,
    )


def mutate_and_record_books(
    layout: Layout,
    *,
    book_query: str | None = None,
    all_books: bool = False,
    min_score: float = DEFAULT_MIN_MUTATION_SCORE,
    max_mutants: int = 25,
    workers: int = 4,
    limit_per_book: int = 0,
) -> list[GoldenRegistryEntry]:
    """지정 도서(또는 전체) 활성 항목에 Gate 4 변이 테스트를 실행해 golden_registry.json에 기록한다."""
    tracks = _select_target_tracks(layout, book_query, all_books)
    registry = load_golden_registry(layout)
    jobs: list[tuple[str, Path]] = []
    for track in tracks:
        for txt_path in _collect_track_files(layout.content_data / track, limit_per_book):
            jobs.append((track, txt_path))
    recorded: list[GoldenRegistryEntry] = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(
                _evaluate_single_entry,
                layout,
                track,
                txt_path,
                registry.get(f"{track}/{txt_path.stem}"),
                min_score=min_score,
                max_mutants=max_mutants,
            ): f"{track}/{txt_path.stem}"
            for track, txt_path in jobs
        }
        for future in as_completed(futures):
            entry = future.result()
            if entry is None:
                continue
            registry[entry.entry_id] = entry
            recorded.append(entry)
    save_golden_registry(layout, registry)
    return sorted(recorded, key=lambda entry: entry.entry_id)


def _try_approve_record(
    layout: Layout,
    record: GoldenRegistryEntry,
    *,
    strict: bool,
    reviewer: str,
    now_iso: str,
    min_score: float,
) -> GoldenRegistryEntry | None:
    live_item = load_single_content_item(layout.content_data / record.source_file)
    if live_item is None:
        raise ValueError(f"원본 파일이 없어 승인할 수 없습니다: {record.source_file}")
    live_hash = compute_item_sha256(str(live_item.get("target_code") or ""), str(live_item.get("test_code") or ""))
    if live_hash != record.code_sha256:
        if strict:
            raise ValueError(f"해시 불일치(재측정 필요): {record.entry_id}")
        return None
    if record.mutation_score < min_score:
        if strict:
            raise ValueError(f"변이 살해율 미달({record.mutation_score:.1f}% < {min_score:.1f}%): {record.entry_id}")
        return None
    return GoldenRegistryEntry(
        **{
            **record.to_dict(),
            "status": STATUS_VERIFIED,
            "reviewer": reviewer,
            "verified_at": now_iso,
            "surviving_summary": record.surviving_summary,
            "tags": record.tags,
            "citations": record.citations,
        }
    )


def approve_golden_entries(
    layout: Layout,
    *,
    entry_id: str | None = None,
    all_passing: bool = False,
    reviewer: str,
    min_score: float = DEFAULT_MIN_MUTATION_SCORE,
) -> list[GoldenRegistryEntry]:
    """Gate 5 사람 최종 승인: 최신 해시 일치 및 변이 점수 충족 항목만 VERIFIED로 전이한다."""
    clean_reviewer = reviewer.strip()
    if not clean_reviewer:
        raise ValueError("승인자(--reviewer) 이름을 반드시 지정해야 합니다.")
    if not entry_id and not all_passing:
        raise ValueError("승인 대상 entry_id를 지정하거나 --all-passing을 사용하세요.")
    registry = sync_registry_drift(layout)
    targets = [entry_id] if entry_id else sorted(registry)
    now_iso = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    approved: list[GoldenRegistryEntry] = []
    for target_id in targets:
        record = registry.get(target_id)
        if record is None:
            raise KeyError(f"레지스트리에 없는 항목입니다: {target_id}")
        updated = _try_approve_record(
            layout, record, strict=bool(entry_id), reviewer=clean_reviewer, now_iso=now_iso, min_score=min_score,
        )
        if updated is not None:
            registry[target_id] = updated
            approved.append(updated)
    save_golden_registry(layout, registry)
    return approved


def render_review_sheet(layout: Layout, *, book_query: str | None = None) -> str:
    """사람 최종 검수(Gate 5)용 마크다운 리뷰 시트를 생성한다."""
    registry = sync_registry_drift(layout)
    needle = (book_query or "").strip().lower()
    rows = [
        record
        for record in sorted(registry.values(), key=lambda entry: (-entry.mutation_score, entry.entry_id))
        if not needle or needle in record.track.lower() or needle in record.entry_id.lower()
    ]
    lines = [
        "# 검증 정답지 Gate 5 리뷰 시트",
        "",
        f"- 대상 항목: **{len(rows)}건** (`VERIFIED` {sum(r.status == STATUS_VERIFIED for r in rows)} · `PENDING_REVIEW` {sum(r.status == STATUS_PENDING for r in rows)} · `OUTDATED` {sum(r.status == STATUS_OUTDATED for r in rows)})",
        "",
        "| 상태 | 항목 ID | 변이 점수 | Killed/Total | 제목 | 생존 변이 요약 |",
        "|:---:|:---|:---:|:---:|:---|:---|",
    ]
    for record in rows:
        survivor_note = "; ".join(record.surviving_summary[:2]) if record.surviving_summary else "-"
        lines.append(
            f"| `{record.status}` | `{record.entry_id}` | {record.mutation_score:.1f}% | "
            f"{record.killed_mutants}/{record.total_mutants} | {record.title[:48]} | {survivor_note[:60]} |"
        )
    return "\n".join(lines) + "\n"


__all__ = [
    "DEFAULT_MIN_MUTATION_SCORE",
    "REGISTRY_FILENAME",
    "STATUS_OUTDATED",
    "STATUS_PENDING",
    "STATUS_VERIFIED",
    "GoldenRegistryEntry",
    "approve_golden_entries",
    "compute_item_sha256",
    "load_golden_registry",
    "load_single_content_item",
    "mutate_and_record_books",
    "registry_path",
    "render_review_sheet",
    "save_golden_registry",
    "sync_registry_drift",
]
