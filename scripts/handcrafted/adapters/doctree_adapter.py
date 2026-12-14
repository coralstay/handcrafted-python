# ---
# title: handcrafted.adapters.doctree_adapter
# description: doctree 파이프라인 전 모듈 단일 Anti-Corruption Layer 및 무오염(sys.modules 비변조) PyYAML-free 로더
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 doctree_adapter.py는 PyYAML 미설치 환경에서 전역 sys.modules['doctree.runtime_env.track_manifest']를
#   변조·삭제해 멀티스레드 경합과 book_structurer.load_track_manifest의 영구 lambda:None 오염을 유발했고,
#   load_verify_rules()가 raw 업스트림 모듈을 그대로 반환해 doctree.pipeline.verify_rules의
#   _homoglyph_norm → homoglyph_norm 공개 개명과 비공개 _anchor_matches 의존이 hc sample/vlm·ocr.py를 즉시 크래시시켰다.
#   참고: 톰 홈버그 『만들면서 배우는 클린아키텍처』 Ch.7~8 (Ports & Adapters · Dependency Rule),
#   닐 포드 외 『소프트웨어 아키텍처 The Hard Parts』 Ch.7 (Anti-Corruption Layer · Component Coupling),
#   톰 롱 『굳 코드 배드 코드』 §4 (구현 세부사항 비의존 계약 경계),
#   PEP 8 (https://peps.python.org/pep-0008/#descriptive-naming-styles), dev-toolchain decision-26(Python 3.9+).
# [동작] doctree.* 파이프라인 전 모듈 접근을 단일 ACL 함수로 집약하며, load_verify_rules()는 raw 모듈 대신
#   공개 심볼(homoglyph_norm·anchor_matches 등)로 안정화한 타입 안전 VerifyRulesAdapter를 반환하고,
#   book_structurer는 PyYAML 미설치 환경에서 전역 sys.modules를 건드리지 않고 사설 네임스페이스에 격리 로드한다.
# [확인] 2026-12-12 기준 scripts/tests/test_advanced_quality.py(ACL 격리·개명 내성·멀티스레드),
#   test_handcrafted.py, test_scenarios.py, test_reliability_pbt.py 전수 통과 및 ocr.py vlm 스모크 검증.
# [한계] track_manifest.load_track_manifest의 실제 YAML 파싱은 PyYAML이 설치된 환경에서만 실행된다.

"""doctree 파이프라인 단일 Anti-Corruption Layer 어댑터."""

from __future__ import annotations

import builtins
import functools
import importlib
import importlib.util
import re
import sys
import threading
import types
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ISOLATED_STRUCTURER_NAME = "handcrafted.adapters._isolated_book_structurer"
_ISOLATED_STRUCTURER_LOCK = threading.Lock()
_ISOLATED_STRUCTURER_MODULE: types.ModuleType | None = None
_NUMERIC_ANCHOR_RE = re.compile(r"\d+(?:\.\d+)?")


@dataclass(frozen=True)
class VerifyRulesAdapter:
    """`doctree.pipeline.verify_rules` 업스트림 변경을 격리하는 타입 안전 ACL 어댑터."""  # ---- 1

    RULE_KO: Mapping[str, str]
    RULE_NAMES: tuple[str, ...]
    AutoPageVerdict: Any
    PageVerifyOptions: Any
    UnitTest: Any
    homoglyph_norm: Callable[[str], str]
    anchor_matches: Callable[[str, str, Sequence[str]], bool]
    diagnose_formula_syntax: Callable[..., Any]
    diagnose_python_block: Callable[..., Any]
    edit_distance: Callable[[str, str], int]
    extract_page_figure_captions: Callable[..., Any]
    figure_schema_ok: Callable[..., Any]
    formula_syntax_ok: Callable[..., Any]
    norm_compact: Callable[[str], str]
    parse_figure_fields: Callable[..., Any]
    similarity: Callable[[str, str], float]
    split_page_parts: Callable[..., Any]
    auto_verify_page: Callable[..., Any]
    compute_reading_order_metrics: Callable[..., Any]
    deplot_rnss: Callable[..., Any]
    extract_anchors: Callable[..., Any]
    has_repetition_loop: Callable[..., Any]
    select_stratified_anchors: Callable[..., Any]
    verify_python_static_semantics: Callable[..., Any]


def _lazy_load_track_manifest(*args: Any, **kwargs: Any) -> Any:
    """격리된 book_structurer에서 track_manifest가 실제 호출될 때만 정상 임포트한다(조용한 None 반환 금지)."""
    track_manifest_module = importlib.import_module("doctree.runtime_env.track_manifest")
    return track_manifest_module.load_track_manifest(*args, **kwargs)


