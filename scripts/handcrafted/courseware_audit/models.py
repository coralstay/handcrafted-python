# ---
# title: handcrafted.courseware_audit.models
# description: 20회차 코스웨어 정합성 감사 엔진의 도메인 모델 및 상수
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 929줄 단일 모듈(courseware_audit_20.py)을 6개 응집 서브모듈로 분해하면서
#   공통 데이터 모델·상수·패스 메타데이터를 독립 도메인 모델로 격리하고,
#   FAKE_GLOSS_FORMULA_RE 이차 역추적(CWE-1333 ReDoS)과 os.environ/getenv 환경변수 유출(CWE-526/200)을 차단한다.
#   참고: 마틴 파울러 『리팩터링 2판』 Ch.6 (Extract Module / Introduce Parameter Object),
#   조영호 『오브젝트』 Ch.4 (도메인 데이터와 제어 흐름 분리),
#   닐 포드 외 『소프트웨어 아키텍처 The Hard Parts』 Ch.3 (컴포넌트 응집도),
#   데이비드 토머스·앤드류 헌트 『실용주의 프로그래머』, MITRE CWE-1333/CWE-526/CWE-200, OWASP ASVS v5.0.
# [동작] AuditPass 열거형, VerificationResult, PageContext, UnitRecord, AuditPassContext 데이터 클래스와
#   CURATED_TRACKS, PASS_DESCRIPTIONS 및 정규식 패턴 상수를 정의한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py, test_handcrafted.py 전수 통과.
# [한계] 패스 실행 로직과 파일 저장 책임은 passes.py, writer.py, engine.py에 위임한다.

