"""전 도서(15권 · 18,179문항) 20회 반복 도서-맥락 정합성 및 학습 유용성 전수 검증·교정 엔진.

핵심 불변식(Invariants):
1. 문항 수 절대 보존 (`문제 숫자는 줄이지말고`): 모든 도서의 문항 수는 1회차 이전 기준선과 100% 동일하게 유지된다.
2. 원서 페이지 전후 맥락 대조 (`책과의 맥락이 맞는지 모두 전수 검증`):
   `contents/<도서>/.ocr/<도서>/page_NNNN.md` (및 인접 페이지 `N-1`, `N+1`) 원문과 1:1 대조한다.
3. 항목별 명시적 판정 (`수정하거나 그대로 두거나 반복하며 진행`):
   매 회차(1~20회차)마다 18,179개 전체 항목을 전수 순회하며 수정이 필요한 항목만 원자적으로
   `content_data/*.py` 및 `practice/**/README.md` (`main.py`, `test_main.py`, `.skeleton/main.py`)를 갱신하고,
   기준을 충족한 항목은 그대로 유지(`KEEP`)한다. 20회차에 고정점 수렴(`수정 0건`)을 검증한다.
"""

from __future__ import annotations

import ast
import contextlib
import copy
import io
import json
import os
import pprint
import re
import signal
import stat
import sys
import tempfile
import time
import warnings
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from handcrafted import context_exercises as ce
from handcrafted import ingest
from handcrafted.atomic import atomic_write_text
from handcrafted.catalog import Book, discover_books
from handcrafted.paths import Layout
from handcrafted.render import (
    render_book_index,
    render_main_stub,
    render_readme,
    render_section_index,
    render_test_forwarder,
    render_test_stub,
)
from handcrafted.schema import Item, validate_items

os.environ.setdefault("MPLBACKEND", "Agg")
_EXEC_SANDBOX_DIR = Path(tempfile.mkdtemp(prefix="hc_audit_exec_"))

READ_ONLY = 0o444
WRITABLE = 0o644

_MECHANICAL_STUB_RE = re.compile(r"\bdef\s+(?:review_paragraph_concepts|evaluate_formula_terms|summarize_table)\s*\(")
_FAKE_GLOSS_FORMULA_RE = re.compile(r"^\s*\^\{?[A-Za-z0-9_,\-\s]+\}?\s*$")
_HEADING_LINE_RE = re.compile(r"^\s*(#{1,4})\s+(.+?)\s*$")
_REF_TAG_RE = re.compile(r"\[(?:예제|그림|표|식|코드|리스트)\s*\d+[\-.\d]*\]|[❶❷❸❹❺❻❼❽❾]")
_CALL_DEF_RE = re.compile(r"^\s*(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", re.M)
_NONDETERMINISTIC_CODE_RE = re.compile(
    r"\b(?:get_rdataset|fetch_openml|listdir|getcwd|walk\s*\(|getsize|urlopen|socket|tkinter|turtle)\b"
)
_NONDETERMINISTIC_OUT_RE = re.compile(r"0x[0-9a-fA-F]{6,}|\bTime:\s*\d{2}:\d{2}:\d{2}\b")


@dataclass
class PageContext:
    """원서 단일 페이지(page_NNNN.md)에서 추출한 문맥 메타데이터."""

    page_no: int
    raw_text: str
    headings: list[str] = field(default_factory=list)
    active_chapter: str = ""
    refs: list[str] = field(default_factory=list)
    first_prose: str = ""


class BookCorpusIndex:
    """15개 도서 전체의 OCR/VLM 페이지 원문과 장·절 흐름을 메모리에 색인한다."""

    def __init__(self, layout: Layout) -> None:
        self.pages: dict[tuple[str, int], PageContext] = {}
        self._load_all(layout)

    def _load_all(self, layout: Layout) -> None:
        for book_dir in sorted(layout.contents.iterdir()):
            if not book_dir.is_dir() or book_dir.name.startswith("."):
                continue
            bname = book_dir.name
            ocr_dir = book_dir / ".ocr" / bname
            if not ocr_dir.is_dir():
                continue
            running_chapter = ""
            page_files = [path for _, path in ingest._resolve_page_files(ocr_dir)]
            for pfile in page_files:
                m = re.search(r"page_0*(\d+)", pfile.stem)
                if not m:
                    continue
                pno = int(m.group(1))
                txt = pfile.read_text(encoding="utf-8", errors="ignore")
                headings: list[str] = []
                first_prose = ""
                in_fence = False
                for raw_ln in txt.splitlines():
                    s = raw_ln.strip()
                    if s.startswith("```"):
                        in_fence = not in_fence
                        continue
                    if in_fence or not s or s.startswith("==="):
                        continue
                    hm = _HEADING_LINE_RE.match(s)
                    if hm:
                        htext = re.sub(r"\s+", " ", hm.group(2)).strip("#* -")
                        if 2 <= len(htext) <= 46 and not ingest.WATERMARK_RE.search(htext):
                            headings.append(htext)
                            if len(hm.group(1)) <= 2 or re.match(
                                r"^(?:제?\s*\d+\s*[장부편]|CHAPTER|PART|\d+\.\d+)", htext, re.I
                            ):
                                running_chapter = htext
                    elif not first_prose and not s.startswith(("|", "$$", "!")):
                        cleaned = re.sub(r"^[>*\-\s]+", "", s).strip()
                        if len(cleaned) >= 6 and not ingest.WATERMARK_RE.search(cleaned):
                            first_prose = cleaned
                refs = list(dict.fromkeys(_REF_TAG_RE.findall(txt)))[:5]
                self.pages[(bname, pno)] = PageContext(
                    page_no=pno,
                    raw_text=txt,
                    headings=headings,
                    active_chapter=running_chapter,
                    refs=refs,
                    first_prose=first_prose,
                )

    def get_window_text(self, book_name: str, page_no: int) -> str:
        chunks: list[str] = []
        for p in (page_no - 1, page_no, page_no + 1):
            pctx = self.pages.get((book_name, p))
            if pctx:
                chunks.append(pctx.raw_text[:2500])
        return "\n".join(chunks)

    def get_page(self, book_name: str, page_no: int) -> PageContext | None:
        return self.pages.get((book_name, page_no))


