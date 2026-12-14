# ---
# title: handcrafted.statistics.guards
# description: 통계 함수 수학적 정의역(Domain) 사전조건 검증 공통 가드 헬퍼
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 기존 stats.py는 clopper_pearson(-1, 10), clopper_pearson(1.9, 10.9) 비정수 절단, n_estimate(margin=0), n_zero_failure(p_max=0), n_mcnemar(0.1, 0.1),
#   bowker_symmetry_test([[1, 2]]), bowker_symmetry_test([[0, -2], [-2, 0]]), lan_demets_boundaries([], 0.98),
#   betting_cs_without_replacement([1], alpha=0) 및 NaN/음수 가중치/유한모집단 불일치 입력에서 침묵 오염이나 크래시를 일으켰다(EC-23, EC-33).
#   참고: 스티브 맥코넬 『Code Complete 2』 §8.1(사전조건 · 어설션), 톰 롱 『굳코드 배드코드』 §6,
#   로버트 C. 마틴 『클린 소프트웨어』(계약에 의한 설계), OWASP ASVS v5.0, IEEE 754 NaN 전파 규약, ISO/IEC 25010:2023.
# [동작] 확률·유의수준·유한실수·양수·비음수·이항/군집 카운트·비음수 정방행렬·유한모집단·단조 표본크기 사전조건을 단일 가드로 강제한다.
# [확인] scripts/tests/test_advanced_quality.py 경계·변이·변형 테스트로 검증한다.
# [한계] 복소수 입력은 지원하지 않으며 실수/정수 스칼라 및 시퀀스를 대상으로 한다.

"""통계 추론 함수 공통 수학적 정의역(Domain) 사전조건 가드."""

from __future__ import annotations

import math
from collections.abc import Sequence

DEFAULT_ALPHA = 0.0005


def validate_alpha(alpha: float, *, name: str = "alpha") -> float:
    """유의수준이 개구간 (0, 1)의 유한 실수인지 검증한다."""
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)):
        raise ValueError(f"{name}는 숫자여야 합니다: {alpha!r}")
    value = float(alpha)
    if not math.isfinite(value) or value <= 0.0 or value >= 1.0:
        raise ValueError(f"{name}는 (0, 1) 범위여야 합니다: {alpha!r}")
    return value


def validate_open_probability(probability: float, *, name: str = "p") -> float:
    """확률이 개구간 (0, 1)의 유한 실수인지 검증한다."""
    return validate_alpha(probability, name=name)


def validate_closed_probability(probability: float, *, name: str = "p") -> float:
    """확률이 폐구간 [0, 1]의 유한 실수인지 검증한다."""
    if isinstance(probability, bool) or not isinstance(probability, (int, float)):
        raise ValueError(f"{name}는 숫자여야 합니다: {probability!r}")
    value = float(probability)
    if not math.isfinite(value) or value < 0.0 or value > 1.0:
        raise ValueError(f"{name}는 [0, 1] 범위여야 합니다: {probability!r}")
    return value


def validate_positive(value: float, *, name: str) -> float:
    """양의 유한 실수(> 0)인지 검증한다."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name}는 숫자여야 합니다: {value!r}")
    numeric = float(value)
    if not math.isfinite(numeric) or numeric <= 0.0:
        raise ValueError(f"{name}는 0보다 커야 합니다: {value!r}")
    return numeric


def validate_finite_float(value: float, *, name: str) -> float:
    """유한한 실수(bool·NaN·inf 금지)인지 검증한다."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name}는 숫자여야 합니다: {value!r}")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"{name}는 유한한 실수여야 합니다: {value!r}")
    return numeric


def validate_non_negative_float(value: float, *, name: str) -> float:
    """0 이상의 유한 실수(>= 0)인지 검증한다."""
    numeric = validate_finite_float(value, name=name)
    if numeric < 0.0:
        raise ValueError(f"{name}는 0 이상이어야 합니다: {value!r}")
    return numeric