def _load_isolated_book_structurer() -> types.ModuleType:
    """전역 doctree.* sys.modules를 변조하지 않고 자체 사설 네임스페이스에 book_structurer를 격리 로드한다."""  # ---- 2
    global _ISOLATED_STRUCTURER_MODULE
    with _ISOLATED_STRUCTURER_LOCK:
        if _ISOLATED_STRUCTURER_MODULE is not None:
            return _ISOLATED_STRUCTURER_MODULE
        spec = importlib.util.find_spec("doctree.pipeline.book_structurer")
        if spec is None or not spec.origin:
            raise ModuleNotFoundError("doctree.pipeline.book_structurer 모듈을 찾을 수 없습니다.")
        source_text = Path(spec.origin).read_text(encoding="utf-8")
        isolated_module = types.ModuleType(_ISOLATED_STRUCTURER_NAME)
        isolated_module.__file__ = spec.origin
        isolated_module.__package__ = "doctree.pipeline"

        track_manifest_proxy = types.SimpleNamespace(load_track_manifest=_lazy_load_track_manifest)
        real_import = builtins.__import__

        def _scoped_import(
            name: str,
            globals_map: Any = None,
            locals_map: Any = None,
            fromlist: Any = (),
            level: int = 0,
        ) -> Any:
            if name == "doctree.runtime_env.track_manifest":
                return track_manifest_proxy
            return real_import(name, globals_map, locals_map, fromlist, level)

        local_builtins = dict(vars(builtins))
        local_builtins["__import__"] = _scoped_import
        isolated_module.__dict__["__builtins__"] = local_builtins
        sys.modules[_ISOLATED_STRUCTURER_NAME] = isolated_module
        try:
            exec(compile(source_text, spec.origin, "exec"), isolated_module.__dict__)
        except Exception:
            sys.modules.pop(_ISOLATED_STRUCTURER_NAME, None)
            raise
        _ISOLATED_STRUCTURER_MODULE = isolated_module
        return isolated_module


def load_book_structurer() -> Any:
    """`doctree.pipeline.book_structurer`를 안전하게 로드한다(PyYAML 미설치 stdlib 환경 호환)."""
    if "doctree.pipeline.book_structurer" in sys.modules:
        return sys.modules["doctree.pipeline.book_structurer"]
    if importlib.util.find_spec("yaml") is not None:
        return importlib.import_module("doctree.pipeline.book_structurer")
    return _load_isolated_book_structurer()


def load_section_ir() -> Any:
    """`doctree.pipeline.section_ir` 모듈을 ACL 경계를 통해 로드한다."""
    return importlib.import_module("doctree.pipeline.section_ir")


def load_vision_ocr() -> Any:
    """`doctree.pipeline.vision_ocr` 모듈을 ACL 경계를 통해 로드한다."""
    return importlib.import_module("doctree.pipeline.vision_ocr")


def _resolve_homoglyph_norm(raw_module: Any) -> Callable[[str], str]:
    """공개 `homoglyph_norm`을 우선 해석하고 구버전 업스트림 폴백은 어댑터 내부에만 격리한다."""
    public_normalizer = getattr(raw_module, "homoglyph_norm", None)
    if callable(public_normalizer):
        return public_normalizer
    try:
        validator_module = importlib.import_module("doctree.pipeline.code_syntax_validator")
        validator_normalizer = getattr(validator_module, "homoglyph_norm", None)
        if callable(validator_normalizer):
            return validator_normalizer
    except ModuleNotFoundError:
        pass
    legacy_normalizer = getattr(raw_module, "_homoglyph_norm", None)
    if callable(legacy_normalizer):
        return legacy_normalizer
    raise AttributeError("doctree.pipeline.verify_rules에서 homoglyph_norm 심볼을 찾을 수 없습니다.")


def _build_public_anchor_matcher(
    normalize_compact_func: Callable[[str], str],
    homoglyph_norm_func: Callable[[str], str],
    edit_distance_func: Callable[[str, str], int],
    similarity_func: Callable[[str, str], float],
) -> Callable[[str, str, Sequence[str]], bool]:
    """공개 업스트림 원시 함수만 조합해 비공개 `_anchor_matches` 비의존 앵커 매칭 계약을 제공한다."""

    def _matches_fuzzy_word(anchor_compact: str, candidate_words: Sequence[str]) -> bool:
        for word in candidate_words:
            clean_word = word.replace("_", "")
            if abs(len(anchor_compact) - len(clean_word)) > 2:
                continue
            if edit_distance_func(anchor_compact, clean_word) <= 1:
                return True
            if len(anchor_compact) >= 5 and similarity_func(anchor_compact, clean_word) >= 0.75:
                return True
        return False

    def _match_anchor(anchor: str, candidate_compact: str, candidate_words: Sequence[str]) -> bool:
        compact_anchor = normalize_compact_func(anchor)
        if compact_anchor in candidate_compact:
            return True
        if _NUMERIC_ANCHOR_RE.fullmatch(anchor.strip()):
            return False
        normalized_anchor = homoglyph_norm_func(compact_anchor.replace("_", "")).replace("i", "l")
        normalized_candidate = homoglyph_norm_func(candidate_compact.replace("_", "")).replace("i", "l")
        if len(normalized_anchor) >= 4 and normalized_anchor in normalized_candidate:
            return True
        return len(compact_anchor) >= 3 and _matches_fuzzy_word(compact_anchor.replace("_", ""), candidate_words)

    return _match_anchor