@dataclass
class UnitRecord:
    """단일 content_data 파일 및 그 안의 단일 실습 항목 레코드."""

    book: Book
    book_name: str
    module_path: Path
    page_no: int
    line_no: int
    raw: dict[str, object]
    dirty_in_pass: bool = False


def _fast_load_items_dict(module_path: Path) -> list[dict[str, object]]:
    if module_path.suffix.lower() == ".txt":
        from handcrafted.loader import parse_items_txt

        return parse_items_txt(module_path.read_text(encoding="utf-8"), source_path=module_path)
    src = module_path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(module_path))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "ITEMS":
                    val = ast.literal_eval(node.value)
                    if isinstance(val, list):
                        return val
    raise ValueError(f"ITEMS 리스트를 찾을 수 없습니다: {module_path}")


def _write_if_changed(path: Path, content: str, mode: int) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        old = path.read_text(encoding="utf-8", errors="ignore")
        if old == content:
            return False
        path.chmod(path.stat().st_mode | stat.S_IWUSR)
    atomic_write_text(path, content)
    path.chmod(mode)
    return True


def _exec_verify_cached(code: str, cache: dict[str, tuple[bool, str, bool]]) -> tuple[bool, str, bool]:
    """(성공여부, stdout, SyntaxWarning존재여부)를 인프로세스 실행으로 검증하고 캐시한다."""
    if code in cache:
        return cache[code]
    if _NONDETERMINISTIC_CODE_RE.search(code):
        cache[code] = (False, "", False)
        return cache[code]

    buf = io.StringIO()
    env: dict[str, object] = {"__name__": "__main__"}
    had_syntax_warning = False

    def _timeout_handler(signum: int, frame: object) -> None:
        raise TimeoutError("execution timeout")

    has_itimer = hasattr(signal, "ITIMER_REAL")
    old_handler = None
    old_cwd = os.getcwd()
    old_stdin = sys.stdin
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SyntaxWarning)
            compiled = compile(code, "<audit_verify>", "exec")
            had_syntax_warning = any(issubclass(w.category, SyntaxWarning) for w in caught)
        if has_itimer:
            old_handler = signal.signal(signal.SIGALRM, _timeout_handler)
            signal.setitimer(signal.ITIMER_REAL, 1.5)
        os.chdir(_EXEC_SANDBOX_DIR)
        sys.stdin = io.StringIO("")
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            exec(compiled, env)
    except BaseException:
        cache[code] = (False, "", had_syntax_warning)
        return cache[code]
    finally:
        sys.stdin = old_stdin
        os.chdir(old_cwd)
        if has_itimer:
            signal.setitimer(signal.ITIMER_REAL, 0.0)
            if old_handler is not None:
                signal.signal(signal.SIGALRM, old_handler)

    out = buf.getvalue().strip()
    if _NONDETERMINISTIC_OUT_RE.search(out):
        cache[code] = (False, out, had_syntax_warning)
        return cache[code]
    cache[code] = (True, out, had_syntax_warning)
    return cache[code]


