# 실습 코드 생성 파이프라인 교체: 템플릿 → 도서 코드 그대로 + LLM 근거 생성 + 실행 검증

대상: `/Users/flynn_macpro/githubs/freeride/handcrafted-python`(주), `/Users/flynn_macpro/githubs/freeride/doctree`(Stage 3 수정).
doctree는 handcrafted `.venv`에 editable 설치(`../doctree/src`)돼 있어 수정이 즉시 반영된다.

## 0. 진행 방식
- plan mode로 계획을 먼저 보여주고 승인받은 뒤 구현. 각 저장소 작업 브랜치에서 단계마다 커밋.
- §3·§6 결정 사항은 사용자와 합의 완료 — 다시 묻지 않는다. 명세에 없는 판단과 §6에서 "보고 후 결정"으로 남긴 것만 묻는다.
- 줄 번호는 작성 시점 힌트다. 함수명으로 찾아라.
- 약칭: 95제=`95가지-파이썬-알고리즘-인터뷰`, flunt=`flunt-python`.

## 1. 절대 규칙 (모든 단계에 우선)
1. **스냅샷 먼저**: 어떤 쓰기 작업보다 먼저 `content_data/`·`practice/` 전체를 tar로 스냅샷하고 경로·복원법을 기록. 이 둘은 `.gitignore` 대상이라 git이 보호하지 않는다.
2. **학습자 파일 손실 금지**: `.skeleton/`과 다른 `main.py`/`test_main.py`(현재 main.py 1개, test_main.py 39개)는 어떤 쓰기 전에도 `practice/.backup/<날짜>/<원래 경로>`로 백업. 이어서 학습자 파일을 백업 없이 덮어쓰는 기존 경로 — `courseware_audit_20._flush_record_to_disk`의 main.py/test_main.py 덮어쓰기(~:761)와 `.skeleton/` 재작성(~:763) — 를 제거하거나 백업 경유로 바꾼다.
3. **승인 게이트**: 파일럿(§4-5) 결과를 사용자가 승인하기 전에는 `practice/`·`content_data/`의 기존 파일을 바꾸지 않는다. 그 전의 모든 산출물은 임시 루트에, 마이그레이션은 dry-run 매핑표만.
4. **템플릿 금지**: 어떤 실패에도 템플릿·하드코딩 코드로 대체하지 않는다. 실패는 상태 표시로 남긴다.
5. **큐레이션 제외**: `CPython-앤-AI-툴콜링-핸드크래프티드`, `파이토치-넘파이-판다스-사이킷런-핸드크래프티드`는 Stage 3 재실행·생성·requires·마이그레이션 모든 루프에서 제외, 산출물 무변경.
6. **원문 유출 금지**: 도서 원문이 들어가는 산출물(캐시·생성 결과·리포트·파일럿)은 git 제외 경로에만 저장. 공개 push 금지.
7. **비용**: 실행 전 dry-run으로 호출 수·예상 비용 출력, 예산 상한 도달 시 중단.

## 2. 꼭 알아야 할 사실 (저장소에서 재발견이 어렵거나 비싼 것)
- **현상**: 13권의 "따라 칠 목표 코드"가 소수 템플릿으로 수렴(고유 코드 6~25%). 95제는 템플릿 1,453건 = 코드 없는 문단 943 + 원문 코드가 실행 실패로 교체된 510, 원문 생존 24.
- **템플릿 주입 위치**: `scripts/handcrafted/courseware_audit_20.py` `_apply_pass_to_record`의 pass 4(수식)·5(표)·6~10·11·12·18·20이 `scripts/handcrafted/context_exercises.py`(`synthesize_formula_exercise`, `synthesize_table_exercise`, `synthesize_contextual_exercise`)로 target_code를 교체. `courseware_audit_20.py`가 `context_exercises`를 import하고, `test_scenarios.py` A-7이 legacy 파일 목록을 하드코딩.
- **현재 IR은 커밋 `73bac3d` 이전 structurer 산출물**(`git show 73bac3d^:scripts/handcrafted/structurer.py`). HEAD Stage 3는 doctree `src/doctree/pipeline/book_structurer.py`에 위임돼 있어 재생성 결과가 다르다. 그 동작:
  코드 블록이 "열려 있는 유닛"에 붙음(`_handle_fence_step`), 산문 길이 기준으로 유닛을 닫음(`_handle_prose_or_table_step`) → 코드–문단 오정렬,
  `cross_page_stitch=False`(`build_book_content_data`), 첫 코드 블록만 target으로(`_select_target_code`),
  장 디렉터리를 제목 정규식으로 생성 → 본문 문장이 가짜 장이 됨(예: `practice/95제/06_페이지에서_문자열_리스트를_str로_변경하는_과정을_살`).
