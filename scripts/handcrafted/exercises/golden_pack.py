# ---
# title: handcrafted.exercises.golden_pack
# description: 외부 폐루프 소비 모듈용 불변 표준 계약 golden_pack.v1.json 내보내기 및 Fail-Closed 무결성 검증기
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-15'
# updated_date: '2026-12-15'
# ---
# [왜] freeride 공급 모듈과 외부 폐루프 소비·실험 모듈 간 코드 결합을 0으로 유지하기 위해,
#   SHA-256 해시로 봉인된 자체 완결형 JSON 계약(golden_pack.v1.json)과 독립 무결성 검증기를 제공한다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』, 마틴 클레프만 『데이터 중심 어플리케이션 설계』 Ch.4.
# [동작] VERIFIED + 변이 점수 충족 항목만 verified_golden 팩으로 원자 내보내기하고,
#   외부 대조군용 unverified_control 팩 분리 및 pack_sha256·code_sha256 무결성 검증을 수행한다.
# [확인] scripts/tests/test_golden_producer.py 정상·변조·미승인 혼입 차단 테스트 및 arch-fitness 통과.
# [한계] 상용 도서 기반 로컬 팩은 .gitignore 대상(exports/)에 저장하며 외부 소비자는 읽기 전용으로 사용한다.

"""외부 폐루프 소비 모듈용 `golden_pack.v1.json` 표준 계약 내보내기 및 검증기."""

from __future__ import annotations

import ast
import datetime as _dt
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from handcrafted.atomic import atomic_write_json
from handcrafted.exercises.dedup import pending_root
from handcrafted.exercises.golden_registry import (
    DEFAULT_MIN_MUTATION_SCORE,
    STATUS_VERIFIED,
    GoldenRegistryEntry,
    compute_item_sha256,
    load_single_content_item,
    sync_registry_drift,
)
from handcrafted.paths import Layout

PACK_SCHEMA_VERSION = "golden_pack.v1"
PACK_KIND_VERIFIED = "verified_golden"
PACK_KIND_CONTROL = "unverified_control"


@dataclass(frozen=True)
class GoldenPackSummary:
    """내보낸 golden_pack.v1.json 요약."""

    output_path: Path
    pack_kind: str
    entry_count: int
    pack_sha256: str
    min_mutation_score: float


def extract_runtime_deps(target_code: str) -> tuple[str, ...]:
    """AST Import 노드에서 최상위 임포트 모듈명 목록을 결정론적으로 추출한다."""
    try:
        tree = ast.parse(target_code)
    except SyntaxError:
        return ()
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module.split(".")[0])
    return tuple(sorted(modules))