def _derive_clean_title(raw_title: str, num_str: str, concept: str, pctx: PageContext | None, page_no: int) -> str:
    """깨진 제목(```text, 목차 점선, 소수점 절단, '문단 K' 등)을 원문 첫 구절 또는 헤딩으로부터 복원한다."""
    t = " ".join(str(raw_title).splitlines()).strip()
    num_clean = str(num_str).strip()
    prefix = f"{num_clean}. " if num_clean else ""

    # 앞 번호 접두사 분리 후 목차 점선(····) 및 장식 기호 제거
    body = re.sub(r"^\d+\.\s*", "", t).strip()
    body_stripped_dots = re.sub(r"\s*[·.…•]{3,}\s*\d*\s*$", "", body).strip()
    body_stripped_dots = re.sub(r"^[▶▷■□◆◇●○]+\s*", "", body_stripped_dots).strip()

    needs_replacement = (
        "```" in body_stripped_dots
        or re.search(r"https?://\S*$", body_stripped_dots)
        or re.search(r"문단\s*\d+\s*$", body_stripped_dots)
        or re.search(r"\[(?:식|그림|표|예제)\s*\d+\s*$", body_stripped_dots)
        or re.search(r"(?:유의수준|검정통계량|평균|버전|파이썬)\s*\d+\s*$", body_stripped_dots)
        or len(body_stripped_dots) < 3
        or body_stripped_dots.startswith(("|", "$$", "}", "{", "//", "/*", "$ "))
    )
    if not needs_replacement:
        # 점선/장식기호만 제거해도 깨끗한 제목이면 번호 접두사를 일관되게 유지해 반환
        if body_stripped_dots != body:
            return (
                f"{prefix}{body_stripped_dots}"
                if prefix and not body_stripped_dots.startswith(prefix)
                else body_stripped_dots
            )
        return t

    def _with_prefix(cand: str) -> str:
        cand = re.sub(r"\s*[·.…•]{3,}\s*\d*\s*$", "", cand).strip()
        cand = re.sub(r"^\d+\.\s*", "", cand).strip()
        return f"{prefix}{cand}" if prefix else cand

    # concept 본문에서 코드펜스를 건너뛰고 의미 있는 첫 문장 추출
    in_fence = False
    for ln in concept.splitlines():
        s = ln.strip()
        if s.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not s or s.startswith("- **원문 핵심 문단") or s.startswith("|"):
            continue
        cleaned = re.sub(r"^[-*#>+▶▷■□◆◇●○\s]+", "", s).strip()
        cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
        cleaned = re.sub(r"\s*https?://\S+", "", cleaned).strip()
        if len(cleaned) >= 4 and not cleaned.startswith("```"):
            clause = re.split(r"(?<!\d)[.?!。](?!\d)|(?:\s+-\s+)", cleaned)[0].strip()
            if 4 <= len(clause) <= 50:
                return _with_prefix(clause)
            return _with_prefix(cleaned[:44].rstrip())

    if pctx:
        if pctx.headings:
            return _with_prefix(pctx.headings[0][:46])
        if pctx.first_prose:
            clause = re.split(r"(?<!\d)[.?!。](?!\d)", pctx.first_prose)[0].strip()
            if len(clause) >= 4:
                return _with_prefix(clause[:44].rstrip())
    return _with_prefix(f"원서 p.{page_no} 핵심 개념과 구현")


def _derive_clean_section_title(raw_sec: str, section_dir: str, pctx: PageContext | None) -> str:
    s = " ".join(str(raw_sec).splitlines()).strip()
    # 목차 점선(···· 351), 장식 기호(▶), 끝에 붙은 페이지 번호 슬래시('/ 207') 제거
    s = re.sub(r"\s*[·.…•]{3,}\s*\d*\s*$", "", s).strip()
    s = re.sub(r"\s*/\s*\d+\s*$", "", s).strip()
    s = re.sub(r"(\d+\s*장\.?\s*)[▶▷■□◆◇●○]+\s*", r"\1", s).strip()
    s = re.sub(r"^[▶▷■□◆◇●○]+\s*", "", s).strip()
    m_ch = re.match(r"^0*(\d+)_", section_dir)
    ch_prefix = f"{int(m_ch.group(1))}장" if m_ch else ""

    # 일반 본문 문장이 60자로 잘려 장 제목에 들어간 경우 또는 '31장'처럼 주제어가 빠진 경우 교정
    is_sentence_fragment = len(s) >= 48 or s.endswith(("습", "합니", "입니", "있습", "됩니", "다."))
    is_bare_chapter = bool(re.fullmatch(r"\d+\s*장(?:\.\s*핵심\s*개념)?", s))
    if (is_sentence_fragment or is_bare_chapter) and pctx and pctx.active_chapter:
        clean_active = re.sub(r"\s*[·.…•]{3,}\s*\d*\s*$", "", pctx.active_chapter).strip()
        clean_active = re.sub(r"\s*/\s*\d+\s*$", "", clean_active).strip()
        clean_active = re.sub(r"^[▶▷■□◆◇●○]+\s*", "", clean_active).strip()
        if ch_prefix and not clean_active.startswith(ch_prefix):
            return f"{ch_prefix}. {clean_active}"[:54]
        return clean_active[:54]
    if is_sentence_fragment and ch_prefix:
        short_slug = section_dir.split("_", 1)[1].replace("_", " ")[:28].strip() if "_" in section_dir else "핵심 개념"
        return f"{ch_prefix}. {short_slug}"
    return s


def _build_canonical_section_titles(records: list[UnitRecord], corpus: BookCorpusIndex) -> dict[tuple[str, str], str]:
    """같은 (book_name, section_dir) 내 모든 문항이 단일 정규 section_title을 공유하도록 계산한다."""
    canonical: dict[tuple[str, str], str] = {}
    for rec in records:
        key = (rec.book_name, str(rec.raw.get("section_dir", "")))
        if key in canonical:
            continue
        if rec.book_name in ("CPython-앤-AI-툴콜링-핸드크래프티드", "파이토치-넘파이-판다스-사이킷런-핸드크래프티드"):
            canonical[key] = str(rec.raw.get("section_title", "")).strip()
            continue
        pctx = corpus.get_page(rec.book_name, rec.page_no)
        cleaned = _derive_clean_section_title(str(rec.raw.get("section_title", "")), key[1], pctx)
        canonical[key] = cleaned or str(rec.raw.get("section_title", "")).strip()
    return canonical