- handcrafted `scripts/handcrafted/structurer.py`는 어댑터. `hc parse`의 `build_content_data_from_pages`는 `<sec_dir>.txt`로 출력해 기존 명명 `<도서>_<PPP>_<LL>.txt`와 불일치.
- **스키마**: `schema.py` `Item`에 `source` 필드가 이미 있음(모듈 라벨) → 출처 필드는 `code_origin`. `validate_items`는 미지 필드 거부(`KNOWN_FIELDS`), `target_code`는 필수+구문검사.
- **render**: `render.py` `render_readme`(README), `render_main_stub`(main.py, steps를 주석으로), `render_test_stub`(item.test_code를 test_main.py에 미리 넣음; main.py가 스텁이면 skip).
- **실행기**: 기존 것은 동일 프로세스 exec 또는 단순 subprocess. 네트워크 차단 샌드박스는 없음 → 신규.
- **LLM**: `vlm.py`의 Gemini REST(`_post` 429 백오프, `gemini_key`, `_gemini_generate` JSON 모드), 모델은 `GEMINI_MODEL`(기본 `gemini-3.8-flash`). RECITATION 차단 처리 존재 → 원문 장문 인용을 출력시키면 차단될 수 있음.
- 점(.)으로 시작하는 디렉터리는 `frontmatter.apply_all`과 pytest 수집에서 이미 제외된다.
- 모든 책 `content_data/<도서>/__init__.py`의 `requires`가 `[]`. pyproject extras: ocr/dev/data/ml/web/all.
- **테스트 픽스처로 쓸 실제 손상 사례**:
  95제 p.141 "전체 코드는 다음과 같다." → p.142 첫머리 `isPalindrome` 코드(페이지 경계, IR `…_142_01.txt` CONCEPT가 상투문),
  flunt p.46 `beer_card = Card(...)`가 소개 문단이 아닌 다음 문단에 붙음(귀속),
  REPL `>>>` 블록 출력 줄 소실(flunt ~447블록, 95제 163). 원본은 `contents/<도서>/.ocr/<도서>/page_NNNN.md`.

## 3. 결정 사항

### 3.1 Stage 3 (doctree `book_structurer`, 새 동작은 옵션 · 기본값은 기존 동작 · handcrafted가 켬)
- 단위는 **문단** 유지.
- 코드 블록은 **앞 문단**(코드를 소개하는 직전 문단)에 소속. 설명 없이 코드만 있는 블록도 직전 문단에 병합.
- 한 문단에 소속된 블록이 여럿이면 **순서대로 이어 하나의 target_code**로(블록 사이 빈 줄 1개).
- 페이지 머리가 코드로 시작하면 **직전 페이지 마지막 문단 소속**, 페이지에 걸쳐 잘린 블록은 하나로 이음.
- REPL 블록의 **출력 줄을 보존**해 별도 필드로 저장. 출력 리터럴만 있는 블록(예: `['a','m',…]`)은 코드가 아닌 **원서 출력**으로 분류.
- 장 제목 인식 엄격화: md 제목 레벨과 "숫자+장" 패턴으로만 장을 인정(가짜 장 제거).
- 출력 파일명은 `<도서>_<PPP>_<LL>.txt` 유지. 출력 루트는 인자로 받는다(임시 루트 지원).

### 3.2 도서 코드 원칙
- 도서에 코드가 있으면 **실행 성공 여부와 무관하게 언제나 도서 코드**. LLM 코드는 **도서 코드가 없을 때만**.
- **내용 그대로, 형식만 정리**: 코드 토큰 불변. 허용되는 정리는 공통 들여쓰기 제거, `>>>`/`...` 프롬프트 제거, 3.1의 블록 이어 붙이기뿐.

