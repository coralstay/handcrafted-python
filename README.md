# handcrafted-python

파이썬·인공지능 핵심 개념을 직접 손코딩(`Kata`)하며 `pytest`로 체득하고, 5계층 검증 게이트를 통과한 고유 실습을 불변 표준 계약(`golden_pack.v1.json`)으로 공급하는 **[`freeride`](https://github.com/coralstay/freeride) 핸드크래프트 트랙 저장소**입니다.

> [!WARNING]
> **실험 상태: 실험 설계 중 (보류 / 재설계 대기)**  
> 본 저장소에 포함된 ① 광학 문자 인식(`OCR`)·시각-언어 모델(`VLM`) 2단 전사 검증 실험과 ② 검증 정답지 기반 폐루프(`Closed-Loop`) 코드 생성·리뷰 환류 실험은 현재 **실험 설계 중(임시 보류)** 상태입니다. 실험 타당성·벤치마크 난이도 보정·평가 기준이 확정되기 전까지 실험용 기능은 참고·보존 목적으로만 유지하며, 본 저장소(`freeride` 계열)는 **실습(Kata) 생성 및 검증 정답지 공급 모듈** 경계로만 모듈화해 관리합니다.

---

## 1. 공개 트랙 및 모듈 경계

- **공개 자체 집필 트랙 (`git` 추적 · 보호 대상)**
  - `practice/CPython-앤-AI-툴콜링-핸드크래프티드/` (`18`개 항목 — CPython 객체·바이트코드·디스크립터·제너레이터·에이전트 툴콜링·PEP 아키텍처)
  - `practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/` (`21`개 항목 — NumPy 스트라이드·Polars/Arrow·Scikit-Learn 규약·PyTorch Autograd/Attention/KV-Cache·Pydantic v2/FastAPI)
- **상용 도서 기반 트랙 (로컬 전용 · `.gitignore` 제외)**
  - `contents/`, `content_data/`, `content_data_pending/`, `exports/`, `golden_registry.json`, 상용 도서 `practice/<도서>/` 및 `scripts/<도서>/`는 저작권·로컬 격리 원칙에 따라 공개 저장소에 추적하지 않습니다.
- **모듈 경계 (`freeride` 공급 모듈)**
  - 본 저장소는 **실습 생성 + 5계층 검증 + `golden_pack.v1.json` 표준 계약 내보내기/무결성 검증**까지만 책임집니다.
  - 외부 소비·환류 실험 계층은 내부 파이썬 코드를 임포트하지 않고 `golden_pack.v1.json` 파일 계약만 읽기 전용으로 소비합니다.

---

## 2. 디렉터리 구조

```text
handcrafted-python/
├── practice/                  # 학습자 손코딩 실습 폴더 (README.md · PITFALLS.md · main.py · test_main.py · .skeleton/)
├── content_data/              # 활성 실습 중간결과물(IR) (.txt) [로컬 전용]
├── content_data_pending/      # 중복 폴백·저품질 스텁 무손실 보류 폴더 [로컬 전용]
├── contents/                  # 원본 PDF 및 페이지별 전사 산출물 [로컬 전용]
├── exports/                   # Gate 5 리뷰 시트 및 golden_pack.v1.json 산출물 [로컬 전용]
├── scripts/
│   ├── hc                     # 통합 명령줄 인터페이스(CLI) 진입점
│   ├── handcrafted/           # 코어 패키지 (exercises · cli · services · domain · adapters · statistics · metrics)
│   └── tests/                 # 단위 · 속성 기반 · 아키텍처 피트니스 · 회귀 테스트 스위트
├── tips/                      # 도서별 환경 가이드 및 doctree @snippet 레지스트리
├── sample/                    # [실험 설계 중] 표본 기반 OCR/VLM 전사 검증 데이터
└── docs/
    └── MASTER_REFERENCE_AND_EXPERIMENTS.md  # 상세 아키텍처 · 시나리오 · 실험 문헌 통합 아카이브
```

---

## 3. 빠른 시작 및 주요 명령어 (`scripts/hc`)

### 3.1 환경 준비 및 품질 검증
```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m pytest scripts/tests -q
```

### 3.2 학습자 일상 실습 (`Kata`)
```bash
./scripts/hc run   practice/<도서>/<장>/<항목>      # 작성한 main.py 실행
./scripts/hc test  practice/<도서>/<장>/<항목>      # pytest test_main.py 검증
./scripts/hc reset practice/<도서>/<장>/<항목>      # .skeleton/ 원본 스켈레톤 복원
./scripts/hc locate <도서> <페이지>                 # 도서 페이지 대응 실습 경로 조회
./scripts/hc snippets --status                      # doctree @snippet 검증 현황 확인
```

### 3.3 실습 생성 및 무결성 동기화
```bash
./scripts/hc sync                                   # validate -> generate -> frontmatter -> extlibs -> audit
./scripts/hc validate --run                         # 스키마·구문 + 참조 코드 실실행 및 출력 대조
./scripts/hc generate --all                         # practice/ 실습 패키지 원자 생성 + doctree practice 보강
./scripts/hc audit --run-tests                      # 누락·구문·배치 ruff·pytest 전수 감사
```

### 3.4 중복 폴백 정리 및 선별 합성 (`hc curate`)
```bash
./scripts/hc curate status                          # 트랙별 고유 원문 · 중복 폴백 · 보류 현황
./scripts/hc curate prune --all --generate          # 규칙 폴백·저품질 스텁·2건 중복을 content_data_pending/로 무손실 격리
./scripts/hc curate synthesize <도서> --limit 20 --workers 4 --generate  # 원서 코드 우선 선별 + 4계층 게이트 합성
```

### 3.5 검증 정답지 공급 계약 (`hc golden`)
```bash
./scripts/hc golden mutate --all --min-score 80     # Gate 4: 공용 mut-audit.py 기반 AST 변이 살해율 실측
./scripts/hc golden status                          # VERIFIED / PENDING_REVIEW / OUTDATED 및 변이 점수 요약
./scripts/hc golden review-sheet --output exports/golden_review_sheet.md
./scripts/hc golden approve --all-passing --reviewer <이름> --min-score 80
./scripts/hc golden export --output exports/golden_pack.v1.json
./scripts/hc golden verify-pack exports/golden_pack.v1.json
```

---

## 4. 5계층 품질 검증 체계

| 계층 | 검증 대상 | 구현 위치 |
|:---|:---|:---|
| **Gate 1 (정적 · 보안)** | 구문(`ast.parse`), 6줄 이상, 함수/클래스 필수, 보일러플레이트·외부 입출력·동적 실행(`eval`/`exec`/`shell=True`)·`load_main` 재정의 차단 | `scripts/handcrafted/exercises/synth_gate.py` |
| **Gate 2 (구조 중복 차단)** | 리터럴 정규화 `Abstract Syntax Tree` SHA-256 지문 기반 0% 중복 · 저품질 스텁 격리 | `scripts/handcrafted/exercises/dedup.py` |
| **Gate 3 (실실행 · 단위 테스트)** | 격리 임시 디렉터리에서 `main.py` 표준 출력 캡처 및 `pytest` 통과 | `scripts/handcrafted/exercises/synth_gate.py` |
| **Gate 4 (AST 변이 테스트)** | 공용 `dev-tools/engineering-baselines/mut-audit.py` 기반 변이 살해율 `>= 80%` 검증 | `scripts/handcrafted/exercises/mutation_gate.py` |
| **Gate 5 (사람 승인 · 해시 봉인)** | `PENDING_REVIEW → VERIFIED → OUTDATED` 변조 감지 및 `golden_pack.v1.json` SHA-256 봉인 | `scripts/handcrafted/exercises/golden_registry.py`, `golden_pack.py` |

---

## 5. 실험 관련 문서 (실험 설계 중)

> [!NOTE]
> 아래 실험 설계·문헌 자료는 **실험 설계 중(보류)** 상태로 보존되어 있으며, 향후 벤치마크 난이도 보정 및 외부 정본 대조 기준이 확정된 뒤 재개 여부를 판단합니다.

- **상세 아키텍처 · 13대 시나리오 · OCR/VLM 전사 실험 원문 아카이브**: [docs/MASTER_REFERENCE_AND_EXPERIMENTS.md](./docs/MASTER_REFERENCE_AND_EXPERIMENTS.md)
- **학술 참고 문헌 82편 × 코드베이스 매핑**: [실험방법참고.md](./실험방법참고.md)

<!-- BEGIN EXTERNAL_LIBRARIES -->
<!-- `hc extlibs` 실행 시 외부·표준 라이브러리 색인이 이 블록에 자동 갱신됩니다. -->
<!-- END EXTERNAL_LIBRARIES -->
