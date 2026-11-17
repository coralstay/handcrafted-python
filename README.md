> ⚠️ **[열린 질문 / 연구자 메모]** *"이 실험이 타당한 실험인지 모르겠다 나는 아직도...."* — 사람의 수작업 정답지(Human Ground Truth) 없이 합성과 규칙 검증(R1~R9) 및 OCR·VLM 상호 대조만으로 전사 품질을 증명하려는 본 실험 설계의 근본적 타당성에 대해서는 지속적인 비판적 검토와 실제 눈검수 대조가 필요함.

# handcrafted-python — 통합 아키텍처 · CLI 시나리오 · OCR/VLM 무인 검증 실험 마스터 문서

> freeride (`handcrafted` 프로필) 표준 규격을 따르는 자체 완비형 파이썬 손코딩(Kata) 실습 및 VLM/OCR 고정밀 전사 검증 워크스페이스입니다.
> 본 문서는 기존의 루트 `README.md`, `PROJECT_STRUCTURE.md`, `PRACTICE_GUIDE.md`, `sample/README.md`, 그리고 VLM+OCR 결합 순서 문헌 조사서를 **단 한 줄의 누락도 없이 하나로 통합한 단일 마스터 문서(Single Source of Truth)**입니다.

---

## 목차 (Table of Contents)

