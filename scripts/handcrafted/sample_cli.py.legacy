"""무작위 표본 기반 OCR/VLM 인식률 검증 CLI (`hc sample` / `scripts/sample.py`).

절차 (자세한 방법론: README.md)
    ./scripts/sample.py size                         # 1. 표본 크기 계산 (α=0.0005)
    ./scripts/sample.py copyrisk draw --n 20         # 2. 0라운드(20쪽) 층화 비례 배분 추출
    ./scripts/sample.py copyrisk prepare             # 3. 0라운드 OCR 힌트 + 합성/실제 오류 추출
    ./scripts/sample.py copyrisk run --method both   # 4. 0라운드 VLM단독 vs 방식 A vs 방식 B 실행
    ./scripts/sample.py copyrisk score               # 5. 0라운드 베낌 위험(합성+실제) + 9대 무인 자동 판정
    ./scripts/sample.py round plan                   # 6. 본 실험 1~30라운드(최대 1,500쪽, p0=0.98) 경계표
    ./scripts/sample.py round draw --round 1         # 7. 라운드별 50쪽 층화 비복원 추출
    ./scripts/sample.py round prepare --round 1      # 8. 라운드별 OCR + 내장 텍스트 레이어 준비
    ./scripts/sample.py round run --round 1          # 9. 라운드별 VLM 실행
    ./scripts/sample.py round eval                   # 10. 9대 무인 판정 규칙 + 순차 중단 판정
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from handcrafted import sampling, stats
from handcrafted.atomic import (
    EXIT_INTERRUPTED,
    EXIT_PRECONDITION,
    EXIT_TRANSIENT,
    cleanup_stale_temps,
)
from handcrafted.evaluate import evaluate, page_status
from handcrafted.exp_round0 import cmd_copyrisk
from handcrafted.exp_rounds import cmd_round, cmd_run_all
from handcrafted.ingest import clean_ocr_text, ocr_binary
from handcrafted.paths import Layout
from handcrafted.vlm import DEFAULT_VLLM_URL, Vlm, VlmError, VlmPreconditionError, VlmTransientError

# ---------------------------------------------------------------------------
# 기초 표본 설계·추출·감사 명령어 (size / draw / audit)
# ---------------------------------------------------------------------------


def _plan_from_args(population: int, args: argparse.Namespace) -> stats.SizePlan:
    return stats.plan(
        population,
        alpha=args.alpha,
        margin=args.margin,
        p_max=args.pmax,
        p0=args.p0,
        p1=args.p1,
        p10=args.p10,
        p01=args.p01,
        power=args.power,
        element_classes=args.classes,
        element_pmax=args.element_pmax,
    )


def cmd_size(layout: Layout, args: argparse.Namespace) -> int:
    """5대 통계 목적별 필요 표본 크기 및 도서별 해밀턴 비례 배분표를 출력한다."""
    books = sampling.build_frame(layout, with_hash=False)
    total_pages = sum(book.pages for book in books)
    size_plan = _plan_from_args(total_pages, args)
    z_two_sided = stats.z(1 - args.alpha / 2)
    z_one_sided = stats.z(1 - args.alpha)
    z_power = stats.z(args.power)
    print(f"모집단 N = {total_pages} 페이지 ({len(books)}권)   α = {args.alpha}   검정력 1-β = {args.power}")
    print(f"z(1-α/2) = {z_two_sided:.4f}   z(1-α) = {z_one_sided:.4f}   z(1-β) = {z_power:.4f}\n")
    rows = [
        (
            "A. 무결점 실증",
            f"n = ⌈ln α / ln(1-p_max)⌉, p_max={args.pmax}",
            size_plan.zero_failure_n,
            f"n장 모두 합격 시 '실패율 < {args.pmax:.0%}' (p ≤ α)",
        ),
        (
            "B. McNemar 대응비교",
            f"p10={args.p10}, p01={args.p01}",
            size_plan.mcnemar_n,
            "VLM 이 Vision OCR 보다 우수함 (같은 페이지 비교)",
        ),
        (
            "C. 정확 이항검정",
            f"H0 p≤{args.p0} vs H1 p={args.p1}",
            size_plan.exact_n,
            f"합격 {size_plan.exact_k}/{size_plan.exact_n} 이상이면 '합격률 > {args.p0:.0%}'",
        ),
        (
            "D. 정밀 추정",
            f"±{args.margin:.0%}, p=0.5, 유한모집단 보정",
            size_plan.estimate_n,
            f"합격률을 ±{args.margin:.0%} 이내로 추정 (99.95% CI)",
        ),
        (
            "E. 요소별 무결점",
            f"p_max={args.element_pmax}, α/{args.classes} (Bonferroni)",
            size_plan.element_n,
            "요소(그림·표·차트·그래프…)마다 필요한 페이지 수",
        ),
    ]
    print("| 목적 | 조건 | n | 해석 |")
    print("|---|---|---:|---|")
    for purpose, condition, sample_n, interpretation in rows:
        print(f"| {purpose} | {condition} | {sample_n} | {interpretation} |")
    print(
        f"\n→ 가설검정 기준 권장 n = max(A,B,C) = {size_plan.hypothesis_n} 페이지  (정밀 추정까지 원하면 {size_plan.estimate_n})"
    )
    allocation = sampling.allocate(books, size_plan.hypothesis_n)
    print(f"\n도서별 비례 배분 (n={size_plan.hypothesis_n}):")
    for book in books:
        print(f"  {book.name:<45} {book.pages:>5}p → {allocation[book.name]:>3}")
    return 0


def cmd_draw(layout: Layout, args: argparse.Namespace) -> int:
    """1단계 층화 무작위 표본 추출을 수행한다."""
    books = sampling.build_frame(layout, with_hash=False)
    size_plan = _plan_from_args(sum(book.pages for book in books), args)
    sample_n = args.n or (size_plan.estimate_n if args.tier == "estimate" else size_plan.hypothesis_n)
    print(f"[*] 층화 무작위 추출: n={sample_n} (tier={args.tier if not args.n else 'manual'})")
    manifest = sampling.draw(
        layout,
        sample_n,
        seed=args.seed,
        ink_min=args.ink_min,
        scale=args.scale,
        size_plan={**size_plan.__dict__, "hypothesis_n": size_plan.hypothesis_n},
        force=args.force,
    )
    print(f"[+] seed={manifest['seed']}  추출 {len(manifest['pages'])}p · 부적격 대체 {len(manifest['replaced'])}건")
    print(f"[+] {layout.rel(sampling.manifest_path(layout))}")
    return 0


def cmd_audit(layout: Layout, args: argparse.Namespace) -> int:
    """무작위성 감사: (1) 시드 재현 (2) 배분 비례성 (3) 쪽 위치 균일성(KS) (4) PDF 무결성."""
    manifest = sampling.load_manifest(layout)
    seed = manifest["seed"]
    books = {
        book_entry["name"]: sampling.Book(**{key: book_entry[key] for key in ("name", "pdf", "pages", "sha256")})
        for book_entry in manifest["books"]
    }
    pages = [sample_page for sample_page in sampling.manifest_pages(manifest) if sample_page.phase == 1]
    replaced = {(replaced_entry["book"], replaced_entry["page"]) for replaced_entry in manifest["replaced"]}
    reproducible = True

    for name, book in books.items():
        permutation = sampling.stratum_permutation(seed, book)
        book_page_count = sum(1 for sample_page in pages if sample_page.book == name)
        expected = [page_num for page_num in permutation if (name, page_num) not in replaced][:book_page_count]
        actual = [
            sample_page.page
            for sample_page in sorted(
                (sample_page for sample_page in pages if sample_page.book == name),
                key=lambda sample_page: sample_page.rank,
            )
        ]
        if expected != actual:
            reproducible = False
            print(f"  ❌ 재현 불일치: {name}")
    print(f"1. 시드 재현성: {'✅ 모든 도서 일치' if reproducible else '❌ 불일치'} (seed={seed})")

    population_size, sample_size = manifest["population"], len(pages)
    max_deviation = max(
        abs(
            sum(1 for sample_page in pages if sample_page.book == book_name)
            - sample_size * book.pages / population_size
        )
        for book_name, book in books.items()
    )
    print(f"2. 비례 배분: 기대 대비 최대 편차 {max_deviation:.2f}p (최대 나머지 반올림 ≤ 1 이면 정상)")

    normalized_positions = sorted((sample_page.page - 0.5) / books[sample_page.book].pages for sample_page in pages)
    ks_stat = (
        max(max((idx + 1) / sample_size - pos, pos - idx / sample_size) for idx, pos in enumerate(normalized_positions))
        if sample_size
        else 0
    )
    critical_value = 1.36 / sample_size**0.5 if sample_size else 1
    print(
        f"3. 쪽 위치 균일성(KS): D={ks_stat:.4f}, 임계값(α=0.05)={critical_value:.4f} → {'✅ 균일' if ks_stat <= critical_value else '⚠️ 편중'}"
    )

    changed_books: list[str] = []
    if args.hash:
        for name, book in books.items():
            if book.sha256 and sampling._sha256(layout.root / book.pdf) != book.sha256:
                changed_books.append(name)
        print(f"4. PDF 무결성(SHA-256): {'✅ 동일' if not changed_books else '❌ 변경: ' + ', '.join(changed_books)}")
    else:
        print("4. PDF 무결성: --hash 로 확인")
    print(f"   부적격 대체 {len(manifest['replaced'])}건, 2단계 스크리닝 {len(manifest['phase2']['screened'])}건")
    return 0 if reproducible and not changed_books else 1


# ---------------------------------------------------------------------------
# GT 기반 채점용 보조 명령어 (ocr / vlm / classify / supplement / gt-init / eval / status / models)
# ---------------------------------------------------------------------------


def _pages(layout: Layout, args: argparse.Namespace) -> list[sampling.SamplePage]:
    pages = sampling.manifest_pages(sampling.load_manifest(layout))
    if getattr(args, "only", None):
        wanted = set(args.only.split(","))
        pages = [sample_page for sample_page in pages if sample_page.sid in wanted]
    if getattr(args, "limit", None):
        pages = pages[: args.limit]
    return pages


def _vlm(args: argparse.Namespace) -> Vlm:
    return Vlm(
        provider=args.provider,
        model=args.model or "",
        base_url=args.url,
        seed=getattr(args, "vlm_seed", 42),
        thinking_budget=getattr(args, "thinking_budget", None),
    )


def cmd_ocr(layout: Layout, args: argparse.Namespace) -> int:
    binary = ocr_binary(layout)
    pending_pages = [
        sample_page
        for sample_page in _pages(layout, args)
        if args.force or not (sampling.page_dir(layout, sample_page) / "ocr_vision.txt").is_file()
    ]

    def run_ocr(sample_page: sampling.SamplePage) -> str:
        target_dir = sampling.page_dir(layout, sample_page)
        with tempfile.TemporaryDirectory() as tmp_dir:
            proc = subprocess.run(
                [str(binary), str(target_dir / "page.pdf"), tmp_dir, "--mode", args.mode, "--workers", "1", "--force"],
                capture_output=True,
                text=True,
            )
            ocr_out_file = Path(tmp_dir) / "page_0001.txt"
            if proc.returncode != 0 or not ocr_out_file.is_file():
                return f"❌ {sample_page.sid}: {proc.stderr.strip()[:200]}"
            shutil.copy(ocr_out_file, target_dir / "ocr_vision.txt")
        return f"✓ {sample_page.sid}"

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_ocr, sample_page) for sample_page in pending_pages]
        for idx, future in enumerate(as_completed(futures), 1):
            print(f"[{idx}/{len(pending_pages)}] {future.result()}")
    print(f"[+] Vision OCR 완료: {len(pending_pages)}p")
    return 0


def cmd_vlm(layout: Layout, args: argparse.Namespace) -> int:
    vlm = _vlm(args)
    engine_name = args.name or (args.provider + ("+ocr" if args.hint else ""))
    pending_pages = [
        sample_page
        for sample_page in _pages(layout, args)
        if args.force or not (sampling.page_dir(layout, sample_page) / f"vlm_{engine_name}.md").is_file()
    ]
    print(
        f"[*] {vlm.provider}:{vlm.model} → vlm_{engine_name}.md  ({len(pending_pages)}p, hint={'Vision OCR' if args.hint else '없음'})"
    )
    log_path = sampling.sample_root(layout) / "reports" / f"vlm_{engine_name}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    def run_vlm(sample_page: sampling.SamplePage) -> str:
        target_dir = sampling.page_dir(layout, sample_page)
        hint = ""
        if args.hint:
            ocr_file = target_dir / "ocr_vision.txt"
            if not ocr_file.is_file():
                return f"⚠️ {sample_page.sid}: ocr_vision.txt 없음 (먼저 sample.py ocr)"
            hint = ocr_file.read_text(encoding="utf-8")
        try:
            result = vlm.transcribe(target_dir / "page.png", hint)
        except VlmError as exc:
            return f"❌ {sample_page.sid}: {exc}"
        (target_dir / f"vlm_{engine_name}.md").write_text(result.text + "\n", encoding="utf-8")
        with log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(
                json.dumps(
                    {
                        "sid": sample_page.sid,
                        "model": result.model,
                        "tokens": result.tokens,
                        "seconds": round(result.seconds, 2),
                    }
                )
                + "\n"
            )
        return f"✓ {sample_page.sid} ({result.tokens} tok, {result.seconds:.1f}s)"

    failures = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_vlm, sample_page) for sample_page in pending_pages]
        for idx, future in enumerate(as_completed(futures), 1):
            msg = future.result()
            failures += msg.startswith(("❌", "⚠️"))
            print(f"[{idx}/{len(pending_pages)}] {msg}")
            if msg.startswith("❌") and "GEMINI_API_KEY" in msg:
                pool.shutdown(cancel_futures=True)
                return 1
    return 1 if failures else 0


def cmd_classify(layout: Layout, args: argparse.Namespace) -> int:
    vlm = _vlm(args)
    pending_pages = []
    for sample_page in _pages(layout, args):
        labels = sampling.read_labels(layout, sample_page)
        if not labels.get("verified") and (args.force or not labels.get("elements")):
            pending_pages.append(sample_page)

    def run_classify(sample_page: sampling.SamplePage) -> str:
        try:
            elements = vlm.classify(sampling.page_dir(layout, sample_page) / "page.png")
        except VlmError as exc:
            return f"❌ {sample_page.sid}: {exc}"
        labels = sampling.read_labels(layout, sample_page)
        labels["elements"] = elements
        labels.setdefault("notes", "")
        labels["elements_source"] = f"{vlm.provider}:{vlm.model} (초안, 사람 확인 필요)"
        sampling.write_labels(layout, sample_page, labels)
        return f"✓ {sample_page.sid}: {elements}"

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_classify, sample_page) for sample_page in pending_pages]
        for idx, future in enumerate(as_completed(futures), 1):
            print(f"[{idx}/{len(pending_pages)}] {future.result()}")
    return 0


def cmd_supplement(layout: Layout, args: argparse.Namespace) -> int:
    manifest = sampling.load_manifest(layout)
    quota_n = args.quota or int(manifest.get("size_plan", {}).get("element_n", 92))
    elements = args.elements.split(",")
    unknown = set(elements) - set(sampling.ELEMENTS)
    if unknown:
        print(f"[-] 알 수 없는 요소: {unknown}")
        return 1
    vlm = _vlm(args)
    result = sampling.supplement(
        layout,
        {element: quota_n for element in elements},
        vlm.classify,
        max_screen=args.max_screen,
        on_progress=print,
    )
    print(f"[+] 스크리닝 {result['screened']}p · 남은 할당: {result['remaining']}")
    return 0


def cmd_gt_init(layout: Layout, args: argparse.Namespace) -> int:
    created_count = 0
    for sample_page in _pages(layout, args):
        target_dir = sampling.page_dir(layout, sample_page)
        gt_file = target_dir / "gt.md"
        if gt_file.is_file() and not args.force:
            continue
        source_file = target_dir / ("ocr_vision.txt" if args.source == "vision" else f"vlm_{args.source}.md")
        if not source_file.is_file():
            continue
        draft = source_file.read_text(encoding="utf-8")
        if args.source == "vision":
            draft = clean_ocr_text(draft)
        gt_file.write_text(draft.rstrip() + "\n", encoding="utf-8")
        labels = sampling.read_labels(layout, sample_page)
        labels["gt_source"] = args.source
        labels["verified"] = False
        sampling.write_labels(layout, sample_page, labels)
        created_count += 1
    print(f"[+] GT 초안 {created_count}개 생성 (출처: {args.source}).")
    print("    각 페이지의 page.png 를 보며 gt.md 를 고치고 labels.json 의 elements·facts 를 채운 뒤")
    print('    "verified": true, "verified_by": "<이름>" 으로 바꾸세요. 미검증 페이지는 평가에서 제외됩니다.')
    print(f"    ⚠️ '{args.source}' 엔진을 평가할 때는 이 GT 가 그 엔진에 유리할 수 있습니다 (보고서에 표시됨).")
    return 0


def cmd_eval(layout: Layout, args: argparse.Namespace) -> int:
    engines = args.engines.split(",") if args.engines else None
    result = evaluate(layout, engines)
    report_path = sampling.sample_root(layout) / "reports" / "report.md"
    print(report_path.read_text(encoding="utf-8"))
    if not result["summaries"]:
        print(f"[i] 검증된 GT 가 없습니다 (미검증 {len(result['skipped_unverified'])}p).")
    return 0


def cmd_status(layout: Layout, args: argparse.Namespace) -> int:
    rows = page_status(layout)
    manifest = sampling.load_manifest(layout)
    print(f"seed={manifest['seed']}  N={manifest['population']}  1단계 n={manifest['n']}  전체 {len(rows)}p")
    engines: dict[str, int] = {}
    elements: dict[str, int] = {}
    for row in rows:
        for engine in row["engines"]:
            engines[engine] = engines.get(engine, 0) + 1
        for element in row["elements"]:
            elements[element] = elements.get(element, 0) + 1
    print(
        "엔진 출력: "
        + (", ".join(f"{engine_name}={count}" for engine_name, count in sorted(engines.items())) or "없음")
    )
    print(f"GT: {sum(row['gt'] for row in rows)}  · 검증 완료: {sum(row['verified'] for row in rows)}")
    print(
        "요소 라벨: "
        + (
            ", ".join(f"{sampling.ELEMENT_KO[element_name]}={count}" for element_name, count in elements.items())
            or "없음"
        )
    )
    if args.verbose:
        for row in rows:
            print(
                f"  {row['sid']} {row['book']} p.{row['page']} ph{row['phase']} {row['engines']} gt={row['gt']} ✔={row['verified']} {row['elements']}"
            )
    return 0


def cmd_models(layout: Layout, args: argparse.Namespace) -> int:
    try:
        for model_name in _vlm(args).models():
            print(model_name)
    except VlmError as exc:
        print(f"[-] {exc}", file=sys.stderr)
        return 1
    return 0


# ---------------------------------------------------------------------------
# CLI 파서 및 엔트리포인트
# ---------------------------------------------------------------------------


def _add_plan_args(parser: argparse.ArgumentParser) -> None:
    plan_group = parser.add_argument_group("표본 크기 가정")
    plan_group.add_argument("--alpha", type=float, default=stats.DEFAULT_ALPHA, help="유의수준 (기본 0.0005)")
    plan_group.add_argument("--power", type=float, default=0.95, help="검정력 1-β (기본 0.95)")
    plan_group.add_argument("--pmax", type=float, default=0.05, help="무결점 실증 실패율 상한 (기본 0.05)")
    plan_group.add_argument("--p0", type=float, default=0.90, help="귀무 합격률 (기본 0.90)")
    plan_group.add_argument("--p1", type=float, default=0.97, help="대립 합격률 (기본 0.97)")
    plan_group.add_argument("--p10", type=float, default=0.27, help="VLM만 통과 비율 가정 (기본 0.27)")
    plan_group.add_argument("--p01", type=float, default=0.02, help="OCR만 통과 비율 가정 (기본 0.02)")
    plan_group.add_argument("--margin", type=float, default=0.05, help="정밀 추정 허용오차 (기본 0.05)")
    plan_group.add_argument("--classes", type=int, default=len(sampling.ELEMENTS), help="요소 클래스 수 (Bonferroni)")
    plan_group.add_argument("--element-pmax", type=float, default=0.10, help="요소별 무결점 실패율 상한 (기본 0.10)")


def _add_vlm_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--provider", choices=["gemini", "vllm"], default="gemini")
    parser.add_argument("--model", default="", help="모델명 (기본: GEMINI_MODEL / VLLM_MODEL 환경 변수)")
    parser.add_argument("--url", default=None, help="vLLM base URL (기본: VLLM_BASE_URL)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--vlm-seed", type=int, default=42, help="VLM 디코딩 재현성 시드 (기본: 42)")
    parser.add_argument("--thinking-budget", type=int, default=None, help="Gemini 사고(thinking) 토큰 예산 상한")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sample", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--root", type=Path, default=None, help="프로젝트 루트 (기본: scripts/ 상위)")
    subparsers = parser.add_subparsers(dest="command", required=True)

    size_parser = subparsers.add_parser("size", help="표본 크기 계산")
    _add_plan_args(size_parser)
    size_parser.set_defaults(func=cmd_size)

    draw_parser = subparsers.add_parser("draw", help="층화 무작위 추출")
    _add_plan_args(draw_parser)
    draw_parser.add_argument("--n", type=int, default=None, help="표본 크기 직접 지정")
    draw_parser.add_argument("--tier", choices=["hypothesis", "estimate"], default="hypothesis")
    draw_parser.add_argument("--seed", type=int, default=None, help="난수 시드 (생략 시 OS 난수로 생성해 기록)")
    draw_parser.add_argument("--ink-min", type=float, default=0.005, help="적격 최소 잉크 비율 (기본 0.005)")
    draw_parser.add_argument("--scale", type=float, default=2.5)
    draw_parser.add_argument("--force", action="store_true", help="기존 표본 폐기 후 새로 추출")
    draw_parser.set_defaults(func=cmd_draw)

    audit_parser = subparsers.add_parser("audit", help="무작위성·재현성 감사")
    audit_parser.add_argument("--hash", action="store_true", help="PDF SHA-256 재확인")
    audit_parser.set_defaults(func=cmd_audit)

    for cmd_name, func, helptext in (
        ("ocr", cmd_ocr, "Apple Vision OCR 베이스라인"),
        ("vlm", cmd_vlm, "VLM 전사"),
        ("classify", cmd_classify, "요소 라벨 초안"),
    ):
        subparser = subparsers.add_parser(cmd_name, help=helptext)
        subparser.add_argument("--only", default=None, help="S0001,S0002 처럼 일부만")
        subparser.add_argument("--limit", type=int, default=None)
        subparser.add_argument("--force", action="store_true")
        if cmd_name == "ocr":
            subparser.add_argument("--mode", choices=["auto", "ocr", "text"], default="auto")
            subparser.add_argument("--workers", type=int, default=8)
        else:
            _add_vlm_args(subparser)
        if cmd_name == "vlm":
            subparser.add_argument(
                "--hint", action="store_true", help="Vision OCR 결과를 힌트로 함께 전송 (하이브리드)"
            )
            subparser.add_argument("--name", default=None, help="엔진 이름 (기본: provider[+ocr])")
        subparser.set_defaults(func=func)

    supplement_parser = subparsers.add_parser("supplement", help="희소 요소 2단계 무작위 보충")
    _add_vlm_args(supplement_parser)
    supplement_parser.add_argument("--elements", default="table,figure,graphic,chart,graph,formula,code")
    supplement_parser.add_argument(
        "--quota", type=int, default=None, help="요소별 목표 페이지 수 (기본 size_plan.element_n)"
    )
    supplement_parser.add_argument("--max-screen", type=int, default=500)
    supplement_parser.set_defaults(func=cmd_supplement)

    gt_init_parser = subparsers.add_parser("gt-init", help="GT 초안 생성 (사람 검증 필요)")
    gt_init_parser.add_argument(
        "--from", dest="source", default="vision", help="vision 또는 VLM 엔진명 (예: gemini+ocr)"
    )
    gt_init_parser.add_argument("--only", default=None)
    gt_init_parser.add_argument("--limit", type=int, default=None)
    gt_init_parser.add_argument("--force", action="store_true")
    gt_init_parser.set_defaults(func=cmd_gt_init)

    eval_parser = subparsers.add_parser("eval", help="채점 + 통계 검정")
    eval_parser.add_argument("--engines", default=None, help="vision,gemini,gemini+ocr ...")
    eval_parser.set_defaults(func=cmd_eval)

    status_parser = subparsers.add_parser("status", help="진행 현황")
    status_parser.add_argument("-v", "--verbose", action="store_true")
    status_parser.set_defaults(func=cmd_status)

    models_parser = subparsers.add_parser("models", help="사용 가능한 VLM 모델 목록")
    _add_vlm_args(models_parser)
    models_parser.set_defaults(func=cmd_models)

    copyrisk_parser = subparsers.add_parser(
        "copyrisk", help="0라운드: 방식 A(힌트형) vs B(대조형) 직접 비교 및 OCR 오류 베낌 측정"
    )
    copyrisk_parser.add_argument("action", choices=["draw", "prepare", "run", "score", "diff"])
    copyrisk_parser.add_argument("--n", type=int, default=20, help="draw: 페이지 수 (기본 20)")
    copyrisk_parser.add_argument("--seed", type=int, default=None, help="draw: 시드 (생략 시 OS 난수)")
    copyrisk_parser.add_argument("--per-type", type=int, default=2, help="prepare: 유형별 주입 개수/쪽 (기본 2)")
    copyrisk_parser.add_argument(
        "--method", choices=["A", "B", "both"], default="both", help="run: 실행할 방식 (기본 both=A와 B 동시 비교)"
    )
    copyrisk_parser.add_argument(
        "--style", choices=["strict", "neutral"], default="strict", help="run/score: A 방식 힌트 지시문"
    )
    copyrisk_parser.add_argument("--force", action="store_true")
    _add_vlm_args(copyrisk_parser)
    copyrisk_parser.set_defaults(func=cmd_copyrisk)

    round_parser = subparsers.add_parser(
        "round", help="본 실험 1~30라운드: 50쪽씩 층화 비복원 추출·실행·9대 무인 자동 판정"
    )
    round_parser.add_argument("action", choices=["plan", "draw", "prepare", "run", "eval"])
    round_parser.add_argument("--round", type=int, default=1, help="draw/prepare/run 대상 라운드 번호 (1~30)")
    round_parser.add_argument("--rounds", type=int, default=30, help="최대 라운드 수 (기본 30)")
    round_parser.add_argument("--per-round", type=int, default=50, help="라운드당 추출 쪽수 (기본 50)")
    round_parser.add_argument("--p0", type=float, default=0.98, help="귀무 합격률 기준선 (기본 0.98 = 98%%)")
    round_parser.add_argument("--p1", type=float, default=0.995, help="대립 합격률 (기본 0.995 = 99.5%%)")
    round_parser.add_argument("--alpha", type=float, default=stats.DEFAULT_ALPHA, help="전체 유의수준 (기본 0.0005)")
    round_parser.add_argument("--seed", type=int, default=None, help="draw: 난수 시드")
    round_parser.add_argument("--method", choices=["only", "A", "B"], default="B", help="run: 전사 방식 (기본 B)")
    round_parser.add_argument("--style", choices=["strict", "neutral"], default="strict")
    round_parser.add_argument("--force", action="store_true")
    _add_vlm_args(round_parser)
    round_parser.set_defaults(func=cmd_round)

    run_all_parser = subparsers.add_parser(
        "run-all",
        help="실험 전 과정(Round 0 파일럿 → 우승 방식 선정 → Round 1~30 순차 검정 및 조기 중단) 원클릭 멱등 실행",
    )
    run_all_parser.add_argument("--r0-n", type=int, default=20, help="0라운드 표본 쪽수 (기본 20)")
    run_all_parser.add_argument("--per-type", type=int, default=2, help="0라운드 유형별 합성 주입 개수/쪽 (기본 2)")
    run_all_parser.add_argument("--rounds", type=int, default=30, help="집단순차 계획 전체 라운드 수 (기본 30)")
    run_all_parser.add_argument("--max-rounds", type=int, default=30, help="1회 호출 시 최대 진행 라운드 수 (기본 30)")
    run_all_parser.add_argument("--per-round", type=int, default=50, help="라운드당 추출 쪽수 (기본 50)")
    run_all_parser.add_argument("--p0", type=float, default=0.98, help="귀무 합격률 기준선 (기본 0.98)")
    run_all_parser.add_argument("--p1", type=float, default=0.995, help="대립 합격률 (기본 0.995)")
    run_all_parser.add_argument("--alpha", type=float, default=stats.DEFAULT_ALPHA, help="전체 유의수준 (기본 0.0005)")
    run_all_parser.add_argument("--seed", type=int, default=None, help="난수 시드")
    run_all_parser.add_argument("--style", choices=["strict", "neutral"], default="strict")
    run_all_parser.add_argument("--force", action="store_true")
    _add_vlm_args(run_all_parser)
    run_all_parser.set_defaults(func=cmd_run_all)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if getattr(args, "url", "unset") is None:
        args.url = DEFAULT_VLLM_URL
    layout = Layout.resolve(args.root)
    try:
        return int(args.func(layout, args) or 0)
    except KeyboardInterrupt:
        cleanup_stale_temps(sampling.sample_root(layout))
        print(
            "\n[!] 사용자 중단(SIGINT) 감지: 미완성 임시 파일을 정리했으며 완료된 체크포인트는 보존되었습니다.",
            file=sys.stderr,
        )
        return EXIT_INTERRUPTED
    except (sampling.SamplingError, VlmPreconditionError) as exc:
        print(f"[-] [사전조건 오류] {exc}", file=sys.stderr)
        return EXIT_PRECONDITION
    except VlmTransientError as exc:
        print(f"[-] [일시적 API 오류] {exc}", file=sys.stderr)
        return EXIT_TRANSIENT
    except VlmError as exc:
        print(f"[-] {exc}", file=sys.stderr)
        return EXIT_TRANSIENT
