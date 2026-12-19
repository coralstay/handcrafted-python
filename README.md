---
title: handcrafted-python
description: 파이썬·인공지능 손코딩 실습(Kata) 생성, 5계층 품질 검증 및 golden_pack.v1.json 표준 계약 공급 트랙 저장소
authors: [coralstay, ai-antigravity]
license: AGPL-3.0-only
status: draft
created_date: '2026-11-06'
updated_date: '2026-12-19'
---

# handcrafted-python

- **소개**: 파이썬·인공지능 핵심 개념을 직접 손코딩(`Kata`)하며 `pytest`로 체득하고, 5계층 품질 검증 게이트를 통과한 고유 실습을 불변 표준 계약(`golden_pack.v1.json`)으로 공급하는 [`freeride`](https://github.com/coralstay/freeride) 핸드크래프트 학습 트랙 저장소입니다.
- **실측 · 특징**: 공개 자체 집필 트랙 2종(`13`장 · `39`개 실습), Python `>=3.9` (`pyproject.toml` 기준, 로컬 `.tool-versions` `3.14.11`), 5계층 검증 게이트(`Gate 1`~`Gate 5`) 적용. 광학 문자 인식(`Optical Character Recognition`)·시각-언어 모델(`Vision-Language Model`) 2단 전사 검증과 폐루프(`Closed-Loop`) 환류 실험은 인간 정답지 `0쪽` 상태로 **실험 설계 중(보류 / 재설계 대기)**입니다.
- **트랙 · 실습 실행**: [CPython · AI 툴콜링 트랙 (`18`개)](practice/CPython-앤-AI-툴콜링-핸드크래프티드/) · [PyTorch · 데이터 스택 트랙 (`21`개)](practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/) · 통합 명령줄 인터페이스 `./scripts/hc` (`run` · `test` · `reset` · `sync` · `curate` · `golden`)
- **규격 · 문서 지도**: [트랙 규격 · 마스터 아카이브 (`MASTER_REFERENCE_AND_EXPERIMENTS.md`)](docs/MASTER_REFERENCE_AND_EXPERIMENTS.md) · [트랙 설정 (`.doctree-track.yaml`)](.doctree-track.yaml) · [전체 문서 (`docs/`)](docs/)
- **검증 · 출처**: [표준 검증 리포트 (`VERIFICATION.md`)](docs/docsync/VERIFICATION.md) · [검증 핵심 문헌 8편 (`실험방법참고.md`)](실험방법참고.md) · [2단 전사 재실험 보고서 (`FINAL_EXPERIMENT_REPORT.md`)](sample/FINAL_EXPERIMENT_REPORT.md)

> **실험 상태 — 실험 설계 중 (보류 / 재설계 대기)**: 본 저장소에 포함된 (1) 광학 문자 인식·시각-언어 모델 2단 전사 검증 실험과 (2) 검증 정답지 기반 폐루프 코드 생성·리뷰 환류 실험은 실험 타당성·벤치마크 난이도 보정·평가 기준이 확정되기 전까지 참고·보존 목적으로만 유지합니다. 본 저장소는 **실습(`Kata`) 생성 및 검증 정답지 공급 모듈** 경계로만 관리합니다.

---

## 1. 핵심 구조

- **공개 자체 집필 트랙 (`git` 추적 · 보호 대상)**
  - [`practice/CPython-앤-AI-툴콜링-핸드크래프티드/`](practice/CPython-앤-AI-툴콜링-핸드크래프티드/) (`6`장 `18`개 항목 — CPython 객체·바이트코드·디스크립터·제너레이터·에이전트 툴콜링·PEP 아키텍처)
  - [`practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/`](practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/) (`7`장 `21`개 항목 — NumPy 스트라이드·Polars/Arrow·Scikit-Learn 규약·PyTorch Autograd/Attention/KV-Cache·Pydantic v2/FastAPI)
- **공급 모듈 계약 경계**: 실습 생성, 5계층 검증, `golden_pack.v1.json` 표준 계약 내보내기·무결성 검증까지만 책임지며, 외부 소비 계층은 내부 파이썬 코드를 임포트하지 않고 파일 계약만 읽기 전용으로 소비합니다.

| 계층 | 검증 대상 | 구현 위치 |
| :--- | :--- | :--- |
| **Gate 1 (정적 · 보안)** | 구문(`ast.parse`), 6줄 이상, 함수·클래스 필수, 보일러플레이트·외부 입출력·동적 실행(`eval`/`exec`/`shell=True`)·`load_main` 재정의 차단 | `scripts/handcrafted/exercises/synth_gate.py` |
| **Gate 2 (구조 중복 차단)** | 리터럴 정규화 추상 구문 트리(`Abstract Syntax Tree`) `SHA-256` 지문 기반 `0%` 중복 · 저품질 스텁 격리 | `scripts/handcrafted/exercises/dedup.py` |
| **Gate 3 (실실행 · 단위 테스트)** | 격리 임시 디렉터리에서 `main.py` 표준 출력 캡처 및 `pytest` 통과 | `scripts/handcrafted/exercises/synth_gate.py` |
| **Gate 4 (추상 구문 트리 변이 테스트)** | 공용 `dev-tools/engineering-baselines/mut-audit.py` 기반 변이 살해율 `>= 80%` 검증 | `scripts/handcrafted/exercises/mutation_gate.py` |
| **Gate 5 (사람 승인 · 해시 봉인)** | `PENDING_REVIEW -> VERIFIED -> OUTDATED` 변조 감지 및 `golden_pack.v1.json` `SHA-256` 봉인 | `scripts/handcrafted/exercises/golden_registry.py`, `golden_pack.py` |

---

## 2. 저장소 구조

```text
handcrafted-python/
├── practice/                  # 학습자 손코딩 실습 폴더 (README.md · PITFALLS.md · main.py · test_main.py · .skeleton/)
├── content_data/              # 활성 실습 중간 표현(Intermediate Representation, .txt) [로컬 전용]
├── content_data_pending/      # 중복 폴백·저품질 스텁 무손실 보류 폴더 [로컬 전용]
├── contents/                  # 원본 PDF 및 페이지별 전사 산출물 [로컬 전용]
├── exports/                   # Gate 5 리뷰 시트 및 golden_pack.v1.json 산출물 [로컬 전용]
├── scripts/
│   ├── hc                     # 통합 명령줄 인터페이스(Command-Line Interface) 진입점
│   ├── handcrafted/           # 코어 패키지 (exercises · cli · services · domain · adapters · statistics · metrics)
│   └── tests/                 # 단위 · 속성 기반 · 아키텍처 피트니스 · 회귀 테스트 스위트
├── tips/                      # 도서별 환경 가이드 및 doctree @snippet 레지스트리
├── sample/                    # [실험 설계 중] 표본 기반 전사 검증 데이터 및 재실험 보고서
├── 실험방법참고.md            # 현행 2단 전사 파이프라인 검증 핵심 문헌 8편 (서지 감사 정화 정본)
└── docs/
    ├── MASTER_REFERENCE_AND_EXPERIMENTS.md  # 상세 아키텍처 · 시나리오 · 실험 문헌 통합 아카이브
    └── docsync/                             # 표준 사실 원장(facts.v1.json) · 검증 리포트(VERIFICATION.md)
```

---

## 3. 빠른 시작

### 환경 준비 및 학습자 일상 실습 (`Kata`)

```bash
# 1. 가상환경 구성 및 테스트 스위트 검증
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m pytest scripts/tests -q

# 2. 학습자 일상 실습 실행 · 검증 · 초기화 · 위치 조회 · 스니펫 점검
./scripts/hc run   practice/<도서>/<장>/<항목>      # 작성한 main.py 실행
./scripts/hc test  practice/<도서>/<장>/<항목>      # pytest test_main.py 검증
./scripts/hc reset practice/<도서>/<장>/<항목>      # .skeleton/ 원본 스켈레톤 복원
./scripts/hc locate <도서> <페이지>                 # 도서 페이지 대응 실습 경로 조회
./scripts/hc snippets --status                      # doctree @snippet 검증 현황 확인
```

### 실습 생성 · 선별 합성 · 검증 정답지 공급 (`scripts/hc`)

```bash
# 3. 실습 생성 및 무결성 동기화
./scripts/hc sync                                   # validate -> generate -> frontmatter -> extlibs -> audit
./scripts/hc validate --run                         # 스키마·구문 + 참조 코드 실실행 및 출력 대조
./scripts/hc generate --all                         # practice/ 실습 패키지 원자 생성 + doctree practice 보강
./scripts/hc audit --run-tests                      # 누락·구문·배치 ruff·pytest 전수 감사

# 4. 중복 폴백 정리 및 선별 합성 (hc curate)
./scripts/hc curate status                          # 트랙별 고유 원문 · 중복 폴백 · 보류 현황
./scripts/hc curate prune --all --generate          # 규칙 폴백·저품질 스텁·2건 중복을 content_data_pending/로 무손실 격리
./scripts/hc curate synthesize <도서> --limit 20 --workers 4 --generate  # 원서 코드 우선 선별 + 4계층 게이트 합성

# 5. 검증 정답지 공급 계약 (hc golden)
./scripts/hc golden mutate --all --min-score 80     # Gate 4: 공용 mut-audit.py 기반 추상 구문 트리 변이 살해율 실측
./scripts/hc golden status                          # VERIFIED / PENDING_REVIEW / OUTDATED 및 변이 점수 요약
./scripts/hc golden review-sheet --output exports/golden_review_sheet.md
./scripts/hc golden approve --all-passing --reviewer <이름> --min-score 80
./scripts/hc golden export --output exports/golden_pack.v1.json
./scripts/hc golden verify-pack exports/golden_pack.v1.json
```

---

## 4. 문서 지도

| 문서 | 경로 | 내용 |
| :--- | :--- | :--- |
| **트랙 규격 · 마스터 아카이브** | [`docs/MASTER_REFERENCE_AND_EXPERIMENTS.md`](docs/MASTER_REFERENCE_AND_EXPERIMENTS.md) | 워크스페이스 규격, `ITEM` 스키마, 5대 도메인 계층 아키텍처, `hc` 명령어, 13대 시나리오, 보류 중 실험 설계 원문 |
| **트랙 설정 매니페스트** | [`.doctree-track.yaml`](.doctree-track.yaml) | `freeride` 트랙 언어·진입점(`scripts/hc`)·실행기(`runner`)·비추적 규칙 정본 |
| **표준 검증 리포트** | [`docs/docsync/VERIFICATION.md`](docs/docsync/VERIFICATION.md) | `docsync v2` 사실 원장(`facts.v1.json`) 기반 기계 실측 검증 요약 |
| **검증 핵심 문헌 (8편)** | [`실험방법참고.md`](실험방법참고.md) | 적대적 서지 감사 정화 이후 웹 교차 검증을 통과한 현행 2단 전사 파이프라인 핵심 8편 |
| **2단 전사 재실험 보고서** | [`sample/FINAL_EXPERIMENT_REPORT.md`](sample/FINAL_EXPERIMENT_REPORT.md) | 5개 라운드 100쪽 대응표본 실측 결과 및 보류 판정 근거 (인간 정답지 `0쪽` 한계 명시) |
| **코드 스니펫 레지스트리** | [`tips/snippets.md`](tips/snippets.md) | `doctree @snippet` 검증 상태 색인 |
| **전체 문서 디렉터리** | [`docs/`](docs/) | 마스터 아카이브 및 `docsync` 산출물 전체 |

> 실험 설계·문헌 자료(`docs/MASTER_REFERENCE_AND_EXPERIMENTS.md`, `실험방법참고.md`, `sample/FINAL_EXPERIMENT_REPORT.md`)는 **실험 설계 중(보류)** 상태로 보존되며, 벤치마크 난이도 보정 및 외부 정본 대조 기준 확정 후 재개 여부를 판단합니다.

---

## 5. 적용 경계 및 라이선스

- **상용 도서 비추적 경계**: `contents/`, `content_data/`, `content_data_pending/`, `exports/`, `golden_registry.json`, 상용 도서 `practice/<도서>/` 및 `scripts/<도서>/`는 저작권·로컬 격리 원칙에 따라 `.gitignore`로 제외하며 공개 저장소에 추적하지 않습니다.
- **공급 모듈 경계**: 본 저장소는 실습 생성, 5계층 품질 검증, `golden_pack.v1.json` 표준 계약 내보내기·무결성 검증까지만 담당합니다. 외부 소비·환류 계층은 내부 파이썬 코드를 임포트하지 않고 파일 계약만 읽기 전용으로 소비합니다.
- **실험 보류 경계**: 광학 문자 인식·시각-언어 모델 2단 전사 검증 및 폐루프 환류 실험은 인간 정답지 `0쪽`과 실험 설계 보류 상태로, 본 저장소에서 전사 정확도 향상을 주장하지 않습니다.
- **라이선스**: `AGPL-3.0-only` ([LICENSE](LICENSE)).

<!-- BEGIN EXTERNAL_LIBRARIES -->
<!-- `hc extlibs` 실행 시 외부·표준 라이브러리 색인이 이 블록에 자동 갱신됩니다. -->
<!-- END EXTERNAL_LIBRARIES -->
