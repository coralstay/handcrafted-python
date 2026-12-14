# ---
# title: handcrafted.domain.text_norm
# description: 유니코드 NFC/대소문자 정규화, ADP R 코드 판별 및 코드 행번호 제거 공유 도메인 커널
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 sampling._nfc 비공개 교차 접근과 newbook -> sampling 계층 역전 의존,
#   Layer 3 metrics/code.py -> Layer 2 ingest.py -> 외부 doctree 누수 의존,
#   및 ADP_R_CODE_RE의 중복 `\b[A-Za-z0-9_.]+\s*<-\s*` 역추적(CWE-1333 ReDoS)을 제거하고
#   macOS APFS 대소문자·NFD 충돌을 단일 도메인 커널에서 차단한다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』 Ch.7~8 (Dependency Rule),
#   닐 포드 외 『소프트웨어 아키텍처 The Hard Parts』 Ch.7 (컴포넌트 경계·의존 방향),
#   최범균 『도메인 주도 개발 시작하기』 Ch.1 (공유 커널),
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』(성능·알고리즘 복잡도 추정),
#   CWE-1333 (https://cwe.mitre.org/data/definitions/1333.html), OWASP ASVS v5.0,
#   Unicode UAX #15 (https://www.unicode.org/reports/tr15/).
# [동작] 문자열을 NFC 또는 NFC+casefold로 정규화하고, ADP R 코드 판별 및 코드 블록 행번호·원문자 콜아웃 제거를 순수 표준 라이브러리로 수행한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py, test_handcrafted.py,
#   test_reliability_pbt.py, test_scenarios.py 전수 통과.
# [한계] macOS APFS/HFS+ 유니코드 정규화 경계에 초점을 맞추며 로케일별 특수 정렬(collation)은 다루지 않는다.

"""유니코드 정규화(NFC · casefold) 및 ADP R 코드 판별 공유 도메인 커널 (Layer 0, Ce = 0)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

_CODE_LINE_NUM_RE = re.compile(r"^\s*(?:l|\d{1,3})\s*:[ \t]?")
_CODE_SPACE_LINE_NUM_RE = re.compile(r"^\s*\d{1,3}(?:[ \t]|$)")
_CODE_KEYWORD_LINE_NUM_RE = re.compile(
    r"^\s*\d{1,3}[ \t]+(?=(?:from|import|def|class|return|if|elif|else|for|while|try|except|with|async|await|print|#)\b)"
)
_CODE_CALLOUT_RE = re.compile(r"[ \t]*[\u2460-\u2473\u2776-\u2793\u3251-\u32bf]+\s*$")

ADP_R_CODE_RE = re.compile(
    r"(?:"
    r"<-|〈-|"
    r"(?:^|\n)[ \t]*>[ \t]*[A-Za-z_.][A-Za-z0-9_.]*[ \t]*(?:<-|\(|=)|"
    r"\b(?:library|install\.packages|as\.data\.frame|data\.frame|rbind|cbind|lapply|sapply|tapply|ddply|"
    r"sqldf|dcast|ctree|rpart|randomForest|princomp|prcomp|hclust|auto\.arima|ggplot|qplot|ifelse|"
    r"rnorm|pnorm|qnorm|dnorm|t\.test|chisq\.test|cor\.test|shapiro\.test|wilcox\.test|var\.test|prop\.test)\s*\(|"
    r"Signif\.\s*codes|Multiple\s+R-squared|Adjusted\s+R-squared|Pr\(>\||"
    r"\bc\s*\(\s*[\"'0-9]"
    r")"
)


def normalize_nfc(text: str) -> str:
    """유니코드 문자열을 정준 결합 형식(NFC)으로 정규화한다 (Unicode UAX #15)."""  # ---- 1
    return unicodedata.normalize("NFC", text)


def casefold_nfc(text: str) -> str:
    """macOS 대소문자 비구분·NFD 파일시스템 충돌 방지를 위해 NFC 정규화 후 casefold한다."""  # ---- 2
    return unicodedata.normalize("NFC", text).casefold()


def is_adp_r_code_page(book_name: str, text: str) -> bool:
    """ADP 도서 페이지에 R 언어 전용 코드(`<-` 대입, R 프롬프트, 통계 함수)가 있는지 판별한다."""
    if "adp" not in normalize_nfc(book_name).lower() or not text.strip():
        return False
    return bool(ADP_R_CODE_RE.search(text))


def _has_space_numbered_block(non_empty: Sequence[str]) -> bool:
    if len(non_empty) < 2 or not re.match(r"^\s*0?1[ \t]+\S", non_empty[0]):
        return False
    matches = sum(1 for line in non_empty if _CODE_SPACE_LINE_NUM_RE.match(line))
    return matches >= max(2, int(len(non_empty) * 0.7))


def strip_code_line_numbers(code: str) -> str:
    """코드 블록의 행 번호 접두어와 줄 끝 원문자 콜아웃(❶~❿)을 순수 표준 라이브러리로 제거한다."""
    raw_lines = code.splitlines()
    non_empty = [line for line in raw_lines if line.strip()]
    line_num_re = _CODE_SPACE_LINE_NUM_RE if _has_space_numbered_block(non_empty) else _CODE_KEYWORD_LINE_NUM_RE
    cleaned: list[str] = []
    for line in raw_lines:
        stripped = _CODE_LINE_NUM_RE.sub("", line)
        stripped = line_num_re.sub("", stripped)
        cleaned.append(_CODE_CALLOUT_RE.sub("", stripped))
    return "\n".join(cleaned)


# ======== 노트 ========
# 1 Unicode UAX #15 NFC 정규화
#   설명: macOS APFS는 NFD/NFC 조합이 혼재될 수 있어 비교·색인 전 반드시 NFC로 통일한다.
#   관련: https://www.unicode.org/reports/tr15/, scripts/tests/test_advanced_quality.py
#   개념: Unicode Normalization Form C (NFC)
# 2 APFS 대소문자·유니코드 중복 차단
#   설명: main.py vs MAIN.py, NFC vs NFD 중복을 검증 단계에서 미리 잡아 무경고 덮어쓰기를 막는다.
#   관련: https://www.unicode.org/reports/tr15/, 『도메인 주도 개발 시작하기』 Ch.1
#   개념: 도메인 불변식 (Invariant)