### 3.3 출처별 처리 (`code_origin`)
| 경우 | code_origin | target_code | expected_output | test_code (README + test_main.py) |
|---|---|---|---|---|
| 도서 파이썬 코드 | `book` | 도서 코드 | 실제 실행 결과. 원서 출력과 다르면 원서 출력 병기 + `원서 출력과 다름` | LLM 생성, 검증 |
| 도서 코드가 그대로는 실행 실패 (메서드 조각, 앞 문단 변수 의존 등) | `book` | 도서 코드 | 하네스 실행 결과(병기 규칙 동일). 실패면 원서 출력만 | LLM이 **하네스**(래퍼·입력·import 보완) 포함 테스트 생성, 검증. 실패 시 `검증 불가` |
| 도서 R 코드 | `llm-translated` | LLM 파이썬 변환(R 원문은 기존 "원서 원본 코드 (R)" 섹션에 그대로, `newbook.translate_r_to_python` 결과는 참고 입력) | 실제 실행 결과 | LLM 생성, 검증 |
| 도서 코드 없음 | `llm` | LLM 근거 생성 | 실제 실행 결과 | LLM 생성, 검증 |
| 도서 코드 없음 + 문단이 실습 대상 아님 | `none` | README에 "원서: 실습 없음" + 사유, 그 아래 `## LLM 생성 실습 (원서 외)` 섹션에 LLM 실습 문단(해설)+코드. main.py·test는 이 LLM 코드 기준 | 실제 실행 결과 | LLM 생성, 검증 |

- 도서 코드가 있는 문단은 `실습 없음`이 될 수 없다.
- 실행이 실패하면 먼저 그대로 실행 → 실패 시 하네스 → 실패 시 `검증 불가`.

### 3.4 저장 구조
- **원문 IR(Stage 3 산출)과 생성 결과를 분리**. 생성 결과는 IR과 같은 이름의 오버레이 `content_data/<도서>/.generated/<도서>_<PPP>_<LL>.json`
  (code_origin, target_code, expected_output, original_output, test_code, steps, pitfalls, problem, status, 캐시 키)에 저장.
  render는 IR + 오버레이를 합쳐 렌더. Stage 3 재실행은 오버레이를 건드리지 않고, 캐시 키 불일치로 재생성 대상을 판정.
- 생성 파이프라인은 **새 단일 명령**(`hc` 서브커맨드, IR → 생성·검증 → 오버레이 → 렌더)으로 만든다. `courseware_audit_20`의 템플릿 교체 pass는 제거하고 생성에 쓰지 않는다. 나머지 pass의 존치는 §6.
- loader·생성기·render는 **IR 루트와 practice 루트를 인자로** 받는다(파일럿은 임시 루트).

### 3.5 README·스텁 렌더
- `render_readme` 현재 구성 유지. concept·수식·표·그림·R 원문은 IR 원문 그대로(LLM이 쓰지 않음).
- 목표 코드 섹션 제목을 출처별로: `## 따라 칠 목표 코드 (원서 코드)` / `(LLM 생성 · 원서 외)` / `(R → 파이썬 변환)`.
- LLM `problem`→문제 영역, `pitfalls`→주의할 점, `test_code`→"추천 pytest 검증 코드", `steps`→main.py 스켈레톤 주석.
- **test_main.py에는 검증된 test_code(하네스 포함)를 현행처럼 미리 넣는다**(`render_test_stub` 동작 유지).
- 상태 표시: `검증 불가` · `실행 환경 필요(네트워크/GPU)` · `실행마다 다름` · `원서 출력과 다름`.
- 대가들의 조언(`masters.select_advice`)·실행 명령 섹션은 기존대로.

### 3.6 LLM 생성·검증
- **모델**: Gemini, `vlm.py` 클라이언트 재사용(필요하면 public 래퍼 추가). 모델명은 설정값.
- **출력 JSON**: `{practice, reason, grounding_quotes, problem, target_code, test_code, steps, pitfalls}`.
  도서 코드 문단은 target_code 없이 test(하네스)·steps·pitfalls만 생성. 도서 코드를 LLM이 다시 출력하게 하지 않는다(IR에서 가져옴).