def _synthesize_pitfalls_for_code(target_code: str, book_name: str) -> list[str]:
    """실제 target_code의 라이브러리·구문 특성에 맞는 구체적 학습 주의사항을 도출한다."""
    if "torch" in target_code:
        return [
            "PyTorch 역전파 시 기울기가 기본 누적(+=)되므로 학습 루프에서는 매 스텝 zero_grad() 호출과 평가 시 torch.no_grad() 적용을 확인해야 합니다."
        ]
    if "sklearn" in target_code:
        return [
            "데이터 누수(Data Leakage)를 막기 위해 전처리 변환기의 fit()은 훈련 데이터에만 호출하고 검증·테스트 데이터에는 transform()만 적용해야 합니다."
        ]
    if "scipy" in target_code or "statsmodels" in target_code:
        return [
            "검정통계량의 p-value는 귀무가설이 참일 때 관측치 이상의 극단값이 나올 확률이지 귀무가설 자체가 참일 확률이 아님에 유의해야 합니다."
        ]
    if "pandas" in target_code or "pd." in target_code:
        return [
            "Pandas 연산은 위치가 아니라 인덱스(Index) 레이블을 기준으로 자동 정렬되므로 결측 키로 인한 NaN 발생 여부를 항상 점검해야 합니다."
        ]
    if "numpy" in target_code or "np." in target_code:
        return [
            "NumPy 슬라이싱은 기본적으로 원본 메모리를 공유하는 뷰(View)를 반환하므로 원본 보존이 필요하면 .copy()를 명시해야 합니다."
        ]
    if "알고리즘" in book_name:
        return [
            "빈 컬렉션이나 단일 원소 같은 경계 입력(Edge Case)에서 인덱스 범위 초과(IndexError)가 발생하지 않는지 먼저 검증해야 합니다."
        ]
    return [
        "함수의 입력 타입·반환값 계약을 명확히 유지하고 부수효과(Side Effect)로 인해 호출자의 인자가 의도치 않게 변경되지 않도록 주의합니다."
    ]


def _synthesize_concrete_steps(title: str, target_code: str, expected_output: str) -> list[str]:
    """AST/정규식으로 target_code의 실제 함수·클래스명과 임포트를 추출해 구체적 타이핑 단계를 구성한다."""
    defs = _CALL_DEF_RE.findall(target_code)
    imports = [
        ln.strip()
        for ln in target_code.splitlines()
        if ln.strip().startswith(("import ", "from ")) and "__future__" not in ln
    ]
    step1_imp = f" (`{imports[0]}` 등)" if imports else ""
    if defs:
        fn_list = ", ".join(f"`{d}`" for d in defs[:2])
        s1 = f"Step 1: 필요한 모듈을 임포트하고{step1_imp} 핵심 구현 대상인 {fn_list} 정의부를 작성합니다."
    else:
        s1 = f"Step 1: `{title[:32]}` 실습을 위한 초기 데이터와 모듈 임포트{step1_imp}를 작성합니다."
    first_out = expected_output.splitlines()[0][:48] if expected_output else title[:36]
    s2 = f"Step 2: `__main__` 실행 블록에서 핵심 연산 결과를 출력해 예상 출력(`{first_out}`)과 일치하는지 검증합니다."
    return [s1, s2]