def _wrap_verify_rules_module(raw_module: Any) -> VerifyRulesAdapter:
    """업스트림 `doctree.pipeline.verify_rules` 모듈을 안정화된 공개 ACL 계약으로 래핑한다."""
    normalize_compact_func = getattr(raw_module, "normalize_compact", raw_module.norm_compact)
    homoglyph_norm_func = _resolve_homoglyph_norm(raw_module)
    public_anchor_matcher = getattr(raw_module, "anchor_matches", None)
    anchor_matcher = (
        public_anchor_matcher
        if callable(public_anchor_matcher)
        else _build_public_anchor_matcher(
            normalize_compact_func,
            homoglyph_norm_func,
            raw_module.edit_distance,
            raw_module.similarity,
        )
    )
    return VerifyRulesAdapter(
        RULE_KO=raw_module.RULE_KO,
        RULE_NAMES=tuple(raw_module.RULE_NAMES),
        AutoPageVerdict=raw_module.AutoPageVerdict,
        PageVerifyOptions=raw_module.PageVerifyOptions,
        UnitTest=raw_module.UnitTest,
        homoglyph_norm=homoglyph_norm_func,
        anchor_matches=anchor_matcher,
        diagnose_formula_syntax=raw_module.diagnose_formula_syntax,
        diagnose_python_block=raw_module.diagnose_python_block,
        edit_distance=raw_module.edit_distance,
        extract_page_figure_captions=raw_module.extract_page_figure_captions,
        figure_schema_ok=raw_module.figure_schema_ok,
        formula_syntax_ok=raw_module.formula_syntax_ok,
        norm_compact=raw_module.norm_compact,
        parse_figure_fields=raw_module.parse_figure_fields,
        similarity=raw_module.similarity,
        split_page_parts=raw_module.split_page_parts,
        auto_verify_page=raw_module.auto_verify_page,
        compute_reading_order_metrics=raw_module.compute_reading_order_metrics,
        deplot_rnss=raw_module.deplot_rnss,
        extract_anchors=raw_module.extract_anchors,
        has_repetition_loop=raw_module.has_repetition_loop,
        select_stratified_anchors=raw_module.select_stratified_anchors,
        verify_python_static_semantics=raw_module.verify_python_static_semantics,
    )


@functools.lru_cache(maxsize=1)
def load_verify_rules() -> VerifyRulesAdapter:
    """`doctree.pipeline.verify_rules`를 타입 안전 ACL(`VerifyRulesAdapter`)로 래핑해 반환한다."""
    return _wrap_verify_rules_module(importlib.import_module("doctree.pipeline.verify_rules"))


def load_vlm_prompts() -> Any:
    """`doctree.pipeline.vlm_prompts` 모듈을 ACL 경계를 통해 로드한다."""
    return importlib.import_module("doctree.pipeline.vlm_prompts")


def load_two_stage_vlm() -> Any:
    """`doctree.pipeline.two_stage_vlm` 모듈을 ACL 경계를 통해 로드한다."""
    return importlib.import_module("doctree.pipeline.two_stage_vlm")


def load_boundary_errors() -> Any:
    """`doctree.runtime_env.boundary_errors` 모듈을 ACL 경계를 통해 로드한다."""
    return importlib.import_module("doctree.runtime_env.boundary_errors")


__all__ = [
    "VerifyRulesAdapter",
    "load_book_structurer",
    "load_boundary_errors",
    "load_section_ir",
    "load_two_stage_vlm",
    "load_verify_rules",
    "load_vision_ocr",
    "load_vlm_prompts",
]

# ======== 노트 ========
# 1 업스트림 비공개 심볼 개명 격리 어댑터
#   설명: 업스트림 모듈을 그대로 노출하지 않고 VerifyRulesAdapter에서 공개 homoglyph_norm과 공개 원시 함수 기반
#     anchor_matches 계약을 안정화해 PEP 8 비공개 심볼(`_...`) 변경에 따른 런타임 AttributeError를 원천 차단한다.
#   관련: https://peps.python.org/pep-0008/#descriptive-naming-styles, 『굳 코드 배드 코드』 §4
#   개념: Anti-Corruption Layer (ACL) · Public API Contract
# 2 무오염 사설 네임스페이스 격리 로드
#   설명: 전역 sys.modules['doctree.runtime_env.track_manifest']를 덮어쓰는 대신 자체 사설 모듈 네임스페이스의
#     지역 __builtins__['__import__']만 한정 우회해 스레드 안전성과 비오염 바인딩을 보장한다.
#   관련: 『만들면서 배우는 클린아키텍처』 Ch.7~8 Ports & Adapters, dev-toolchain decision-26
#   개념: Thread-Safe Anti-Corruption Layer (ACL)
