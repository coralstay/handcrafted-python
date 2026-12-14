# ---
# title: handcrafted
# description: handcrafted-python 실습 파이프라인·품질 검증 최상위 패키지 및 형제 doctree 경로 부트스트랩
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-11'
# updated_date: '2026-12-12'
# ---
# [왜] handcrafted-python 5대 도메인 계층 패키지를 진입점으로 제공하고,
#   doctree가 site-packages에 미설치된 순수 stdlib 환경에서도 형제 저장소 `../doctree/src`를 자동 연결한다.
#   참고: dev-toolchain decision-26 (Python 3.9+ stdlib 호환), source-header decision-1.
# [동작] 패키지 임포트 시 `doctree` 스펙이 없으면 형제 `../doctree/src`를 sys.path에 1회 추가한다.
# [확인] 2026-12-12 기준 scripts/tests/ 전수 단위·시나리오·고급 품질 테스트 및 source-header lint --strict 통과.
# [한계] 형제 디렉터리 `../doctree/src`가 없는 독립 배포 환경에서는 별도 PYTHONPATH 또는 패키지 설치가 필요하다.
"""handcrafted-python 실험 검증 및 손코딩 실습 파이프라인 공통 패키지.

전체 패키지는 사람이 읽고 유지보수하기 쉽도록 **5개 도메인 계층**으로 모듈화되어 있습니다.

1. 인프라 · 경로 · 원자적 I/O 계층 (Infrastructure & Atomic I/O)
    - paths          : 프로젝트 루트(`Layout`) 및 `contents/`, `content_data/`, `practice/`, `sample/` 경로 해석
    - atomic         : 표준 종료 코드(`0, 1, 2, 3, 130`), `.tmp` + `fsync` + `os.replace` 원자적 쓰기, 체크포인트 무결성 검사

2. 문서 수집 · 광학 OCR · VLM 정밀 전사 계층 (Ingestion, OCR & VLM Transcription)
    - ingest         : macOS Swift Vision OCR 실행, 스캔 워터마크/헤더/줄번호 정제, 키워드 검색 및 마크다운 내보내기
    - vlm_prompts    : VLM 전사 프롬프트(단독·방식 A·방식 B 대조·1회 자기교정) 및 VLM vs OCR 불일치 구간 추출(`extract_disagreements`)
    - vlm            : Google Gemini / vLLM API 클라이언트(`Vlm`), 지수 백오프 재시도(2s→4s→8s) 및 오류 분류
    - vlm_pipeline   : 프로덕션(`hc vlm`) 도서 전사 + 9대 규칙 검증 + 1회 자기교정 + 불합격 격리(`Quarantine`) 파이프라인

3. 무인 품질 검증 · 표본추출 · 순차 통계 계층 (Verification, Sampling & Sequential Statistics)
    - benchmark      : 마크다운/OCR 요소 분해(`split_parts`) 및 정답지(GT) 기반 정량 채점(`score_page`, CER, Table F1)
    - verify_rules   : 9대 무인 자동 판정 규칙 엔진(`auto_verify_page`, `R1_gold_text` ~ `R9_figure_schema`)
    - stats          : 표본 크기 설계, 정확 이항·McNemar·Cochran 군집 검정, Lan-DeMets O'Brien-Fleming 30라운드 순차 경계
    - sampling       : 코퍼스 전수 조사, 해밀턴 최대 나머지 비례 배분, SHA-256 결정론적 순열 및 라운드 간 비복원 추출
    - copyrisk       : 0라운드 5대 합성 오류 주입, 실제 OCR 오타 추출, 베낌률 채점 및 우승 방식 자동 선정(`select_winning_method`)
    - evaluate       : 사람 검증 GT 대비 다중 엔진 종합 통계 보고서 생성

4. 실험 오케스트레이션 계층 (Experiment Runners & CLI)
    - two_stage_vlm  : Stage 1-B(`page_NNNN.vlm.txt`, Gate 1) → Stage 2(`page_NNNN.md`, Gate 2 + Lexical Diff)
                       + `visual_consult_log` / `escalation_log` 감사 추적 단일 페이지 오케스트레이터
    - exp_two_stage  : 2단 분리 대응표본 실험기(`hc sample run|score`) 및 FINAL_EXPERIMENT_REPORT.md 생성기
    - (비활성) exp_round0*.py.legacy · exp_rounds.py.legacy · sample_cli.py.legacy · scripts/sample.py.legacy
                       : 구형 단일패스 실험 코드. 확장자 변경 + 실행 권한 제거로 import/실행 불가

5. 실습 패키지 생성 · 대가의 조언 · 학습자 워크플로 계층 (Practice Generation & Learner Workflow)
    - catalog        : `contents/` · `content_data/` · `practice/` 도서 카탈로그 탐색
    - loader         : 파일 경로 기반 `ITEMS` 데이터 모듈 동적 로딩
    - schema         : `ITEMS` 스키마 검증 및 목표 코드 실제 실행·출력 대조(`validate --run`)
    - newbook        : 신규 도서 및 페이지·줄 기반 실습 스캐폴딩 생성(`hc new`)
    - masters        : 파이썬 창시자·코어 개발자·PEP 원문 링크 기반 맥락별 조언 매칭 엔진
    - render         : 학습자용 `README.md`, `PITFALLS.md`, `main.py`, `test_main.py` 마크다운/코드 렌더러
    - generator      : `practice/` 실습 패키지 원자적 생성기 (기존 학습자 작성 코드 보존)
    - frontmatter    : `@file` / `@path` / `@book` 프론트매터 배너 정규화
    - extlibs        : 표준 라이브러리 및 서드파티 패키지 소스 경로 색인(`EXTERNAL_LIBRARIES.md`)
    - runner         : 학습자 코드 실행(`hc run`) 및 `pytest` 검증(`hc test`)
    - locate         : 실습 위치 검색 및 전체 목차 트리(`hc locate`)
    - audit          : `practice/` 구문·린트·테스트 전수 감사(`hc audit`)
    - docs           : 오프라인 파이썬 내장 문서 조회(`hc doc`)
    - doctree_bridge : 외부 `doctree` CLI 연동 브리지
    - cli            : 최상위 통합 CLI 진입점(`hc` / `scripts/hc`)
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


def _ensure_doctree_on_path() -> None:
    """`doctree` 패키지가 sys.path에 없을 때 형제 저장소 `../doctree/src`를 자동 연결한다."""
    if importlib.util.find_spec("doctree") is not None:
        return
    sibling_src = Path(__file__).resolve().parents[3] / "doctree" / "src"
    if (sibling_src / "doctree").is_dir() and str(sibling_src) not in sys.path:
        sys.path.append(str(sibling_src))


_ensure_doctree_on_path()