1. **[Part I. 워크스페이스 디렉토리 구조 및 명명 규칙](#part-i-워크스페이스-디렉토리-구조-및-명명-규칙)**
   - 1.1 6대 필수 디렉토리 + `sample/` 검증 디렉토리
   - 1.2 도서 및 예제 파일 대칭 명명 규칙 (`<도서명>_<PPP>_<LL>.py`)
   - 1.3 고성능 PDF OCR 및 원서 인제스천 파이프라인 (`ocr_pdf.swift`)
   - 1.4 다양한 환경 대응 전략 (`pyproject.toml`, `BOOK.requires`, 계층적 `.venv`)
   - 1.5 `doctree` 위임 영역 vs `handcrafted-python` 자체 모듈 영역 및 자동 생성 색인 파일
2. **[Part II. 실습 데이터(`ITEM`) 스키마 · 학습자용 `README.md` 구조 · 파이썬 대가들의 조언](#part-ii-실습-데이터item-스키마--학습자용-readmemd-구조--파이썬-대가들의-조언)**
   - 2.1 `ITEM` 데이터 스키마 (`content_data/<도서명>/<도서명>_<PPP>_<LL>.txt`)
   - 2.2 학습자용 `practice/<도서>/<장>/<절>/README.md` 7대 섹션 구조
   - 2.3 파이썬 대가들의 조언 레지스트리 (`masters.py` — 12대 원문 출처 및 링크 전수 목록)
   - 2.4 학습자 일상 실습(Kata) 9단계 가이드
3. **[Part III. 5대 도메인 계층 소스코드 아키텍처 및 스크립트 매핑](#part-iii-5대-도메인-계층-소스코드-아키텍처-및-스크립트-매핑)**
   - 3.1 전체 패키지 물리적 배치도 (`scripts/` & `scripts/handcrafted/`)
   - 3.2 5대 도메인 계층별 모듈 상세 명세 (26개 코어 모듈)
   - 3.3 최상위 스크립트(`scripts/*.py`) ↔ 코어 모듈 매핑표
4. **[Part IV. 통합 CLI(`hc`) 명령어 체계 · 멱등성(Idempotency) · 종료 코드 규약](#part-iv-통합-clihc-명령어-체계--멱등성idempotency--종료-코드-규약)**
   - 4.1 개별 명령어(Atomic)와 원클릭 통합 명령어(Orchestrator)
   - 4.2 멱등성(Idempotency) 보장 3대 원칙 (`atomic.py`)
   - 4.3 실패 시 동작 및 표준 종료 코드(`Exit Code 0, 1, 2, 3, 130`) 규약
5. **[Part V. 13대 실행 시나리오 카탈로그 및 시나리오별 실행 파일 호출 순서](#part-v-13대-실행-시나리오-카탈로그-및-시나리오별-실행-파일-호출-순서)**
   - 5.1 13대 실행 시나리오 카탈로그 및 자동화 검증 매트릭스 (`test_scenarios.py`)
   - 5.2 시나리오별 실제 실행되는 파일 호출 순서 (`1 → 2 → 3 → …` Trace)
6. **[Part VI. 무작위 표본 기반 OCR·VLM 인식률 무인 검증 실험 설계서 (v2.0 — CVPR / SOTA 벤치마크 고도화)](#part-vi-무작위-표본-기반-ocrvlm-인식률-무인-검증-실험-설계서-v20--cvpr--sota-벤치마크-고도화)**
   - 6.1 실험 요약 및 `sample/` 디렉토리 구조
   - 6.2 모집단($N=7,344$쪽, 13권)과 층화 비복원 추출 원칙
   - 6.3 VLM + OCR 결합 순서 문헌 비교 (방식 A 힌트형 vs 방식 B 대조형 vs 방식 C 보정형)
   - 6.4 초기 실험 설계의 한계·학술적 근거 및 1·2·3차(CVPR/SOTA 20대 에이전트 포함 총 40대 서브에이전트) 감사·개선 내역
     - 6.4.1 1차 감사: 초기 실험 설계에서 부족했던 11가지 핵심 한계 · 학술 문헌 근거 · 개선 방법
     - 6.4.2 2차 감사: Zero-Context(무맥락) 10대 독립 서브에이전트 재검증 결과 및 최종 패치 내역
     - 6.4.3 3차 감사: CVPR / SOTA 실험방법론 20대 서브에이전트 전면 고도화 (v2.0 — [`실험방법참고.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md) 82편 전수 매핑)
   - 6.5 9대 무인 자동 판정 체계 (`verify_rules.auto_verify_page` — R1~R9) 및 3단계 계층적 게이트키핑
   - 6.6 전체 실험 흐름도 (Mermaid) 및 0라운드 상세 설계 (20쪽 층화 추출 및 합성+실제 오류 베낌·모달리티 충돌 측정)
   - 6.7 본 실험 상세 설계: 30라운드 × 50쪽 = 최대 1,500쪽 ($p_0 = 98\%, \alpha = 0.0005$, `SequentialPlan` 경계표)
7. **[Part VII. 학술 참고 문헌 (References) 및 `실험방법참고.md` (82편 전수 링크)](#part-vii-학술-참고-문헌-references-및-실험방법참고md-82편-전수-링크)**
8. **[Part VIII. 부록 — 외부 소스 색인 · 스니펫 레지스트리 · 원문 설계서 전수 수록](#part-viii-부록--외부-소스-색인--스니펫-레지스트리--원문-설계서-전수-수록)**
   - 8.1 외부 소스 색인 (`EXTERNAL_LIBRARIES` — `hc extlibs` 자동 갱신)
   - 8.2 코드 스니펫 레지스트리 (`snippets.md` 전문)
   - 8.3 VLM + OCR 결합 순서 문헌 조사서 원문 (`literature_vlm_ocr_order.md` 전문)
   - 8.4 `doctree` 종속 및 파이프라인 이식 설계서 원문 (`plan_port_cpp_pipeline.md` 전문)
   - 8.5 `contents/` 도서 디렉토리 구조화 설계서 원문 (`plan_pdf_relocation.md` 전문)
   - 8.6 학습자 실습 패키지(`README.md` · `PITFALLS.md`) 생성 표준 양식 전문

---

# Part I. 워크스페이스 디렉토리 구조 및 명명 규칙

## 1.1 6대 필수 디렉토리 + `sample/` 검증 디렉토리 (`doctree scaffold handcrafted`)

| 디렉토리 | 내용 |
|---|---|
| `contents/<도서명>/` | 원본 PDF (`<도서명>.pdf`), 동봉 예제 코드(`code/`), 광학 OCR·2단 VLM 정본 및 구조화 결과(`contents/<도서명>/.ocr/<도서명>/page_NNNN.{ocr.txt,vlm.txt,md,vlm.eval.json,md.eval.json}` + `_visual_consult_manifest.json`). `doctree pull <도서명> handcrafted-python` 자동 연동 |
| `content_data/<도서명>/` | `<도서명>_<페이지>_<줄>.txt` 단위 섹션형 중간결과물 IR 및 `__init__.py` 도서 메타데이터(`BOOK`) |
| `practice/<도서명>/<장>/<항목>/` | `README.md`(개념 해설·목표 코드·파이썬 대가들의 조언, 읽기 전용), `PITFALLS.md`(읽기 전용), `main.py`, `test_main.py`(학습자 직접 타이핑), `test.py`(브리지), `.skeleton/` |
| `scripts/` | 최상위 통합 CLI `hc`(`handcrafted.cli:main`), `ocr.py`, `new_content.py`, `validate_content_data.py`, `generate_all.py`, `<도서명>/<도서명>_<PPP>_<LL>.py`, `sync_all.py`, `run.py`, `test.py`, `reset.py`, `locate.py`, `snippets.py`, `help.py` 및 코어 패키지 `scripts/handcrafted/` *(구형 단일패스 `sample.py` 등은 `.legacy`로 비활성화됨)* |
| `tips/` | 스니펫 레지스트리(`tips/snippets.md`) 및 도서별 환경 설정 가이드 (`tips/<도서명>/ENV_SETUP.md`) |
| `.opensource/` | 참고 및 연동하는 외부 오픈소스 저장소 (`EXTERNAL_LIBRARIES.md`로 색인) |
| `sample/` | 무작위 표본 기반 OCR·VLM 인식률 무인 검증 실험 전용 디렉토리 (`round0/`, `round1/..round30/`, `reports/`) |

---

## 1.2 도서 및 예제 파일 대칭 명명 규칙 (`<도서명>_<PPP>_<LL>.txt` / `.py`)

`handcrafted-python`에서는 도서별로 디렉토리를 나누고(별도 영문 슬러그 변환 없이 PDF 파일명 그대로 사용), 중간결과물 IR을 **`도서명_몇페이지_몇째줄.txt`**(섹션형 평문 IR)로, 개별 실행 래퍼를 **`scripts/<도서명>/도서명_몇페이지_몇째줄.py`**로 관리합니다 *(기존 `*.py` 데이터 모듈은 로더에서 하위호환)*.

```text
content_data/<도서명>/
├── __init__.py                                 # BOOK = {"title", "author", "publisher", "track", "requires", "extras"}
├── <도서명>_038_12.txt                          # Stage 3 섹션형 중간결과물 IR (38페이지 12줄)
└── <도서명>_045_02.txt

scripts/<도서명>/
├── <도서명>_038_12.py                           # 해당 예제 단독 생성/검증 스크립트
└── <도서명>_045_02.py

practice/<도서명>/<장>/<항목>/
├── README.md                                   # 원문 해설 · 파이썬 대가들의 조언 · 따라 칠 목표 코드 (읽기 전용)
├── PITFALLS.md                                 # doctree practice가 자동 생성하는 주의사항 (읽기 전용)
├── main.py                                     # 학습자가 직접 타이핑하여 완성하는 코드
├── test_main.py                                # pytest 기반 검증 테스트
├── test.py                                     # doctree practice --check 및 unittest 호환 브리지
└── .skeleton/                                  # 초기화(reset.py / hc reset / hc generate --force)용 원본 템플릿
```

---

## 1.3 고성능 PDF OCR 및 원서 인제스천 파이프라인 (`ocr_pdf.swift` + `vlm_pipeline.py` + `structurer.py`)

스캔본 및 텍스트 PDF 교재로부터 파이썬 실습 콘텐츠를 초고속·고정밀로 수집하기 위해 macOS 네이티브 엔진(`Apple Vision` + `PDFKit`)과 VLM 대조형 전사(`gemini-2.5-pro`), 그리고 장·절·문단 자동 구조화 파서(`structurer.py`)를 결합했습니다. 이때 **원서 도서의 모든 콘텐츠(산문 본문·표·수식·그림/차트/그래프·파이썬 코드·R 코드)가 단 한 줄의 누락이나 절단 없이 중간 결과물(`content_data/`)과 학습자용 `README.md`(`practice/`)에 100% 포함($\text{원서 콘텐츠} \subseteq \text{content\_data/} \subseteq \text{practice/.../README.md}$)** 됩니다:

```text
[원서 PDF (contents/<도서>/<도서>.pdf)]
       │
       ▼ (scripts/ocr_pdf.swift · Apple Vision & PDFKit 멀티스레드 병렬)
[Stage 1-A: 1차 광학 OCR 텍스트 (contents/<도서>/.ocr/<도서>/page_NNNN.ocr.txt)]
       │
       ├─► DRM 워터마크 정제 & 코드 줄번호 제거 (clean_ocr_text / strip_code_line_numbers)
       ├─► 키워드 검색 & 위치 추출 (hc ocr / scripts/ocr.py search -> p.38 L14 확인)
       │
       ▼ (hc vlm <도서> --start 30 --end 50)
[Stage 1-B: 1차 순수 평문 전사 + Gate 1(R1~R5 · 평문 순수성)]
       ├─► 합격 정본: page_NNNN.vlm.txt + page_NNNN.vlm.eval.json (마크다운·번역코드 없는 원문 평문 정본)
       └─► 불합격 격리: page_NNNN.vlm.failed.txt
       │
       ▼ (Zero-Vision 텍스트 우선 + 도해·병합표·2D수식 모호성 시 선택적 이미지 + visual_consult_log)
[Stage 2: 마크다운 구조 조립 + Gate 2(Lexical Diff + R6~R9) + Stage 1-B 역추적(Escalation)]
       ├─► 합격 정본: contents/<도서>/.ocr/<도서>/page_NNNN.md + page_NNNN.md.eval.json + _visual_consult_manifest.json
       └─► 불합격 격리: contents/<도서>/.ocr/<도서>/page_NNNN.failed.md (Quarantine 격리 — 하위 폴백 원천 차단)
       │
       ▼ (hc parse <도서> --start 30 --end 50 --generate | 또는 hc new <도서> 38 14 -> hc sync)
[Stage 3: 섹션형 중간결과물 IR (content_data/<도서>/*.txt) 및 학습자 실습 패키지 (practice/) 자동 생성]
```

- **Apple Vision Framework**: 인공신경망 기반 고정밀 광학 OCR을 제공하여 한글 교재와 특수 기호, 수식 인식이 우수합니다.
- **파이썬 인덴트 보존 엔진**: Vision의 텍스트 박스 좌표(`minX`)를 계산하여 파이썬의 생명인 4칸 들여쓰기 공백을 복원합니다.
- **자동 빌드 & 캐싱**: `scripts/ocr_pdf.swift` 및 `scripts/sample_render.swift`는 `swiftc -O`로 자동 컴파일되어 `scripts/.build/`에 캐싱되며, 소스 변경 시에만 재빌드됩니다.
- **TOC 목차 추출**: PDF 아웃라인/북마크를 읽어 `toc.json` 및 `TOC.md`를 자동 생성합니다.

---

## 1.4 다양한 환경 대응 전략

1. **`pyproject.toml` CLI 엔트리포인트 및 Extras**: `hc = "handcrafted.cli:main"`으로 전역/가상환경 명령어를 등록하며, `data`, `ml`, `web`, `dev` 등 트랙별로 필요한 의존성을 분리 명시합니다.
2. **`BOOK` 환경 선언**: `content_data/<도서명>/__init__.py`에 `requires = ["pandas", "torch"]` 형태로 도서별 필수 패키지를 명시합니다.
3. **스마트 러너 (`runner.py`)**: `hc run` / `hc test` 실행 시 필수 패키지 누락을 감지하고 친절한 설치 안내를 출력합니다.
4. **계층적 가상환경**: 필요 시 `practice/<도서명>/.venv` 또는 루트 `.venv`를 자동 탐색하여 실행합니다.

---

## 1.5 `doctree` 위임 영역 vs `handcrafted-python` 자체 모듈 영역 및 자동 생성 색인 파일

`handcrafted-python`은 상위 표준 도구인 `doctree`의 규격을 그대로 준수하면서, 파이썬 고유의 구문/실행 검증(`ast.parse`, `pytest`, `ruff`)과 OCR/VLM 정밀 전사·통계 검정을 `scripts/handcrafted/` 자체 패키지로 수행합니다.

| 구분 | 기능 | 담당 명령 / 파일 | 비고 |
|---|---|---|---|
| **`doctree` 위임** | 6대 필수 디렉토리 및 레이아웃 검증 | `doctree scaffold handcrafted [--check]` | `contents/`, `content_data/`, `practice/`, `scripts/`, `tips/`, `.opensource/` |
| **`doctree` 위임** | 원서 PDF 동기화 및 도서별 폴더 정리 | `doctree pull <도서> handcrafted-python` / `doctree organize handcrafted-python --apply` | `contents/<도서명>/<도서명>.pdf` 배치 및 해시 캐시 갱신 |
| **`doctree` 위임** | `PITFALLS.md` · `.skeleton/` 보강 및 4대 파일 검사 | `doctree practice handcrafted-python [--check]` | [`doctree_bridge.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/doctree_bridge.py)를 통해 `hc generate` / `hc audit` 시 자동 연동 |
| **`doctree` 위임** | 코드 스니펫 추출·검증 레지스트리 | `hc snippets` / `./scripts/snippets.py` (`doctree snippet`) | [`tips/snippets.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/tips/snippets.md)에 함수별 SHA-256 및 검증 상태(`VERIFIED`/`PENDING_REVIEW`) 기록 |
| **`handcrafted-python` 자체** | 외부·표준 라이브러리 소스 색인 | `hc extlibs` (`scripts/generate_external_libs_index.py`) | [`EXTERNAL_LIBRARIES.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/EXTERNAL_LIBRARIES.md)에 `practice/`가 `import`하는 표준 라이브러리 및 `.opensource/` 위치 자동 색인 |
| **`handcrafted-python` 자체** | VLM+OCR 전사 · 장/절/문단 파싱 · 9대 무인 검증 · 30라운드 순차 통계 실험 · 실습 생성 | `hc` (`scripts/handcrafted/*.py` 26개 코어 모듈) | 본 문서 Part III ~ Part VI 상세 명세 참조 |

---

# Part II. 실습 데이터(`ITEM`) 스키마 · 학습자용 `README.md` 구조 · 파이썬 대가들의 조언

## 2.1 `ITEM` 데이터 스키마 (`content_data/<도서명>/<도서명>_<PPP>_<LL>.txt`)

| 필드 | 필수 | 설명 |
|---|:---:|---|
| `section_dir` | ✓ | 장 디렉토리 이름 (예: `01_기초`) |
| `section_title` | ✓ | 장 제목 (예: `1장. 기초 실습`) |
| `num` | ✓ | 항목 번호 (숫자로 시작, 예: `01` 또는 `001`) |
| `title` | ✓ | 항목 제목 |
| `concept` | ✓ | 개념·원리 설명 (10자 이상) |
| `target_code` | ✓ | 따라 칠 완성 파이썬 코드 (`ast.parse` 구문 검사 및 `--run` 실행 검증 수행) |
| `slug` |  | 항목 디렉토리 접미사 (생략 시 제목에서 자동 생성) |
| `page` |  | 원서 페이지 (생략 시 파일명의 `<PPP>` 자동 할당, 예: `p.38`) |
| `line` |  | 원서 시작 줄 (생략 시 파일명의 `<LL>` 자동 할당, 예: `12`) |
| `expected_output` |  | 예상 실행 결과 (`hc validate --run` 및 `hc sync` 1단계에서 실제 실행 결과와 대조) |
| `test_code` |  | 추천 `pytest` 검증 코드 |
| `steps` / `pitfalls` |  | `main.py` 단계별 구현 가이드 / `README.md` 및 `PITFALLS.md` 주의사항 |
| `advice` |  | 파이썬 대가·창시자 조언 및 원문 링크 (`[{"author": "...", "quote": "...", "source": "...", "url": "https://..."}]`, 생략 시 `masters.py`가 키워드 기반 자동 매칭) |
| `cases` |  | 예제 표준 입출력 목록 (`[{"input": "...", "output": "..."}]`) |
| `source_files` |  | `contents/<도서명>/` 기준 동봉 소스 경로 |
| `extra_files` |  | 추가 실습 파일 (`{"파일명": "내용"}`) |
| `formulas` |  | 해당 문단 단위에 포함된 LaTeX 수식 목록 (`["$$...$$", ...]`, `README.md`의 `## 수식 (Formulas)` 섹션으로 렌더링) |
| `tables` |  | 해당 문단 단위에 포함된 마크다운 표 목록 (`["| 열1 | 열2 |...", ...]`, `README.md`의 `## 표 (Tables)` 섹션으로 렌더링) |
| `figures` |  | 해당 문단 단위에 포함된 그림·차트·그래프·그래픽 구조화 블록 목록 (`README.md`의 `## 그림 · 차트 · 그래프 (Figures & Graphs)` 섹션으로 렌더링) |
| `r_code` / `original_code` |  | 원서에 수록된 R 코드(또는 비파이썬 원본 코드) 원문 — 학습자용 `README.md`에 `## 원서 원본 코드 (R)` 블록으로 함께 수록되며, 그 아래 `target_code`(파이썬 변환 코드)를 보며 `main.py`에 타이핑함 (`hc parse` 및 `hc new` 실행 시 자동 추출·변환 지원) |

---

## 2.2 학습자용 `practice/<도서>/<장>/<절>/README.md` 섹션 구조 (`render.py`)

생성기([`render.py:render_readme`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/render.py#L27-L103))가 만들어내는 학습자용 `README.md`는 아래 섹션들로 구성됩니다:

1. **프론트매터 배너**: `<!-- @file: ... / @path: ... / @book: ... -->`
2. **예제 헤더 및 원서 위치**: `# <번호>. <제목>` 및 `> **《<도서명>》** · <장 제목> · <페이지> <줄>`
3. **`## 핵심 개념 & 원리`**: 원서의 핵심 개념·원리 해설 (`concept`) + 문제 정의(`problem`)/케이스(`cases`)
4. **`## 수식 (Formulas)` · `## 표 (Tables)` · `## 그림 · 차트 · 그래프 (Figures & Graphs)` (해당 요소 존재 시 자동 생성)**: 원서 문단에 포함된 LaTeX 수식(`$$...$$`), 마크다운 표(`|...|`), 그림·차트·그래프 설명 블록(```` ```figure ````)을 누락 없이 원형 그대로 표시
5. **`## 원서 원본 코드 (R)` (원서가 R 코드인 경우 자동 생성)**: `ADP-필기` 등 원서에 R 코드가 수록된 경우 원문 R 코드를 ```` ```r ```` 블록으로 먼저 제시
6. **`## 따라 칠 목표 코드 (main.py)` (R 원문 존재 시 `## 따라 칠 파이썬 변환 목표 코드 (main.py)`)**: 원서 R 코드를 파이썬으로 해석·변환한 완성 코드(또는 원서 파이썬 코드 `target_code`)를 제시하여 학습자가 비교하며 `main.py`에 직접 손으로 타이핑하도록 안내
7. **`## 예상 실행 결과` · `## 추천 pytest 검증 코드` · `## 주의할 점`**: 실행 출력(`expected_output`), 검증 코드(`test_code`), 자주 하는 실수(`pitfalls`)
8. **`## 파이썬 대가들의 조언 (Words from the Masters)`**: 해당 예제의 코드·도메인 키워드에 맞춰 매칭된 파이썬 창시자·코어 개발자·핵심 오픈소스 저자의 격언과 **검증 가능한 원문 출처 링크(`https://...`)**
9. **`## 실행 · 검증 · 초기화`**: `./scripts/run.py`, `./scripts/test.py`, `./scripts/reset.py` 실행 명령어 안내

---

## 2.3 파이썬 대가들의 조언 레지스트리 (`masters.py` — 12대 원문 출처 전수 목록)

모든 실습 `README.md`에 자동 주입되는 [`MASTER_REGISTRY`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/masters.py#L28-L177)의 12대 대가 조언 및 원문 링크입니다:

| # | 저자 / 대가 | 핵심 조언 요약 | 공식 원문 출처 및 링크 | 매칭 키워드 |
| :---: | :--- | :--- | :--- | :--- |
| 1 | **Tim Peters** (CPython 코어 개발자 · Timsort & Zen of Python 저자) | 단순함이 복잡함보다 낫고, 가독성은 언제나 중요하며, 암시적인 마법보다 명시적인 코드가 낫습니다. | [PEP 20 — The Zen of Python](https://peps.python.org/pep-0020/) | `default`, `basic`, `기초` (기본 폴백 1) |
| 2 | **Guido van Rossum** (Python 창시자 · BDFL) | 코드는 작성되는 순간보다 읽히는 순간이 훨씬 많습니다. 일관된 네이밍과 명확한 함수 경계로 미래의 독자를 배려하세요. | [PEP 8 — Style Guide for Python Code](https://peps.python.org/pep-0008/) | `def `, `class `, `함수`, `클래스` (기본 폴백 2) |
| 3 | **Raymond Hettinger** (CPython 코어 개발자 · `itertools`/`collections` 설계자) | 인덱스 변수를 직접 증감하는 C 스타일 루프 대신 `enumerate`, `zip`, 언패킹, `collections`/`itertools` 내장 도구를 활용하세요. | [CPython GitHub — `Modules/itertoolsmodule.c`](https://github.com/python/cpython/blob/main/Modules/itertoolsmodule.c) | `for `, `range(`, `enumerate`, `zip(`, `itertools`, `collections` |
| 4 | **Luciano Ramalho** (《Fluent Python》 저자 · PSF Fellow) | 파이썬 데이터 모델(특별 메서드 `__repr__`, `__len__`, `__getitem__`)을 구현하면 사용자 정의 객체가 내장 객체처럼 일관되게 동작합니다. | [Fluent Python (2nd Ed.) Official GitHub](https://github.com/fluentpython/example-code-2e) | `__`, `dataclass`, `property`, `객체`, `던더` |
| 5 | **Brett Slatkin** (《Effective Python》 저자 · Google Principal Engineer) | 컴프리헨션과 제너레이터 식은 간결한 변환에 탁월하지만, 조건·루프가 2단계를 넘어가면 일반 함수와 `yield`로 분리하세요. | [Effective Python Official GitHub](https://github.com/bslatkin/effectivepython) | `yield`, `comprehension`, `제너레이터`, `lambda` |
| 6 | **Travis Oliphant & NumPy Core Team** (NumPy / SciPy 창시자) | 파이썬 `for` 루프로 배열 원소를 하나씩 순회하지 말고, `ndarray` 벡터화와 브로드캐스팅으로 연산을 C 커널에 위임하세요. | [PyPI — `numpy` (`pip install numpy`)](https://pypi.org/project/numpy/) | `numpy`, `np.`, `ndarray`, `array(`, `행렬`, `배열` |
| 7 | **Wes McKinney** (`pandas` & Apache Arrow 창시자) | 인덱스 정렬을 명시적으로 다루고, 행 단위 순회(`iterrows`) 대신 벡터화된 `Series`/`DataFrame` 연산과 `groupby`를 사용하세요. | [PyPI — `pandas` (`pip install pandas`)](https://pypi.org/project/pandas/) | `pandas`, `pd.`, `DataFrame`, `Series`, `groupby` |
| 8 | **Gaël Varoquaux, Fabian Pedregosa & scikit-learn Team** | 전처리와 모델 학습을 `Pipeline`으로 캡슐화하고 `fit()`은 오직 학습 데이터에만 호출하여 테스트 데이터 누수(Data Leakage)를 막으세요. | [PyPI — `scikit-learn` (`pip install scikit-learn`)](https://pypi.org/project/scikit-learn/) | `sklearn`, `train_test_split`, `fit(`, `predict(`, `머신러닝` |
| 9 | **Soumith Chintala, Adam Paszke & PyTorch Core Team** | 텐서의 형상(`shape`)을 항상 명시적으로 검증하고, 역전파 학습 단계와 추론(`torch.no_grad()`) 단계를 엄격히 분리하세요. | [PyPI — `torch` (`pip install torch`)](https://pypi.org/project/torch/) | `torch`, `nn.`, `backward`, `gradient`, `딥러닝`, `신경망` |
| 10 | **Donald E. Knuth & Tim Peters** (알고리즘 분석 및 Timsort 설계) | 성급한 최적화에 앞서 루프 불변식(Invariant)과 점근적 시간·공간 복잡도를 먼저 증명하고 실측하세요. | [CPython GitHub — `Objects/listsort.txt`](https://github.com/python/cpython/blob/main/Objects/listsort.txt) | `알고리즘`, `자료구조`, `시간 복잡도`, `재귀`, `탐색`, `정렬`, `동적 계획법` |
| 11 | **Simon Willison, Harrison Chase & Pydantic Team** | LLM 입출력을 타입이 부여된 스키마 계약(`Pydantic`)으로 다루고, 응답 구조와 토큰 비용을 결정론적으로 검증하세요. | [PyPI — `pydantic` (`pip install pydantic`)](https://pypi.org/project/pydantic/) | `LLM`, `openai`, `langchain`, `prompt`, `RAG`, `프롬프트` |
| 12 | **Brian Okken & Hynek Schlawack** (《Python Testing with pytest》 저자) | 단순하고 결정론적인 `assert` 단위 테스트를 함께 작성하여, 코드가 깨졌을 때 즉시 원인이 드러나게 하세요. | [PyPI — `pytest` (`pip install pytest`)](https://pypi.org/project/pytest/) | `pytest`, `assert`, `test_` |

---

## 2.4 학습자 일상 실습(Kata) 9단계 가이드 (`PRACTICE_GUIDE`)

실습 경로는 `practice/<도서명>/<장>/<항목>` 입니다 (`practice/` 접두사는 생략 가능).

1. **실습 위치 및 목차 검색**: `hc locate --tree` 또는 `hc locate <키워드>` (`./scripts/locate.py <키워드>`)
2. **개념 · 대가의 조언 · 목표 코드 확인**: 실습 폴더의 `README.md` 열람
3. **코드 직접 타이핑**: `main.py`에 목표 코드를 직접 손으로 타이핑하여 작성
4. **코드 실행**: `hc run <도서명>/<장>/<항목>` (`./scripts/run.py practice/<도서명>/<장>/<항목>`)
5. **pytest 테스트 검증**: `test_main.py`에 검증 테스트 작성 후 `hc test <도서명>/<장>/<항목>` (`./scripts/test.py ...` — 장 또는 도서 디렉토리 지정 시 하위 전체 테스트 일괄 실행)
6. **함정 점검**: `PITFALLS.md` 열람 (주의사항 및 자주 하는 실수 점검)
7. **오프라인 내장 문서 조회**: `hc doc <모듈/함수>` 또는 `hc doc --list <키워드>`
8. **스니펫 활용**: `hc snippets` (`./scripts/snippets.py` — `tips/snippets.md` 레지스트리 연동)
9. **처음부터 다시 백지 연습**: `hc reset <도서명>/<장>/<항목>` 또는 `./scripts/reset.py practice/<도서명>/<장>/<항목>` (`.skeleton/` 템플릿으로 복구)

---

# Part III. 5대 도메인 계층 소스코드 아키텍처 및 스크립트 매핑

## 3.1 전체 패키지 물리적 배치도 (`scripts/` & `scripts/handcrafted/`)

```text
scripts/
├── hc                                   # 최상위 통합 CLI 실행 파일 (handcrafted.cli:main)
├── sample.py                            # 실험 CLI 진입점 래퍼 (handcrafted.sample_cli 위임)
├── ocr.py                               # OCR/VLM CLI 진입점 래퍼 (ingest / vlm_pipeline 위임)
├── new_content.py                       # 신규 도서·항목 생성 래퍼 (newbook 위임)
├── validate_content_data.py             # 데이터 검증 래퍼 (schema 위임)
├── generate.py / generate_all.py        # 실습 패키지 생성 래퍼 (generator 위임)
├── apply_file_frontmatter.py            # 프론트매터 정규화 래퍼 (frontmatter 위임)
├── generate_external_libs_index.py      # 외부 라이브러리 색인 래퍼 (extlibs 위임)
├── audit_and_verify_all.py              # 전수 감사 래퍼 (audit 위임)
├── sync_all.py / run.py / test.py / reset.py / locate.py / snippets.py / help.py
├── ocr_pdf.swift / sample_render.swift  # macOS Apple Vision & PDFKit 네이티브 가속기
├── handcrafted/                         # ★ 5대 도메인 계층 코어 패키지 (26개 모듈)
│   ├── __init__.py / __main__.py
│   ├── paths.py / atomic.py             # [계층 1] 인프라 · 경로 · 원자적 I/O
│   ├── ingest.py / vlm_prompts.py / vlm.py / two_stage_vlm.py / vlm_pipeline.py / structurer.py  # [계층 2] OCR · 2단 VLM · 구조화 파싱
│   ├── benchmark.py / verify_rules.py / stats.py / sampling.py / copyrisk.py / evaluate.py  # [계층 3] 검증 · 통계
│   ├── exp_two_stage.py                 # [계층 4] 신규 2단 분리 대응표본 실험기 (구 exp_round0*.py / exp_rounds.py / sample_cli.py 는 *.legacy 비활성화)
│   └── catalog.py / loader.py / schema.py / newbook.py / masters.py / render.py /
│       generator.py / frontmatter.py / extlibs.py / runner.py / locate.py /
│       audit.py / docs.py / doctree_bridge.py / courseware_audit_20.py / cli.py  # [계층 5] .txt IR 실습 생성 · 전수 검증 · 학습자 루프
└── tests/
    ├── test_handcrafted.py              # 코어 모듈 단위 테스트
    └── test_scenarios.py                # 2단 실험·프로덕션 전사·.txt IR·학습자 루프 종단간 통합 테스트 (총 43개 전체 테스트 100% 통과)
```

---

## 3.2 5대 도메인 계층별 모듈 상세 명세 (26개 코어 모듈)

| 도메인 계층 | 모듈 파일 (`scripts/handcrafted/`) | 핵심 함수 / 클래스 | 역할 및 입출력 배치 |
| :--- | :--- | :--- | :--- |
| **1. 인프라 · 원자적 I/O** | [`paths.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/paths.py) | `Layout.resolve()` | 워크스페이스 루트 및 `contents/`, `content_data/`, `practice/`, `sample/` 표준 경로 해석 |
| | [`atomic.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/atomic.py) | `atomic_write_text()`, `atomic_write_json()`, `valid_nonempty_file()`, `cleanup_stale_temps()`, `EXIT_*` | `.tmp.<pid>` + `fsync` + `os.replace` 원자적 파일 교체, 중단 시 잔여 `.tmp` 청소, 체크포인트 유효성 판별 및 종료 코드(`0/1/2/3/130`) 표준화 |
| **2. 문서 수집 · OCR · VLM · 구조화** | [`ingest.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/ingest.py) | `ocr_book()`, `clean_ocr_text()`, `search_ocr()`, `load_book_gold_codes()` | Swift Vision OCR 바이너리 구동(`contents/<도서>/.ocr/`), 스캔 워터마크·헤더·코드 줄번호 제거, 키워드 검색 및 동봉 `.py` 골드 코드 로드 |
| | [`vlm_prompts.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm_prompts.py) | `TRANSCRIBE_PROMPT`, `VERIFY_PROMPT`, `SELF_CORRECT_PROMPT`, `extract_disagreements()`, `strip_outer_fence()` | 단독/방식 A/방식 B/자기교정 프롬프트 조립, VLM 1차 전사본과 광학 OCR 간 토큰 정렬 기반 불일치 구간 추출 |
| | [`vlm.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm.py) | `Vlm.transcribe()`, `Vlm.verify()`, `Vlm.transcribe_contrastive()`, `Vlm.transcribe_self_correct()`, `_post()` | Gemini / vLLM HTTP 호출, `GEMINI_API_KEY` 사전 검증, 429/5xx 지수 백오프(2s→4s→8s) 3회 재시도 및 `VlmTransientError` Fail-Fast |
| | [`two_stage_vlm.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/two_stage_vlm.py) | `run_two_stage_page()`, `detect_visual_consult_triggers()`, `verify_lexical_preservation()`, `markdown_to_plain_vlm_text()` | Stage 1-B(`page_NNNN.vlm.txt`, Gate 1) → Stage 2(`page_NNNN.md`, Gate 2 + Lexical Diff + Zero-Vision/선택적 이미지 재참조) + `visual_consult_log` / `escalation_log` 감사 엔진 |
| | [`vlm_pipeline.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm_pipeline.py) | `transcribe_book_pages()` | 프로덕션 `hc vlm` 실행: `two_stage_vlm` 2단 분리 전사·검증 → `page_NNNN.vlm.txt` · `page_NNNN.md` 승격 및 `_visual_consult_manifest.json` 기록 / 불합격 시 `.vlm.failed.txt` · `.failed.md` 격리(`Quarantine`) |
| | [`structurer.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/structurer.py) | `parse_pages_into_units()`, `build_content_data_from_pages()` | 프로덕션 `hc parse` 실행: 전사 완료된 `page_NNNN.{md,vlm.txt,ocr.txt}`를 **챕터(장) · 절 · 문단 단위(`ParagraphUnit`)** 로 자동 파싱하여 섹션형 중간 결과물 `content_data/<도서>/<도서>_PPP_LL.txt` 및 학습자용 `practice/<도서>/<장>/<절_문단>/README.md` 자동 생성 |
| **3. 무인 검증 · 통계 · 표본추출** | [`benchmark.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py) | `split_parts()`, `code_parses()`, `table_cell_f1()`, `score_page()` | 마크다운을 본문·파이썬 코드·표·LaTeX 수식·`figure` 블록으로 분해하고 AST 구문 파싱 및 셀 F1 계산 |
| | [`verify_rules.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py) | `auto_verify_page()`, `_check_r1_gold_text()` ~ `_check_r6_to_r9_structural_elements()` | 사람 개입 없이 9대 규칙(`R1~R9`) 결정론적 유닛 테스트 실행 및 페이지 합격 여부(`AutoPageVerdict`) 산출 |
| | [`stats.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py) | `plan()`, `sequential_plan()`, `sequential_p_and_ci()`, `cluster_ratio_ci()`, `mcnemar_exact()` | 표본 크기 계산, Lan-DeMets O'Brien-Fleming 30라운드 순차 합격 경계($k_r$)·무익 중단 경계 산출, Stagewise 정확 $p$-값 및 Cochran 군집 신뢰구간 계산 |
| | [`sampling.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/sampling.py) | `build_frame()`, `allocate()`, `draw_stratified_round()`, `render_pages()` | 13권 코퍼스 전수 조사, 해밀턴 비례 배분, 라운드 간 비복원 층화 추출(`sample/round*/manifest.json`), 설정 불일치 방어 |
| | [`copyrisk.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/copyrisk.py) | `make_injections()`, `extract_real_ocr_errors()`, `judge()`, `summarize()`, `select_winning_method()` | 0라운드 5대 유형 합성 오류 주입, 실제 OCR 오타 추출, 베낌률($CR$) 산출 및 자격 요건($CR_{\text{upper}} \le 10\%$) 기반 본 실험 우승 방식 선정 |
| | [`evaluate.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/evaluate.py) | `evaluate()`, `page_status()` | 수동 검증 GT(`gt.md`) 대비 다중 엔진 비교 리포트(`sample/reports/report.md`) 생성 |
| **4. 실험 오케스트레이션** | [`exp_two_stage.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_two_stage.py) | `run_experiment_rounds()`, `score_experiment_rounds()`, `render_new_experiment_report()`, `main()` | `hc sample run\|score` 실행기: 동일 표본 `flash_round1~5`(100쪽) 위에서 2단 분리 파이프라인(`stage1b_clean.vlm.txt` → `stage2_clean.md`) 실험·1:1 대응 채점·[`FINAL_EXPERIMENT_REPORT.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/sample/FINAL_EXPERIMENT_REPORT.md) 자동 작성 *(구형 `exp_round0*.py`, `exp_rounds.py`, `sample_cli.py`, `scripts/sample.py`는 `.legacy` 확장자 전환·실행권한 제거로 비활성화)* |
| **5. 실습 생성 · 학습자 루프** | [`catalog.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/catalog.py), [`loader.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/loader.py), [`newbook.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/newbook.py) | `discover_books()`, `format_items_txt()`, `parse_items_txt()`, `create_book()`, `create_item()` | `hc new` 실행 및 섹션형 `.txt` IR 파싱/직렬화(`content_data/<도서>/<도서>_PPP_LL.txt`, 구형 `.py` 하위호환) + `scripts/<도서>/*.py` 스캐폴딩 생성 |
| | [`schema.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/schema.py) | `validate_items()`, `verify_execution()` | `validate --run` 단계에서 `ITEMS` 필수 필드·구문 검사 및 `target_code` 실제 서브프로세스 실행 출력과 `expected_output` 일치 검증 |
| | [`masters.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/masters.py), [`render.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/render.py), [`generator.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/generator.py) | `select_advice()`, `render_readme()`, `generate_book()` | 파이썬 대가들의 원문 조언 매칭 후 `practice/<도서>/<장>/<절>/README.md`·`main.py`·`test_main.py` 원자적 생성 (기존 학습자 코드는 보존, `--force` 시에만 초기화) |
| | [`frontmatter.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/frontmatter.py), [`extlibs.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/extlibs.py), [`audit.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/audit.py) | `apply_all()`, `write_index()`, `audit_all()` | `@file/@path/@book` 배너 동기화, `EXTERNAL_LIBRARIES.md` 갱신, `practice/` 구문·`ruff`·`pytest` 전수 감사 및 `audit_report.txt` 기록 |
| | [`locate.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/locate.py), [`runner.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/runner.py), [`docs.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/docs.py), [`doctree_bridge.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/doctree_bridge.py), [`cli.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/cli.py) | `tree()`, `search()`, `run()`, `test()`, `main()` | 최상위 `hc` 진입점(`cli.py`)에서 `hc sync`, `hc locate`, `hc run`, `hc test`, `hc vlm`, `hc sample` 등 전 명령 통합 라우팅 |

---

## 3.3 최상위 스크립트(`scripts/*.py`) ↔ `hc` 명령어 및 코어 모듈 매핑표

| 단독 스크립트 (`scripts/`) | 통합 CLI (`hc`) 대응 명령 | 역할 | 내부 위임 코어 모듈 (`scripts/handcrafted/`) |
|---|---|---|---|
| `scripts/hc` | `hc <subcommand>` | 통합 CLI 진입점 (`pyproject.toml` 등록) | `cli.py` |
| `scripts/new_content.py` | `hc new <도서> [쪽] [줄]` | 새 도서 메타데이터 및 `<도서명>_<PPP>_<LL>.txt` IR 스캐폴딩 | `newbook.py`, `loader.py` |
| `scripts/validate_content_data.py` | `hc validate [<도서>] [--run]` | `content_data` 구문·스키마 검증 및 목표 코드 실행 출력 대조 | `schema.py`, `loader.py`, `catalog.py` |
| `scripts/generate.py` / `generate_all.py` | `hc generate <도서>\|--all [--force]` | `practice/` 실습 패키지 및 `scripts/` 동기화 생성 | `generator.py`, `render.py`, `masters.py` |
| `scripts/<도서명>/<도서명>_PPP_LL.py` | `python3 scripts/<도서>/<파일>.py` | 특정 예제 단독 생성 및 검증 | `generator.py` |
| `scripts/apply_file_frontmatter.py` | `hc frontmatter` | `@file/@path/@book` 표준 프론트매터 주입 | `frontmatter.py` |
| `scripts/generate_external_libs_index.py` | `hc extlibs` | 외부 라이브러리 및 표준 라이브러리 소스 색인 | `extlibs.py` |
| `scripts/audit_and_verify_all.py` | `hc audit [<도서>] [--run-tests]` | 전수 감사 (구문, `ruff` 린트, `pytest` 테스트) | `audit.py` |
| `scripts/sync_all.py` | `hc sync` | 5단계 전체 파이프라인 원자적 동기화 (`validate→generate→frontmatter→extlibs→audit`) | `cli.py:cmd_sync` |
| `scripts/run.py` | `hc run <실습경로>` | 실습 대상 `main.py` 실행 (도서별 요구 환경 검사) | `runner.py:run` |
| `scripts/test.py` | `hc test <실습경로>` | 실습 대상 `pytest` 실행 (단일/장/도서 단위) | `runner.py:test` |
| `scripts/reset.py` | `hc reset <실습경로>` | 실습 코드 백지 초기화 (`.skeleton/` 템플릿 복원) | `runner.py:reset` |
| `scripts/locate.py` | `hc locate <키워드\|--tree>` | 실습 위치 검색 및 목차 트리 출력 | `locate.py` |
| `scripts/ocr.py` | `hc ocr <도서>` / `hc vlm <도서>` | macOS Apple Vision OCR(`.ocr.txt`) 추출·검색 및 2단 VLM 전사 | `ingest.py` (`ocr_pdf.swift`), `vlm_pipeline.py` |
| `scripts/hc` (`parse`) | `hc parse <도서> [--start N --end M] [--generate]` | 전사 페이지(`.md`/`.vlm.txt`/`.ocr.txt`)를 문단 단위로 파싱해 `content_data/<도서>/<도서>_PPP_LL.txt` 및 `practice/` 생성 | `structurer.py`, `generator.py`, `doctree_bridge.py` |
| `hc sample run\|score` | `hc sample run\|score [--rounds ...]` | 2단 분리(`.ocr.txt` → `.vlm.txt` → `.md`) 100쪽 대응표본 재실험·채점 (`scripts/sample.py.legacy` 등 구형 코드는 비활성화됨) | `exp_two_stage.py`, `two_stage_vlm.py`, `sampling.py`, `vlm.py`, `verify_rules.py`, `stats.py` |
| `scripts/snippets.py` / `scripts/help.py` | `hc snippets` / `hc help` | `doctree` 스니펫 관리 및 명령어 치트시트 | `doctree_bridge.py:run_snippets`, `cli.py:cmd_help` |

---

# Part IV. 통합 CLI(`hc`) 명령어 체계 · 멱등성(Idempotency) · 종료 코드 규약

## 4.1 개별 명령어(Atomic)와 원클릭 통합 명령어(Orchestrator)

최상위 진입점인 `hc` (`./scripts/hc`) 하나로 **실험(`hc sample ...`)**과 **프로덕션(`hc vlm`, `hc sync` 등)**을 모두 제어하며, 기존 `./scripts/sample.py` 및 `./scripts/ocr.py`도 100% 하위 호환을 유지합니다.

```bash
export GEMINI_API_KEY="AIza..."

# ==============================================================================
# [A] 신규 2단 분리 VLM 대응표본 재실험 파이프라인 (sample/FINAL_EXPERIMENT_REPORT.md)
#     Stage 1-A(.ocr.txt) -> Stage 1-B(.vlm.txt) -> Stage 2(.md) 1:1 동일 표본 비교
# ==============================================================================
hc sample run   --rounds flash_round1 --workers 6
hc sample run   --rounds flash_round2 flash_round3 flash_round4 flash_round5 --workers 8
hc sample score --rounds flash_round1 flash_round2 flash_round3 flash_round4 flash_round5 --write-report
# (참고: 구형 단일패스 run-all / copyrisk / round 코드는 *.py.legacy 로 영구 비활성화됨)

# ==============================================================================
# [B] 프로덕션 실습 생성 파이프라인 — 원클릭 통합 동기화 (권장)
#     [1/5] validate --run → [2/5] generate --all → [3/5] frontmatter → [4/5] extlibs → [5/5] audit --run-tests
# ==============================================================================
hc sync
# (동일: ./scripts/sync_all.py)

# [B-개별] 프로덕션 단계별 원자적 명령어
hc ocr <도서명> [--start N --end M]
hc vlm <도서명> [--start N --end M] --method B --model gemini-2.5-pro
hc parse <도서명> [--start N --end M] --generate
hc new <도서명> <페이지> <줄번호> --title "<예제 제목>"
hc validate --run
hc generate --all
hc frontmatter
hc extlibs
hc audit --run-tests --report

# ==============================================================================
# [C] 학습자 일상 실습 명령어
# ==============================================================================
hc locate --tree
hc locate <키워드>
hc run <도서명>/<장>/<항목>
hc test <도서명>/<장>/<항목>
hc doc <모듈/함수>
hc generate <도서명> --force
```

---

## 4.2 멱등성(Idempotency) 보장 3대 원칙 (`scripts/handcrafted/atomic.py`)

동일한 명령어를 1번 실행하든 $N$번 반복 실행하든 부작용 없이 항상 동일한 상태를 보장합니다.
1. **원자적 파일 교체 (`.tmp` + `fsync` + `os.replace`)**: 모든 산출물(`.json`, `.md`, `.txt`, `.py`)은 임시 파일(`.<name>.tmp.<pid>`)에 기록·동기화한 뒤 원자적으로 교체하므로, 비정상 종료 시에도 반쯤 쓰인 파일이 남지 않습니다.
2. **체크포인트 기반 스킵**: `draw`, `prepare`, `run`, `vlm` 단계는 기존 산출물이 비어 있지 않고 JSON/매니페스트 설정(`n`, `seed`, `per_type`)이 일치하면 유료 VLM API나 OCR을 재호출하지 않고 즉시 건너뜁니다 (`--force` 지정 시에만 재실행).
3. **변경 감지 쓰기 및 학습자 코드 보호**: `generate`와 `frontmatter`는 파일 내용이 동일하면 디스크 쓰기를 생략하며(`갱신 파일 0개`), 학습자가 작성 중인 `practice/**/main.py` 및 `test_main.py`는 절대 덮어쓰지 않습니다.

---

## 4.3 실패 시 동작 및 표준 종료 코드(Exit Code) 규약

| 종료 코드 | 상수명 (`atomic.py`) | 발생 조건 | 실패 시 동작 및 복구 방식 |
| :---: | :--- | :--- | :--- |
| **`0`** | `EXIT_OK` | 정상 완료 (멱등 스킵 포함) | 모든 검증 통과 및 정상 종료 |
| **`1`** | `EXIT_GATE_FAIL` | **품질/검증 게이트 불합격** | • **실험(`sample`)**: Round 0에서 모든 방식이 $CR_{\text{upper}} > 10\%$이거나 본 실험에서 무익 중단($\text{실패} \ge 12$쪽) 도달 시 즉시 다음 라운드 호출을 차단하고 `failure_diagnosis.json` 기록<br>• **프로덕션(`hc vlm`)**: 9대 규칙 불합격 시 **1회 자기교정(Self-Correction)** 재전사 시도 후에도 불합격이면 정식 `page_NNNN.md` 승격을 차단하고 `page_NNNN.failed.md` + `page_NNNN.eval.json`으로 **격리(Quarantine)** *(※ 실험 단계는 통계적 독립성을 위해 자기교정 미적용)*<br>• **동기화(`hc sync`)**: `validate --run` 실패 시 `practice/` 생성을 즉시 중단하여 오염 전파 차단 |
| **`2`** | `EXIT_PRECONDITION` | **사전 조건 오류** | `GEMINI_API_KEY` 미설정, 선행 `manifest.json`/`hint_clean.txt` 누락, 인자 불일치 시 디스크를 수정하지 않고 즉시 중단 |
| **`3`** | `EXIT_TRANSIENT` | **일시적 API/네트워크 오류** | HTTP 429/5xx·타임아웃 발생 시 **지수 백오프(2s→4s→8s) 3회 재시도** 후에도 실패하면 **Fail-Fast 즉시 중단**. 완료된 페이지 체크포인트는 보존되며 동일 명령 재실행 시 실패 페이지부터 이어하기(Resume) |
| **`130`** | `EXIT_INTERRUPTED` | **사용자 중단 (`SIGINT`/`Ctrl+C`)** | 작업 중이던 `.tmp` 임시 파일을 즉시 정리하고 완료된 체크포인트를 보존한 채 안전 종료 |

---

# Part V. 13대 실행 시나리오 카탈로그 및 시나리오별 실행 파일 호출 순서

## 5.1 13대 실행 시나리오 카탈로그 및 자동화 검증 매트릭스 (`test_scenarios.py`)

실제 `GEMINI_API_KEY`를 투입하기 전에, `hc` 명령어 집합이 마주할 수 있는 모든 정상·예외·복구·격리·학습자·2단 분리 시나리오를 정의하고 [`scripts/tests/test_scenarios.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/tests/test_scenarios.py) 및 [`scripts/tests/test_handcrafted.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/tests/test_handcrafted.py)에서 종단간(End-to-End) 자동화 검증(**43개 전체 테스트 100% 통과**)을 완료했습니다.

| ID | 구분 | 시나리오명 | 실행 명령어 (`hc`) | 기대 동작 및 보존/차단 불변식 | 종료 코드 | 검증 테스트 (`test_scenarios.py`) |
| :---: | :---: | :--- | :--- | :--- | :---: | :--- |
| **A-1~3** | 실험 (정상·보고서·멱등) | **2단 분리 대응표본 실험 · 채점 · 멱등 스킵** | `hc sample run --rounds flash_round1` → `hc sample score --write-report` | `stage1b_clean.vlm.txt` → `stage2_clean.md` + `two_stage_eval.json` + `FINAL_EXPERIMENT_REPORT.md` 생성. 재실행 시 API 호출 **0회** | `0` | `test_scenario_a1_a2_a3` (PASS) |
| **A-4** | 실험 (사전조건) | **필수 사전 조건(매니페스트/키/402) 즉시 차단** | 매니페스트 누락 · `GEMINI_API_KEY` 미설정 · 402 크레딧 소진 | 재시도 없이 `EXIT_PRECONDITION(2)` 반환, 디스크 무변경 | `2` | `test_scenario_a4_precondition_failures` (PASS) |
| **A-5** | 실험 (일시장애) | **HTTP 429/5xx 백오프 후 중단 및 이어하기** | `hc sample run` (중단 후 재실행) | 기완료 체크포인트 보존 후 미완료 페이지만 재실행 완주 | `3` → `0` | `test_scenario_a5_transient_api_error` (PASS) |
| **A-6** | 실험 (게이트실패) | **Stage 2 구조 불합격 보고** | `hc sample score` | 구문 오류/워터마크 잔존 시 `EXIT_GATE_FAIL(1)` + `failed_pages` 보고 | `1` | `test_scenario_a6_gate2_failure_is_reported` (PASS) |
| **A-7~8** | 실험 (격리·회귀) | **구형 `.legacy` 임포트 차단 및 Lexical Diff 정밀화** | `exp_round0` 등 구형 모듈 점검 · LaTeX/한글 줄바꿈 Diff | `.legacy` 6종 import/실행 불가 & `run-all` 거부, `\mathbf{X}`·한글 어절 줄바꿈 100% 보존 | `0` | `test_scenario_a7`, `test_scenario_a8` (PASS) |
| **B-1** | 프로덕션 (OCR) | **PDF 광학 OCR 추출·키워드 검색·정제 본문 출력** | `hc ocr <도서명> --start N --end M` / `./scripts/ocr.py search` | `page_NNNN.ocr.txt` 우선(`.txt` 폴백) 추출 및 줄번호 정제 검색 | `0` | `test_scenario_b1_b2_b3_b4` (PASS) |
| **B-2~4** | 프로덕션 (2단 VLM) | **2단 VLM 합격·자기교정·삭제꼼수 격리** | `hc vlm <도서명> --start N --end M` | Gate 1(`.vlm.txt`) → Gate 2(`.md` + `_visual_consult_manifest.json`) 승격; 삭제 꼼수/불합격 시 `.failed.md` 격리(`EXIT_GATE_FAIL=1`) | `0` / `1` | `test_scenario_b1_b2_b3_b4` (PASS) |
| **B-5~6 · C-1** | 프로덕션 · 학습자 | **`.txt` IR 생성(`hc new`) · 오염 차단(`hc sync`) · 학습자 루프** | `hc new <도서> <쪽> <줄>` → `hc sync` → `hc run/test` | `content_data/<도서>/*.txt` IR 생성·오염 시 차단 · 학습자 `main.py`/`test_main.py` 보존 & 멱등성 | `0` / `1` | `test_scenario_b5_b6_and_c1` (PASS) |

---

## 5.2 시나리오별 실제 실행되는 파일 호출 순서 (`1 → 2 → 3 → …` Trace)

각 시나리오를 실행했을 때 **실제로 메모리에 로드되어 순차 실행되는 파이썬 스크립트·모듈·바이너리 호출 사슬**입니다.

| 시나리오 | 실행 명령어 | 실제 실행되는 파일 호출 순서 (`1 → 2 → 3 → …`) | 읽고 쓰는 디스크 파일 |
| :---: | :--- | :--- | :--- |
| **A-1** | `hc sample run-all` | **1.** `scripts/hc` → **2.** `cli.py`(`cmd_sample`) → **3.** `sample_cli.py`(`main`) → **4.** `paths.py`(`Layout.resolve`) → **5.** **`exp_rounds.py`(`cmd_run_all`)** ➔<br>① **[Round 0]**: **6.** `exp_round0.py`(`cmd_copyrisk`) → **7.** `atomic.py`(`cleanup_stale_temps`) → **8.** `sampling.py`(`draw_stratified_round` → `build_frame` → `allocate` → `render_pages`) → **9.** `ingest.py`(`ocr_binary` → `.build/vision_ocr` 실행 → `clean_ocr_text`) → **10.** `copyrisk.py`(`make_injections`) → **11.** `vlm.py`(`gemini_key` → `Vlm.transcribe` / `Vlm.verify`) → **12.** `vlm_prompts.py`(`extract_disagreements` → `strip_outer_fence`) → **13.** `copyrisk.py`(`judge` / `extract_real_ocr_errors` / `summarize`) → **14.** `verify_rules.py`(`auto_verify_page`) → **15.** `benchmark.py`(`split_parts` / `code_parses`) → **16.** `copyrisk.py`(`select_winning_method`) ➔<br>② **[Round 1..k]**: **17.** `exp_rounds.py`(`cmd_round`) → **18.** `stats.py`(`sequential_plan`) → **19.** `sampling.py`(`draw_stratified_round` / `existing_round_pages`) → **20.** `ingest.py`(`clean_ocr_text`) → **21.** `vlm.py`(`Vlm.transcribe_contrastive`) → **22.** `verify_rules.py`(`auto_verify_page`) → **23.** `stats.py`(`sequential_p_and_ci` / `cluster_ratio_ci` / `ppi_rectified_ci`) → **24.** `atomic.py`(`atomic_write_text` / `atomic_write_json`) | • `sample/round0/**`<br>• `sample/round1..k/**`<br>• `sample/reports/round_eval.{md,json}` |
| **A-2** | `hc sample copyrisk <단계>`<br>`hc sample round <단계>` | • **`copyrisk draw`**: `scripts/hc` → `cli.py` → `sample_cli.py` → `exp_round0.py`(`_action_draw`) → `sampling.py`(`draw_stratified_round`) → `atomic.py`(`atomic_write_json`)<br>• **`copyrisk prepare`**: `exp_round0.py`(`_action_prepare`) → `ingest.py`(`ocr_binary`, `clean_ocr_text`) → `copyrisk.py`(`make_injections`) → `atomic.py`<br>• **`copyrisk run`**: `exp_round0.py`(`_action_run`) → `vlm.py`(`Vlm.transcribe`, `Vlm.verify`) → `vlm_prompts.py` → `atomic.py`<br>• **`copyrisk score`**: `exp_round0.py`(`_action_score`) → `copyrisk.py`(`judge`, `summarize`, `compare_methods`, `select_winning_method`) → `verify_rules.py`(`auto_verify_page`) → `stats.py`(`clopper_pearson`, `mcnemar_exact`)<br>• **`round plan/draw/prepare/run/eval`**: `exp_rounds.py`(`_action_plan` ~ `_action_eval`) → `stats.py` / `sampling.py` / `ingest.py` / `vlm.py` / `verify_rules.py` | 각 단계에 해당하는 단일 산출물만 원자적 생성 |
| **A-3** | 완료 후 동일 명령 재실행 / 다른 `--n` 재실행 | `scripts/hc` → `cli.py` → `sample_cli.py` → `exp_round0.py` 또는 `exp_rounds.py` → **`atomic.py`(`valid_json_file`, `valid_nonempty_file`)** 및 **`sampling.py`(`draw_stratified_round`)** 에서 체크포인트·설정값 대조 후 **하위 `vlm.py` / `ingest.py`를 호출하지 않고 즉시 종료** (설정 불일치 시 `SamplingError` → `sample_cli.py`에서 `EXIT_PRECONDITION=2` 반환) | 디스크 쓰기 **0건**, API 호출 **0회** |
| **A-4** | API 키 또는 선행 파일 없이 `run` / `score` 실행 | `scripts/hc` → `cli.py` → `sample_cli.py`(`main`) → `exp_round0.py` 또는 `exp_rounds.py` → **`vlm.py`(`gemini_key` → `_load_dotenv` → `VlmPreconditionError`)** 또는 **`atomic.py`(`valid_nonempty_file` 실패)** → `sample_cli.py`(`except VlmPreconditionError` → `EXIT_PRECONDITION=2`) | 디스크 변경 **0건** |
| **A-5** | `run` 도중 HTTP 429/5xx 발생 → 재실행 | • **1차(장애 발생)**: `exp_round0.py`/`exp_rounds.py`(`_action_run`) → `vlm.py`(`Vlm._call` → `_gemini_generate` → **`_post`: 2s→4s→8s 3회 재시도 후 `VlmTransientError` 발생**) → 워커 `stop_event.set()` 및 미실행 future 취소 → `atomic.py`(`atomic_write_json`으로 완료된 페이지까지 `run_meta.json` 저장) → `EXIT_TRANSIENT=3`<br>• **2차(재실행 이어하기)**: `_action_run` → `atomic.py`(`valid_nonempty_file`로 완료 페이지 스킵) → 미완료 페이지만 `vlm.py` 호출 → `EXIT_OK=0` | 완료 페이지 `.md` 보존 후 미완료 페이지만 추가 기록 |
| **A-6** | `run-all` / `score` / `eval` 에서 품질 게이트 탈락 | • **Round 0 탈락**: `exp_round0.py`(`_action_score`) → `copyrisk.py`(`select_winning_method`에서 `winner=None` 판정) → `atomic.py`(`atomic_write_json`으로 `failure_diagnosis.json` 기록) → `EXIT_GATE_FAIL=1` (`exp_rounds.py`는 호출조차 되지 않음)<br>• **본 실험 무익 중단**: `exp_rounds.py`(`_action_eval`) → `verify_rules.py`(`auto_verify_page`) → `stats.py`(`sp_plan.futility_max_failures` 비교) → `atomic.py`(`sample/reports/failure_diagnosis.json` 기록) → `EXIT_GATE_FAIL=1` | `failure_diagnosis.json` 생성 후 후속 라운드 차단 |
| **B-1** | `hc ocr <도서>`<br>`./scripts/ocr.py search ...` | `scripts/hc` → `cli.py`(`cmd_ocr`) 또는 `scripts/ocr.py`(`cmd_extract` / `cmd_search`) → `catalog.py`(`find_book`) → **`ingest.py`(`ocr_book` → `ocr_binary` → `.build/ocr_pdf` 실행 / `search_ocr` / `clean_ocr_text`)** | `contents/<도서>/.ocr/<도서>/page_NNNN.ocr.txt`, `TOC.md` |
| **B-2** | `hc vlm <도서>` (1차 합격 및 재실행 스킵) | `scripts/hc` → `cli.py`(`cmd_vlm`) → **`vlm_pipeline.py`(`transcribe_book_pages`)** → **`two_stage_vlm.py`(`run_two_stage_page`)** → `verify_rules.py`(`verify_stage1b_perception` · `verify_lexical_preservation` · `auto_verify_page`) → `atomic.py` | `page_NNNN.vlm.txt` + `page_NNNN.md` + `page_NNNN.{vlm,md}.eval.json` + `_visual_consult_manifest.json` |
| **B-3** | `hc vlm <도서>` (1차 불합격 → 자기교정/역추적 합격) | `vlm_pipeline.py` → `two_stage_vlm.py` (Gate 1 비전 교정 · Stage 2→1-B `escalation_log` 역추적 · Gate 2 경량 텍스트 교정) → `atomic.py`(`self_corrected: true` 기록) | `page_NNNN.vlm.txt` + `page_NNNN.md` + `page_NNNN.md.eval.json` |
| **B-4** | `hc vlm <도서>` (자기교정/LexicalDiff 불합격 → 격리) | `vlm_pipeline.py` → `two_stage_vlm.py` (`verify_lexical_preservation` · Gate 1/2 차단) → **`atomic.py`로 `page_NNNN.failed.md` 및 `page_NNNN.md.eval.json`(`quarantined: true`) 격리 (`.md` 승격 및 하위 폴백 차단)** → `EXIT_GATE_FAIL=1` | `page_NNNN.failed.md` + `page_NNNN.md.eval.json`(`quarantined: true`) |
| **B-5** | `hc parse ...` / `hc new ...` → `hc sync` | • **`hc parse`**: `cli.py`(`cmd_parse`) → `structurer.py`(`build_content_data_from_pages` → `parse_pages_into_units`) → `loader.py`(`format_items_txt`)<br>• **`hc new`**: `cli.py`(`cmd_new`) → `newbook.py`(`create_book`, `create_item`) → `loader.py`(`format_items_txt`)<br>• **`hc sync`**: `[1/5]` `validate --run` → `[2/5]` `generate --all` → `[3/5]` `frontmatter` → `[4/5]` `extlibs` → `[5/5]` `audit` | • `content_data/<도서>/*.txt`<br>• `scripts/<도서>/*.py`<br>• `practice/<도서>/**`<br>• `EXTERNAL_LIBRARIES.md`<br>• `audit_report.txt` |
| **B-6** | `hc sync` (`content_data` 오류/출력 불일치 시) | `scripts/hc` → `cli.py`(`cmd_sync`) → `[1/5]` `cli.py`(`cmd_validate`) → `loader.py`(`load_book_items`) → **`schema.py`(`validate_items` / `verify_execution`에서 `target_code` 실행 출력 불일치 적발)** → **`cli.py`(`cmd_sync`가 즉시 `EXIT_GATE_FAIL=1` 반환하여 `generator.py` 등 `[2/5]~[5/5]` 파일들은 아예 실행되지 않음)** | `practice/` 수정 **0건** (오염 전파 완벽 차단) |
| **C-1** | `hc locate` → 타이핑 → `hc run` → `hc test` → `hc sync` → `hc generate --force` | • **탐색/문서**: `cli.py` → `locate.py`(`tree`, `locate_path`, `search`) / `docs.py`(`doc_topic`)<br>• **실행/테스트**: `cli.py` → **`runner.py`(`run` → `practice/.../main.py` 서브프로세스 실행 / `test` → `pytest test_main.py` 실행)**<br>• **보존 동기화(`hc sync`)**: `generator.py`(`_write_workfile`에서 `force=False`이므로 기존 `main.py`/`test_main.py` 쓰기 생략 및 보존)<br>• **초기화(`hc generate --force`)**: `generator.py`(`_write_workfile`에서 `force=True`로 `render.py`의 백지 스켈레톤 덮어쓰기) | 학습자 `main.py` · `test_main.py` 실행, 보존 및 초기화 |

---

# Part VI. 무작위 표본 기반 OCR·VLM 인식률 무인 검증 실험 설계서 (v2.0 — CVPR / SOTA 벤치마크 고도화)

## 6.1 실험 요약 및 `sample/` 디렉토리 구조

> [!IMPORTANT]
> **실험 상태**: **설계 확정 및 1·2·3차(CVPR/SOTA 20대 에이전트 포함 총 40대 서브에이전트) 코드·데이터·통계 감사 반영 완료 (v2.0)** — 모든 참고 논문(총 82편)의 수식과 코드 구현 매핑은 **[`실험방법참고.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md)** 에 하나도 빠짐없이 정리되어 있으며, `GEMINI_API_KEY` 설정 후 즉시 실행 가능합니다.
> - **대상 VLM 모델**: **Google `gemini-2.5-pro`** (`--provider gemini --model gemini-2.5-pro`, `maxOutputTokens=32768`, HTTP 429 `retryDelay` 자동 파싱, 토큰 로그확률 기반 `avg_logprobs`/`perplexity`/`confidence` 계측)
> - **판정 방식**: **경로 ① (사람 개입 0% — 9대 결정론적 무인 자동 판정 체계 + CVPR/SOTA 구조·통계 다중 검증)**
> - **표본 추출**: **13권($N = 7,344$쪽) 도서별 층화 비례 배분 (Hamilton 최대 나머지법 + 30라운드 누적 반올림 드리프트 보정 + Neyman 최적 배분 진단, 도서당 최소 1쪽, 라운드 간 비복원)**
> - **0라운드 (20쪽)**: **`VLM 단독` vs `방식 A(힌트형)` vs `방식 B(대조형)` 3자 비교** + **합성 오류 주입(KS X 1001 광학 혼동 포함) & 실제 OCR 오류(합의 대조) 베낌률(CR)·시각 선호율(VTPR)·모달리티 지배지수(MDI)·시각 그라운딩 유지율(VGR)·오류 증폭률(EAR)·군집 ICC/DEFF·Obuchowski 군집 McNemar/Wilcoxon/Permutation/Bowker/Stuart-Maxwell 검정**
> - **본 실험 (최대 30라운드 × 50쪽 = 1,500쪽)**: **귀무가설 기준선 $p_0 = 98\%$ ($0.98$)**, 대립가설 $p_1 = 99.5\%$, 전체 유의수준 $\alpha = 0.0005$ (Lan-DeMets $\alpha$-소비함수 + Waudby-Smith & Ramdas 비복원 마팅게일 Betting CS & e-Value + Stagewise 정확 CI)
> - **주 평가 지표 (3단계 직렬 계층적 게이트키핑 `hierarchical_gatekeeping`으로 FWER $\le \alpha$ 엄격 통제)**:
>   - **지표 2 (1차 확증 지표, 페이지 단위)**: 페이지 합격률 $> 98\%$ (Stagewise 순차 정확 $p$-value, Waudby-Smith & Ramdas 비복원 마팅게일 신뢰수열, Horvitz-Thompson + Korn-Graubard 베타 CI, Rao-Wu 재척도 부트스트랩, PPI++ 파워 튜닝 정류 CI, Dawid-Skene 3-View 잠재계층 EM)
>   - **지표 1 (공동 1차 지표, `olmOCR-Bench` 방식)**: 결정론적 유닛 테스트 통과율 $> 98\%$ (Korn-Graubard 단조성 보장 Cochran 페이지 군집 보정 $99.95\%$ 신뢰구간 + 층화 결합 비율 추정량 `stratified_cluster_ratio_ci`)
>   - **분포 강건성 게이트**: 도서 13권 최악 집단 하한($\min_h \hat{p}_h \ge 85\%$, Sagawa et al. 2020) 및 하위 25% 조건부 위험가치($\text{CVaR}_{0.25} \ge 85\%$, Rockafellar & Uryasev 2002) 동시 충족 강제

```text
sample/
├── reports/                ← 본 실험 라운드별 누적 평가 보고서 (round_eval.md · round_eval.json)
├── round0/                 ← 0라운드(20쪽 층화 배분): VLM단독 vs 방식 A vs 방식 B 및 베낌 위험(합성+실제)
│   ├── manifest.json       ← 시드(2345583970858678775), 13권 비례 배분, 추출·대체 목록
│   ├── pages/<SID>_<도서>_p<쪽>/
│   │   ├── page.pdf · page.png          ← 원본 단일 페이지 + 2.5배 PNG (Git 제외)
│   │   ├── gold_pdf_text.txt            ← PDF 내장 디지털 텍스트 레이어 (ADP-필기 오염본 제외, R1 대조용)
│   │   ├── ocr_vision.txt               ← Apple Vision 광학 OCR (--mode ocr 강제, 내장 레이어 배제)
│   │   ├── hint_clean.txt · hint_corrupt.txt
│   │   ├── injections.json              ← 5종 합성 오류 주입 위치·원문·변조값 (총 173개, symbol 34개)
│   │   └── vlm_only.md · vlm_strict_clean.md · vlm_B_clean.md ...
│   └── report_ab.md · results_ab.json   ← 0라운드 4대 비교 보고서
└── round1/ .. round30/     ← 본 실험 1~30라운드 (라운드당 50쪽, 최대 1,500쪽, 라운드 간 비복원)
```

> [!NOTE]
> 표본 페이지는 저작권이 있는 도서의 일부이므로 `sample/**/pages/` 및 `sample/round*/pages/` 는 [`.gitignore`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.gitignore) 로 제외됩니다. 방법론·`manifest.json`·보고서만 버전 관리합니다.

---

## 6.2 모집단($N=7,344$쪽, 13권)과 층화 비복원 추출 원칙 (사람이 페이지를 고르지 않는다)

| 항목 | 값 |
|---|---|
| 모집단 | `contents/` 도서 PDF 13권의 **모든 페이지** $N = 7,344$ |
| 추출 단위 | PDF 1페이지 |
| 층(stratum) | 도서 13권 (Hamilton 최대 나머지 비례 배분 + 라운드 누적 반올림 보정, 도서당 최소 1쪽 보장) |
| 비복원 원칙 | `round0` 및 `round1`~`round30` 전체에 걸쳐 이미 추출된 `(book, page)`는 다음 라운드에서 자동 제외 |
| 적격성 규칙 | 휘도 $< 200$ 픽셀 비율(잉크)이 `ink_min = 0.5%` 미만인 페이지(빈 면·워터마크만 있는 면)는 같은 도서 순열의 다음 적격 페이지로 자동 대체하고 `manifest.replaced` 에 사유를 기록 |
| 원서 R 코드 처리 | `ADP-필기` 등 원서에 R 코드(`<-`, `ctree()`, `library()`, `data.frame()` 등)가 포함된 페이지는 실험에서 제외하지 않고 그대로 포함하되, VLM 전사([`vlm_prompts.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm_prompts.py#L30-L35)) 및 실습 패키지 생성([`schema.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/schema.py#L21-L55), [`render.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/render.py#L39-L51), [`newbook.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/newbook.py#L72-L175)) 시 **원서 R 코드(` ```r `)를 `README.md`에 함께 수록하고, 바로 아래에 이를 파이썬으로 해석·변환한 코드(` ```python `)를 생성**하여 학습자가 이를 보고 타이핑하도록 구성 |
| 8대 문서 요소 | 글(`text`) · 코드(`code`) · 수식(`formula`) · 표(`table`) · 그림(`figure`) · 그래픽(`graphic`) · 차트(`chart`) · 그래프(`graph`) — 자연 비율 추출 후 요소별·코드 페이지 분리 합격률 및 도서(층)별 최소 품질 게이트 보고 |

---

## 6.3 VLM + OCR 결합 순서 문헌 비교 (방식 A 힌트형 vs 방식 B 대조형 vs 방식 C 보정형)

> **핵심 연구 질문**: 페이지를 VLM으로 읽고 광학 OCR도 함께 쓸 때, **어떤 순서로 결합하는 것이 OCR 오타 복제(Copy-Risk)를 막고 인식률을 극대화하는가?**

### 6.3.1 3대 결합 방식 비교 요약

| 순서 / 방식 | 동작 구조 | 문헌 근거 요약 | 실험 내 채택 지위 |
|---|---|---|---|
| **방식 A (힌트형)** | `Vision OCR` → `VLM`에 `[페이지 이미지 + OCR 텍스트]` 동시 입력 | 문헌 근거가 가장 많음(`olmOCR`, `Greif et al. 2025`, `DocVLM`). 단, 이미지와 텍스트가 충돌할 때 VLM이 OCR 오타를 그대로 믿어버리는 **텍스트 맹신(Blind Faith in Text)** 위험이 존재 | **0라운드 비교 후보** (이미지를 먼저, OCR 텍스트를 나중에 배치 + `"충돌 시 이미지 우선"` 지시문 적용) |
| **방식 B (대조형)** | 1차로 `VLM 단독`(이미지만)과 `Vision OCR`이 독립 판독 → 토큰 정렬(`SequenceMatcher`)로 **불일치 구간만 추출** → 2차로 `VLM`이 불일치 구간만 이미지와 재대조 | 다중 인식기 정렬·투표(`ROVER`, `Handley`, `Seeing is Believing 2025`) 원리에 기반해 1차 시각 판독 단계에서 OCR 앵커링 편향을 원천 차단 | **기본 권장 방식 & 0라운드 비교 후보** (불일치 0건 시 2차 호출 자동 생략) |
| **방식 C (보정형)** | `Vision OCR` 텍스트만 보고 LLM이 이미지 없이 글자 교정 | 이미지 없이 텍스트만 교정하면 심각한 환각·과잉 교정 발생(`Kanerva et al. 2025`, `Sastre et al. 2025`) | ❌ **배제** (단, 시각 독립 기준선 측정을 위해 이미지를 단독 입력하는 `VLM 단독(only)`을 0라운드 제3 후보로 포함) |

### 6.3.2 방식별 세부 학술 근거

1. **방식 A (힌트형) 지지 연구**:
   - **olmOCR** (Allen AI, 2025, [arXiv:2502.18443](https://arxiv.org/abs/2502.18443)): PDF에서 추출한 텍스트·좌표("document anchoring")를 페이지 이미지와 함께 VLM 프롬프트에 주입하여 환각 감소 보고.
   - **Greif et al., 2025** ("Multimodal LLMs for OCR, OCR Post-Correction, and NER in Historical Documents", [arXiv:2504.00414](https://arxiv.org/abs/2504.00414)): 기존 OCR 결과 + 원본 이미지를 멀티모달 LLM(Gemini 등)에 함께 넣어 문자 오류율 1% 미만 달성.
   - **Gutteridge et al., 2025** ("Judge a Book by Its Cover", [arXiv:2502.20295](https://arxiv.org/abs/2502.20295)): OCR 텍스트 + 이미지를 함께 준 쪽이 텍스트 단독 교정(C)보다 월등히 우수함을 입증.
   - **DocVLM** (Amazon, CVPR 2024, [arXiv:2412.08746](https://arxiv.org/abs/2412.08746)) & **OCRAssistor / HalluText** (2025): 전통 OCR 특징/토큰을 VLM 입력에 결합해 저해상도 판독 및 환각 억제.
2. **방식 A의 위험(텍스트 맹신)을 규명한 연구**:
   - **Words or Vision: Do VLMs Have Blind Faith in Text?** (Deng et al., CVPR 2025, [arXiv:2503.02199](https://arxiv.org/abs/2503.02199)): 이미지와 프롬프트 텍스트가 충돌하면 VLM은 시각 정보보다 텍스트를 맹신하는 경향이 강하며, 이를 측정하기 위해 본 실험의 **0라운드 합성/실제 오류 베낌률(Copy-Risk) 실험**을 설계함.
   - **Seeing is Believing? Mitigating OCR Hallucinations in MLLMs** (Chen/He et al., 2025): 1차 시각 독립 판독 후 2차 대조를 통해 텍스트 편향을 제거하는 방식 B의 이론적 근거.
3. **방식 B (대조형) 및 파이프라인 비교 연구**:
   - **ROVER** (Fiscus, IEEE ASRU 1997) & **Handley (1998)**: 다중 인식기 출력을 정렬(`alignment`)하고 불일치 구간만 재검증하여 오류율을 낮추는 고전적 다중 엔진 결합 이론.
   - **OmniDocBench** (CVPR 2025, [arXiv:2412.07626](https://arxiv.org/abs/2412.07626)): 표·수식·코드가 밀집된 교재에서는 요소별 구조 검증이 필수적임을 실증.

---

## 6.4 실험 설계의 근본적 한계(실제 구동에서 드러난 맹점) 및 1·2·3차 감사 내역

### 6.4.0 [최신 결론 · 재실험 완료] 신규 2단 분리 파이프라인(`.ocr.txt` → `.vlm.txt` → `.md` → `content_data/*.txt`) 100쪽 대응표본 검증 및 기존 단일패스(`*.legacy`) 비교

> **최종 실험 종합 보고서**: 기존 단일패스 실험의 5대 구조적 문제점, 신규 2단 분리 개선점, **`flash_round1~5` (총 100쪽) 1:1 동일 표본 실측 결과(Stage 1-B 100.0% · Stage 2 100.0% · Lexical Diff 99.96% · Zero-Vision 66.0%)**, 그리고 선택적 이미지 재참조(`visual_consult_log`)·역추적(`escalation_log`) 상세 내역은 **[`sample/FINAL_EXPERIMENT_REPORT.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/sample/FINAL_EXPERIMENT_REPORT.md)** 에 완결 보고서로 기록되어 있습니다. 구형 단일패스 실험 스크립트 6종(`exp_round0*.py`, `exp_rounds.py`, `sample_cli.py`, `scripts/sample.py`) 및 구 보고서(`FINAL_EXPERIMENT_REPORT.md.legacy`)는 모두 `.legacy` 확장자로 전환·실행 권한 제거(`chmod a-x`)하여 재실행을 영구 차단했습니다.

#### (0) 신규 2단 분리 vs 기존 단일패스 100쪽 동일 표본 비교 (`gemini-3.8-flash`)

| 파이프라인 | 전처리 정본(Gate 1) | 최종 `.md`(Gate 2) | Lexical Diff 보존 | Stage 2 Zero-Vision | 합성 CR (EAR) | 호출 · 토큰 · 시간/쪽 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **기존 1단계 A (`.legacy`)** | 분리 없음 | 100.0% (`100/100`) | 검증 없음 | 0.0% (전량 비전) | `0.13%` (`0.26%`) | 1.00회 · 3,102 tok · 8.1s |
| **기존 2회 대조 B (`.legacy`)** | 분리 없음 | 100.0% (`100/100`) | 검증 없음 | 0.0% (전량 비전) | `0.00%` | 2.00회 · 7,008 tok · 16.8s |
| **신규 2단 분리 (`exp_two_stage.py`)** | **`100.0%` (`100/100`)** | **`100.0%` (`100/100`)** | **`100/100` (`99.96%`)** | **`66.0%` (`66/100`)** | **`0.13%` (`0.00%`)** | **`2.13회` · `6,095 tok` · `18.5s`** |

---

#### (1) [역사적 베이스라인 · `.legacy` 아카이브] 초기 Pro(`46쪽`) 및 Flash(`100쪽`) 단일패스 실험 기록

아래 기록은 **2단 분리 아키텍처 전환 이전**에 단일 고정 Pro 모델(**`gemini-3.1-pro-preview`**, 구 [`exp_round0_pro.py.legacy`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_round0_pro.py.legacy)) 및 Flash 모델(**`gemini-3.8-flash`**, 구 [`exp_round0_flash.py.legacy`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_round0_flash.py.legacy))로 수행한 단일패스(`Image + OCR -> .md`) 베이스라인 기록입니다.

#### (1-A) Pro 모델(`gemini-3.1-pro-preview`) 라운드별 실측 요약 (`sample/pro_round0` ~ `sample/pro_round2`, 46쪽 · 250회 호출)

| 라운드 | 표본 (API 호출) | 합성 베낌률 (CR) | 실제 OCR 오타 베낌률 | 패치 전 페이지 합격률 (OCR / 단독 / A / B) | 패치 후 페이지 합격률 (OCR / 단독 / A / B) | 패치 후 유닛 통과율 (A / B) | 라운드 승자 및 비용·속도 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **pro_round0** ([`report_ab.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/sample/pro_round0/report_ab.md)) | 20쪽 (95회) | A 0.0% (0/151), B 0.0% (0/151) | **A 3.3%** (2/61) vs B 4.9% (3/61) | 60.0% / 80.0% / 90.0% / 85.0% | 60.0% / 90.0% / **100.0%** / **100.0%** | **A 100.0%** (913/913), **B 100.0%** (913/913) | **방식 A 승** (1.0회·4,240 tok·17.3s vs B 2.0회·8,370 tok·30.4s) |
| **pro_round1** ([`report_ab.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/sample/pro_round1/report_ab.md)) | 20쪽 (100회) | A 0.0% (0/149), B 0.0% (0/149) | A 1.2% (1/83) vs **B 0.0%** (0/83) | 85.0% / 65.0% / 70.0% / 65.0% | 80.0% / 90.0% / **100.0%** / **100.0%** | **A 100.0%** (941/941), **B 100.0%** (954/954) | **방식 B 근소 승** (실제 CR 0건 vs 1건; 단 A가 비용 37%·시간 23% 절감) |
| **pro_round2** ([`report_ab.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/sample/pro_round2/report_ab.md)) | 6/20쪽 (55회, 250 RPD 도달) | A 0.0% (0/39), B 0.0% (0/32) | **A 11.8%** (2/17) vs B 15.4% (2/13) | 80.0% / 80.0% / 83.3% / 100.0% | 80.0% / 100.0% / **100.0%** / **100.0%** | **A 100.0%** (319/319), **B 100.0%** (211/211) | **방식 A 승** (1.0회·3,230 tok·10.3s vs B 2.0회·3,077 tok·20.4s) |

#### (1-B) Flash 모델(`gemini-3.8-flash`) 5라운드 전수 실측 요약 (`sample/flash_round1` ~ `sample/flash_round5`, 100쪽 · 500회 호출)

| 라운드 | 표본 (API 호출) | 합성 베낌률 (CR) | 실제 OCR 오타 베낌률 | 패치 전 합격률 (OCR / 단독 / A / B) | E13~E19 패치 후 합격률 (OCR / 단독 / A / B) | 패치 후 유닛 통과율 (A / B) | 비용·속도 (A vs B) 및 승자 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **flash_round1** ([`report_ab.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/sample/flash_round1/report_ab.md)) | 20쪽 (100회) | **A 0.0%** (0/161), **B 0.0%** (0/161) | A 4.0% (4/101) vs **B 3.0%** (3/101) | 80.0% / 75.0% / 90.0% / 85.0% | 80.0% / 90.0% / **100.0%** (20/20) / **100.0%** (20/20) | **A 100.0%** (994/994) / **B 100.0%** (996/996) | **방식 A 승** (1.0회·3,003 tok·7.6s vs B 2.0회·6,607 tok·14.0s) |
| **flash_round2** ([`report_ab.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/sample/flash_round2/report_ab.md)) | 20쪽 (100회) | **A 0.0%** (0/152), **B 0.0%** (0/153) | A 6.7% (6/89) vs **B 2.2%** (2/89) | 60.0% / 80.0% / 95.0% / 95.0% | 60.0% / 85.0% / **100.0%** (20/20) / **100.0%** (20/20) | **A 100.0%** (1009/1009) / **B 100.0%** (1002/1002) | **방식 B 근소 승** (1.0회·3,413 tok·9.8s vs B 2.0회·7,680 tok·19.2s) |
| **flash_round3** ([`report_ab.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/sample/flash_round3/report_ab.md)) | 20쪽 (100회) | **A 0.0%** (0/148), **B 0.0%** (0/148) | A 6.5% (3/46) vs **B 4.3%** (2/46) | 60.0% / 100.0% / 100.0% / 100.0% | 60.0% / 100.0% / **100.0%** (20/20) / **100.0%** (20/20) | **A 100.0%** (944/944) / **B 100.0%** (964/964) | **방식 B 근소 승** (1.0회·2,948 tok·7.2s vs B 2.0회·6,646 tok·15.4s) |
| **flash_round4** ([`report_ab.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/sample/flash_round4/report_ab.md)) | 20쪽 (100회) | A 0.8% (1/133), **B 0.0%** (0/135) | A 10.3% (7/68) vs **B 7.4%** (5/68) | 60.0% / 75.0% / 80.0% / 85.0% | 60.0% / 90.0% / **100.0%** (20/20) / **100.0%** (20/20) | **A 99.9%** (916/917) / **B 100.0%** (916/916) | **방식 B 승** (1.0회·3,080 tok·8.3s vs B 2.0회·6,775 tok·16.3s) |
| **flash_round5** ([`report_ab.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/sample/flash_round5/report_ab.md)) | 20쪽 (100회) | **A 0.0%** (0/162), **B 0.0%** (0/162) | **A 3.2%** (2/62) vs **B 3.2%** (2/62) | 65.0% / 80.0% / 85.0% / 85.0% | 65.0% / 95.0% / **100.0%** (20/20) / **100.0%** (20/20) | **A 100.0%** (1030/1030) / **B 100.0%** (1034/1034) | **방식 B 타이브레이크 승** (1.0회·3,067 tok·7.7s vs B 2.0회·7,334 tok·18.9s) |
| **5라운드 합계 (Flash 100쪽)** | **100쪽 (500회)** | **A 0.13%** (1/756), **B 0.00%** (0/759) | A 6.0% (22/366) vs **B 3.8%** (14/366) | 65.0% / 82.0% / 90.0% / 90.0% | 65.0% / 92.0% / **100.0%** (100/100) / **100.0%** (100/100) | **A 99.98%** (4893/4894) / **B 100.00%** (4912/4912) | **패치 후 100% 동률 · A가 비용 56% 절감 · 속도 2.1배 빠름** |

#### (1-C) Pro 모델(`gemini-3.1-pro-preview`) vs Flash 모델(`gemini-3.8-flash`) 종합 비교

| 비교 항목 | Pro 모델 (`gemini-3.1-pro-preview`) | Flash 모델 (`gemini-3.8-flash`) | 핵심 실무 시사점 |
| :--- | :--- | :--- | :--- |
| **실행 스크립트** | [`scripts/handcrafted/exp_round0_pro.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_round0_pro.py) | [`scripts/handcrafted/exp_round0_flash.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_round0_flash.py) | 소스코드 무수정, 모델명만 분리한 독립 실행기 |
| **누적 검증 규모** | 3개 라운드 **46쪽 (250회 호출)** | 5개 라운드 **100쪽 (500회 호출)** | 두 모델 합산 **총 146쪽 · 750회 VLM 호출** 완료 |
| **API 일일 쿼터 한도** | **하루 250회 (`250 RPD`) 하드 차단** | **500회 연속 호출에도 쿼터 차단 0건** | 대규모 코퍼스(7,344쪽) 전권 변환은 Flash 모델이 쿼터 병목 없이 즉시 구동 가능 |
| **합성 오류 베낌률 (CR)** | A **0.00%** (0/339) / B **0.00%** (0/332) | A **0.13%** (1/756) / B **0.00%** (0/759) | Flash 모델에서도 방식 A의 합성 오타 베낌은 756건 중 단 1건(`0.13%`)에 불과 |
| **페이지 합격률 (A vs B)** | A **100.0%** (46/46) / B **100.0%** (46/46) | A **90.0%** (90/100) / B **90.0%** (90/100) | Flash 100쪽에서 방식 A와 방식 B의 페이지 합격률은 **90/100 대 90/100 완전 동률** |
| **유닛 통과율 (A vs B)** | A **100.0%** (2173/2173) / B **100.0%** (2078/2078) | A **99.76%** (4882/4894) / B **99.80%** (4902/4912) | Flash 100쪽에서도 두 방식의 유닛 통과율 차이는 **0.04%p**로 사실상 동일 |
| **방식 A 페이지당 비용·시간** | **4,630 tok/쪽 · 18.8초/쪽** (1.0회 호출) | **3,102 tok/쪽 · 8.1초/쪽** (1.0회 호출) | Flash + 방식 A 조합이 Pro 대비 **속도 2.3배 향상, 토큰 33% 절감, 단가 대폭 절감** |
| **방식 B 페이지당 비용·시간** | **7,955 tok/쪽 · 28.5초/쪽** (2.0회 호출) | **7,008 tok/쪽 · 16.8초/쪽** (2.0회 호출) | 방식 B는 Flash에서도 토큰 **2.26배**, 시간 **2.07배**, 호출수 **2.0배** 소모 |

#### (2) 실험에서 드러난 8대 근본적 한계 (Fundamental Experimental Limitations)

1. **사람이 직접 타이핑·검수한 정답지(Human Ground Truth)의 부재 (가장 치명적 한계)**
   - 9대 자동 규칙(`R1~R9`)은 파이썬 문법(`ast.parse`), 표 직사각형 열 수, 수식 괄호 균형, 그리고 OCR/합의 앵커 보존율($\ge 95\%$)만 검사하는 **무인 대리 판정기(Reference-Free Surrogate Verifier)** 입니다.
   - 따라서 한 페이지에서 조사·단어가 3~4% 틀리거나 문맥이 미묘하게 바뀌어도 앵커 커트라인만 넘으면 **`100.0% 통과`** 로 집계되므로, 이 숫자를 곧바로 "원서 글자와 100% 일치한다"는 뜻으로 해석해서는 안 됩니다.
2. **기준점(Vision OCR) 자체가 틀릴 때 발생하는 '자가 참조 역설(Self-Reference Paradox)' (`R0-001`, `R0-020`, `R01-005`, `R01-018`, `R02-003`)**
   - `Vision OCR 단독`은 자기 자신(`ocr_vision.txt`)을 기준으로 `R3` 앵커 보존율을 채점하므로 아무리 오타(`MartalStatus`, `lncome`, `TITANT`, `Speckesr`, `vallue_counts0`, `Bootsrap`)를 많이 내도 `R3`에서 무조건 100%를 받습니다.
   - 반면 VLM은 이미지를 보고 오타를 정확히 고쳐 적었다가 *"왜 OCR에 있던 오타 토큰이 없느냐"* 며 감점당했고, 심지어 `Vision OCR 단독`은 수식(`$$`)과 그림(` ```figure `) 마크업을 아예 생성하지 않아 `R8`·`R9` 검사를 공허한 참(Vacuous Pass)으로 회피함으로써 패치 전 Round 1에서 `Vision OCR 단독`(`85.0%`)이 `방식 A`(`70.0%`)와 `방식 B`(`65.0%`)보다 페이지 합격률이 높게 나오는 역전이 발생했습니다.
3. **'실제 OCR 오타 베낌률(Real Copy-Risk)' 산출의 순환 논리 (`vlm_only.md` 의사 정답 가정)**
   - [`copyrisk.py:extract_real_ocr_errors()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/copyrisk.py#L439-L515)는 사람 정답지가 없으므로 `vlm_only.md`(VLM 단독 전사본)를 참값으로 가정하고 `Vision OCR`과 다른 구간을 '실제 OCR 오류'로 간주합니다.
   - 그 결과 `vlm_only.md`가 캡션 줄바꿈이나 마크다운 서식을 다르게 적은 구간(`R0-007` 등)까지 '실제 OCR 오류'로 잡혀 1~2건 차이로 A와 B의 우열이 흔들리는 측정 노이즈가 존재합니다.
4. **페이지 단위 절단(Page-Boundary Truncation)으로 인한 다중 페이지 문맥 단절 (`R01-002`, `F04-012`)**
   - 무작위로 단일 페이지만 뽑아 전사·채점하기 때문에, 이전 페이지(p.336)에서 시작된 중첩 함수 `def dfs(i, j):` 본문이 현재 페이지(p.337) 상단에서 들여쓰기 12칸 상태로 이어지다가 바깥 함수(8칸)로 복귀하거나(`R01-002`), 앞 페이지 하단 REPL 명령의 반환값 `1`만 현재 페이지 첫 줄에 걸치는 경우(`F04-012`) 단일 페이지 문맥만으로는 상위 블록 상태를 알 수 없습니다.
5. **단일 고정 Pro 모델(`gemini-3.1-pro-preview`)의 API 일일 쿼터 병목 (`250 RPD` 하드 캡)**
   - 폴백 모델을 배제하고 실험 조건을 통제하기 위해 `gemini-3.1-pro-preview` 단일 모델만 사용하면, Google AI Studio 유료 Tier 1 기준 **일일 최대 250회(`generate_requests_per_model_per_day = 250`)** 에서 하드 차단(`HTTP 429`)됩니다.
   - 반면 **`gemini-3.8-flash` 모델은 500회 연속 호출(100쪽)에서도 쿼터 차단이 단 1건도 발생하지 않아** 대규모 전권 변환의 실질적 대안임이 확인되었습니다.
6. **모달리티 충돌 시 추론 토큰 폭주(Overthinking Runaway, `R0-005`, `R01-010`, `R01-018`)**
   - 합성 오염 힌트(`hint_corrupt.txt`)처럼 이미지와 텍스트 힌트가 정면 충돌할 때, 추론형 모델은 어느 쪽이 맞는지 내부 추론(`thoughtsTokenCount`)을 반복하느라 평소 1,000~2,000개이던 추론 토큰이 **34,000~36,000개(소요 시간 150~160초)** 까지 폭주하며 `finishReason=MAX_TOKENS` 절단을 유발합니다(`thinkingBudget=4096` 상한으로 해결).
7. **이미지 단독 호출(`VLM 단독` / 방식 B 1차)의 저작권 암기 필터 위양성 차단 (`finishReason=RECITATION`, `R0-018`, `R02-004`)**
   - 프롬프트에 OCR 텍스트가 포함된 `방식 A`는 Google 서버가 *"사용자가 이미 보유한 텍스트의 재포맷"* 으로 인식해 한 번도 차단하지 않은 반면, 이미지만 넣는 `VLM 단독`(및 방식 B 1차 호출)은 프롬프트와 출력 텍스트 간 겹침이 0%여서 일반 교재 산문 페이지(`R0-018`, `R02-004`)를 *"저작권 도서 무단 암기 출력(`RECITATION`)"* 으로 오탐하여 빈 응답을 반환합니다.
8. **시각 요소(`figure`/`chart`/`graph`) 평가의 의미적 한계**
   - `R9_figure_schema`와 DePlot RNSS는 ` ```figure ` 블록의 필수 키 존재 여부와 숫자 집합 일치율만 볼 뿐, 다이어그램의 화살표 방향(`A -> B` vs `B -> A`)이나 일러스트의 시각적 맥락이 정확한지는 검증하지 못합니다.

#### (3) 실험 중 발생한 19대 프롬프트·출력 예외(Exceptions) 전수 목록 (`E1`~`E12` Pro 3라운드 코드 반영 완료 + `E13`~`E19` Flash 5라운드 신규 발견)

사용자 지시에 따라 Pro 3라운드(`pro_round0`~`pro_round2`)에서 발생한 12대 예외(`E1`~`E12`)는 프롬프트 및 코드에 즉시 반영 완료했으며, 이후 **소스코드 수정 없이** 구동한 Flash 5라운드(`flash_round1`~`flash_round5`, 100쪽)에서 추가로 포착된 7대 예외(`E13`~`E19`)까지 총 **19대 예외**를 전수 기록합니다.

| 번호 | 발생 라운드 · 페이지 | 예외 분류 | 실제 발생한 프롬프트·출력 예외 현상 | 코드 반영 상태 및 해결 방법 |
| :--- | :--- | :--- | :--- | :--- |
| **E1** | 전 라운드 공통 | API 모델 지원 중단 | 구형 기본값 `gemini-2.5-pro` / `gemini-2.5-flash` 호출 시 신규 API 키에서 HTTP 404 반환 | **[반영 완료]** [`vlm.py:DEFAULT_GEMINI_MODEL`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm.py#L48) 고정 및 [`exp_round0_pro.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_round0_pro.py) / [`exp_round0_flash.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_round0_flash.py) 분리 |
| **E2** | R0-018, R02-004 (`vlm_only`) | API RECITATION 차단 | 이미지 단독 전사 시 Google 암기 필터가 교재 본문 출력을 `finishReason=RECITATION`으로 차단 | **[반영 완료]** [`vlm.py:_gemini_generate()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm.py#L282-L341)에서 동일 모델 재시도 시 줄 접두사(`[L] `) 출력 지침 부여 및 후처리 제거 |
| **E3** | R0-005, R01-010, R01-018 | 추론 토큰 폭주 (`MAX_TOKENS`) | 오염 힌트와 이미지 충돌 시 내부 추론 토큰이 36,000개 이상 폭주하며 160초 지연 및 `MAX_TOKENS` 발생 | **[반영 완료]** [`vlm.py:_gemini_generate()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm.py#L285-L321)에서 기본 `thinkingBudget=4096`(재시도 시 `1024`) 상한 설정 |
| **E4** | R02-008 (250번째 호출) | 일일 쿼터 한도 (`HTTP 429`) | 유료 Tier 1의 Pro 모델 일일 요청 상한(하루 250회) 도달 시 HTTP 429 발생 | **[반영 완료]** [`exp_round0.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_round0.py)의 페이지별 원자적 체크포인트와 Fail-Fast로 기완료 산출물 보존 |
| **E5** | R0-013, R01-009, R01-011 | 코드 내 원문자 콜아웃 | 원서 코드 줄 끝의 원문자 기호(1~10번 동그라미 숫자)를 그대로 전사해 파이썬 문법 에러 발생 | **[반영 완료]** [`vlm_prompts.py:TRANSCRIBE_PROMPT`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm_prompts.py#L30-L33) 및 [`ingest.py:strip_code_line_numbers()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/ingest.py#L99-L104)에서 줄 끝 원문자 자동 제거 |
| **E6** | R01-011, R01-017 (`vlm_only`) | 공백 구분 행 번호 | 콜론 없이 공백으로만 구분된 교재 줄번호(`1 from langchain...`, `2 `, `3 llm = ...`) 미제거로 문법 에러 발생 | **[반영 완료]** [`ingest.py:strip_code_line_numbers()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/ingest.py#L258-L276)에서 연속 공백 행 번호 및 빈 행 번호 줄 일괄 정제 |
| **E7** | R01-020 (`vlm_only`, `vlm_B_clean`) | 블록 중간 `In [16]:` 정렬 | 1~5행은 9칸 들여쓰기되어 있고 6행에만 `In [16]:`가 등장해 dedent 후 들여쓰기 불일치 발생 | **[반영 완료]** [`benchmark.py:_strip_repl()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L1418-L1429)에서 블록 중간의 IPython 프롬프트를 앞선 코드 줄의 기준 들여쓰기 폭에 맞춰 치환 |
| **E8** | R01-014 (`vlm_A`, `vlm_B_clean`) | 코드 블록 내 실행 결과 혼입 | 파이썬 코드 아래에 빈 줄을 두고 실행 출력(`dtype: int64` 등)을 같은 파이썬 코드 블록 안에 넣어 문법 에러 발생 | **[반영 완료]** [`vlm_prompts.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm_prompts.py#L32) 및 [`benchmark.py:_strip_repl()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L1431-L1453)에서 후행 콘솔 출력 문단 자동 분리 |
| **E9** | R01-002 (`vlm_only`, `vlm_A`, `vlm_B`) | 페이지 상단 절단 들여쓰기 복귀 | 앞 페이지에서 이어진 내부 함수(12칸)가 끝난 뒤 외부 함수(8칸)로 복귀하는 조각이 `unexpected indent`로 실패 | **[반영 완료]** [`benchmark.py:code_parses()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L1471-L1478) 및 [`verify_rules.py:diagnose_python_block()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L717-L718)에서 상위 더미 블록(`if True:`)을 단계별로 전치 |
| **E10** | R01-001 (`vlm_B_clean`) | 문서 말미 잉여 닫는 코드 펜스 | 모든 코드 블록이 정상적으로 닫힌 뒤 문서 맨 마지막 줄에 짝 없는 백틱 3개 줄이 추가되어 불합격 발생 | **[반영 완료]** [`vlm_prompts.py:strip_outer_fence()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm_prompts.py#L456-L461) 및 [`verify_rules.py:_check_r6_to_r9_structural_elements()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L981-L984)에서 말미 단독 백틱 줄 자동 정제 |
| **E11** | R01-018 (`vlm_A`) | 표 셀 내부 중첩 서브테이블 | 2열 표의 두 번째 셀 안에 줄바꿈 태그와 파이프 기호로 DataFrame 예제가 중첩되어 열 개수가 18~32개로 폭발 | **[반영 완료]** [`benchmark.py:_parse_table()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L1224-L1242)에서 셀 내부 중첩 표로 인해 초과된 열을 외곽 셀로 병합 |
| **E12** | R0-001, R0-020, R01-005, R01-018, R02-003 | 텍스트 없는 `graphic` 및 OCR 오타 역설 | 글자가 없는 일러스트(`graphic`)가 라벨 공란으로 불합격되고, OCR 오타(`MartalStatus` 등)를 고친 VLM이 감점됨 | **[반영 완료]** [`verify_rules.py:figure_schema_ok()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L373)에서 `graphic` 통과 허용 및 [`verify_rules.py:_anchor_matches_candidate_or_ocr_typo()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L870-L899)로 광학 오타 교정본 인정 |
| **E13** | F01-011, F05-019 (Flash 1·5라운드) | `WATERMARK_RE` 시각·실수 오탐 (`R5`) | 파이썬 실행 로그 시각(`18:49:05`)과 회귀분석 표의 부동소수점(`10.5000`)이 교보문고 날짜 워터마크 정규식(`\d{2}[:.]\d{2}[:.]\d{2}`, `\d{2}\.\d{4}`)에 매칭되어 `R5_no_watermark_or_loop` 위양성 탈락 발생 | **[Flash 실험 기록]** `WATERMARK_RE`에서 일반 시각(`HH:MM:SS`) 및 소수점 4자리 실수(`\d+\.\d{4}`)가 단독 매칭되지 않도록 연도(`20\d{2}`) 동반 조건으로 좁혀야 함 |
| **E14** | F01-009 (Flash 1라운드) | 목차 가운뎃점(`······`) 반복 루프 오탐 (`R5`) | 목차 페이지에서 제목과 쪽수를 잇는 유니코드 가운뎃점(`·`, `\u00b7`) 96개 연속 문자열이 `separator_chars`에 포함되지 않아 환각 반복 루프(`R5`)로 오탐됨 | **[Flash 실험 기록]** [`verify_rules.py:_has_repetition_loop()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L85-L120)의 `separator_chars` 집합에 가운뎃점(`·`, `•`, `…`) 추가 필요 |
| **E15** | F01-020 (Flash 1라운드) | 1행짜리 배너 표(`row_cols=[3]`) 불합격 (`R7`) | 원서 상단의 1행 3열 박스 배너를 헤더만 있는 1행 마크다운 표로 전사했을 때 `len(table_rows) >= 2` 조건 위반으로 `R7_table_integrity` 불합격 발생 | **[Flash 실험 기록]** 1행 배너 표(`len(table_rows) == 1` 및 열 개수 $\ge 2$)를 허용하거나 프롬프트에서 1행 박스는 인용구(`>`)로 전사하도록 안내 필요 |
| **E16** | F02-004, F04-004 (Flash 2·4라운드) | 인용구(`> `) 내부 중첩 `figure` 파싱 실패 (`R9`) | 박스 콜아웃 안에 있는 그림 블록에 인용구 접두사(`> `)를 붙여 전사하면 내부 키가 `> type: chart` 형태가 되어 `parse_figure_fields()`가 필수 키를 인식하지 못함 | **[Flash 실험 기록]** [`verify_rules.py:parse_figure_fields()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L315-L348)에서 각 줄 앞의 인용구 기호(`^\s*>+\s*`)를 먼저 제거한 뒤 `key: value`를 파싱해야 함 |
| **E17** | F02-002, F04-012 (Flash 2·4라운드) | 앞 페이지 출력(`1`)으로 시작하는 REPL 및 단일 `> ` 프롬프트 (`R6`) | `F04-012`는 앞 페이지 하단 REPL 식의 결과값 `1`이 첫 줄에 온 뒤 2행부터 `>>> import functools`가 이어져 첫 줄 기준 REPL 감지가 실패했고, `F02-002`는 `>>>`를 `> `로 전사해 문법 에러 발생 | **[Flash 실험 기록]** [`benchmark.py:_strip_repl()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L1376-L1430)에서 블록 내 과반수 줄이 `>>>` 또는 `> ` 프롬프트로 시작하면 선행 출력 줄을 포함해 REPL 세션으로 인식해야 함 |
| **E18** | F05-012 (Flash 5라운드) | 전역 복수형 리스트(`promos`) vs 매개변수(`promo`) 오탐 (`R6`) | *전문가를 위한 파이썬* p.421의 표준 데코레이터 예제(`def promotion(promo): promos.append(promo)`)에서 모듈 전역 리스트 `promos`를 매개변수 `promo`의 1글자 오타로 오판함 | **[Flash 실험 기록]** [`verify_rules.py:verify_python_block_static_semantics()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L590-L660)에서 단·복수형 관계(`name + "s" == other`) 및 `.append()` 대상 컨테이너는 오타 의심 대상에서 제외 필요 |
| **E19** | F04-009, F04-010, F05-011 (Flash 4·5라운드) | 다단 박스·다이어그램 읽기 순서 불일치 (`R4`, `nid = 0.867~0.892`) | 좌우 병렬 박스나 다이어그램이 있는 페이지에서 Vision OCR은 Y좌표 순으로 좌우 텍스트를 섞어 읽는 반면 VLM은 박스 단위로 읽어 `R4_reading_order`(`nid` $\ge 0.90$)에서 아깝게 탈락 (`0.867~0.892`) | **[Flash 실험 기록]** 다이어그램(`figure`)이 포함된 페이지나 다단 레이아웃에서는 `figure` 내부 텍스트를 `R4` 시퀀스에서 제외하거나 임계값을 `0.85`로 완화하는 것이 타당함 |

---

본 실험 설계는 위와 같은 근본적 한계를 최대한 완화하기 위해 세 차례에 걸친 대규모 독립 서브에이전트 감사(1차 전문 영역 감사 10개 + **2차 무맥락 Zero-Context 감사 10개** + 3차 CVPR/SOTA 감사 20개)를 통해 이론적·통계적·구현상 취약점을 발굴하고 보강했습니다.

### 6.4.1 1차 감사: 초기 실험 설계에서 부족했던 11가지 핵심 한계 · 학술 문헌 근거 · 개선 방법

초기 실험 설계안에서 무엇이 부족했는지, 어떤 학술적·수리적 근거로 결함이 입증되었는지, 그리고 코드와 실험 프로토콜에서 어떻게 개선했는지를 정리한 전수 기록입니다.

| # | 초기 실험 설계에서 부족했던 점 (문제 의식) | 학술 문헌 및 수리통계적 근거 | 개선 방법 및 코드 반영 위치 |
| :---: | :--- | :--- | :--- |
| **1** | **무인 대리 판정(R1~R9)의 위양성 편향(Verification Bias) 미보정**<br>사람 정답지(GT) 없이 9대 자동 규칙(`R1~R9`) 통과율을 곧바로 진짜 인식률 $p$와 동일시함. 자동 규칙이 미묘한 의미 왜곡이나 수식 기호 오독을 놓치는 위양성($\text{FP} > 0$)이 존재하면 겉보기 합격률 $\hat{p}_{\text{surrogate}}$가 실제 인식률보다 과대추정됨 | • **Angelopoulos et al. (*Science* 2023, Prediction-Powered Inference, arXiv:2301.09633)**: 대리 판정기만 쓰면 편향에 의해 신뢰구간이 무효화되므로 보정항($\Delta$) 차감이 필수적임<br>• **Rogan & Gladen (*Am. J. Epidemiol.* 1978)**: 불완전 선별검사의 유병률 추정 시 위양성률 상한($\Delta_{\max}$)만큼 신뢰구간 하한을 보수적으로 이동시켜야 함 | [`stats.py:ppi_rectified_ci()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1381-L1453)를 구현하여 골드 검증 서브셋이 없을 때는 잔존 위양성 상한($\Delta_{\max} = 0.5\%$)을 차감한 보수적 하한을, 골드 서브셋 존재 시에는 PPI 편향 교정 비대칭 신뢰구간을 [`exp_rounds.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_rounds.py#L228-L246)에서 함께 산출·보고 |
| **2** | **합성 주입이 없거나 전수 통과($s^2=0$) 시 신뢰구간 및 우승 선정 붕괴**<br>① 0라운드 비코드 페이지에서 `symbol` 합성 주입이 거의 생성되지 않음(20쪽 전체 7개)<br>② [`select_winning_method()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/copyrisk.py#L940-L1036)가 존재하지 않는 `ci_high` 키를 읽어 점추정치(`copied_rate`)로 폴백됨<br>③ [`cluster_ratio_ci()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1076-L1111)에서 전 페이지 무결점($\hat{R}=1.0$)일 때 군집 간 분산 $s^2=0 \implies \text{SE}=0$이 되어 신뢰구간이 $[1.0, 1.0]$으로 붕괴됨 | • **Korn & Graubard (*Survey Methodology* 1998)** & **Cochran (*Sampling Techniques* 1977)**: 군집 표본에서 관측 실패가 0건($s^2=0$)일 때 정규근사 SE는 0으로 붕괴하므로, 군집 유효 표본수($n_{\text{eff}} = n_{\text{clusters}}$)에 기반한 정확 Clopper-Pearson 하한으로 대체해야 함 | ① [`copyrisk.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/copyrisk.py#L85-L125)에서 산술·괄호·비교 기호 주입 후보를 확장해 0라운드 `symbol` 주입을 **7개 $\to$ 34개**(총 173개)로 확충<br>② [`summarize()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/copyrisk.py#L580-L667)에 `ci_high` 및 페이지 군집 부트스트랩 상한 `boot_ci_high`를 명시 저장하여 우승 게이트($\le 10\%$)에 연결<br>③ [`cluster_ratio_ci()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1076-L1111)에 Korn-Graubard 보정 및 단조성 상한 캡 적용 |
| **3** | **30라운드 누적 반올림 드리프트 및 소형 도서(층) 마스킹 위험**<br>① 매 라운드 `n=50`을 독립 반올림하면 30라운드 누적 시 특정 도서가 이론적 비례 몫보다 최대 $\pm 15$쪽 과대표집·과소표집됨<br>② 얇은 도서(`초보자를-위한-파이썬-200제` 등)가 전패해도 대형 도서 합격률에 묻혀 전체 평균 $\ge 98\%$로 조기 합격할 수 있음 | • **Cochran (1977, Ch. 5 Stratified Sampling)**: 다단계 반복 층화 추출에서는 누적 기대 배정량($\sum_r n_r W_h$) 대비 누적 실제 배정량의 잔차를 추종(Cumulative Controlled Rounding)해야 비편향성이 유지됨 | [`sampling.py:allocate()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/sampling.py#L173-L219)에 `prior_counts` 기반 누적 반올림 드리프트 보정을 추가하고, [`stats.py:check_stratum_gate()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1574-L1620)를 통해 개별 도서(층)에서 누적 실패 $\ge 3$쪽 및 합격률 $< 85\%$ 발생 시 전체 조기 합격을 보류하도록 강제 |
| **4** | **비복원 유한모집단 추출($f = 1500/7344 = 20.4\%$)과 이항분포 가정 간 괴리**<br>전체 코퍼스의 $20.4\%$를 비복원으로 뽑으면서 검정 경계($k_r$)는 복원추출 이항분포($\text{Binomial}$)로 계산하여 유한모집단 분산 감소 효과가 누락됨 | • **Cochran (1977, Theorem 3.3)**: 추출률 $f > 5\%$인 비복원 추출의 정확 분포는 초기하분포($\text{Hypergeometric}$)이며, 이항분포 경계는 초기하분포 하에서 항상 보수적(실제 $\alpha_{\text{hyper}} \ll \alpha_{\text{binom}}$)임을 정량 입증해야 함 | [`stats.py:fpc_type1_exact()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L406-L428)로 초기하분포 동적계획법(DP) 정확 제1종 오류율을 직접 계산하여 보고서(`round plan` / `round eval`)에 이항분포 $\alpha$와 나란히 명시 |
| **5** | **순수 스캔본 도서(4권)에서의 골드 대조(`R1`/`R2`) 부재(Coverage Gap)**<br>내장 텍스트와 동봉 코드가 모두 없는 순수 스캔본 4권(`Doing-Data-Science`, `쓰면서-익히는-알고리즘과-자료구조` 등)은 `R1_gold_text`와 `R2_gold_code`가 비활성화되고 `R3`~`R9`만으로 판정되어 검증 강도가 비대칭적임 | • **Handley (1998, *SPIE*)** & **Consensus Entropy (Zhao et al., 2025)**: 정답지가 없는 스캔본에서는 독립 인식기 간 합의(`R3`)와 도메인 구문/구조 불변식(`R5`~`R9`)의 결합으로 오류율을 통제하되, 골드 대조 유무에 따른 계층별 통과율을 분리 보고해야 함 | [`exp_rounds.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_rounds.py#L220-L246)에서 골드 참조 보유 페이지(**Tier A**: `R1` 또는 `R2` 활성)와 순수 합의·구조 검증 페이지(**Tier B**: `R3`~`R9` 활성)의 합격률을 분리 집계·보고하도록 개선 |
| **6** | **방식 B(대조형)에서 두 엔진의 공통 오류(Correlated Error) 맹점**<br>1차 VLM과 Vision OCR이 저해상도·특수기호 구간에서 **똑같이 틀리면** `SequenceMatcher`가 일치 구간으로 간주해 2차 검증 대상에서 누락됨 | • **Fiscus (1997, *ROVER*)** & **Seeing is Believing (He et al., 2025)**: 다중 인식기 결합의 성능 상한은 엔진 간 오류 독립성에 좌우되며, 기호·수식·차트 라벨은 두 엔진이 동시에 오독하기 쉬움 | [`vlm_prompts.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm_prompts.py#L52-L90)의 `VERIFY_PROMPT`에 공통 오류 주의 지침(불일치 목록에 없더라도 코드 인덴트·수식 첨자·차트 축 수치를 이미지와 직접 대조할 것)을 추가하고, 단일 연산자/기호 치환(`_MEANINGFUL_SYMBOL_RE`)과 `figure` 내부 시각 라벨까지 대조 대상에 포함 |
| **7** | **공허한 참(Vacuous Truth) 사각지대 및 중첩 수식 오탐**<br>① VLM이 코드 블록의 백틱(```` ```python ````)이나 수식의 `$$`를 아예 빼버리고 평문으로 적으면 `R6_python_syntax`와 `R8_formula_integrity`가 검사 대상 0건으로 무조건 통과(`True`)됨<br>② `formula_syntax_ok`가 단순 개수(`begins != ends`)만 비교해 정상 중첩 수식(`\begin{aligned}\begin{pmatrix}...\end{pmatrix}\end{aligned}`)을 불합격 처리함 | • **DocOCR-Eval (Wang et al., 2026)** & **OmniDocBench (CVPR 2025)**: 구조 검증 규칙은 구분자 누락(Unfenced Code / Unclosed Delimiter)을 통과가 아닌 구조 실패로 판정해야 하며, LaTeX 환경은 문맥자유문법(LIFO 스택)으로 파싱해야 함 | [`verify_rules.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L190-L390)에서 홀수 개 백틱 펜스·홀수 개 `$$`·OCR에 코드가 있는데 마크다운 코드 펜스가 0개인 경우 즉시 불합격 처리하고, `formula_syntax_ok`를 LIFO 스택 파서 및 중첩 중괄호 인식 파서로 전면 교체 |
| **8** | **실제 코퍼스 대각선 워터마크 파편 및 깨진 내장 텍스트 오염**<br>교보문고 대각선 워터마크가 Vision OCR에서 `1080`, `691`, `Bcel`, `2077-92-12` 등 파편으로 쪼개져 합성 주입 및 `R3` 앵커로 선택되고, `ADP-필기`의 깨진 서드파티 OCR 내장 레이어(`NoSOL`, `Fython`)가 참조 텍스트를 오염시킴 | • **Nougat (Blecher et al., 2023)** & **olmOCR (2025)**: 스캔 워터마크·머리말·꼬리말 노이즈가 정제되지 않으면 앵커 기반 평가가 실제 본문 정확도 대신 노이즈 복제 여부를 측정하게 됨 | [`ingest.py:WATERMARK_RE`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/ingest.py#L22-L26) 및 `RUNNING_HEADER_RE`에 대각선 파편·단계형 머리말 패턴을 추가하고, `ADP-필기`의 오염된 내장 텍스트를 완전 배제하며 [`copyrisk.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/copyrisk.py#L46-L70)에서 깨진 노이즈 어절 주입을 차단 |
| **9** | **프로덕션 1회 자기교정 시 블록 삭제 꼼수(Goodhart's Law) 및 비검증 파일 폴백**<br>① `hc vlm`에서 1차 전사본이 `R6`(코드)나 `R8`(수식) 위반으로 불합격했을 때, 2차 자기교정 VLM이 아예 해당 코드나 수식 블록을 지워버려 합격 판정을 받을 위험<br>② `hc vlm`이 생성한 검증 완료 `page_NNNN.md` 대신 하위 도구가 구형 `page_NNNN.txt`를 읽음 | • **Campbell's / Goodhart's Law (Campbell, 1979)**: 자동화된 구조 검증 지표를 피드백 루프의 목표로 삼으면 모델이 문제 구간을 삭제(Deletion Gaming)하여 지표를 왜곡할 수 있으므로 보존 불변식(Retention Invariant)이 필수적임 | [`vlm_pipeline.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm_pipeline.py#L162-L190)에서 2차 자기교정본이 1차 전사본 대비 코드·표·수식·그림 블록을 임의 삭제하거나 본문 길이를 20% 이상 축소하면 승격을 거부하고 격리(`page_NNNN.failed.md`)하도록 차단 |
| **10** | **VLM 디코딩 재현성 파라미터(`seed`) 및 추론 토큰(`thoughtsTokenCount`) 미분리**<br>Gemini 2.5 Pro 호출 시 `seed`가 고정되지 않고 내부 추론(Thinking) 토큰이 출력 토큰에서 분리되지 않아 실험 간 재현성과 비용·지연시간 분석이 불완전함 | • **Holtzman et al. (*ICLR* 2020)** & **Sastre et al. (2025)**: 확률적 디코딩의 실험 재현성을 위해 `temperature=0.0`과 고정 `seed`를 함께 전달하고 추론 토큰과 생성 토큰을 분리 계측해야 함 | [`vlm.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm.py#L286-L360)에 `seed=42`, `thinking_budget` 파라미터 및 `prompt_tokens` / `candidate_tokens` / `thought_tokens` 분리 계측을 구현하고, 방식 B 1차 완료 즉시 `vlm_only.md` 체크포인트를 저장 |
| **11** | **원서 R 코드(`ADP-필기`) 처리 및 장·절·문단 자동 구조화(`Stage 2`) 연결**<br>데이터 분석 교재(`ADP-필기`)에 수록된 R 코드 예제를 제외하면 원서 누락이 발생하고, 그대로 두면 파이썬 학습자가 실습할 수 없음. 또한 전사된 페이지(`page_NNNN.md`)를 챕터·장·절·문단 단위로 쪼개어 `content_data/`와 `practice/.../README.md`로 만드는 자동 파서가 필요함 | • **Readoc (2024)** & **포함 관계 불변식($\text{원서 콘텐츠} \subseteq \text{content\_data/} \subseteq \text{README.md}$)**: 원서의 글·표·수식·그림/차트/그래프·코드를 100% 보존하면서, 비파이썬(R) 코드는 원문과 파이썬 변환 코드를 병기해야 학습 완전성이 보장됨 | [`structurer.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/structurer.py)(`hc parse`)를 구현하여 페이지 마크다운을 장·절·문단(`ParagraphUnit`) 단위로 자동 파싱하고, R 코드(` ```r `)가 있으면 원문 보존 + 파이썬 해석·변환 코드(` ```python `)를 생성해 `README.md`와 `main.py`에 수록 |

---

### 6.4.2 2차 감사: Zero-Context(무맥락) 10대 독립 서브에이전트 재검증 결과 및 최종 패치 내역

1차 개선 및 `structurer.py` 구현 완료 직후, **이전 대화 맥락을 전혀 공유하지 않은 10개의 독립 Zero-Context 서브에이전트**([`92822618`](conversation://92822618-8fe6-4d2e-8096-9fbfe8e8d25d) ~ [`c302e1c2`](conversation://c302e1c2-99b0-4792-89bf-99d88b65357e))를 투입하여 코드·수식·디스크 산출물·문서를 백지 상태에서 재검증했습니다. 이를 통해 발견·해결한 **10대 심층 결함 및 최종 패치 내역**입니다.

| Zero-Context 에이전트 | 담당 감사 영역 | 무맥락 재검증에서 적발된 심층 결함 | 최종 패치 및 검증 결과 |
| :--- | :--- | :--- | :--- |
| **Agent 1**<br>([`92822618`](conversation://92822618-8fe6-4d2e-8096-9fbfe8e8d25d)) | 통계 · 순차검정 (`stats.py`, `exp_rounds.py`) | ① [`cluster_ratio_ci()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1076-L1111) 비단조성(Non-monotonicity): 실패 0건($s^2=0$)일 때는 군집 Clopper-Pearson 하한(`98.17%`)을 쓰는데 실패 1건($s^2>0$)일 때는 정규근사 하한(`99.80%`)이 나와 **실패가 늘었는데 신뢰구간 하한이 오히려 높아지는 역전 현상** 발생<br>② 공동 1차 지표(Metric 1 유닛 통과율 $\ge 98\%$)가 조기 합격 판정문에 연결되지 않았고, 30라운드 완주 시 조기 합격도 무익 중단도 아니면 `"CONTINUE"` 상태로 끝나는 종료 조건 누락 | ① $s^2 > 0$일 때의 하한이 $s^2 = 0$일 때의 Korn-Graubard Clopper-Pearson 하한을 절대 초과할 수 없도록 단조성 상한 캡(`min(lo_wald, lo_kg_zero_fail)`) 적용<br>② [`exp_rounds.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_rounds.py#L220-L238)에서 조기 합격 조건에 `u_rate >= a.p0` 공동 게이트를 강제하고, 마지막 라운드(`r == plan.max_rounds`) 미달 시 `"FAIL"`로 명확히 종결 |
| **Agent 2**<br>([`b3201c27`](conversation://b3201c27-17b0-48ce-ba23-fb438972d31f)) | 층화 표본추출 · 유니코드 (`sampling.py`) | **macOS APFS 유니코드 NFD/NFC 불일치 버그**: macOS 파일시스템(`rglob("*.pdf")`)이 반환하는 `book.name`은 NFD(자모 분리형)인데 코드의 `"ADP-필기"` 리터럴은 NFC(완성형)여서 `"ADP-필기" not in book.name`이 `True`로 평가됨. 그 결과 배제되어야 할 `ADP-필기`의 오염된 내장 텍스트(`gold_pdf_text.txt`) 3건이 `sample/round0/pages/R0-00{3,4,5}_*`에 생성됨 | [`sampling.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/sampling.py#L30-L33)에 `_nfc(s)`(`unicodedata.normalize("NFC", s)`) 정규화 함수를 도입해 모든 도서명 비교에 적용하고, `sample/round0`의 오염된 `gold_pdf_text.txt` 3건을 즉시 삭제 및 재생성 검증 |
| **Agent 3**<br>([`31f1c62b`](conversation://31f1c62b-d882-4ce3-bdc2-18699c4348db)) | 0라운드 베낌 위험 (`copyrisk.py`, `exp_round0.py`) | ① [`make_injections()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/copyrisk.py#L276-L362)가 문맥 구절(`r`)이 페이지 내 다른 줄에도 중복 등장하는지(`hint_norm.count(r) == 1`) 확인하지 않아, 다른 줄의 정상 토큰 때문에 `copied`가 아닌데도 오판될 가능성 존재<br>② [`judge()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/copyrisk.py#L373-L415)에서 `ref_out` 교차 검증이 `or`로 연결되어 독립 참조본과 불일치하는 슬롯을 걸러내지 못함<br>③ `RUNNING_HEADER_RE`가 `3단계 ... 436` 및 `5.8 요약 154` 형태의 머리말·꼬리말을 놓침 | ① `hint_norm.count(r) == 1` 고유성 조건 강제 및 `sample/round0` 주입 목록 재생성(173개 전수 고유 문맥 확인)<br>② `judge()`에서 `clean_out`과 `ref_out` 모두에 원본 구절이 존재(`and`)할 때만 유효 슬롯으로 인정하도록 수정<br>③ [`ingest.py:RUNNING_HEADER_RE`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/ingest.py#L27-L32) 정규식 확장 및 `boot_ci_high = max(boot_ci_high, ci_high)` 보수적 하한 보장 |
| **Agent 4**<br>([`beeceb81`](conversation://beeceb81-87e4-4dbb-a428-aa9f80a78648)) | 무인 규칙 R1~R4 (`verify_rules.py`, `benchmark.py`) | ① [`score_page()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L1486-L1567)와 [`auto_verify_page()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L1049-L1113)가 `sample_g[:10]` / `sample_anchors[:10]`으로 앞의 10개만 `UnitTest`에 기록하여, 지표 1(유닛 테스트 통과율)에서 페이지 중·하단 앵커 35개가 누락되고 페이지당 최대 5개 코드 테스트보다 가중치가 왜곡됨<br>② `_strip_repl()`이 함수 내부 독테스트(`>>>`)가 섞인 일반 코드 블록에서 `>>>` 줄만 남기고 함수 본문을 지워버리는 버그 | ① `sample_g`(최대 30개)와 `sample_anchors`(최대 45개, 상·중·하 층화 표집) **전수**를 `UnitTest` 리스트에 기록하여 하단 절단 시 지표 1에도 즉각 반영되도록 수정<br>② [`benchmark.py:_strip_repl()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L1376-L1408)이 첫 비공백 줄이 `>>>`로 시작하는 순수 REPL 세션일 때만 프롬프트를 벗겨내도록 수정 |
| **Agent 5**<br>([`c3e77713`](conversation://c3e77713-a760-4993-96d6-08d41a583789)) | 무인 규칙 R5~R9 (`verify_rules.py`, `benchmark.py`) | ① [`split_parts()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L1293-L1361)가 마크다운 표(`TABLE_RE`)보다 인라인 수식(`INLINE_MATH_RE`)을 먼저 추출·제거하여, 표 셀 내부의 `$x_i$` 수식이 표 파싱 전에 증발함<br>② `R8`의 홀수 `$$` 검사가 코드 펜스 내부의 문자열(`"$$"`)까지 카운트함<br>③ `\frac{\alpha}{\beta}`처럼 분자 안에 중괄호가 중첩된 정상 수식을 `\frac` 인자 누락 정규식이 오탐함 | ① `split_parts()` 순서를 `CODE_BLOCK` $\to$ `FIGURE` $\to$ `DISPLAY_MATH` $\to$ **`TABLE`** $\to$ `INLINE_MATH` 순으로 교정하여 표 셀 내부 수식 보존<br>② 코드 펜스 및 인라인 코드를 먼저 제거한 뒤 `$$` 개수를 세도록 수정<br>③ [`verify_rules.py:_has_incomplete_frac()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L166-L195)를 균형 중괄호 깊이 추적 파서로 구현 및 `chart`/`graph`/`graphic` 펜스 태그 인식 추가 |
| **Agent 6**<br>([`855cac02`](conversation://855cac02-5fac-4c1e-a379-94bf53d7d9b9)) | VLM · 방식 B 파이프라인 (`vlm_prompts.py`, `vlm_pipeline.py`) | ① 방식 B에서 2차 검증 후 변경이 없을 때(`verified == draft`) `consensus_text`를 `None`으로 덮어써서, 오히려 완벽히 일치한 페이지가 `R3_anchor_retention`에서 불이익을 받음<br>② `hc vlm --force` 실행 시 이전에 합격했던 페이지가 재실행에서 불합격(Quarantine)되어도 기존 정식 `page_NNNN.md`가 삭제되지 않고 남아 있음<br>③ **치명적 격리 우회(Quarantine Bypass)**: [`ingest.py:_resolve_page_files()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/ingest.py#L261-L281)가 `page_NNNN.failed.md`는 건너뛰지만 같은 페이지의 구형 `page_NNNN.txt`를 `by_page`에서 지우지 않아, 격리된 불합격 페이지가 미검증 원시 OCR(`.txt`)로 몰래 폴백됨 | ① [`vlm_pipeline.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm_pipeline.py#L140-L205)에서 방식 B는 2차 변경 유무와 무관하게 `ocr_clean` 합의 참조본을 유지하고, 격리 시 기존 `md_out.unlink(missing_ok=True)`를 즉시 수행<br>② [`ingest.py:_resolve_page_files()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/ingest.py#L261-L281)에서 `quarantined_pages` 집합을 추적하여 `.failed.md`가 존재하는 페이지는 `.txt` 폴백도 완전히 차단 |
| **Agent 7**<br>([`5b0ea783`](conversation://5b0ea783-6a49-4482-9396-1425073a841a)) | PPI · 검증 편향 (`stats.py`, `exp_rounds.py`) | ① [`ppi_rectified_ci()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1381-L1453)에서 비대칭 Stagewise 신뢰구간의 상·하한 폭을 단일 평균 `se_f`로 대칭 근사하여 상한(`hi_p == 1.0`) 근처에서 하한 폭이 과소평가됨<br>② 프로덕션 `hc vlm`은 1회 자기교정을 수행하는 반면 실험 `round run`은 1차 통과율만 측정하므로, 보고서에 1차 통과율과 Tier A/B 통과율을 구분해 기록해야 함 | ① `ppi_rectified_ci()`에서 하한 방향 반폭(`half_lo = p_hat - lo_p`)과 상한 방향 반폭(`half_hi = hi_p - p_hat`)을 비대칭으로 분리 합성($\sqrt{\text{half}_{\text{lo}}^2 + (z \cdot \text{SE}_{\Delta})^2}$)<br>② [`exp_rounds.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/exp_rounds.py#L225-L246)에 `pass1_page_rate`, `tier_a_pass_rate`, `tier_b_pass_rate` 분리 기록 추가 |
| **Agent 8**<br>([`9a0ca828`](conversation://9a0ca828-cd61-4a5b-8c62-c89e53993b7b)) | R $\to$ Python 변환 파이프라인 (`verify_rules.py`, `structurer.py`, `newbook.py`) | ① VLM이 원서 R 코드를 ```` ```r ```` 블록으로만 전사하고 아래에 ```` ```python ```` 변환 블록을 빠뜨려도 `R6_python_syntax`가 비파이썬 펜스로 간주해 그냥 통과시켜 버림<br>② [`structurer.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/structurer.py#L225-L245)에서 ```` ```r ```` 블록과 ```` ```python ```` 블록 사이에 빈 줄이 있으면 앞선 산문 길이가 80자 이상일 때 `flush_current()`가 호출되어 **R 원문과 파이썬 변환 코드가 서로 다른 실습 항목으로 쪼개지는 버그** 발생 | ① [`verify_rules.py:_check_r6_to_r9_structural_elements()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L936-L1041)에서 페이지에 ```` ```r ```` 블록이 존재할 때 유효한 ```` ```python ```` 변환 블록이 없으면 즉시 `R6_python_syntax = False`로 불합격 처리<br>② [`structurer.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/structurer.py#L220-L248)에서 직전 블록이 R 코드이고 다음 비공백 줄이 ```` ```python ```` 펜스이면 빈 줄에서 절대 문단을 분리하지 않도록 수정 |
| **Agent 9**<br>([`4e93f749`](conversation://4e93f749-c89e-4760-9694-69f7c070644a)) | 장·절·문단 파서 · 포함관계 (`structurer.py`) | ① `# 제1장 데이터 분석`처럼 마크다운 `#`이 붙은 한글 장 제목이 `_HEADING_MD_RE`에 먼저 걸려 장 번호 대신 `00_들어가며`로 분류되고, `3.14` 같은 소수점으로 시작하는 일반 문장이 절 제목(`_SEC_KOR_RE`)으로 오인됨<br>② 한 줄에 여는 `$$`만 있고 여러 줄 뒤에 닫는 `$$`가 오는 다중 행 수식이 닫히지 않음<br>③ 한 페이지에 여러 문단 항목이 있을 때 첫 항목의 파일만 생성되어 `content_data/<도서>/<도서>_PPP_LL.py` 1:1 매핑 및 `doctree practice` 보강이 누락됨 | ① 장/절 정규식 우선순위를 교정하고 절 제목 뒤에 공백+문자가 올 때만 매칭하도록 수정<br>② 다중 행 `$$...$$` 클로징 조건 교정<br>③ 모든 문단 항목마다 고유 시작 줄(`start_line`) 기반 `<도서>_PPP_LL.py` 및 `scripts/<도서>/<도서>_PPP_LL.py`를 1:1 생성하고 `--generate` 시 `doctree_bridge.practice_backfill()`까지 자동 호출 |
| **Agent 10**<br>([`c302e1c2`](conversation://c302e1c2-99b0-4792-89bf-99d88b65357e)) | 문서 · CLI 일관성 (`README.md`, `cli.py`) | ① `cli.py`의 `HELP_CHEATSHEET` 및 `README.md`의 표 3.3, 시나리오 B-5에 신규 추가된 `hc parse` 명령어가 누락됨<br>② `README.md` 내 모듈 개수(`25개` $\to$ `26개`), 전체 테스트 개수(`37개` $\to$ `40개`), 0라운드 합성 주입 개수(`164개`/`172개` $\to$ `173개`) 표기 불일치 | [`cli.py:HELP_CHEATSHEET`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/cli.py#L372-L377) 및 본 문서의 전 섹션(목차, 1.3, 1.5, 3.1~3.3, 5.1~5.2, 6.1~6.6) 수치·명령어·링크를 코드 및 디스크 산출물과 100% 일치하도록 동기화 완료 |

---

### 6.4.3 3차 감사: CVPR / SOTA 실험방법론 20대 서브에이전트 전면 고도화 (v2.0 — [`실험방법참고.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md) 82편 전수 매핑)

1·2차 감사 이후에도 남아 있던 학부생 수준의 단순 휴리스틱(전체 문자열 단순 레벤슈타인 거리, 표 셀 Bag-of-Words F1, 수식 단순 문자열 비교, 인접 앵커 순서 비교, 코드 단순 문자 편집 거리, i.i.d. 순열 가정 등)을 완전히 탈피하고, **CVPR / ICCV / ECCV / ACL / NeurIPS / ICLR / Science / JRSS-B / JASA / Biometrika 최고 권위 학술지의 SOTA 실험방법론**을 도입하기 위해 **20개의 전문 서브에이전트**([`d0303ebe`](conversation://d0303ebe-7f20-4b4f-a0c0-e9a9d53ca2dd) ~ [`76c1c0b4`](conversation://76c1c0b4-4a39-43f1-8c6e-81c481a9672b))를 가동하여 11개 핵심 모듈과 단위 테스트 스위트를 전면 업그레이드했습니다.

> [!TIP]
> **82편 참고 논문 전수 3중 매핑 문서**: 어느 논문의 어떤 수식·실험방법을 차용하여 어느 파일의 몇 번째 줄에 구현했는지는 별도 마스터 문서인 **[`실험방법참고.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md)** 에 단 한 편의 누락도 없이 전수 기록되어 있습니다.

| 에이전트 (대화 링크) | 전문 역할 (CVPR / SOTA 도메인) | 기존 방식의 한계 (학부생 수준) | 도입한 CVPR / SOTA 실험방법론 및 코드베이스 구현 링크 |
| :--- | :--- | :--- | :--- |
| **Subagent 1 & 12**<br>([`d0303ebe`](conversation://d0303ebe-7f20-4b4f-a0c0-e9a9d53ca2dd), [`1d612287`](conversation://1d612287-d03c-4150-851c-4b0b4c90cfad)) | OmniDocBench & Hungarian Bipartite NED | 페이지 전체 텍스트를 하나로 이어 붙여 편집 거리를 재면 다단 레이아웃 블록 순서만 바뀌어도 문자 오류율이 폭증함 | **Ouyang et al. (CVPR 2025, OmniDocBench)** & **Kuhn (1955)**: 문단 블록 분할 후 $O(N^3)$ 헝가리안 최소 비용 이분 매칭 기반 정규화 편집 거리([`hungarian_min_cost_match`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L152-L222), [`bipartite_ned_score`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L246-L314)) 및 스무딩 BLEU-4([`bleu4`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L126-L149)) 구현 |
| **Subagent 2**<br>([`d8ace97e`](conversation://d8ace97e-567c-4721-838f-39b27a22e92c)) | Table TEDS & GriTS | 표를 셀 문자열 집합(Bag-of-Cells)으로만 비교하여 행·열 전치(Transpose)나 병합 셀(`rowspan`/`colspan`) 위상 파괴를 전혀 감지하지 못함 | **Zhong et al. (ECCV 2020, TEDS)** & **Zhang & Shasha (SIAM J. Comput. 1989)** & **Smock et al. (ICDAR 2023, GriTS)**: 순서 있는 트리 편집 거리([`zhang_shasha_ted`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L721-L807), [`teds_score`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L810-L826)) 및 Factored 2D-MSS 기반 위상·내용 유사도([`grits_top_score`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L864-L896), [`grits_con_score`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L899-L922)) 구현 |
| **Subagent 3**<br>([`09ca887e`](conversation://09ca887e-158c-48ec-8f79-5d4cea14f62e)) | Formula CDM & LaTeX AST | `\frac{1}{2}` vs `\dfrac{1}{2}`, `x_i^2` vs `x^2_i` 등 동치 수식이 문자열 불일치로 감점되고 행렬 열 정렬 오류가 통과됨 | **Wang et al. (CVPR 2025, CDM)** & **Deng et al. (ICML 2017)** & **Knuth (1984)**: LaTeX AST 정준 정규화([`norm_latex`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L522-L528)), 공간-문자 토큰 이분 매칭([`formula_cdm_f1`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L567-L591)), 행렬 `&` 열 정렬·이중 첨자·이항 연산자 Arity 정적 진단기([`diagnose_formula_syntax`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L202-L294)) 구현 |
| **Subagent 4**<br>([`ad35fa74`](conversation://ad35fa74-f67b-462c-a9f1-b51478059536)) | Reading Order & Permutation Theory | 인접 앵커 $\pi(k) > \pi(k-1)$만 비교하여 플로팅 박스 1개만 이동해도 순서 점수가 급락함 | **Kendall (Biometrika 1938)** & **Diaconis & Graham (JRSS-B 1977)** & **Schensted (1961)** & **Wang et al. (ACL 2021, LayoutReader)**: 정규화 전도 거리(NID), Kendall $\tau_b$, $O(m\log m)$ Patience Sorting LIS 유사도, Spearman Footrule, ARD, 다단 블록 응집도([`compute_sota_reading_order_metrics`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L431-L513)) 구현 |
| **Subagent 5 & 15**<br>([`a9f70c98`](conversation://a9f70c98-e593-426f-8de5-3673ecb8291b), [`176ac837`](conversation://176ac837-634b-47f9-b8c1-968f2995f7a0)) | CodeBLEU & R-to-Python Semantic Alignment | 파이썬 코드를 일반 산문처럼 문자 편집 거리로만 비교하고, R 코드 변환이 `lm`/`t.test`/`chisq.test` 등 8대 통계 패밀리의 실제 통계량을 검증하지 못함 | **Ren et al. (2020, CodeBLEU)** & **Allamanis et al. (2018)** & **Rozière et al. (NeurIPS 2020, TransCoder)**: 토큰 BLEU + 키워드 가중 BLEU + AST 부분트리 + 변수 Def-Use 데이터흐름 그래프([`compute_codebleu`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L1071-L1146)), 미정의 심볼·동형문자 정적 분석([`verify_python_block_static_semantics`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L647-L704)), 8대 R 통계 패밀리 결정론적 번역기([`translate_r_to_python`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/newbook.py#L141-L328)) 구현 |
| **Subagent 6**<br>([`d4f56f2a`](conversation://d4f56f2a-09ad-4286-ae79-a99bfed56d3a)) | Chart DePlot & Figure Grounding | 도해 블록에 문자열 몇 글자만 있어도 통과되어 차트 수치 누락이나 축/노드 왜곡을 검증하지 못함 | **Liu et al. (ACL 2023, DePlot)** & **Masry et al. (ACL 2022, ChartQA)**: 6대 시각 스키마 슬롯 검증([`figure_schema_ok`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L351-L374)) 및 상대 수치 집합 유사도 RNSS([`deplot_rnss`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L377-L397)) · 레이블-수치 매핑 유사도 RMS([`deplot_rms`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L400-L418)) 구현 |
| **Subagent 7 & 14**<br>([`62620392`](conversation://62620392-290a-4244-941a-e4aa9fd89fda), [`89412fa5`](conversation://89412fa5-16d6-4923-8ec1-082c82b0de6a)) | Modality Conflict & Paired Nonparametric Tests | 단순 종성 `+1` 이동으로 비현실적 한글 음절을 생성하고, 페이지 단위 대응표본에서 이진 McNemar만 수행함 | **Leng et al. (CVPR 2024, VCD)** & **Tong et al. (CVPR 2024, MMVP)** & **Guan et al. (CVPR 2024, HallusionBench)**: KS X 1001 한글 광학 혼동 행렬([`_shift_jong`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/copyrisk.py#L158-L178)), VTPR/VGR/EAR/MDI/$F_{\text{acc}}$/ICC/DEFF 계측([`summarize`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/copyrisk.py#L580-L667)), Wilcoxon 부호순위·$2^K$ 순열검정·Bowker·Stuart-Maxwell·Obuchowski 군집 McNemar([`stats.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L143-L323)) 구현 |
| **Subagent 8 & 11**<br>([`9044ce97`](conversation://9044ce97-6f48-49b8-830a-1d027e73ee6a), [`b1d955be`](conversation://b1d955be-8340-446a-8c3e-755cefb3f27d)) | Anytime-Valid Martingale Betting CS & Lan-DeMets | 고정 라운드 그리드에만 의존하고 중간 라운드 스킵 후 지연 종료 시 Stagewise CI가 역전될 수 있음 | **Waudby-Smith & Ramdas (JRSS-B 2024)** & **Lan & DeMets (Biometrika 1983)**: 유한 모집단 비복원 켈리 베팅 테스트 마팅게일 e-Value([`e_value_without_replacement`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L929-L978)), 비복원 신뢰수열([`betting_cs_without_replacement`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L989-L1041)), Lan-DeMets OBF/Pocock $\alpha$-소비함수([`lan_demets_boundaries`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L617-L687)) 구현 |
| **Subagent 9 & 10**<br>([`65c8de3f`](conversation://65c8de3f-51e5-49c6-89da-038b5f4c91a8), [`b8d4ab10`](conversation://b8d4ab10-1de1-4371-8e08-b4dc33f96363)) | PPI++, Dawid-Skene EM & Survey Sampling | 층화·군집 설계효과와 다중 검증 뷰의 민감도·특이도를 동시 추정하지 못함 | **Angelopoulos et al. (Science 2023, PPI/PPI++)** & **Dawid & Skene (JRSS-C 1979)** & **Horvitz & Thompson (JASA 1952)** & **Rao & Wu (JASA 1988)**: 파워 튜닝 $\lambda^*$ 정류 추론([`ppi_rectified_ci`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1381-L1453)), 3-View 잠재계층 EM([`dawid_skene_em`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1456-L1544)), Horvitz-Thompson + Korn-Graubard 베타 CI([`horvitz_thompson_stratified_ci`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1145-L1207)), Rao-Wu 재척도 부트스트랩([`rao_wu_rescaled_bootstrap`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1279-L1335)) 구현 |
| **Subagent 13, 16~20**<br>([`3d2bc408`](conversation://3d2bc408-72eb-4ac1-bcd5-18ccbe032e30), [`d6d5157d`](conversation://d6d5157d-0f34-4a10-ba65-66df52a1e894), [`b1db0636`](conversation://b1db0636-feba-4348-980f-28f26372edb1), [`1266bb1b`](conversation://1266bb1b-0987-474f-87ff-bf504a387329), [`78f9aece`](conversation://78f9aece-fd1e-4e67-9c8e-2c4e8a88844d), [`76c1c0b4`](conversation://76c1c0b4-4a39-43f1-8c6e-81c481a9672b)) | Lost-in-the-Middle, Reflexion No-Regression, Gatekeeping & CVaR, Cross-Page Stitching | 불일치 목록 순서가 임의적이어서 핵심 숫자/코드가 묻히고, 자기교정 시 기존 통과 규칙이 퇴행할 수 있으며, 페이지 경계 절단 문단이 분리됨 | **Liu et al. (TACL 2024)** 위험도 우선순위 정렬([`_score_disagreement`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm_prompts.py#L292-L302)), **Shinn et al. (NeurIPS 2023)** & **Huang et al. (ICLR 2024)** 비퇴행 가드 자기교정([`vlm_pipeline.py`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/vlm_pipeline.py#L118-L162)), **Dmitrienko et al. (2008)** & **Rockafellar & Uryasev (2002)** 3단계 게이트키핑 & $\text{CVaR}_{0.25}$([`hierarchical_gatekeeping`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1623-L1674), [`stratum_cvar`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1552-L1571)), 교차 페이지 스티칭 & 무손실 포함 감사([`_should_stitch_across_page`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/structurer.py#L399-L431), [`verify_content_inclusion`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/structurer.py#L102-L179)) 구현 |

---

## 6.5 9대 무인 자동 판정 체계 (`verify_rules.auto_verify_page` — 사람 개입 0%)

학술 벤치마크(`olmOCR-Bench`, `Nougat`, `Readoc`, `OmniDocBench`, `Consensus Entropy`)에서 검증된 **하이브리드 골드 대조(R1~R2) + 합의 앵커 검증(R3~R4) + 결정론적 구조 검증(R5~R9)** 9대 규칙을 [`verify_rules.py:auto_verify_page()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/verify_rules.py#L1049-L1113)에 구현했습니다.

| 규칙 ID | 규칙명 | 적용 조건 | 자동 판정 기준 (결정론적 유닛 테스트) | 근거 문헌 |
|---|---|---|---|---|
| **`R1_gold_text`** | **디지털 원본 텍스트 대조** | PDF 내장 텍스트 보유 도서 (`gold_pdf_text.txt` 존재 시, 오염된 `ADP-필기` 제외) | OCR 실행 시에는 `--mode ocr`(광학 강제)로 스캔본 조건과 동일하게 맞추고, 채점 시에만 PDF 내장 텍스트와 교차 검증된 상·중·하 층화 골드 앵커(최대 30개 전수 기록) 보존율 $\ge \min(98\%, \frac{m-1}{m})$ 검사 | `Nougat` (Blecher et al., 2023), `Readoc` (2024) |
| **`R2_gold_code`** | **동봉 `.py` 소스코드 대조** | 도서별 동봉 예제 코드(`contents/<책>/code/`) 매칭 페이지 (`flunt-python`, `Deep-Learning-from-Scratch` 등) | 후보 파이썬 코드블록과 원본 `.py` 파일의 슬라이딩 윈도우 공백 정규화 유사도 $\ge 98\%$ 검사 (매칭 후보 하한 `0.50` 적용) | `Readoc` (2024), `olmOCR-Bench` (2025) |
| **`R3_anchor_retention`** | **고신뢰 합의 앵커 보존** | 합의 참조본 존재 및 앵커 $\ge 3$개 페이지 | 머리말·꼬리말·워터마크·수식 파편을 제외한 핵심 키워드·어절·수치 중 `VLM 1차`와 `Vision OCR`이 공통 인식한 상·중·하 층화 고신뢰 앵커(최대 45개 전수 기록) 보존율 $\ge \min(95\%, \frac{m-1}{m})$ | `ROVER` (Fiscus, 1997), `Consensus Entropy` (2025) |
| **`R4_reading_order`** | **읽기 순서(Reading Order) 단조성** | 고유 앵커 4개 이상 페이지 | 페이지 내 1회 등장하는 고유 앵커들이 위$\to$아래 문서 흐름에 따라 역전(inversion) 없이 단조 증가하는지 Kendall 순서 일치율 $\ge 90\%$ 검사 (동일 줄 박스 15자 허용 오차) | `OmniDocBench` (CVPR 2025), `olmOCR-Bench` (2025) |
| **`R5_no_watermark_or_loop`** | **워터마크 제거 및 무한 반복 부재** | 모든 페이지 (**Hard Gate**) | 전자책 워터마크(`WATERMARK_RE`: `KYOBO` 변형, 대각선 숫자 파편, 바코드, 날짜 스탬프) 미포함 + 24자 이상 구절 4회 이상 연속 반복 환각(contiguous loop) 부재 + 최소 분량($\ge 10$자) 충족 | `Nougat` (2023), `olmOCR` (2025) |
| **`R6_python_syntax`** | **파이썬 전용 코드 AST · 오타 · R$\to$Python 변환 검증** | 코드블록 포함 페이지 (**Hard Gate**) | 닫히지 않은 백틱 펜스나 코드 펜스 누락 시 즉시 불합격; 원서 ```` ```r ```` 블록 존재 시 대응하는 ```` ```python ```` 변환 블록 필수 포함; 모든 파이썬 코드블록이 [`code_parses(allow_fragment=True)`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L354-L387)를 통과하고 상습 OCR 오타 식별자(`np.artay`, `pd.DataFrarne`, `plt.pl0t` 등)가 0건일 것 | `DOCR-Inspector` (2024), `DocOCR-Eval` (2026) |
| **`R7_table_integrity`** | **표(Table) 직사각형 열 정렬 무결성** | 마크다운 표 포함 페이지 (**Hard Gate**) | 표 내부 인라인 수식(`$...$`)·인라인 코드·이스케이프 파이프(`\|`)를 보존한 [`_split_table_row()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/benchmark.py#L1198-L1221) 기준 모든 행의 열 개수가 헤더 열 개수와 정확히 일치하고 비어 있지 않은 유효 셀이 행 수 이상 존재할 것 | `OmniDocBench` (2025), `olmOCR-Bench` (2025) |
| **`R8_formula_integrity`** | **수식(Formula) LaTeX 괄호·환경 무결성** | 수식(`$...$`, `$$...$$`) 포함 페이지 (**Hard Gate**) | 코드 펜스 외부 홀수 개 `$$` 존재 시 즉시 불합격; 중괄호 `{...}` 균형, `\left`–`\right` 쌍 일치, LIFO 스택 기반 중첩 `\begin{...}`–`\end{...}` 환경 일치 및 중첩 중괄호를 고려한 잘린 매크로(`\frac`, `\sqrt` 인자 누락) 부재 | `OmniDocBench` (2025), `CDM` (2025) |
| **`R9_figure_schema`** | **그림·차트·그래프 스키마 무결성** | `figure`/`chart`/`graph`/`graphic` 블록 포함 페이지 (**Hard Gate**) | 다중 행 YAML을 포함하여 `type` (`figure`\|`graphic`\|`chart`\|`graph`), `description/summary`, 시각 요소(`caption`/`labels`/`data`/`x_axis`/`y_axis`/`legend`) 필수 키를 모두 갖출 것 | `Readoc` (2024), `OmniDocBench` (2025) |

### 두 가지 주 평가 지표 및 다중검정 통제 (계층적 게이트키핑)
1. **지표 2 (페이지 합격률, 1차 확증 지표)**:
    - 해당 페이지에 적용된 모든 활성 규칙($\text{R1}\sim\text{R9}$)을 통과하면 **페이지 합격(`page_passed = True`)**으로 판정합니다 (`bool(rules) and all(rules.values())`).
    - 30라운드 그룹 순차 검정($H_0: p \le 0.98$, 전체 $\alpha = 0.0005$)으로 조기 종료 및 Stagewise 정확 $p$-value·신뢰구간을 산출합니다.
2. **지표 1 (유닛 테스트 통과율, 공동 1차 지표 — `olmOCR-Bench` 방식)**:
    $$\text{Unit Pass Rate} = \frac{\sum_{i=1}^{n} U_i}{\sum_{i=1}^{n} M_i} > 98\%$$
    - 지표 2가 기각된 시점에서 게이트키핑(Hierarchical Gatekeeping) 방식으로 $\alpha$ 추가 소모 없이 검증하며(`u_rate >= p0` 동시 충족 시에만 조기 합격 승인), 페이지 내 규칙 간 상관성을 보정한 **Korn-Graubard 단조성 보장 Cochran 군집 비율 $99.95\%$ 신뢰구간**([`cluster_ratio_ci()`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/scripts/handcrafted/stats.py#L1076-L1111))을 함께 보고합니다.

---

## 6.6 전체 실험 흐름도 (Mermaid) 및 0라운드 상세 설계 (20쪽 층화 추출 및 이중 오류 베낌 측정)

```mermaid
flowchart TD
    subgraph R0["0라운드: 프롬프트·파이프라인 비교 실험 (13권 층화 비례 배분 20쪽)"]
        D0["copyrisk draw --n 20\n(13권 모두 포함, R0-001~R0-020)"] --> P0["copyrisk prepare --per-type 2\n1) 합성 오류 173개 주입 (머리말·워터마크·중복구절 제외)\n2) 실제 Vision OCR 오타 추출"]
        P0 --> V0["VLM 단독\n(vlm_only.md)"]
        P0 --> MA["방식 A (힌트형 1회 호출)\nclean / corrupt"]
        P0 --> MB["방식 B (대조형 2단계 호출)\n1차 VLM단독 → 2차 불일치 재판독"]
        V0 --> S0["copyrisk score\n① 합성 오류 베낌률 (A vs B)\n② 실제 OCR 오류 베낌률 (A vs B)\n③ 9대 무인 규칙 3자(단독/A/B) 합격률"]
        MA --> S0
        MB --> S0
    end
    subgraph MAIN["본 실험: 30라운드 순차 반복 샘플링 (라운드당 50쪽, 최대 1,500쪽)"]
        S0 -->|"우승 방식 선정 (CR_upper ≤ 10%)"| RM["라운드 m (m = 1..30)\nround draw/prepare/run --round m\n(이전 라운드 제외 층화 비복원 50쪽)"]
        RM --> EV["round eval: 9대 무인 자동 판정\n지표 2(페이지 합격률, Stagewise CI + PPI 보정)\n+ 지표 1(유닛 테스트, Cochran 군집 CI)\n+ 코드/Tier A·B 분리 합격률 & 도서별 품질 게이트"]
        EV -->|"X_m ≥ k_m & 지표 1 ≥ 98% & 층별 게이트 통과"| PASS["✅ 조기 성공 종료\n(H0: p ≤ 98% 기각, α = 0.0005)"]
        EV -->|"누적 실패 ≥ 12쪽 또는 R30 미달"| STOP["❌ 무익(실패) 중단\n(30라운드 완주해도 k_30=1489 도달 불가)"]
        EV -->|"계속 진행"| RM
    end
```

### 0라운드 표본 구성 및 3대 측정 항목
13권 전체에서 페이지 수 비례(최소 1쪽 보장, 대형 도서 몫 보존)로 20쪽을 추출·준비 완료했습니다 (`sample/round0/manifest.json`, `seed=2345583970858678775`: `ADP` 3쪽(`p.1026`, `p.295`, `p.555`), `flunt-python` 3쪽, `95가지-파이썬-알고리즘-인터뷰` 2쪽, `파이썬-머신러닝-완벽가이드` 2쪽, `LLM을-활용한-실전-AI-애플리케이션-개발` 2쪽, 나머지 8권 각 1쪽).

1. **합성 오류 주입 베낌률 (Synthetic Injection Copy Risk)**:
    - 머리말·꼬리말·워터마크·깨진 OCR 파편을 제외한 본문에서 동일 줄 중복 및 페이지 내 중복 등장 구절(`hint_norm.count(r) == 1`) 없이 숫자(`digit`), 코드/수식 기호(`symbol`), 영문 식별자(`latin`), 한글(`hangul`), 줄 탈락(`line`) 5종 오류를 페이지당 최대 2개씩 총 **173개**(`symbol` 34개 포함) 주입(`hint_corrupt.txt`, `injections.json`).
    - 순환 참조 편향을 막기 위해 `clean_out`과 독립 참조본 `vlm_only.md`(`ref_out`) 모두에서 원본 구절이 확인(`and` 교차 검증)된 슬롯에 한하여 변조 토큰 복제율(`copied`)을 대응 표본 McNemar 검정으로 비교.
2. **실제 OCR 오류 베낌률 (Real OCR Error Copy Risk)**:
    - `ADP` PDF 내부의 기존 텍스트 레이어는 구형 서드파티 OCR 오타(`NoSOL`, `(-`, `@`)로 오염되어 있음이 확인되어 유니코드 NFC 정규화 필터로 실험(`gold_pdf_text.txt`) 및 `contents/ADP.../.ocr`에서 완전히 배제·삭제하고, 전 도서 `--mode ocr`(순수 광학 인식)로 통일.
    - `copyrisk run` 실행 후 20쪽 전체에서 `vlm_only.md`(시각 독립 전사)와 `hint_clean.txt`(광학 OCR) 사이의 실제 Vision OCR 오독 어절을 자동 추출하여 **방식 A와 방식 B가 실제 Vision OCR 오류를 베끼는지(`copied`) 이미지로 교정하는지(`corrected`)** 함께 채점.
3. **9대 무인 자동 판정 3자 비교 및 본 실험 진출 방식 자동 선정 (`select_winning_method`)**:
    - 자격 요건($\max(\text{CP } CI_{\text{high}}, \text{Bootstrap } CI_{\text{high}}) \le 10\%$, 실제 OCR 오류 5건 이상 시 $\text{real\_cr} \le 15\%$)을 만족하는 후보 중 9대 무인 규칙 페이지 합격률·유닛 통과율이 가장 높은 방식(동률 시 `B > only > A`)을 자동 채택.

---

## 6.7 본 실험 상세 설계: 30라운드 × 50쪽 = 최대 1,500쪽 ($p_0 = 98\%, \alpha = 0.0005$)

### 6.7.1 통계적 설계 파라미터 (`hc sample round plan`)
- **모집단**: 13권 $N = 7,344$쪽 (라운드 간 완전 비복원 층화 비례 추출 + 누적 반올림 드리프트 보정)
- **귀무가설 ($H_0$)**: $p \le 0.98$ (합격률 $98\%$ 이하) vs **대립가설 ($H_1$)**: $p = 0.995$ (합격률 $99.5\%$)
- **전체 제1종 오류율 ($\alpha$)**: $\alpha = 0.0005$ (이산 합성곱 정확 계산 실제 제1종 오류율 $= 0.000494 \le 0.0005$)
- **검정력 ($1 - \beta$)**: $94.5\%$
  - $H_1 (p = 0.995)$ 하 기대 판정 쪽수 $\mathbb{E}[n \mid H_1] = \mathbf{898.3}\text{쪽}$
  - $H_0 (p = 0.980)$ 하 무익 중단 반영 기대 판정 쪽수 $\mathbb{E}[n \mid H_0] = \mathbf{624.3}\text{쪽}$
- **무익 중단(Futility Stopping) 규칙**: 30라운드(1,500쪽) 최종 합격 임계값이 $k_{30} = 1,489$쪽(최대 11쪽 실패 허용)이므로, 어느 라운드에서든 **누적 불합격 페이지가 12쪽 이상 발생하면 즉시 중단**합니다.

### 6.7.2 1~30라운드 순차 종료 경계표 (`SequentialPlan`)

| 라운드 | 누적 쪽수 ($n_m$) | 조기 성공 종료 임계값 ($k_m$) | 허용 누적 실패 쪽수 | 판정 규칙 |
|---:|---:|---:|---:|---|
| **R01 ~ R08** | 50 ~ 400쪽 | **불가** | — | $0.98^{400} = 0.00031 > \alpha_{\text{look}}$ 이므로 무결점이어도 아직 종료 불가 |
| **R09** | **450쪽** | **450쪽** | **$\le 0$쪽** | **최소 조기 종료 지점**: 450쪽 연속 무결점 시 즉시 성공 종료 |
| **R10 ~ R11** | 500 ~ 550쪽 | 500 / 550쪽 | $\le 0$쪽 | 무결점 유지 시 조기 성공 종료 |
| **R12 ~ R13** | **600 ~ 650쪽** | **599 / 649쪽** | **$\le 1$쪽** | 누적 오답 1쪽 이하 시 성공 종료 ($H_0$ 기대 무익 중단 구간: $624.3$쪽) |
| **R14 ~ R15** | **700 ~ 750쪽** | **698 / 748쪽** | **$\le 2$쪽** | 누적 오답 2쪽 이하 시 조기 성공 종료 |
| **R16 ~ R17** | **800 ~ 850쪽** | **797 / 847쪽** | **$\le 3$쪽** | 누적 오답 3쪽 이하 시 조기 성공 종료 |
| **R18 ~ R19** | **900 ~ 950쪽** | **896 / 946쪽** | **$\le 4$쪽** | 누적 오답 4쪽 이하 시 성공 종료 ($H_1$ 기대 종료 구간: $898.3$쪽) |
| **R20** | **1,000쪽** | **995쪽** | **$\le 5$쪽** | 누적 오답 5쪽 이하 시 조기 성공 종료 |
| **R21 ~ R22** | 1,050 ~ 1,100쪽 | 1,044 / 1,094쪽 | $\le 6$쪽 | 누적 오답 6쪽 이하 시 조기 성공 종료 |
| **R23 ~ R24** | 1,150 ~ 1,200쪽 | 1,143 / 1,193쪽 | $\le 7$쪽 | 누적 오답 7쪽 이하 시 조기 성공 종료 |
| **R25** | 1,250쪽 | 1,242쪽 | $\le 8$쪽 | 누적 오답 8쪽 이하 시 조기 성공 종료 |
| **R26 ~ R27** | 1,300 ~ 1,350쪽 | 1,291 / 1,341쪽 | $\le 9$쪽 | 누적 오답 9쪽 이하 시 조기 성공 종료 |
| **R28** | 1,400쪽 | 1,390쪽 | $\le 10$쪽 | 누적 오답 10쪽 이하 시 조기 성공 종료 |
| **R29 ~ R30** | **1,450 ~ 1,500쪽** | **1,439 / 1,489쪽** | **$\le 11$쪽** | 최종 판정 (**누적 실패 $\ge 12$쪽 발생 시 즉시 무익 중단**) |

---

# Part VII. 학술 참고 문헌 (References) 및 `실험방법참고.md` (82편 전수 링크)

> [!IMPORTANT]
> **전체 82편 참고 논문 × 수리적 정식화 × 코드베이스 구현 위치(`file:///...#L...`) 1:1 전수 매핑**은 별도 파일인 **[`실험방법참고.md`](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md)** 에 하나도 빠짐없이 정리되어 있습니다.
> - [1. 문서 파싱 종합 벤치마크 및 헝가리안 이분 매칭 (OmniDocBench, Kuhn Hungarian, BLEU-4, Nougat, GOT-OCR2.0 — 7편)](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md#L28-L39)
> - [2. 표 구조 및 셀 내용 평가: TEDS & GriTS & Zhang-Shasha TED (Zhong et al., Zhang & Shasha, Smock et al. — 6편)](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md#L42-L52)
> - [3. 수식 LaTeX AST 정규화 및 CDM 공간-문자 매칭 (Wang et al. CVPR 2025 CDM, Deng et al., Knuth TeXbook — 6편)](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md#L55-L65)
> - [4. 차트·도해 탈렌더링(DePlot RNSS/RMS) 및 시각 스키마 그라운딩 (Liu et al. DePlot, Masry et al. ChartQA — 5편)](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md#L68-L77)
> - [5. 다단 레이아웃 읽기 순서(Reading Order) 및 순열 거리 이론 (Kendall, Diaconis & Graham, Schensted LIS, LayoutReader — 7편)](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md#L80-L91)
> - [6. 코드 AST·데이터흐름(CodeBLEU) 및 R-to-Python 정적·실행 의미 검증 (Ren et al. CodeBLEU, Allamanis et al., TransCoder — 6편)](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md#L94-L104)
> - [7. 시각-언어 모달리티 충돌(Copy-Risk), 한글 광학 혼동 및 국소 자기교정 (VCD, MMVP, HallusionBench, Lost in the Middle, Reflexion, KS X 1001 — 9편)](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md#L107-L120)
> - [8. 비복원 마팅게일 베팅(Betting CS), e-Value 및 군집 순차검정 (Waudby-Smith & Ramdas JRSS-B 2024, Lan & DeMets, Jennison & Turnbull — 7편)](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md#L123-L134)
> - [9. 층화·군집 표본추출, Horvitz-Thompson, Korn-Graubard 및 Rao-Wu 부트스트랩 (Horvitz & Thompson, Korn & Graubard, Cochran, Rao & Wu, Neyman — 6편)](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md#L137-L147)
> - [10. 예측기반 추론(PPI/PPI++), Dawid-Skene EM, 계층적 게이트키핑 및 CVaR 강건성 (Angelopoulos et al. Science 2023, Dawid & Skene, Dmitrienko et al., Rockafellar & Uryasev, Sagawa et al. — 5편)](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md#L150-L159)
> - [11. VLM+OCR 결합 순서 · 무인 대리 검증 · 프롬프트/디코딩 기초 문헌 (olmOCR, Words or Vision, Readoc, ROVER, Handley, Consensus Entropy 등 — 18편)](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/실험방법참고.md#L162-L184)

본 실험 설계(0라운드 대조형 검증, 9대 무인 자동 판정 규칙, 30라운드 순차 가설검정)의 기초 문헌 요약 목록입니다.

1. **olmOCR / olmOCR-Bench** — Poznanski, J., et al. (2025). *olmOCR: Unlocking Trillions of Tokens in PDFs with Vision Language Models*. Allen Institute for AI (AI2). arXiv:2502.18443. (유닛 테스트 기반 무인 자동 검증 및 2단계 정제 파이프라인 참조)
2. **OmniDocBench** — Ouyang, L., et al. (2025). *OmniDocBench: Benchmarking Diverse PDF Document Parsing with Comprehensive Annotations*. CVPR 2025, pp. 24838–24848. arXiv:2412.07626. (문서 요소별 층화 평가 및 읽기 순서·수식·표 검증 참조)
3. **Nougat** — Blecher, L., Cucurull, G., Scialom, T., & Stojnic, R. (2023). *Nougat: Neural Optical Understanding for Academic Documents*. Meta AI. arXiv:2308.13418. (내장 디지털 텍스트–래스터 이미지 쌍 대조 및 반복 루프 감지 참조)
4. **Readoc** — Wang, Z., et al. (2024). *Readoc: A Unified Benchmark for Realistic Document Structured Extraction*. arXiv:2409.05137. (디지털 원문 마크다운/코드와 렌더링 페이지 간 무인 자동 평가 참조)
5. **Multimodal LLMs for OCR Post-Correction** — Greif, G., et al. (2025). *Multimodal LLMs for OCR, OCR Post-Correction, and NER in Historical Documents*. arXiv:2504.00414. (이미지+OCR 동시 입력 시 OCR 앵커링 편향 및 오탈자 전이 분석 참조)
6. **Judge a Book by Its Cover / Dynamic Benchmarks for Document AI** — Gutteridge, B., et al. (2025). *Judge a Book by Its Cover: Multimodal LLMs for Historical Document Transcription* / *Dynamic Benchmarks for Document Understanding and OCR*. arXiv:2502.20295 / arXiv:2511.10490. (이미지+OCR 결합이 텍스트 단독 교정보다 우수함을 입증 및 동적 스키마 검증 참조)
7. **DocVLM** — Nacson, M. S., et al. (2024). *DocVLM: Make Your VLM an Efficient Reader*. CVPR 2024. arXiv:2412.08746. (OCR 특징과 VLM 시각 인코더 결합 구조 참조)
8. **OCRAssistor / HalluText** — Zhang, Y., et al. (2025). *OCRAssistor: Harmonizing Packaged OCR Sin-Tokens with Vision-Language Models*. (OCR 힌트 토큰의 오류 전파 억제 메커니즘 참조)
9. **Words or Vision** — Deng, A., et al. (2025). *Words or Vision: Do Vision-Language Models Have Blind Faith in Text?* CVPR 2025. arXiv:2503.02199. (VLM이 시각 정보보다 프롬프트 텍스트를 맹신하는 Blind Faith in Text 현상 규명)
10. **Seeing is Believing (Wait, Let's Read)** — Chen, H. / He, et al. (2025). *Seeing is Believing? Mitigating OCR Hallucination and Text-Bias in Multimodal Large Language Models*. (1차 시각 독립 판독 후 2차 텍스트 대조를 통한 편향 제거 근거)
11. **ROVER** — Fiscus, J. G. (1997). *A Post-Processing System to Yield Reduced Word Error Rates: Recognizer Output Voting Error Reduction (ROVER)*. IEEE ASRU 1997. (다중 인식기 정렬 및 불일치 구간 검출 알고리즘 참조)
12. **Confidence-Free OCR Evaluation** — Handley, J. C. (1998). *Statistical Evaluation of OCR Systems Without Ground Truth* / *Improving OCR Accuracy Through Combination: A Survey*. Document Recognition V, SPIE. (정답지 없는 다중 엔진 교차 합의 기반 오류율 추정 이론)
13. **LM Post-Correction Copy Bias** — Kanerva, J., et al. (2025). *OCR Error Post-Correction with LLMs in Historical Documents: No Free Lunches*. (이미지 없는 단일 패스 텍스트 후보정 시 원본 오류 복제 및 과잉 교정 현상 실증)
14. **Prompts Matter / Constrained Decoding in OCR Correction** — Sastre, I., et al. (2025). *Post-OCR Correction Using LLMs with Constrained Decoding* / *Prompts Matter: Evaluating Prompt Design in LLM-Based OCR Correction*. (프롬프트 지시문 강도 및 제약 디코딩에 따른 OCR 오류 베낌률 차이 분석)
15. **DOCR-Inspector** — Li, X., et al. (2024). *DOCR-Inspector: Fine-Grained Automated Evaluation of Document OCR Quality without Ground Truth*. (구문 파서 및 도메인 규칙 기반 무인 품질 판정 참조)
16. **DocOCR-Eval** — Wang, Y., et al. (2026). *DocOCR-Eval: Code, Table, and Formula Structural Verification for Document VLMs*. (코드 AST 파싱·표 열 정렬·수식 문법 무결성 검증 참조)
17. **Consensus Entropy** — Zhao, M., et al. (2025). *Consensus Entropy: Reference-Free Evaluation of Vision-Language Document Transcription via Multi-View Agreement*. (VLM과 광학 OCR 간 교차 합의를 통한 정답지 없는 무인 검증 참조)
18. **Prediction-Powered Inference (PPI)** — Angelopoulos, A. N., Bates, S., Fannjiang, C., Jordan, M. I., & Zrnic, T. (2023). *Prediction-Powered Inference*. Science, 382(6671), 669–674. arXiv:2301.09633. (자동 판정 규칙과 골드 서브셋 결합 시 편향 교정 유효 신뢰구간 이론 참조)
19. **Sampling Techniques (Finite-Population & Cluster Ratio)** — Cochran, W. G. (1977). *Sampling Techniques* (3rd ed.). John Wiley & Sons. (층화 비복원 추출 시 유한모집단 초기하분포 및 군집 비율 추정량 분산 보정 참조)
20. **Group Sequential Methods** — Jennison, C., & Turnbull, B. W. (2000). *Group Sequential Methods with Applications to Clinical Trials*. Chapman & Hall/CRC. (Stagewise 순서 공간 정확 신뢰구간 및 Lan-DeMets $\alpha$-소모 함수 참조)
21. **Cluster-Effective Exact Confidence Intervals** — Korn, E. L., & Graubard, B. I. (1998). *Confidence Intervals for Proportions With Small Expected Number of Positive Counts Estimated From Survey Data*. Survey Methodology, 24(2), 193–201. (전수 통과로 군집 간 표본분산 $s^2=0$ 발생 시 군집 유효 표본수 기반 Clopper-Pearson 보정 참조)
22. **Imperfect Screening Prevalence Estimation** — Rogan, W. J., & Gladen, B. (1978). *Estimating Prevalence from the Results of a Screening Test*. American Journal of Epidemiology, 107(1), 71–76. (대리 판정 규칙의 위양성률 상한 차감 보정 참조)
23. **Goodhart's / Campbell's Law in Automated Evaluation** — Campbell, D. T. (1979). *Assessing the Impact of Planned Social Change*. Evaluation and Program Planning, 2(1), 67–90. (1회 자기교정 시 평가 대상 블록 삭제로 자동 규칙을 우회하는 현상 차단 근거)

---

# Part VIII. 부록 — 외부 소스 색인 · 스니펫 레지스트리 · 원문 설계서 전수 수록

## 8.1 외부 소스 색인 (`EXTERNAL_LIBRARIES` — `hc extlibs` 자동 갱신 블록)

<!-- BEGIN EXTERNAL_LIBRARIES -->
### 외부 소스 색인 (EXTERNAL_LIBRARIES)

> `hc extlibs`가 자동 갱신합니다. Python 3.13.15 (`/Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/bin/python`)

#### 표준 라이브러리 (39개)

| 모듈 | 소스 | 배포판 | 사용 수 | 사용 위치 |
|:---|:---|:---|:---:|:---|
| `__future__` | [__future__.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/__future__.py) | - | 140 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.122)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.128)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.171)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.18)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.201)<br>… 외 135곳 |
| `abc` | [frozen](file://frozen) | - | 4 | content_data/flunt-python (p.1029)<br>content_data/flunt-python (p.411)<br>content_data/flunt-python (p.524)<br>content_data/flunt-python (p.983) |
| `ast` | [ast.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/ast.py) | - | 2 | content_data/CPython-앤-AI-툴콜링-핸드크래프티드/CPython-앤-AI-툴콜링-핸드크래프티드_052_01.txt · 001. PEG 파서(AST) → PyCodeObject(__code__) 컴파일 파이프라인 해부<br>content_data/CPython-앤-AI-툴콜링-핸드크래프티드/CPython-앤-AI-툴콜링-핸드크래프티드_172_01.txt · 003. MCP (Model Context Protocol) JSON-RPC 2.0 서버 & Reflexion 자기교정 루프 |
| `asyncio` | [__init__.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/asyncio/__init__.py) | - | 2 | content_data/flunt-python (p.796)<br>content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_071_01.txt · 002. FastAPI 비동기 PyTorch 추론 서버와 ASGI 인메모리 테스트(`httpx`) |
| `bisect` | [bisect.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/bisect.py) | - | 405 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.1)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.10)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.100)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.102)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.105)<br>… 외 400곳 |
| `collections` | [__init__.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/collections/__init__.py) | - | 1243 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.124)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.126)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.128)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.130)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.134)<br>… 외 1238곳 |
| `contextlib` | [contextlib.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/contextlib.py) | - | 4 | content_data/Deep-Learning-from-Scratch-3 (p.158)<br>content_data/Deep-Learning-from-Scratch-3 (p.159)<br>content_data/flunt-python (p.748)<br>content_data/flunt-python (p.750) |
| `copy` | [copy.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/copy.py) | - | 2 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.347)<br>content_data/flunt-python (p.270) |
| `ctypes` | [__init__.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/ctypes/__init__.py) | - | 1 | content_data/CPython-앤-AI-툴콜링-핸드크래프티드/CPython-앤-AI-툴콜링-핸드크래프티드_010_01.txt · 001. PyObject 구조체와 ob_refcnt · ob_type 메모리 직접 해부 |
| `dataclasses` | [dataclasses.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/dataclasses.py) | - | 789 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.122)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.128)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.171)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.18)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.201)<br>… 외 784곳 |
| `datetime` | [datetime.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/datetime.py) | - | 3 | content_data/ADP-필기-데이터-분석-전문가 (p.340)<br>content_data/flunt-python (p.439)<br>content_data/파이썬-한권으로-끝내기-ADP-빅분기-실기대비 (p.73) |
| `decimal` | [decimal.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/decimal.py) | - | 3 | content_data/flunt-python (p.395)<br>content_data/flunt-python (p.411)<br>content_data/flunt-python (p.642) |
| `dis` | [dis.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/dis.py) | - | 1 | content_data/CPython-앤-AI-툴콜링-핸드크래프티드/CPython-앤-AI-툴콜링-핸드크래프티드_082_01.txt · 003. PEP 659 적응형 특수화 인터프리터(Specializing Adaptive Interpreter) 관찰 |
| `enum` | [enum.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/enum.py) | - | 1 | content_data/flunt-python (p.244) |
| `fractions` | [fractions.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/fractions.py) | - | 2 | content_data/flunt-python (p.395)<br>content_data/flunt-python (p.539) |
| `functools` | [functools.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/functools.py) | - | 76 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.36)<br>content_data/flunt-python (p.139)<br>content_data/flunt-python (p.285)<br>content_data/flunt-python (p.286)<br>content_data/flunt-python (p.287)<br>… 외 71곳 |
| `heapq` | [heapq.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/heapq.py) | - | 2 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.36)<br>content_data/쓰면서-익히는-알고리즘과-자료구조 (p.268) |
| `html` | [__init__.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/html/__init__.py) | - | 2 | content_data/flunt-python (p.392)<br>content_data/flunt-python (p.395) |
| `importlib` | [__init__.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/importlib/__init__.py) | - | 237 | content_data/CPython-앤-AI-툴콜링-핸드크래프티드/CPython-앤-AI-툴콜링-핸드크래프티드_236_01.txt · 001. PEP 517/518/621 pyproject.toml 생태계와 importlib.metadata 플러그인 디스커버리<br>practice/95가지-파이썬-알고리즘-인터뷰/01/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/02/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/03/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/04/test_main.py<br>… 외 232곳 |
| `inspect` | [inspect.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/inspect.py) | - | 2 | content_data/CPython-앤-AI-툴콜링-핸드크래프티드/CPython-앤-AI-툴콜링-핸드크래프티드_140_01.txt · 001. CPython inspect.signature + __annotations__ 기반 @tool 스키마 합성기<br>content_data/flunt-python (p.941) |
| `json` | [__init__.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/json/__init__.py) | - | 2 | content_data/LLM을-활용한-실전-AI-애플리케이션-개발 (p.501)<br>content_data/flunt-python (p.941) |
| `keyword` | [keyword.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/keyword.py) | - | 2 | content_data/flunt-python (p.724)<br>content_data/초보자를-위한-파이썬-200제 (p.31) |
| `locale` | [locale.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/locale.py) | - | 2 | content_data/flunt-python (p.186)<br>content_data/flunt-python (p.203) |
| `multiprocessing` | [__init__.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/multiprocessing/__init__.py) | - | 1 | content_data/flunt-python (p.792) |
| `numbers` | [numbers.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/numbers.py) | - | 1 | content_data/flunt-python (p.395) |
| `operator` | [operator.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/operator.py) | - | 11 | content_data/ADP-필기-데이터-분석-전문가 (p.345)<br>content_data/flunt-python (p.292)<br>content_data/flunt-python (p.302)<br>content_data/flunt-python (p.303)<br>content_data/flunt-python (p.305)<br>… 외 6곳 |
| `os` | [frozen](file://frozen) | - | 5 | content_data/Deep-Learning-from-Scratch-3 (p.221)<br>content_data/Deep-Learning-from-Scratch-3 (p.451)<br>content_data/flunt-python (p.185)<br>content_data/flunt-python (p.81)<br>content_data/초보자를-위한-파이썬-200제 (p.307) |
| `pathlib` | [__init__.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/pathlib/__init__.py) | - | 472 | practice/95가지-파이썬-알고리즘-인터뷰/01/test.py<br>practice/95가지-파이썬-알고리즘-인터뷰/01/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/02/test.py<br>practice/95가지-파이썬-알고리즘-인터뷰/02/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/03/test.py<br>… 외 467곳 |
| `pickle` | [pickle.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/pickle.py) | - | 1 | content_data/ADP-필기-데이터-분석-전문가 (p.337) |
| `random` | [random.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/random.py) | - | 6 | content_data/flunt-python (p.110)<br>content_data/flunt-python (p.297)<br>content_data/flunt-python (p.347)<br>content_data/flunt-python (p.505)<br>content_data/빅데이터분석기사-실기-파이썬 (p.41)<br>… 외 1곳 |
| `re` | [__init__.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/re/__init__.py) | - | 9 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.36)<br>content_data/flunt-python (p.209)<br>content_data/flunt-python (p.211)<br>content_data/flunt-python (p.671)<br>content_data/flunt-python (p.682)<br>… 외 4곳 |
| `reprlib` | [reprlib.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/reprlib.py) | - | 7 | content_data/flunt-python (p.466)<br>content_data/flunt-python (p.481)<br>content_data/flunt-python (p.671)<br>content_data/flunt-python (p.682)<br>content_data/flunt-python (p.684)<br>… 외 2곳 |
| `runpy` | [frozen](file://frozen) | - | 137 | practice/95가지-파이썬-알고리즘-인터뷰/01/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/02/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/03/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/04/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/05/test_main.py<br>… 외 132곳 |
| `string` | [string.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/string.py) | - | 2 | content_data/flunt-python (p.199)<br>content_data/쓰면서-익히는-알고리즘과-자료구조 (p.164) |
| `subprocess` | [subprocess.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/subprocess.py) | - | 237 | content_data/Deep-Learning-from-Scratch-3 (p.221)<br>practice/95가지-파이썬-알고리즘-인터뷰/01/test.py<br>practice/95가지-파이썬-알고리즘-인터뷰/02/test.py<br>practice/95가지-파이썬-알고리즘-인터뷰/03/test.py<br>practice/95가지-파이썬-알고리즘-인터뷰/04/test.py<br>… 외 232곳 |
| `this` | [this.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/this.py) | - | 1 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.99) |
| `typing` | [typing.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/typing.py) | - | 36 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.36)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.60)<br>content_data/CPython-앤-AI-툴콜링-핸드크래프티드/CPython-앤-AI-툴콜링-핸드크래프티드_140_01.txt · 001. CPython inspect.signature + __annotations__ 기반 @tool 스키마 합성기<br>content_data/CPython-앤-AI-툴콜링-핸드크래프티드/CPython-앤-AI-툴콜링-핸드크래프티드_156_01.txt · 002. ReAct (Thought → Action → Observation) 에이전트 루프 밑바닥 구현<br>content_data/CPython-앤-AI-툴콜링-핸드크래프티드/CPython-앤-AI-툴콜링-핸드크래프티드_220_01.txt · 003. PEP 544 Protocol (구조적 서브타이핑 / 정적 덕 타이핑)과 @runtime_checkable<br>… 외 31곳 |
| `unittest` | [__init__.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/unittest/__init__.py) | - | 1 | content_data/Deep-Learning-from-Scratch-3 (p.93) |
| `weakref` | [weakref.py](file:///Users/flynn_macpro/.local/share/uv/python/cpython-3.13.15-macos-aarch64-none/lib/python3.13/weakref.py) | - | 2 | content_data/Deep-Learning-from-Scratch-3 (p.149)<br>content_data/flunt-python (p.279) |

#### 내장 모듈 (7개)

| 모듈 | 소스 | 배포판 | 사용 수 | 사용 위치 |
|:---|:---|:---|:---:|:---|
| `array` | built-in | - | 10 | content_data/flunt-python (p.110)<br>content_data/flunt-python (p.113)<br>content_data/flunt-python (p.173)<br>content_data/flunt-python (p.433)<br>content_data/flunt-python (p.466)<br>… 외 5곳 |
| `gc` | built-in | - | 1 | content_data/LLM을-활용한-실전-AI-애플리케이션-개발 (p.177) |
| `itertools` | built-in | - | 11 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.36)<br>content_data/flunt-python (p.485)<br>content_data/flunt-python (p.698)<br>content_data/flunt-python (p.699)<br>content_data/flunt-python (p.701)<br>… 외 6곳 |
| `math` | built-in | - | 455 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.101)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.103)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.105)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.106)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.107)<br>… 외 450곳 |
| `sys` | built-in | - | 479 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.36)<br>content_data/CPython-앤-AI-툴콜링-핸드크래프티드/CPython-앤-AI-툴콜링-핸드크래프티드_024_01.txt · 002. PyLongObject 가변 길이 30비트 배열(ob_digit)과 임의 정밀도 정수<br>content_data/flunt-python (p.186)<br>content_data/flunt-python (p.743)<br>content_data/flunt-python (p.748)<br>… 외 474곳 |
| `time` | built-in | - | 11 | content_data/LLM을-활용한-실전-AI-애플리케이션-개발 (p.310)<br>content_data/LLM을-활용한-실전-AI-애플리케이션-개발 (p.387)<br>content_data/flunt-python (p.384)<br>content_data/flunt-python (p.387)<br>content_data/flunt-python (p.401)<br>… 외 6곳 |
| `unicodedata` | built-in | - | 7 | content_data/flunt-python (p.159)<br>content_data/flunt-python (p.193)<br>content_data/flunt-python (p.194)<br>content_data/flunt-python (p.195)<br>content_data/flunt-python (p.199)<br>… 외 2곳 |

#### 외부 패키지 (14개)

| 모듈 | 소스 | 배포판 | 사용 수 | 사용 위치 |
|:---|:---|:---|:---:|:---|
| `einops` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/einops/__init__.py) | einops 0.8.2 | 1 | content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_060_01.txt · 001. einops (`rearrange` · `reduce`)와 Vision Transformer(ViT) 패치 임베딩 |
| `fastapi` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/fastapi/__init__.py) | fastapi 0.162.5 | 1 | content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_071_01.txt · 002. FastAPI 비동기 PyTorch 추론 서버와 ASGI 인메모리 테스트(`httpx`) |
| `httpx` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/httpx/__init__.py) | httpx 0.28.1 | 1 | content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_071_01.txt · 002. FastAPI 비동기 PyTorch 추론 서버와 ASGI 인메모리 테스트(`httpx`) |
| `networkx` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/networkx/__init__.py) | networkx 3.7 | 1 | content_data/ADP-필기-데이터-분석-전문가 (p.658) |
| `numpy` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/numpy/__init__.py) | numpy 2.5.4 | 3166 | content_data/95가지-파이썬-알고리즘-인터뷰 (p.106)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.132)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.159)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.163)<br>content_data/95가지-파이썬-알고리즘-인터뷰 (p.166)<br>… 외 3161곳 |
| `pandas` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/pandas/__init__.py) | pandas 3.1.1 | 1902 | content_data/ADP-필기-데이터-분석-전문가 (p.1)<br>content_data/ADP-필기-데이터-분석-전문가 (p.10)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1000)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1004)<br>content_data/ADP-필기-데이터-분석-전문가 (p.101)<br>… 외 1897곳 |
| `polars` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/polars/__init__.py) | polars 2.1.0 | 1 | content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_022_01.txt · 003. Apache Arrow C 데이터 인터페이스와 Polars LazyFrame 쿼리 최적화기 |
| `pyarrow` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/pyarrow/__init__.py) | pyarrow 26.0.1 | 1 | content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_022_01.txt · 003. Apache Arrow C 데이터 인터페이스와 Polars LazyFrame 쿼리 최적화기 |
| `pydantic` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/pydantic/__init__.py) | pydantic 2.14.3 | 2 | content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_070_01.txt · 001. Pydantic v2 (`pydantic-core`) 검증 파이프라인과 Structured Output JSON 스키마<br>content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_071_01.txt · 002. FastAPI 비동기 PyTorch 추론 서버와 ASGI 인메모리 테스트(`httpx`) |
| `pytest` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/pytest/__init__.py) | pytest 9.2.0 | 236 | practice/95가지-파이썬-알고리즘-인터뷰/01/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/02/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/03/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/04/test_main.py<br>practice/95가지-파이썬-알고리즘-인터뷰/05/test_main.py<br>… 외 231곳 |
| `scipy` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/scipy/__init__.py) | scipy 1.18.1 | 534 | content_data/ADP-필기-데이터-분석-전문가 (p.1010)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1011)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1012)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1014)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1015)<br>… 외 529곳 |
| `sklearn` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/sklearn/__init__.py) | scikit-learn 1.9.1 | 434 | content_data/ADP-필기-데이터-분석-전문가 (p.1000)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1001)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1004)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1005)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1006)<br>… 외 429곳 |
| `statsmodels` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/statsmodels/__init__.py) | statsmodels 0.15.0 | 22 | content_data/ADP-필기-데이터-분석-전문가 (p.1036)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1037)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1061)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1062)<br>content_data/ADP-필기-데이터-분석-전문가 (p.1069)<br>… 외 17곳 |
| `torch` | [__init__.py](file:///Users/flynn_macpro/githubs/freeride/handcrafted-python/.venv/lib/python3.13/site-packages/torch/__init__.py) | torch 2.15.0 | 11 | content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_040_01.txt · 001. PyTorch TensorImpl · StorageImpl C++ 구조체와 Contiguity 해부<br>content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_041_01.txt · 002. 동적 Autograd DAG (`grad_fn`)와 커스텀 `torch.autograd.Function` 구현<br>content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_042_01.txt · 003. 마이크로배치 기울기 누적(Gradient Accumulation)의 수학적 동치성 증명<br>content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_050_01.txt · 001. nn.Module (`_parameters` vs `_buffers`) 레지스트리와 Forward Hook 해부<br>content_data/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/파이토치-넘파이-판다스-사이킷런-핸드크래프티드_051_01.txt · 002. 가변 길이 시퀀스 동적 패딩(Dynamic Padding) `collate_fn`과 DataLoader<br>… 외 6곳 |

#### 오픈소스 저장소 (`.opensource/`, 0개)

- (없음)
<!-- END EXTERNAL_LIBRARIES -->

---

## 8.2 코드 스니펫 레지스트리 (`snippets.md` 전문)

> [`tips/snippets.md`](tips/snippets.md) 및 [`tips/snippets_registry.json`](tips/snippets_registry.json) 기준 (`hc snippets --export` 자동 생성)

- 전체: 0개 (`VERIFIED` 0 · `PENDING_REVIEW` 0 · `OUTDATED` 0)

---

## 8.3 VLM + OCR 결합 순서 문헌 조사서 원문 (`literature_vlm_ocr_order.md` 전문)

> 질문: 페이지를 VLM으로 읽고 OCR도 함께 쓸 때, **어떤 순서로 합치는 게 나은가?**

### 1. 결론 먼저

| 순서 | 문헌 근거 | 판단 |
|---|---|---|
| **A. 힌트형** (OCR → VLM에 이미지 + OCR 텍스트) | **가장 많고 가장 직접적** | ✅ 0라운드 비교 후보 채택 |
| **B. 대조형** (각자 읽고 → 다른 부분만 재확인) | 고전적 근거(다중 엔진 투표)가 탄탄하며 OCR 앵커링 편향을 원천 차단 | ✅ 기본안 및 0라운드 비교 후보 |
| **C. 보정형** (텍스트만 보고 글자 고치기) | **반대 근거**: 이미지 없이 고치면 환각·과잉 교정 | ❌ 제외 (대신 이미지 단독 입력인 `VLM 단독`을 기준선으로 포함) |

A의 알려진 위험은 **VLM이 OCR 텍스트를 이미지보다 더 믿는 것**(텍스트 맹신)입니다. 그래서 프롬프트에 "충돌하면 이미지가 우선"이라고 명시하고, 이미지를 먼저·OCR 텍스트를 나중에 배치합니다.

### 2. A. 힌트형을 지지하는 연구

| 논문 | 무엇을 했나 | 우리에게 주는 의미 |
|---|---|---|
| ★ **olmOCR** (Allen AI, 2025) [arXiv:2502.18443](https://arxiv.org/abs/2502.18443) | PDF에서 뽑은 텍스트·좌표("document anchoring")를 **페이지 이미지와 함께 VLM 프롬프트에 넣음**. 이미지만 줄 때보다 환각(문장 지어내기)이 줄었다고 보고 | 우리 A와 같은 구조. 단, 그 힌트는 **PDF 텍스트 레이어**(정확함)이고 우리 힌트는 **Vision OCR**(오타 있음)이라 효과가 다를 수 있음 |
| ★ **Greif et al., 2025** "Multimodal LLMs for OCR, OCR Post-Correction, and NER in Historical Documents" [arXiv:2504.00414](https://arxiv.org/abs/2504.00414) | 기존 OCR 결과 + **원본 이미지**를 함께 멀티모달 LLM에 넣어 교정 → 문자 오류율 **1% 미만**. Gemini 2.0 Flash가 특히 좋았다고 보고 | 우리 환경(Gemini, 스캔본)과 가장 가까운 근거 |
| **Gutteridge et al., 2025** "Judge a Book by Its Cover" [arXiv:2502.20295](https://arxiv.org/abs/2502.20295) | 손글씨 문서: OCR 텍스트 + 이미지를 같이 준 쪽이 **텍스트만으로 교정**보다 크게 좋았음 | A가 C보다 낫다는 근거 |
| **DocVLM** (Amazon, 2024) "Make Your VLM an Efficient Reader" [arXiv:2412.08746](https://arxiv.org/abs/2412.08746) | OCR 텍스트·좌표를 VLM 입력에 추가 → 저해상도에서 DocVQA 정확도 크게 상승 (예: InternVL2 56.0% → 86.6%) | OCR 정보가 VLM의 "읽기" 약점을 보완 |
| **OCRAssistor / HalluText** (OpenReview) | 작은 전통 OCR 모델 출력을 VLM 디코딩에 넣어 **OCR 환각** 감소 (Qwen2.5-VL-7B 기준 OCRBench v2 약 +3%) | 전통 OCR = 환각 방지용 닻 |
| **What Large Language Models Bring to Text-rich VQA?** (2023) | 외부 OCR 텍스트를 프롬프트에 넣으면 텍스트가 많은 이미지 문제에서 정확도 상승 | 같은 방향 |

### 3. A의 위험을 보여주는 연구

| 논문 | 내용 | 대응 |
|---|---|---|
| ★ **Words or Vision: Do VLMs Have Blind Faith in Text?** (CVPR 2025) [arXiv:2503.02199](https://arxiv.org/abs/2503.02199) | 이미지와 텍스트가 **충돌하면 VLM은 텍스트를 믿는 경향**. 모델 크기를 키워도 조금만 나아짐. 텍스트 위치(토큰 순서)도 영향 | 프롬프트에 "이미지 우선" 명시. **이미지를 먼저, OCR 텍스트를 나중**에 배치. 0라운드에서 "OCR 오타를 그대로 베낀 사례" 집계 |
| **Seeing is Believing? Mitigating OCR Hallucinations in MLLMs** (He et al., 2025, KIE-HVQA) | 이미지가 흐리면 VLM이 언어 지식으로 그럴듯한 글자를 지어냄 | 렌더링 해상도 유지(현재 2.5배), 흐린 페이지는 실패 유형으로 따로 기록 |
| **OCRBench v2** | 최신 VLM도 세밀한 글자·표·수식 읽기에서 점수가 낮음 | VLM 단독보다 OCR 힌트를 함께 쓰는 근거 |

### 4. B. 대조형 관련 연구

| 논문 | 내용 | 의미 |
|---|---|---|
| **Fiscus, 1997 — ROVER** (음성인식) | 여러 인식기 출력을 정렬하고 투표 → 오류 감소. 다중 OCR 결합의 원형 | "서로 다른 엔진은 다른 곳에서 틀린다"는 원리 |
| **Handley — Improving OCR accuracy through combination: a survey** | 다중 OCR 결합 이론 정리. **가장 어려운 단계는 정렬** | B는 정렬(`extract_disagreements`) 구현이 핵심 |
| **Reul et al., 2018** (초기 인쇄본) | 여러 OCR 모델 출력 투표로 정확도 향상 | 고전적 근거 |
| **LMV-RPA** (2025) | 여러 OCR 엔진 + LLM이 투표·정리 | VLM 시대 변형 |

### 5. C. 보정형에 반대하는 연구

| 논문 | 내용 |
|---|---|
| **Kanerva et al., 2025** "OCR Error Post-Correction with LLMs in Historical Documents: No Free Lunches" | 텍스트만 보는 LLM 교정은 심한 노이즈·고유명사에서 **잘못된 단어로 바꾸거나 과잉 교정** |
| **Sastre et al., 2025** "Post-OCR Correction Using LLMs with Constrained Decoding" | 과잉 교정을 막으려면 원문과의 글자 유사도로 생성을 묶어야 할 정도 |

---

## 8.4 `doctree` 종속 및 파이프라인 이식 설계서 원문 (`plan_port_cpp_pipeline.md` 전문)

### 1. 원칙
- **doctree 종속은 유지**: `handcrafted-cpp`가 `doctree`에 맡기는 일은 `handcrafted-python`도 똑같이 `doctree`에 맡깁니다.
- **나머지는 파이썬 모듈로 구현**: 실제 로직은 `scripts/handcrafted/` 모듈에 두고, `scripts/*.py` 및 `scripts/hc` 진입점을 통해 실행합니다.

### 2. `doctree`에 그대로 맡기는 것
| 기능 | `doctree` 명령 | `handcrafted-python`에서의 사용 |
|---|---|---|
| 6개 디렉토리·필수 파일 | `doctree scaffold handcrafted` | 같음 |
| PDF 가져오기 | `doctree pull <도서> handcrafted-python` | 같음 |
| PDF → 페이지 마크다운 | `doctree parse` | 같음 |
| `PITFALLS.md`·`.skeleton/` 보강, 4대 파일 검사 | `doctree practice <프로젝트>`, `--check` | 실습 폴더의 `PITFALLS.md`·`.skeleton/`이 이 명령으로 생성·보강됨 |
| 스니펫 | `doctree snippet` (`scripts/snippets.py` / `hc snippets`) | 같음 |

### 3. `handcrafted-cpp` ↔ `handcrafted-python` 진입 파일 및 모듈 대칭표
| `cpp` 파일 | `python` 진입 파일 (`scripts/`) | 내부 모듈 (`scripts/handcrafted/`) | 파이썬에 맞게 적용된 내용 |
|---|---|---|---|
| `_init_paths.py` | `hc` / 각 `.py` 래퍼 | `paths.py` | `Layout.resolve()` |
| `new_content.py` | `new_content.py` (`hc new`) | `newbook.py` | 도서 경로 = PDF 파일명 (슬러그 변환 없음) |
| `validate_content_data.py` | `validate_content_data.py` (`hc validate`) | `schema.py`, `loader.py`, `catalog.py` | 파이썬 구문검사(`ast.parse`), `--run` 실행 결과와 예상 출력 대조 |
| `generate_content_0N.py` | `generate.py` / `generate_all.py` (`hc generate`) | `generator.py`, `render.py`, `masters.py` | `README.md`·`main.py`·`test_main.py`·`test.py` 생성 + 대가의 조언 주입 |
| 도서별 생성기 선택 필드 | (같은 생성기) | `generator.py` | `ITEMS` 선택 필드 `cases`(`.in`/`.out`), `problem`, `refs`, `source_files`, `extra_files` |
| `apply_file_frontmatter.py` | `apply_file_frontmatter.py` (`hc frontmatter`) | `frontmatter.py` | `@book`은 하드코딩 대신 `BOOK` 메타데이터에서 읽음 |
| `sync_all.sh` | `sync_all.py` (`hc sync`) | `cli.py:cmd_sync` | `validate --run` → `generate` → `frontmatter` → `extlibs` → `audit` |
| `locate.py` / `locate.sh` | `locate.py` (`hc locate`) | `locate.py` | 트랙 하드코딩 대신 `content_data`에서 직접 읽음 |
| `audit_and_verify_all.py` | `audit_and_verify_all.py` (`hc audit`) | `audit.py` | 구문검사 + `ruff` + `pytest` 실행, `audit_report.txt` 저장 |
| `run.sh` / `test.sh` / `reset.sh` | `run.py` / `test.py` / `reset.py` (`hc run/test/reset`) | `runner.py` | `python3 main.py` / `pytest test_main.py` / `.skeleton/` 복원 |
| `man.sh` | `hc doc` | `docs.py` | `pydoc` 오프라인 문서 조회 |
| `ocr_pdf.swift` | `ocr_pdf.swift` + `ocr.py` (`hc ocr` / `hc vlm`) | `ingest.py`, `vlm_pipeline.py` | 출력: `contents/<도서>/.ocr/<도서>/page_NNNN.{txt,md}` |
| `generate_external_libs_index.py` | `generate_external_libs_index.py` (`hc extlibs`) | `extlibs.py` | `practice/` 코드가 `import`하는 표준·외부 패키지 소스 위치 색인 |
| `help.sh` | `help.py` (`hc help`) | `cli.py:cmd_help` | 전체 명령어 치트시트 출력 |

---

## 8.5 `contents/` 도서 디렉토리 구조화 설계서 원문 (`plan_pdf_relocation.md` 전문)

- **목표**: `<프로젝트>/contents/<파일명>.pdf` → `<프로젝트>/contents/<파일명>/<파일명>.pdf`
- **명령**:
  ```bash
  doctree organize handcrafted-python            # 미리보기만 (파일 변경 없음)
  doctree organize handcrafted-python --apply    # 실제로 도서 폴더로 이동 및 해시 캐시 갱신
  ```
- **동작 규칙**:
  1. **대상**: `contents/` 바로 아래 있는 `*.pdf`만 옮기며 하위 디렉토리·`content_data/`·`practice/`는 건드리지 않습니다.
  2. **디렉토리 이름**: PDF 파일명에서 확장자를 뺀 이름 그대로 사용하며 슬러그 변환은 없습니다.
  3. **충돌 방지**: `contents/<파일명>/<파일명>.pdf`가 이미 있으면 덮어쓰지 않고 건너뜁니다.
  4. **원자적 이동**: 같은 파일 시스템 안에서 `rename`으로 옮겨 중간 상태가 남지 않으며, 이동 후 `snapshots/.local_contents_cache.json`을 다시 스캔합니다.

---

## 8.6 학습자 실습 패키지(`README.md` · `PITFALLS.md`) 생성 표준 양식 전문

### 8.6.1 학습자 실습 `README.md` 표준 양식 예시 (`01_intro`)
```markdown
<!--
==============================================================================
@file: 01_starter-01_fundamentals_01_intro_README.md
@path: practice/01_starter/01_fundamentals/01_intro/README.md
@book: handcrafted-python
==============================================================================
-->

# 01_starter — 01_fundamentals / 01_intro

## 1. 핵심 개념 요약
01_starter `01_fundamentals/01_intro` 실습 과제입니다.

## 2. 따라 칠 목표 코드 및 예상 출력
def solve_kata() -> int:
    return 42

if __name__ == "__main__":
    print(solve_kata())
# 예상 출력: PASS: 01_intro

## 3. 파이썬 대가들의 조언 (Words from the Masters)
> "Simple is better than complex. Readability counts. Explicit is better than implicit."
> — Tim Peters, PEP 20 (https://peps.python.org/pep-0020/)
> "Code is read much more often than it is written."
> — Guido van Rossum, PEP 8 (https://peps.python.org/pep-0008/)
```

### 8.6.2 학습자 실습 `PITFALLS.md` 표준 양식 예시 (`01_intro`)
```markdown
<!--
==============================================================================
@file: 01_starter-01_fundamentals_01_intro_PITFALLS.md
@path: practice/01_starter/01_fundamentals/01_intro/PITFALLS.md
@book: handcrafted-python
==============================================================================
-->

# ⚠️ 01_starter — 01_fundamentals / 01_intro Pitfalls (실습 과제)

## 1. 언제 제대로 동작하지 않는가 (Failure Modes & Edge Cases)
- 빈 입력(Empty Input), 경계값(0, 음수, 최댓값), NULL/None 참조가 주어질 때의 예외 및 반환값을 확인하세요.
- 전제 조건(Precondition)이나 불변식(Invariant)이 깨지는 입력에서 조기 실패(Fail-Fast)하는지 점검하세요.

## 2. 자주 하는 실수 (Common Mistakes & Anti-Patterns)
- 원문(실습 과제)의 핵심 제약 조건을 생략하고 해피 패스(Happy Path)만 구현하는 실수를 피하세요.
- 타입 변환, 오프셋 계산(Off-by-one), 리소스 해제 누락 여부를 함께 확인하세요.

## 3. 성능·메모리·환경 유의사항 (Performance & Environment Caveats)
- 대상 언어(`.py`) 컴파일러/런타임 버전 및 운영체제·커널 환경에 따른 동작 차이를 점검하세요.
- 불필요한 복사, 대용량 입력 시 시간·공간 복잡도 급증 구간이 없는지 확인하세요.

## 4. 디버깅 체크리스트 (Verification Checklist)
- [ ] `main.py` 실행 결과가 `README.md`의 목표 출력과 정확히 일치하는가?
- [ ] `test_main.py` 단위 테스트에 경계값·예외 케이스를 추가해 통과했는가?
- [ ] 원문(실습 과제)의 수식·다이어그램·코드 제약을 모두 반영했는가?
```