"""20회차 코스웨어 정합성 감사 엔진의 도메인 모델 및 상수."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import IntEnum
from pathlib import Path
from typing import Protocol

from handcrafted.catalog import Book

READ_ONLY_MODE = 0o444
WRITABLE_MODE = 0o644


class AuditPass(IntEnum):
    """20회차 코스웨어 정합성 감사 패스 번호 열거형(매직 리터럴 제거)."""

    TITLES_AND_FORMULAS = 1
    SECTION_TITLES = 2
    PROBLEM_CONTEXT = 3
    FORMULA_EXERCISES = 4
    TABLE_EXERCISES = 5
    ALGO_BOOKS = 6
    PYTHON_CORE_BOOKS = 7
    DEEP_LEARNING_BOOKS = 8
    ML_STATS_BOOKS = 9
    ADP_LLM_BOOKS = 10
    NONDETERMINISTIC = 11
    EXPLICIT_STATS_APIS = 12
    PITFALLS = 13
    CONCRETE_STEPS = 14
    STRONGER_TESTS = 15
    HYGIENE_AND_ESCAPES = 16
    NONEMPTY_CONCEPT = 17
    EXEC_VERIFY = 18
    SYNC_README = 19
    FIXED_POINT = 20


FIXED_POINT_SUBPASSES: tuple[AuditPass, ...] = (
    AuditPass.TITLES_AND_FORMULAS,
    AuditPass.SECTION_TITLES,
    AuditPass.PROBLEM_CONTEXT,
    AuditPass.PITFALLS,
    AuditPass.CONCRETE_STEPS,
    AuditPass.STRONGER_TESTS,
    AuditPass.HYGIENE_AND_ESCAPES,
    AuditPass.NONEMPTY_CONCEPT,
    AuditPass.EXEC_VERIFY,
)


@dataclass(frozen=True)
class VerificationResult:
    """코드 실행 검증 결과 불변 값 객체(속성 접근 및 레거시 3-튜플 언패킹 동시 지원)."""

    ok: bool
    stdout: str
    has_syntax_warning: bool

    def __iter__(self) -> Iterator[object]:
        yield self.ok
        yield self.stdout
        yield self.has_syntax_warning

CURATED_TRACKS = frozenset({
    "CPython-앤-AI-툴콜링-핸드크래프티드",
    "파이토치-넘파이-판다스-사이킷런-핸드크래프티드",
})

MECHANICAL_STUB_RE = re.compile(
    r"\bdef\s+(?:review_paragraph_concepts|evaluate_formula_terms|summarize_table)\s*\("
)
FAKE_GLOSS_FORMULA_RE = re.compile(
    r"^\s*\^\s*(?:\{\s*[A-Za-z0-9_,\-]+(?:\s+[A-Za-z0-9_,\-]+)*\s*\}|[A-Za-z0-9_,\-]+(?:\s+[A-Za-z0-9_,\-]+)*)\s*$"
)
HEADING_LINE_RE = re.compile(r"^\s*(#{1,4})\s+(.+?)\s*$")
REF_TAG_RE = re.compile(r"\[(?:예제|그림|표|식|코드|리스트)\s*\d+[\-.\d]*\]|[❶❷❸❹❺❻❼❽❾]")
CALL_DEF_RE = re.compile(r"^\s*(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", re.M)
NONDETERMINISTIC_CODE_RE = re.compile(
    r"\b(?:get_rdataset|fetch_openml|listdir|getcwd|walk\s*\(|getsize|urlopen|socket|tkinter|turtle|environ|environb|getenv)\b"
)
NONDETERMINISTIC_OUT_RE = re.compile(r"0x[0-9a-fA-F]{6,}|\bTime:\s*\d{2}:\d{2}:\d{2}\b")

PASS_DESCRIPTIONS: dict[int, str] = {  # ---- 1
    1: "원문 페이지 매핑 검증 & 절단·오염 제목 복원 및 비수식 각주($^{gloss}$) 정리",
    2: "장·절 계층 제목(section_title) 도서 목차 헤딩 정합성 전수 교정",
    3: "인접 페이지(p.N-1~N+1) 예제·그림·수식·콜아웃(❶~❾) 전후 맥락(problem) 연결",
    4: "수식(Formula) 문단 전수 검증 — 기계적 숫자 합산 제거 및 실제 수학 수식 구현 전환",
    5: "표(Table) 문단 전수 검증 — 빈 워크시트 제거 및 구조화 레코드·평가지표 구현 전환",
    6: "알고리즘·자료구조 2권(2,775문항) 도서 맥락 맞춤형 자료구조·탐색 실습 전환",
    7: "파이썬 코어·데이터모델 2권(3,449문항) 도서 맥락 맞춤형 파이썬 관용구 실습 전환",
    8: "딥러닝 2권(2,004문항) 계산그래프·합성곱·퍼셉트론 수치 구현 전환",
    9: "머신러닝·통계·빅분기·데이터사이언스 5권(5,658문항) 실제 라이브러리 실습 전환",
    10: "ADP-필기(3,032문항) & LLM 실전 개발(1,222문항) RAG·양자화·가설검정·거버넌스 전환",
    11: "R 원문 변환 코드 정합성 및 비결정론 출력(Time: 시각·네트워크 데이터셋) 전수 교정",
    12: "원문 스니펫 내 미실행 핵심 통계·ML API(friedman/chi2/f_oneway/ttest) 직접 연동 보강",
    13: "실전 학습 주의사항(## 주의할 점 / pitfalls) 코드·도메인 맞춤형 전수 보강",
    14: "단계별 타이핑 가이드(steps) AST 함수·임포트 기반 구체화 전수 교정",
    15: "pytest 검증 코드(test_main.py) 약한 단언문(test_module_loads) 출력 검증 보강",
    16: "마크다운·코드 위생 교정 — 워터마크 잔재 정리 및 SyntaxWarning 이스케이프 수리",
    17: "원문 핵심 문단(concept) 무손실 포함성 대조 검증 및 공백 해설 복원",
    18: "18,179개 전 문항 target_code 실제 실행 검증 & expected_output 100% 일치 보증",
    19: "도서·장 목차 인덱스(README.md) 및 .skeleton/main.py · PITFALLS.md 정합성 동기화",
    20: "최종 20회차 전수 고정점 수렴 검증 (Fixed-Point Convergence & 문항 수 불변 확인)",
}


@dataclass
class PageContext:
    """원서 단일 페이지(page_NNNN.md)에서 추출한 문맥 메타데이터."""

    page_no: int
    raw_text: str
    headings: list[str] = field(default_factory=list)
    active_chapter: str = ""
    refs: list[str] = field(default_factory=list)
    first_prose: str = ""


@dataclass
class UnitRecord:
    """단일 content_data 파일 내 개별 실습 항목 레코드."""

    book: Book
    book_name: str
    module_path: Path
    page_no: int
    line_no: int
    raw: dict[str, object]
    dirty_in_pass: bool = False


class CorpusLookup(Protocol):
    """감사 패스가 참조하는 도서 원문 코퍼스 조회 계약."""

    def get_page(self, book_name: str, page_no: int) -> PageContext | None: ...
    def get_window_text(self, book_name: str, page_no: int) -> str: ...


@dataclass
class AuditPassContext:
    """감사 패스 핸들러에 전달되는 공유 실행 컨텍스트 매개변수 객체."""

    corpus: CorpusLookup
    canonical_section_titles: dict[tuple[str, str], str]
    exec_cache: dict[str, VerificationResult]
    records_by_module: dict[Path, list[UnitRecord]] = field(default_factory=dict)
    force_work_files: bool = False
    python_for_book: Callable[[str], Path] | None = None


# ======== 노트 ========
# 1 20회차 감사 로그 설명 레이블(2026-11 기준 스냅샷 기준선)
#   설명: PASS_DESCRIPTIONS 내 도서별 문항 수 표기(예: 18,179개)는 2026-11 초기 전수 감사 기준선 설명 레이블이며,
#     실제 런타임 불변식 검증은 engine._verify_item_count_invariant()가 동적 적재 기준선으로 계산한다.
#   관련: scripts/handcrafted/courseware_audit/engine.py
#   개념: Historical Audit Label vs Live Runtime Baseline