def validate_non_negative_int(value: int, *, name: str) -> int:
    """0 이상의 정수(bool 제외)인지 검증한다."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name}는 0 이상의 정수여야 합니다: {value!r}")
    return value


def validate_unit_interval_open_left(value: float, *, name: str) -> float:
    """반개구간 (0, 1] 범위의 유한 실수인지 검증한다."""
    numeric = validate_finite_float(value, name=name)
    if numeric <= 0.0 or numeric > 1.0:
        raise ValueError(f"{name}는 (0, 1] 범위여야 합니다: {value!r}")
    return numeric


def validate_finite_sequence(values: Sequence[float], *, name: str) -> list[float]:
    """시퀀스의 모든 원소가 유한 실수(NaN/inf/bool 제외)인지 검증한다."""
    return [validate_finite_float(item, name=name) for item in values]


def validate_binomial_counts(successes: int, trials: int) -> tuple[int, int]:
    """이항 시행 횟수(n >= 0)와 성공 횟수(0 <= k <= n)를 엄격한 정수(bool 제외)로 검증한다."""
    if (
        isinstance(successes, bool)
        or isinstance(trials, bool)
        or not isinstance(successes, int)
        or not isinstance(trials, int)
        or trials < 0
        or successes < 0
        or successes > trials
    ):
        raise ValueError(f"유효하지 않은 이항 카운트입니다: k={successes!r}, n={trials!r} (정수 0 <= k <= n)")
    return successes, trials


def validate_cluster_counts(
    passed_per_page: Sequence[int],
    total_per_page: Sequence[int],
) -> tuple[list[int], list[int]]:
    """군집별 (통과 수, 전체 수) 목록의 길이 일치와 0 <= passed <= total 불변식을 검증한다."""
    if len(passed_per_page) != len(total_per_page):
        raise ValueError(
            f"passed_per_page({len(passed_per_page)})와 total_per_page({len(total_per_page)})의 길이가 일치해야 합니다."
        )
    validated_passed: list[int] = []
    validated_total: list[int] = []
    for passed, total in zip(passed_per_page, total_per_page):
        if isinstance(passed, bool) or isinstance(total, bool) or not isinstance(passed, int) or not isinstance(total, int):
            raise ValueError(f"군집 카운트는 정수여야 합니다: passed={passed!r}, total={total!r}")
        if total < 0 or passed < 0 or passed > total:
            raise ValueError(f"군집 카운트는 0 <= passed <= total 이어야 합니다: passed={passed}, total={total}")
        validated_passed.append(passed)
        validated_total.append(total)
    return validated_passed, validated_total


def validate_positive_int(value: int, *, min_required: int = 1, name: str = "value") -> int:
    """min_required 이상의 양의 정수(bool 제외)인지 검증한다."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name}은 정수여야 합니다: {value!r}")
    if value <= 0 or value < min_required:
        raise ValueError(f"{name}({value})은 {min_required} 이상의 양수여야 합니다.")
    return value


def validate_population(population: int | None, *, min_required: int = 1, name: str = "population") -> int | None:
    """유한모집단 크기(None 또는 min_required 이상의 양의 정수)를 검증한다."""
    if population is None:
        return None
    return validate_positive_int(population, min_required=min_required, name=name)


def validate_square_matrix(matrix: Sequence[Sequence[int]], *, name: str = "table", min_dim: int = 2) -> int:
    """비음수 정수로 구성된 K×K 정방 분할표(K >= min_dim)인지 검증하고 차원 K를 반환한다."""
    dim = len(matrix)
    if dim < min_dim or any(len(row) != dim for row in matrix):
        raise ValueError(f"{name}는 {min_dim}×{min_dim} 이상의 정방행렬이어야 합니다.")
    for row in matrix:
        for cell in row:
            if isinstance(cell, bool) or not isinstance(cell, int) or cell < 0:
                raise ValueError(f"{name}의 모든 셀은 0 이상의 정수여야 합니다: {cell!r}")
    return dim


def validate_increasing_sample_sizes(sample_sizes: Sequence[int]) -> list[int]:
    """라운드별 누적 표본 크기 목록이 비어 있지 않고 양수이며 단조 증가하는지 검증한다."""
    if not sample_sizes:
        raise ValueError("표본 크기 목록(ns)은 비어 있을 수 없습니다.")
    validated = [int(size) for size in sample_sizes]
    if validated[0] <= 0 or any(validated[idx] <= validated[idx - 1] for idx in range(1, len(validated))):
        raise ValueError(f"표본 크기 목록(ns)은 양수이며 엄격히 증가해야 합니다: {validated}")
    return validated
