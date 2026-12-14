# ---
# title: handcrafted.docs
# description: 오프라인 파이썬 내장 문서 조회(pydoc) 유틸리티
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-11-06'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 docs.py는 축약어(buf, obj)와 미사용 데드코드(show/search)가 혼재했다(#12, EC-38).
#   참고: 더스틴 보즈웰 『읽기 쉬운 코드』 §2(보편적 이름 피하기), 켄트 벡 『켄트 벡의 Tidy First』(죽은 코드 정리).
# [동작] 표준 pydoc 토픽·키워드·모듈/심볼의 평문 문서를 조회하고 일치 토픽 목록을 정렬 반환한다.
# [확인] scripts/tests/test_reliability_pbt.py hc doc 회귀 테스트로 검증한다.
# [한계] 동적 외부 패키지가 현재 인터프리터에 설치되지 않은 경우 LookupError를 반환한다.

"""오프라인 파이썬 문서 조회 (표준 pydoc 사용)."""

from __future__ import annotations

import io
import pydoc
import sys


def doc_topic(name: str) -> str:
    """모듈·함수·클래스·pydoc 토픽의 평문 문서를 반환한다 (없으면 LookupError)."""
    cleaned = name.strip()
    if not cleaned:
        raise LookupError("조회할 문서 이름을 입력하세요.")

    helper_topics = set(pydoc.Helper.topics) | set(pydoc.Helper.keywords)
    if cleaned in helper_topics or cleaned.upper() in pydoc.Helper.topics:
        output_buffer = io.StringIO()
        helper = pydoc.Helper(output=output_buffer)
        topic_key = cleaned if cleaned in helper_topics else cleaned.upper()
        helper.help(topic_key)
        rendered = output_buffer.getvalue().strip()
        if rendered:
            return rendered

    try:
        resolved_object, _resolved_name = pydoc.resolve(cleaned, forceload=0)
    except (ImportError, pydoc.ErrorDuringImport, ValueError) as exc:
        raise LookupError(f"문서를 찾을 수 없습니다: {name}") from exc

    return pydoc.render_doc(resolved_object, title="Python Library Documentation: %s", renderer=pydoc.plaintext)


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