- **문맥**: "절" = 문단이 속한 **가장 가까운 md 소제목(##/###) 구간**. 대상 문단 전문 + 제목 경로(장 > 소제목) + 같은 구간 앞뒤 문단 각 k개(기본 2) + 같은 구간의 앞선 도서 코드. 구간 밖 제외. 토큰 상한 초과 시 먼 문단부터 블록 단위로 제거(코드 블록 중간 절단 금지).
- **코드 사양**(LLM이 쓰는 target_code 전부: `llm`, `none`의 LLM 실습, R 변환은 원문 길이 허용): 15~40줄, 함수 + `__main__`에서 결과 출력. 주석·docstring 한국어 기본, **도서 코드 주석이 영어인 책은 영어**. 식별자 영문, 도서 식별자가 있으면 그대로. 하네스는 길이 제한 없음.
- **패키지**: 책별 `requires` 안에서만. 다운로드·GPU·외부 API 금지.
- **실행**: 신규 샌드박스(subprocess + 타임아웃 + 네트워크 차단). 다운로드·GPU·외부 API가 필요한 도서 코드는 실행하지 않고 `실행 환경 필요`.
- **결정성**: 모든 실행을 2회 수행해 출력 비교. LLM 코드는 시드 고정·반올림 필수(불일치면 재시도). 도서 코드는 수정 없이 `실행마다 다름`.
- **검증 루프**: 실행 → stdout을 expected_output으로 확정 → pytest → 실패 시 오류를 넣어 재시도(상한 3) → `검증 불가`.
- **근거 검사**: `grounding_quotes`(구절당 한 문장 이하, RECITATION 회피)가 문맥에 실제로 있는지 문자열 대조 + 원문 핵심 용어가 코드·주석에 등장하는지 확인. 실패 시 재시도.
- **중복 검사**: 같은 소제목 구간의 기존 생성 코드와 정규화 토큰 유사도 0.8 초과면 "다르게" 지시로 재생성(상한은 설정값), 그래도 넘으면 표시. 책별 중복률 리포트.
- **캐시·멱등**: 키 = 문단 + 문맥 + 프롬프트 버전 + 모델. 같은 키는 재호출 금지. 파일럿과 전 권 실행은 같은 캐시 공유(프롬프트 버전이 바뀌면 재생성).

### 3.7 practice/ 마이그레이션 (승인 후)
- 옛→새 항목 매핑은 **줄 범위 겹침**(옛 항목의 끝은 같은 페이지 다음 항목 시작 줄 직전). main.py 스텁의 `p.X LY` 배지 활용. N:1·1:N은 리포트로 표시.
- **목표 코드가 바뀐 항목**: 학습자 파일 백업(§1-2) 후 main.py·test_main.py·`.skeleton/`을 새 스텁으로 교체.
- 매핑 안 되는 옛 디렉터리(가짜 장 포함)는 `practice/.orphaned/`로 격리. 매핑표 리포트.

## 4. 구현 순서
0. §1-1 스냅샷 → §1-2 학습자 파일 백업·덮어쓰기 경로 제거 → 기준선 측정 스크립트(책별 중복률, md 도서 코드 블록의 IR 보존율(REPL 포함), 템플릿 건수)와 결과 저장.
1. 스키마: `code_origin`·원서 출력·상태 필드, `target_code` 선택화, `KNOWN_FIELDS`, 오버레이 로딩. 기존 IR·render·generator·test_scenarios 하위호환 확인.
2. doctree Stage 3(§3.1) + handcrafted 어댑터(파일명·출력 루트). §2 손상 사례를 픽스처로 한 단위 테스트. **전 권(큐레이션 제외)을 임시 IR 루트에 재생성**.
3. 생성기(§3.6) + 샌드박스 + 캐시 + 오버레이. 임시 IR로 개발·테스트. 템플릿 pass 제거, `context_exercises.py`는 `.legacy`로 비활성화, import·A-7 정리.
4. render(§3.5).
5. **파일럿**: 임시 IR에서 13권 × 20문단 ≈ 260개를 유형별 층화(도서 코드 / 코드 없음 / REPL / R / 페이지 경계 / 실습 없음 후보[휴리스틱]) 고정 시드 추출 → 임시 practice 루트에 생성·렌더 → 검수 리포트(원문 문단·출처·코드·상태 나란히). **사용자 승인 대기.**
6. 승인 후 전 권: 임시 루트에서 생성 완료 → "목표 코드가 바뀐 항목" 판정 → dry-run 매핑표 → 백업 → IR 교체 → 이동·격리 → 렌더.
7. 기준선 대비 비교 리포트.

## 5. 완료 기준
- 13권 템플릿 기반 target_code 0건(`binary_search_index`, `top_k_with_zip_unpack`, `bfs_shortest_hops`, `is_valid_brackets_and_rotate`, `detect_iqr_outliers_and_scale`, `retrieve_rag_context`, `forward_and_analytical_grad`, `Vector2D`, `deterministic_box`, 수식·표 템플릿 포함).
- md 도서 코드 블록(REPL 출력 포함)의 §3.2 기준 보존율 책별 보고. 가짜 장 디렉터리 0.
- 모든 항목이 검증 통과 또는 상태 표시. 책별 중복률을 기준선과 비교.
- 재실행 시 변경 없음(멱등). 큐레이션 2권 무변경. 학습자 파일 손실 0(백업·매핑 리포트).
- handcrafted·doctree 기존 pytest 전부 통과 + 새 단위 테스트(귀속, REPL 보존, 페이지 경계, 형식 정리, 가짜 장, 캐시 멱등, 백업·매핑; LLM은 모킹).
- 루트 `README.md`의 Part II(IR 스키마·README 구조), Part III(모듈 매핑), Part IV(CLI)를 갱신.

## 6. 추가 결정 사항 (사용자 확정)
- **문맥·재생성**: 문맥 토큰 상한 8k, 중복 재생성 1회(그래도 유사하면 표시).
- **requires** (파일럿 전 `uv sync`로 한 번 설치, 필요한 extras는 pyproject에 추가):
  - 표준 라이브러리만: `95가지-파이썬-알고리즘-인터뷰`, `쓰면서-익히는-알고리즘과-자료구조`, `flunt-python`, `초보자를-위한-파이썬-200제`
  - numpy + matplotlib: `Deep-Learning-from-scratch`, `Deep-Learning-from-Scratch-3`
  - `data` extras(numpy·pandas·scipy·scikit-learn·matplotlib, 도서에 쓰이면 statsmodels 추가): `파이썬-머신러닝-완벽가이드`, `통계와-머신러닝-파이썬-코드북`, `빅데이터분석기사-실기-파이썬`, `파이썬-한권으로-끝내기-ADP-빅분기-실기대비`, `ADP-필기-데이터-분석-전문가`, `Doing-Data-Science`
  - `data` + torch + transformers: `LLM을-활용한-실전-AI-애플리케이션-개발` (모델 다운로드 코드는 `실행 환경 필요`)
- **샌드박스**: macOS `sandbox-exec` 네트워크 거부 프로파일 + subprocess 타임아웃. 사용 불가 환경이면 `sitecustomize`로 socket 연결 차단으로 대체.
- **휴리스틱** (각각 단위 테스트로 고정, 파일럿 리포트에 오판정 사례 보고):
  - 출력 리터럴 블록: 표현식 하나뿐(리스트·숫자·문자열 리터럴)이고, 직전이 코드 블록이거나 "다음과 같다/결과" 류 문구 뒤.
  - 무거운 코드: `from_pretrained`, `load_dataset`, `.cuda()`/`device="cuda"`, `requests.`/`urllib` 다운로드, `!pip`, 외부 API 클라이언트·API 키 패턴.
  - 원문 핵심 용어: 문단의 백틱 식별자, 영문 단어, 장·소제목의 명사.
  - 영어 주석 책: 그 책 도서 코드 주석 중 영어 비율 50% 초과.
  - 실습 없음 후보(파일럿 층화용): 머리말·지은이·추천사 등 앞부분, 코드·식별자가 없는 짧은 문단. 최종 판정은 LLM `practice=false`.
- **예산**: 파일럿은 LLM 호출 1,000회 상한. 파일럿 실측(호출 수·토큰)으로 전 권 비용을 추정해 파일럿 승인 요청 시 함께 보고하고, 전 권 상한은 그때 사용자와 확정. 모델 기본값 `gemini-3.8-flash`(설정값).
- **audit pass**: 템플릿 pass(4·5·6~12·18·20)는 제거 확정. 나머지 pass는 계획 단계에서 pass별 기능·입출력·새 파이프라인과의 충돌(LLM이 만든 steps·pitfalls 덮어쓰기 등)을 표로 보고하고 사용자 결정을 받는다.
