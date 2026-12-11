"""오프라인 파이썬 문서 조회 (표준 pydoc 사용).

scripts/hc doc <이름>          표준 라이브러리·심볼·토픽 문서 출력 (예: json.dumps, str.split)
scripts/hc doc --list <키워드>  표준 모듈·토픽·키워드 목록 검색
"""

from __future__ import annotations

import io
import pydoc
import subprocess
import sys


def doc_topic(name: str) -> str:
    """모듈·함수·클래스·pydoc 토픽의 평문 문서를 반환한다 (없으면 LookupError)."""
    cleaned = name.strip()
    if not cleaned:
        raise LookupError("조회할 문서 이름을 입력하세요.")

    helper_topics = set(pydoc.Helper.topics) | set(pydoc.Helper.keywords)
    if cleaned in helper_topics or cleaned.upper() in pydoc.Helper.topics:
        buf = io.StringIO()
        helper = pydoc.Helper(output=buf)
        topic_key = cleaned if cleaned in helper_topics else cleaned.upper()
        helper.help(topic_key)
        rendered = buf.getvalue().strip()
        if rendered:
            return rendered

    try:
        obj, _resolved_name = pydoc.resolve(cleaned, forceload=0)
    except (ImportError, pydoc.ErrorDuringImport, ValueError) as exc:
        raise LookupError(f"문서를 찾을 수 없습니다: {name}") from exc

    return pydoc.render_doc(obj, title="Python Library Documentation: %s", renderer=pydoc.plaintext)


def list_topics(keyword: str) -> list[str]:
    """표준 라이브러리 모듈명·내장 모듈명·pydoc 토픽/키워드에서 키워드 일치 항목을 정렬해 반환한다."""
    needle = keyword.strip().lower()
    if not needle:
        return []
    candidates = (
        set(sys.stdlib_module_names)
        | set(sys.builtin_module_names)
        | set(pydoc.Helper.topics.keys())
        | set(pydoc.Helper.keywords.keys())
    )
    return sorted(entry for entry in candidates if needle in entry.lower())


def show(name: str) -> int:
    return subprocess.call([sys.executable, "-m", "pydoc", name])


def search(keyword: str) -> int:
    return subprocess.call([sys.executable, "-m", "pydoc", "-k", keyword])
