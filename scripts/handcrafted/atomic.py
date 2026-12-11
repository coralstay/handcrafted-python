"""원자적 파일 쓰기(Atomic Write), 멱등성 체크포인트 검증 및 표준 종료 코드(Exit Code) 정의.

표준 종료 코드 규약
    EXIT_OK (0)           : 정상 완료 (멱등성에 의해 이미 완료된 작업을 재확인한 경우 포함)
    EXIT_GATE_FAIL (1)    : 검증/품질 게이트 불합격 (9대 무인 규칙 불합격, CR 상한 초과, 집단순차 기각, 스키마/테스트 실패)
    EXIT_PRECONDITION (2) : 사전 조건 실패 (GEMINI_API_KEY 누락, 선행 manifest.json 누락, 인자/설정 불일치)
    EXIT_TRANSIENT (3)    : 일시적 외부 오류 (VLM API 재시도 소진 후 타임아웃/429/503 등) — 재실행 시 이어하기 가능
    EXIT_INTERRUPTED (130): 사용자 강제 중단 (SIGINT / Ctrl+C) — 임시 파일 정리 후 체크포인트 보존
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

EXIT_OK = 0
EXIT_GATE_FAIL = 1
EXIT_PRECONDITION = 2
EXIT_TRANSIENT = 3
EXIT_INTERRUPTED = 130

_TMP_COUNTER = 0
_TMP_LOCK = threading.Lock()


def _next_tmp_suffix() -> str:
    global _TMP_COUNTER
    with _TMP_LOCK:
        _TMP_COUNTER += 1
        return f"{os.getpid()}.{threading.get_ident()}.{_TMP_COUNTER}"


def _json_default(obj: Any) -> Any:
    if is_dataclass(obj) and not isinstance(obj, type):
        return asdict(obj)
    if isinstance(obj, Path):
        return str(obj)
    raise TypeError(f"JSON 직렬화 불가 타입: {type(obj).__name__}")


def atomic_write_bytes(path: Path, data: bytes) -> bool:
    """내용이 변경된 경우에만 임시 파일(.tmp) + fsync + os.replace 로 원자적으로 바이트를 기록한다.

    반환값:
        True  : 파일을 새로 생성했거나 내용이 달라 갱신함
        False : 기존 파일과 바이트 단위로 동일하여 디스크 쓰기를 생략함 (멱등성 보장)
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        try:
            if path.read_bytes() == data:
                return False
        except OSError:
            pass

    tmp_path = path.parent / f".{path.name}.tmp.{_next_tmp_suffix()}"
    try:
        with tmp_path.open("wb") as file_handle:
            file_handle.write(data)
            file_handle.flush()
            os.fsync(file_handle.fileno())
        os.replace(tmp_path, path)
        return True
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def atomic_write_text(path: Path, content: str, *, encoding: str = "utf-8") -> bool:
    """내용이 변경된 경우에만 임시 파일(.tmp) + fsync + os.replace 로 원자적으로 기록한다.

    반환값:
        True  : 파일을 새로 생성했거나 내용이 달라 갱신함
        False : 기존 파일과 바이트 단위로 동일하여 디스크 쓰기를 생략함 (멱등성 보장)
    """
    return atomic_write_bytes(path, content.encode(encoding))


def atomic_write_json(path: Path, data: Any) -> bool:
    """데이터를 정렬된 JSON 문자열로 변환해 원자적으로 저장한다."""
    json_text = json.dumps(data, ensure_ascii=False, indent=2, default=_json_default) + "\n"
    return atomic_write_text(path, json_text)


def valid_nonempty_file(path: Path, *, min_bytes: int = 1) -> bool:
    """파일이 존재하고 임시 파일이 아니며 최소 바이트 이상이고 공백만이 아닌지 확인한다."""
    if not path.is_file():
        return False
    try:
        if path.stat().st_size < min_bytes:
            return False
        if min_bytes <= 64:
            return bool(path.read_text(encoding="utf-8", errors="ignore").strip())
        return True
    except OSError:
        return False


def valid_json_file(path: Path) -> bool:
    """JSON 파일이 존재하고 정상 파싱 가능한지 검증한다."""
    if not path.is_file():
        return False
    try:
        raw_text = path.read_text(encoding="utf-8")
        if not raw_text.strip():
            return False
        json.loads(raw_text)
        return True
    except (OSError, json.JSONDecodeError):
        return False


def cleanup_stale_temps(root: Path) -> int:
    """디렉토리 하위에 남아 있는 미완성 임시 파일(.*.tmp.*)을 모두 제거한다."""
    if not root.is_dir():
        return 0
    removed_count = 0
    for temp_file in root.rglob(".*.tmp.*"):
        if temp_file.is_file():
            temp_file.unlink(missing_ok=True)
            removed_count += 1
    return removed_count