def compute_pack_sha256(entries: list[dict[str, Any]]) -> str:
    """정준 정렬된 entries 배열 전체의 SHA-256 해시를 계산한다."""
    canonical = json.dumps(entries, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _serialize_verified_entry(layout: Layout, record: GoldenRegistryEntry) -> dict[str, Any] | None:
    item = load_single_content_item(layout.content_data / record.source_file)
    if item is None:
        return None
    target_code = str(item.get("target_code") or "").strip()
    test_code = str(item.get("test_code") or "").strip()
    live_hash = compute_item_sha256(target_code, test_code)
    if live_hash != record.code_sha256:
        return None
    return {
        "entry_id": record.entry_id,
        "track": record.track,
        "section_title": record.section_title,
        "title": record.title,
        "page": record.page,
        "problem": str(item.get("problem") or ""),
        "target_code": target_code,
        "expected_output": str(item.get("expected_output") or ""),
        "test_code": test_code,
        "steps": [str(step) for step in (item.get("steps") or [])],
        "pitfalls": [str(pitfall) for pitfall in (item.get("pitfalls") or [])],
        "citations": list(record.citations),
        "tags": list(record.tags),
        "runtime_deps": list(extract_runtime_deps(target_code)),
        "mutation_score": record.mutation_score,
        "killed_mutants": record.killed_mutants,
        "total_mutants": record.total_mutants,
        "code_sha256": live_hash,
        "status": record.status,
        "reviewer": record.reviewer,
        "verified_at": record.verified_at,
    }


def _text(item: dict[str, object], key: str, default: str = "") -> str:
    value = item.get(key)
    return str(value) if value is not None and str(value) else default


def _text_list(item: dict[str, object], key: str) -> list[str]:
    raw = item.get(key)
    return [str(entry) for entry in raw] if isinstance(raw, list) else []


def _serialize_control_entry(track: str, txt_path: Path) -> dict[str, Any] | None:
    item = load_single_content_item(txt_path)
    if item is None:
        return None
    target_code = _text(item, "target_code").strip()
    test_code = _text(item, "test_code").strip()
    page = _text(item, "page")
    return {
        "entry_id": f"control/{track}/{txt_path.stem}",
        "track": track,
        "section_title": _text(item, "section_title"),
        "title": _text(item, "title", txt_path.stem),
        "page": page,
        "problem": _text(item, "problem"),
        "target_code": target_code,
        "expected_output": _text(item, "expected_output"),
        "test_code": test_code,
        "steps": _text_list(item, "steps"),
        "pitfalls": _text_list(item, "pitfalls"),
        "citations": [f"{track} {page}".strip()],
        "tags": [track, "unverified_control"],
        "runtime_deps": list(extract_runtime_deps(target_code)),
        "mutation_score": 0.0,
        "killed_mutants": 0,
        "total_mutants": 0,
        "code_sha256": compute_item_sha256(target_code, test_code),
        "status": "UNVERIFIED_CONTROL",
        "reviewer": "",
        "verified_at": "",
    }


def _collect_control_entries(layout: Layout, book_query: str | None, max_entries: int) -> list[dict[str, Any]]:
    pend_base = pending_root(layout)
    if not pend_base.is_dir():
        return []
    needle = (book_query or "").strip().lower()
    raw_files = [
        (book_dir.name, txt_path)
        for book_dir in sorted(pend_base.iterdir())
        if book_dir.is_dir() and (not needle or needle in book_dir.name.lower())
        for txt_path in sorted(book_dir.glob("*.txt"))
    ]
    if not raw_files:
        return []
    stride = max(1.0, len(raw_files) / max(1, max_entries))
    sampled = [raw_files[int(index * stride)] for index in range(min(len(raw_files), max_entries))]
    return [entry for track, path in sampled if (entry := _serialize_control_entry(track, path)) is not None]


def export_golden_pack(
    layout: Layout,
    output_path: Path,
    *,
    book_query: str | None = None,
    min_score: float = DEFAULT_MIN_MUTATION_SCORE,
    negative_control: bool = False,
    max_control_entries: int = 30,
) -> GoldenPackSummary:
    """VERIFIED 정답지 팩(또는 명시적 대조군 팩)을 golden_pack.v1.json 계약으로 원자 저장한다."""
    if negative_control:
        entries = _collect_control_entries(layout, book_query, max_control_entries)
        pack_kind = PACK_KIND_CONTROL
    else:
        registry = sync_registry_drift(layout)
        needle = (book_query or "").strip().lower()
        entries = []
        for record in sorted(registry.values(), key=lambda entry: entry.entry_id):
            if needle and needle not in record.track.lower():
                continue
            if record.status != STATUS_VERIFIED or record.mutation_score < min_score:
                continue
            serialized = _serialize_verified_entry(layout, record)
            if serialized is not None:
                entries.append(serialized)
        pack_kind = PACK_KIND_VERIFIED
    if not entries:
        raise ValueError(f"내보낼 항목이 0건입니다 (pack_kind={pack_kind}). 먼저 변이 실측·승인을 완료하세요.")
    pack_hash = compute_pack_sha256(entries)
    payload = {
        "schema_version": PACK_SCHEMA_VERSION,
        "pack_kind": pack_kind,
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "min_mutation_score": 0.0 if negative_control else min_score,
        "entry_count": len(entries),
        "pack_sha256": pack_hash,
        "entries": entries,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(output_path, payload)
    return GoldenPackSummary(output_path, pack_kind, len(entries), pack_hash, payload["min_mutation_score"])


def _verify_single_pack_entry(entry: dict[str, Any], pack_kind: str, min_score: float) -> list[str]:
    issues: list[str] = []
    entry_id = str(entry.get("entry_id") or "<unknown>")
    recomputed = compute_item_sha256(str(entry.get("target_code") or ""), str(entry.get("test_code") or ""))
    if recomputed != str(entry.get("code_sha256") or ""):
        issues.append(f"{entry_id}: code_sha256 불일치 (내용 변조 의심)")
    if pack_kind == PACK_KIND_VERIFIED:
        if entry.get("status") != STATUS_VERIFIED:
            issues.append(f"{entry_id}: 미승인 상태 혼입 ({entry.get('status')})")
        if not str(entry.get("reviewer") or "").strip():
            issues.append(f"{entry_id}: 승인자(reviewer) 누락")
        if float(entry.get("mutation_score", 0.0)) < min_score:
            issues.append(f"{entry_id}: 변이 점수 미달 ({entry.get('mutation_score')} < {min_score})")
    return issues


def verify_golden_pack(pack_path: Path) -> tuple[bool, list[str]]:
    """외부 소비 전 golden_pack.v1.json의 스키마·pack_sha256·항목 해시·승인 불변식을 검증한다."""
    if not pack_path.is_file():
        return False, [f"팩 파일이 없습니다: {pack_path}"]
    try:
        payload = json.loads(pack_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return False, [f"JSON 파싱 실패: {exc}"]
    issues: list[str] = []
    if payload.get("schema_version") != PACK_SCHEMA_VERSION:
        issues.append(f"지원하지 않는 schema_version: {payload.get('schema_version')}")
    pack_kind = str(payload.get("pack_kind") or "")
    if pack_kind not in (PACK_KIND_VERIFIED, PACK_KIND_CONTROL):
        issues.append(f"유효하지 않은 pack_kind: {pack_kind}")
    entries = payload.get("entries")
    if not isinstance(entries, list) or not entries:
        return False, [*issues, "entries 배열이 비어 있습니다."]
    if compute_pack_sha256(entries) != str(payload.get("pack_sha256") or ""):
        issues.append("pack_sha256 불일치 (팩 변조 또는 손상)")
    min_score = float(payload.get("min_mutation_score", 0.0))
    for entry in entries:
        if isinstance(entry, dict):
            issues.extend(_verify_single_pack_entry(entry, pack_kind, min_score))
        else:
            issues.append("entries 내부에 비객체 원소가 포함되어 있습니다.")
    return not issues, issues


__all__ = [
    "PACK_KIND_CONTROL",
    "PACK_KIND_VERIFIED",
    "PACK_SCHEMA_VERSION",
    "GoldenPackSummary",
    "compute_pack_sha256",
    "export_golden_pack",
    "extract_runtime_deps",
    "verify_golden_pack",
]