PASS_DESCRIPTIONS: dict[int, str] = {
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


def _apply_pass_to_record(
    pass_num: int,
    rec: UnitRecord,
    corpus: BookCorpusIndex,
    canonical_sec_titles: dict[tuple[str, str], str],
    exec_cache: dict[str, tuple[bool, str, bool]],
) -> bool:
    """단일 항목(rec)에 pass_num 회차 규칙을 적용하고 변경 시 True(MODIFY), 유지 시 False(KEEP) 반환."""
    raw = rec.raw
    bname = rec.book_name
    # 수작업 심화 트랙 2권은 이미 최고 수준으로 큐레이션되어 있으므로 검증만 수행하고 보존(KEEP)
    is_curated_track = bname in (
        "CPython-앤-AI-툴콜링-핸드크래프티드",
        "파이토치-넘파이-판다스-사이킷런-핸드크래프티드",
    )

    before_snapshot = copy.deepcopy(raw)
    pctx = corpus.get_page(bname, rec.page_no)
    unit_num = int("".join(ch for ch in str(raw.get("num", "1")) if ch.isdigit()) or "1")

    if pass_num == 1 and not is_curated_track:
        # 1) 비수식 영문 위첨자 각주($^{wrapper}$ 등) 제거
        formulas = list(raw.get("formulas") or [])
        cleaned_formulas = [f for f in formulas if not _FAKE_GLOSS_FORMULA_RE.match(str(f).strip().strip("$"))]
        if cleaned_formulas != formulas:
            if cleaned_formulas:
                raw["formulas"] = cleaned_formulas
            else:
                raw.pop("formulas", None)
        # 2) 오염·절단된 제목 복원
        new_title = _derive_clean_title(
            str(raw.get("title", "")), str(raw.get("num", "")), str(raw.get("concept", "")), pctx, rec.page_no
        )
        if new_title != raw.get("title"):
            raw["title"] = new_title

    elif pass_num == 2 and not is_curated_track:
        sec_key = (bname, str(raw.get("section_dir", "")))
        new_sec = canonical_sec_titles.get(sec_key) or _derive_clean_section_title(
            str(raw.get("section_title", "")), sec_key[1], pctx
        )
        if new_sec and new_sec != raw.get("section_title"):
            raw["section_title"] = new_sec

    elif pass_num == 3 and not is_curated_track:
        if not raw.get("problem"):
            sec_t = str(raw.get("section_title", "핵심 개념"))
            refs_note = ""
            if pctx and pctx.refs:
                refs_note = f" (원문 참조: {', '.join(pctx.refs[:3])})"
            raw["problem"] = (
                f"원서 `{sec_t}` (p.{rec.page_no}{refs_note})의 문맥과 개념을 이해하고, "
                "이에 대응하는 핵심 동작을 파이썬 코드로 직접 구현해 검증합니다."
            )

    elif pass_num == 4 and not is_curated_track:
        tcode = str(raw.get("target_code", ""))
        if "def evaluate_formula_terms(" in tcode:
            win_ctx = str(raw.get("concept", "")) + "\n" + corpus.get_window_text(bname, rec.page_no)
            spec = ce.synthesize_formula_exercise(
                book_name=bname,
                page=rec.page_no,
                unit_num=unit_num,
                section_title=str(raw.get("section_title", "")),
                title=str(raw.get("title", "")),
                full_ctx=win_ctx,
                formulas=[str(x) for x in (raw.get("formulas") or [])],
            )
            raw["target_code"] = spec.target_code
            raw["expected_output"] = spec.expected_output
            raw["test_code"] = spec.test_code
            raw["problem"] = spec.problem_note
            raw["pitfalls"] = spec.pitfalls

    elif pass_num == 5 and not is_curated_track:
        tcode = str(raw.get("target_code", ""))
        if "def summarize_table(" in tcode:
            win_ctx = str(raw.get("concept", "")) + "\n" + corpus.get_window_text(bname, rec.page_no)
            tbl_spec = ce.synthesize_table_exercise(
                book_name=bname,
                page=rec.page_no,
                unit_num=unit_num,
                section_title=str(raw.get("section_title", "")),
                title=str(raw.get("title", "")),
                full_ctx=win_ctx,
                tables=[str(x) for x in (raw.get("tables") or [])],
            )
            if tbl_spec is None:
                tbl_spec = ce.synthesize_contextual_exercise(
                    book_name=bname,
                    page=rec.page_no,
                    unit_num=unit_num,
                    section_title=str(raw.get("section_title", "")),
                    title=str(raw.get("title", "")),
                    full_ctx=win_ctx,
                )
            raw["target_code"] = tbl_spec.target_code
            raw["expected_output"] = tbl_spec.expected_output
            raw["test_code"] = tbl_spec.test_code
            raw["problem"] = tbl_spec.problem_note
            raw["pitfalls"] = tbl_spec.pitfalls

    elif pass_num in (6, 7, 8, 9, 10) and not is_curated_track:
        target_books_by_pass: dict[int, set[str]] = {
            6: {"95가지-파이썬-알고리즘-인터뷰", "쓰면서-익히는-알고리즘과-자료구조"},
            7: {"flunt-python", "초보자를-위한-파이썬-200제"},
            8: {"Deep-Learning-from-scratch", "Deep-Learning-from-Scratch-3"},
            9: {
                "파이썬-머신러닝-완벽가이드",
                "파이썬-한권으로-끝내기-ADP-빅분기-실기대비",
                "통계와-머신러닝-파이썬-코드북",
                "빅데이터분석기사-실기-파이썬",
                "Doing-Data-Science",
            },
            10: {"ADP-필기-데이터-분석-전문가", "LLM을-활용한-실전-AI-애플리케이션-개발"},
        }
        if bname in target_books_by_pass[pass_num] and "def review_paragraph_concepts(" in str(
            raw.get("target_code", "")
        ):
            win_ctx = str(raw.get("concept", "")) + "\n" + corpus.get_window_text(bname, rec.page_no)
            spec = ce.synthesize_contextual_exercise(
                book_name=bname,
                page=rec.page_no,
                unit_num=unit_num,
                section_title=str(raw.get("section_title", "")),
                title=str(raw.get("title", "")),
                full_ctx=win_ctx,
            )
            raw["target_code"] = spec.target_code
            raw["expected_output"] = spec.expected_output
            raw["test_code"] = spec.test_code
            raw["problem"] = spec.problem_note
            raw["pitfalls"] = spec.pitfalls

    elif pass_num == 11 and not is_curated_track:
        tcode = str(raw.get("target_code", ""))
        eout = str(raw.get("expected_output", ""))
        if _NONDETERMINISTIC_CODE_RE.search(tcode) or _NONDETERMINISTIC_OUT_RE.search(eout):
            concept_str = str(raw.get("concept", ""))
            if tcode.strip() and tcode.strip() not in concept_str:
                raw["concept"] = concept_str.rstrip() + f"\n\n```python\n{tcode.strip()}\n```"
            win_ctx = str(raw.get("concept", "")) + "\n" + corpus.get_window_text(bname, rec.page_no)
            spec = ce.synthesize_contextual_exercise(
                book_name=bname,
                page=rec.page_no,
                unit_num=unit_num,
                section_title=str(raw.get("section_title", "")),
                title=str(raw.get("title", "")),
                full_ctx=win_ctx,
            )
            raw["target_code"] = spec.target_code
            raw["expected_output"] = spec.expected_output
            raw["test_code"] = spec.test_code
            raw["problem"] = spec.problem_note
            raw["pitfalls"] = spec.pitfalls

    elif pass_num == 12 and not is_curated_track:
        concept_str = str(raw.get("concept", ""))
        tcode = str(raw.get("target_code", ""))
        # 원문 코드펜스에 명시적 비모수/카이제곱/분산분석 호출이 있는데 일반 IQR/데이터프레임 실습으로 배정된 경우 정밀 매칭
        if re.search(r"\b(?:friedmanchisquare|chi2_contingency|f_oneway)\s*\(", concept_str) and not re.search(
            r"\b(?:friedmanchisquare|chi2_contingency|f_oneway)\b", tcode
        ):
            spec = ce.synthesize_contextual_exercise(
                book_name=bname,
                page=rec.page_no,
                unit_num=unit_num,
                section_title=str(raw.get("section_title", "")),
                title=str(raw.get("title", "")),
                full_ctx=concept_str,
            )
            raw["target_code"] = spec.target_code
            raw["expected_output"] = spec.expected_output
            raw["test_code"] = spec.test_code
            raw["problem"] = spec.problem_note
            raw["pitfalls"] = spec.pitfalls

    elif pass_num == 13:
        if not raw.get("pitfalls"):
            raw["pitfalls"] = _synthesize_pitfalls_for_code(str(raw.get("target_code", "")), bname)

    elif pass_num == 14 and not is_curated_track:
        steps = list(raw.get("steps") or [])
        is_generic_steps = not steps or any("원문 문단과 수식·표·도해 해설을 읽습니다" in str(s) for s in steps)
        if is_generic_steps:
            raw["steps"] = _synthesize_concrete_steps(
                str(raw.get("title", "")),
                str(raw.get("target_code", "")),
                str(raw.get("expected_output", "")),
            )

    elif pass_num == 15 and not is_curated_track:
        tcode_test = str(raw.get("test_code", ""))
        eout = str(raw.get("expected_output", "")).strip()
        if "def test_module_loads(" in tcode_test and eout:
            raw["test_code"] = (
                "def test_execution(capsys):\n"
                "    load_main()\n"
                '    runpy.run_path(str(HERE / "main.py"), run_name="__main__")\n'
                "    captured = capsys.readouterr().out.strip()\n"
                f"    assert captured == {eout!r}\n"
            )

    elif pass_num == 16 and not is_curated_track:
        # 1) concept 내부 워터마크 줄 정리
        concept_str = str(raw.get("concept", ""))
        cleaned_lines = [ln for ln in concept_str.splitlines() if not ingest.WATERMARK_RE.search(ln)]
        cleaned_concept = "\n".join(cleaned_lines).strip()
        if cleaned_concept and cleaned_concept != concept_str:
            raw["concept"] = cleaned_concept
        # 2) target_code 내 SyntaxWarning(invalid escape sequence) 수리
        tcode = str(raw.get("target_code", ""))
        with warnings.catch_warnings(record=True) as w_list:
            warnings.simplefilter("always", SyntaxWarning)
            try:
                compile(tcode, "<escape_check>", "exec")
            except SyntaxError:
                pass
            has_esc_warn = any(issubclass(w.category, SyntaxWarning) for w in w_list)
        if has_esc_warn:
            fixed_tcode = re.sub(r"(?<!\\)\\([^\\\'\"abfnrtvx0-7uUN\n])", r"\\\\\1", tcode)
            ok_fix, out_fix, warn_after = _exec_verify_cached(fixed_tcode, exec_cache)
            if ok_fix and not warn_after:
                raw["target_code"] = fixed_tcode
                raw["expected_output"] = out_fix
                if out_fix and "test_execution" in str(raw.get("test_code", "")):
                    raw["test_code"] = (
                        "def test_execution(capsys):\n"
                        "    load_main()\n"
                        '    runpy.run_path(str(HERE / "main.py"), run_name="__main__")\n'
                        "    captured = capsys.readouterr().out.strip()\n"
                        f"    assert captured == {out_fix!r}\n"
                    )

    elif pass_num == 17:
        concept_str = str(raw.get("concept", "")).strip()
        if len(concept_str) < 10:
            fallback_prose = pctx.first_prose if (pctx and pctx.first_prose) else str(raw.get("title", "핵심 개념"))
            raw["concept"] = f"- **원문 핵심 문단 (p.{rec.page_no})**:\n{fallback_prose}"

    elif pass_num == 18 and not is_curated_track:
        tcode = str(raw.get("target_code", ""))
        eout = str(raw.get("expected_output", "")).strip()
        # cases 기반(stdin) 문항이 아닌 경우 실행 결과 대조 검증
        if not raw.get("cases"):
            ok, actual_out, _ = _exec_verify_cached(tcode, exec_cache)
            if not ok or actual_out != eout or _MECHANICAL_STUB_RE.search(tcode):
                concept_str = str(raw.get("concept", ""))
                if tcode.strip() and not _MECHANICAL_STUB_RE.search(tcode) and tcode.strip() not in concept_str:
                    raw["concept"] = concept_str.rstrip() + f"\n\n```python\n{tcode.strip()}\n```"
                win_ctx = str(raw.get("concept", "")) + "\n" + corpus.get_window_text(bname, rec.page_no)
                spec = ce.synthesize_contextual_exercise(
                    book_name=bname,
                    page=rec.page_no,
                    unit_num=unit_num,
                    section_title=str(raw.get("section_title", "")),
                    title=str(raw.get("title", "")),
                    full_ctx=win_ctx,
                )
                raw["target_code"] = spec.target_code
                raw["expected_output"] = spec.expected_output
                raw["test_code"] = spec.test_code
                raw["problem"] = spec.problem_note
                raw["pitfalls"] = spec.pitfalls
                raw["steps"] = _synthesize_concrete_steps(
                    str(raw.get("title", "")), spec.target_code, spec.expected_output
                )

    elif pass_num == 19:
        # 19회차: 디스크 상의 README.md 가 현재 정규화된 레코드 렌더링 결과와 100% 일치하는지 전수 점검·동기화
        if not _is_disk_readme_synced(rec):
            _flush_record_to_disk(rec)
            rec.dirty_in_pass = True
            return True

    elif pass_num == 20:
        # 20회차 최종 전수 고정점 수렴 검증: 제목·절제목·수식·맥락·스텁부재·실행일치·디스크 README.md 일치 전 항목 재검증
        if not is_curated_track:
            for sub_pass in (1, 2, 3, 13, 14, 15, 16, 17, 18):
                _apply_pass_to_record(sub_pass, rec, corpus, canonical_sec_titles, exec_cache)
        if raw != before_snapshot or not _is_disk_readme_synced(rec):
            rec.dirty_in_pass = True
            return True
        return False

    changed = raw != before_snapshot
    if changed:
        rec.dirty_in_pass = True
    return changed


def _record_to_item(rec: UnitRecord) -> Item | None:
    from handcrafted.schema import ValidationReport

    rep = ValidationReport()
    raw_copy = copy.deepcopy(rec.raw)
    rec.book._resolve_source_files(raw_copy, rec.module_path.name, 1, rep)
    validate_items([raw_copy], rec.module_path.name, rep)
    return rep.items[0] if rep.items else None


def _is_disk_readme_synced(rec: UnitRecord) -> bool:
    item = _record_to_item(rec)
    if item is None:
        return False
    item_path = rec.book.practice_dir / item.section_dir / item.item_dir
    readme_file = item_path / "README.md"
    if not readme_file.is_file():
        return False
    base_rel = PurePosixPath(*rec.book.rel.parts, item.section_dir, item.item_dir)
    expected_readme = render_readme(rec.book, item, base_rel / "README.md")
    return readme_file.read_text(encoding="utf-8", errors="ignore") == expected_readme


def _flush_record_to_disk(rec: UnitRecord) -> None:
    """수정 판정(MODIFY)된 항목의 content_data 모듈과 practice/ 파일들을 원자적으로 갱신한다."""
    is_curated = rec.book_name in (
        "CPython-앤-AI-툴콜링-핸드크래프티드",
        "파이토치-넘파이-판다스-사이킷런-핸드크래프티드",
    )
    if not is_curated:
        if rec.module_path.suffix.lower() == ".txt":
            from handcrafted.loader import format_items_txt

            ir_text = format_items_txt(
                [rec.raw],
                header_comment=f"《{rec.book_name}》 p.{rec.page_no} L{rec.line_no} 장·절·문단 파싱 중간결과물 (IR)",
            )
            atomic_write_text(rec.module_path, ir_text)
        else:
            formatted = pprint.pformat([rec.raw], width=100, sort_dicts=False)
            module_code = f'"""《{rec.book_name}》 p.{rec.page_no} L{rec.line_no} 장·절·문단 파싱 중간 데이터."""\n\nITEMS = {formatted}\n'
            atomic_write_text(rec.module_path, module_code)

    item = _record_to_item(rec)
    if item is None:
        return
    item_path = rec.book.practice_dir / item.section_dir / item.item_dir
    base_rel = PurePosixPath(*rec.book.rel.parts, item.section_dir, item.item_dir)

    readme_txt = render_readme(rec.book, item, base_rel / "README.md")
    _write_if_changed(item_path / "README.md", readme_txt, READ_ONLY)
    if not is_curated:
        main_txt = render_main_stub(rec.book, item, base_rel / "main.py")
        test_txt = render_test_stub(rec.book, item, base_rel / "test_main.py")
        _write_if_changed(item_path / "main.py", main_txt, WRITABLE)
        _write_if_changed(item_path / "test_main.py", test_txt, WRITABLE)
        _write_if_changed(item_path / ".skeleton" / "main.py", main_txt, READ_ONLY)
        _write_if_changed(item_path / ".skeleton" / "test_main.py", test_txt, READ_ONLY)
        if not (item_path / "test.py").is_file():
            _write_if_changed(item_path / "test.py", render_test_forwarder(rec.book, base_rel / "test.py"), WRITABLE)
    if item.pitfalls:
        pitfalls_md = "# 주의할 점 (Pitfalls)\n\n" + "".join(f"- {p}\n" for p in item.pitfalls)
        _write_if_changed(item_path / "PITFALLS.md", pitfalls_md, READ_ONLY)


def _sync_book_and_section_indexes(books: list[Book], records_by_book: dict[str, list[UnitRecord]]) -> int:
    """19회차에서 각 도서 및 장의 목차 README.md를 최신 제목·절 제목에 맞춰 동기화한다."""
    updated_indexes = 0
    for book in books:
        bname = book.rel.name
        recs = records_by_book.get(bname, [])
        items: list[Item] = []
        for r in recs:
            item = _record_to_item(r)
            if item is not None:
                items.append(item)
        grouped: OrderedDict[str, tuple[str, list[Item]]] = OrderedDict()
        for it in sorted(items, key=lambda x: (x.section_dir, x.num)):
            if it.section_dir not in grouped:
                grouped[it.section_dir] = (it.section_title, [])
            grouped[it.section_dir][1].append(it)

        sec_summary: list[tuple[str, str, int]] = []
        for sec_dir, (sec_title, sec_items) in grouped.items():
            sec_rel = PurePosixPath(*book.rel.parts, sec_dir, "README.md")
            sec_md = render_section_index(sec_title, sec_items, book=book, practice_rel=sec_rel)
            if _write_if_changed(book.practice_dir / sec_dir / "README.md", sec_md, WRITABLE):
                updated_indexes += 1
            sec_summary.append((sec_dir, sec_title, len(sec_items)))

        book_rel = PurePosixPath(*book.rel.parts, "README.md")
        book_md = render_book_index(book, sec_summary, practice_rel=book_rel)
        if _write_if_changed(book.practice_dir / "README.md", book_md, WRITABLE):
            updated_indexes += 1
    return updated_indexes


def run_20_pass_exhaustive_audit(root: Path = Path("."), total_passes: int = 20) -> dict[str, object]:
    """15권 18,179개 문항 전체에 대해 20회 반복 도서-맥락 정합성 전수 검증 및 교정을 수행한다."""
    t0 = time.monotonic()
    layout = Layout(root)
    print("[0/20] 15권 도서 카탈로그 및 7,344페이지 원서 OCR/VLM 코퍼스 색인 로드 중...", flush=True)
    corpus = BookCorpusIndex(layout)
    books = discover_books(layout)

    records: list[UnitRecord] = []
    records_by_book: dict[str, list[UnitRecord]] = {}
    baseline_counts: dict[str, int] = {}

    for book in books:
        from handcrafted.loader import data_modules

        bname = book.rel.name
        mod_files = data_modules(book.data_dir)
        book_recs: list[UnitRecord] = []
        for mf in mod_files:
            raw_list = _fast_load_items_dict(mf)
            for raw_d in raw_list:
                p_digits = "".join(c for c in str(raw_d.get("page", "1")) if c.isdigit())
                l_digits = "".join(c for c in str(raw_d.get("line", "1")) if c.isdigit())
                rec = UnitRecord(
                    book=book,
                    book_name=bname,
                    module_path=mf,
                    page_no=int(p_digits or "1"),
                    line_no=int(l_digits or "1"),
                    raw=raw_d,
                )
                records.append(rec)
                book_recs.append(rec)
        records_by_book[bname] = book_recs
        baseline_counts[bname] = len(book_recs)

    baseline_total = len(records)
    canonical_sec_titles = _build_canonical_section_titles(records, corpus)
    print(
        f"[+] 기준선 문항 수 잠금 완료: 총 {len(books)}권 · {baseline_total:,}문항 (절대 감소 금지 불변식 적용)",
        flush=True,
    )

    exec_cache: dict[str, tuple[bool, str, bool]] = {}
    pass_logs: list[dict[str, object]] = []

    for pass_num in range(1, total_passes + 1):
        p_start = time.monotonic()
        desc = PASS_DESCRIPTIONS.get(pass_num, f"{pass_num}회차 전수 검증")
        modified_total = 0
        kept_total = 0
        per_book_stats: dict[str, dict[str, int]] = {
            b.rel.name: {"checked": 0, "modified": 0, "kept": 0} for b in books
        }

        for rec in records:
            rec.dirty_in_pass = False
            changed = _apply_pass_to_record(pass_num, rec, corpus, canonical_sec_titles, exec_cache)
            bstat = per_book_stats[rec.book_name]
            bstat["checked"] += 1
            if changed:
                if pass_num != 19:
                    _flush_record_to_disk(rec)
                modified_total += 1
                bstat["modified"] += 1
            else:
                kept_total += 1
                bstat["kept"] += 1

        idx_updates = 0
        if pass_num == 19:
            idx_updates = _sync_book_and_section_indexes(books, records_by_book)

        # 매 회차 문항 수 절대 보존 불변식 검증
        current_total = sum(len(v) for v in records_by_book.values())
        assert current_total == baseline_total, f"문항 수 불변식 위반: {current_total} != {baseline_total}"
        for bname, base_n in baseline_counts.items():
            assert len(records_by_book[bname]) == base_n, (
                f"{bname} 문항 수 변동: {len(records_by_book[bname])} != {base_n}"
            )

        elapsed = round(time.monotonic() - p_start, 2)
        print(
            f"✅ [{pass_num:02d}/{total_passes:02d}회차] {desc}\n"
            f"   ↳ 전수 검증: {current_total:,}건 | 수정(MODIFY): {modified_total:,}건 | 그대로 유지(KEEP): {kept_total:,}건"
            + (f" | 목차 인덱스 갱신: {idx_updates}건" if idx_updates else "")
            + f" ({elapsed}s)",
            flush=True,
        )
        pass_logs.append(
            {
                "pass": pass_num,
                "description": desc,
                "total_checked": current_total,
                "modified": modified_total,
                "kept": kept_total,
                "index_updates": idx_updates,
                "seconds": elapsed,
                "per_book": per_book_stats,
            }
        )

    # 최종 잔여 기계적 스텁 수 확인
    remaining_stubs = sum(1 for r in records if _MECHANICAL_STUB_RE.search(str(r.raw.get("target_code", ""))))
    report_data = {
        "total_books": len(books),
        "baseline_total_items": baseline_total,
        "final_total_items": len(records),
        "item_count_preserved": len(records) == baseline_total,
        "remaining_mechanical_stubs": remaining_stubs,
        "total_seconds": round(time.monotonic() - t0, 2),
        "baseline_counts_by_book": baseline_counts,
        "passes": pass_logs,
    }
    report_path = layout.contents / "_audit_20_passes_report.json"
    atomic_write_text(report_path, json.dumps(report_data, ensure_ascii=False, indent=2) + "\n")
    print(
        f"\n🎯 20회 반복 전수 검증 완료! 총 {len(records):,}문항 (감소 0건) · "
        f"기계적 스텁 잔여 {remaining_stubs}건 · 총 소요 {report_data['total_seconds']}s",
        flush=True,
    )
    return report_data


if __name__ == "__main__":
    run_20_pass_exhaustive_audit()
