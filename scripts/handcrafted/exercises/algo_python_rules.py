# ---
# title: handcrafted.exercises.algo_python_rules
# description: 알고리즘·자료구조 및 파이썬 코어(Fluent Python) 맞춤형 실습 합성 규칙
# authors: [coralstay]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-12'
# updated_date: '2026-12-12'
# ---
# [왜] 알고리즘·자료구조(군집 D)와 파이썬 데이터모델·Fluent Python(군집 E) 규칙을 독립 전략 모듈로 분리하고,
#   PEP 8 클래스 명명 위반(`deterministic_box`)·생성 코드 축약어·PEP 484 pitfalls 튜플 계약을 정제한다.
#   참고: 루시아누 하말류 『전문가를 위한 파이썬(Fluent Python 2e)』 Ch.1·Ch.13,
#   PEP 8 (https://peps.python.org/pep-0008/#class-names), PEP 484 (https://peps.python.org/pep-0484/),
#   마틴 파울러 『리팩터링 2판』 Ch.10 (Decompose Conditional).
# [동작] 해시·연결리스트·스택/데크·BFS·이진검색 및 ABC 컨테이너·데코레이터·제너레이터·불변 Vector2D
#   실습 합성 전략을 제공한다.
# [확인] 2026-12-12 기준 scripts/tests/test_handcrafted.py, test_advanced_quality.py 전수 통과.
# [한계] 정규식 기반 문맥 매칭이므로 복합 주제 페이지는 우선순위 순서대로 첫 일치 규칙을 선택한다.

"""알고리즘·자료구조 및 파이썬 코어(Fluent Python) 맞춤형 실습 합성 규칙."""

from __future__ import annotations

import re

from handcrafted.exercises.models import ContextualExerciseSpec, ExerciseContext, ExerciseRule

_ALGO_DOMAIN_RE = re.compile(
    r"연결\s*리스트|해시\s*테이블|투\s*포인터|이진\s*검색|다익스트라|동적\s*계획법|분할\s*정복|트라이|스택|데크"
)
_PYTHON_CORE_BOOKS = frozenset({"flunt-python", "초보자를-위한-파이썬-200제"})


def _build_hash_zip_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    extra_num = context.context_seed + 5
    code = (
        "from collections import Counter\n\n\n"
        "def top_k_with_zip_unpack(numbers: list[int], top_k: int) -> tuple[list[int], list[int]]:\n"
        '    """Counter.most_common(k)의 (원소, 빈도) 쌍 리스트를 zip(*) 언패킹으로 분리한다."""\n'
        "    pairs = Counter(numbers).most_common(top_k)\n"
        "    items, counts = zip(*pairs)\n"
        "    return list(items), list(counts)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    items, counts = top_k_with_zip_unpack([1, 1, 1, 2, 2, {extra_num}], 2)\n"
        '    print(f"items={items}, counts={counts}")\n'
    )
    test = (
        "def test_top_k_with_zip_unpack():\n"
        "    mod = load_main()\n"
        f"    assert mod.top_k_with_zip_unpack([1, 1, 1, 2, 2, {extra_num}], 2) == ([1, 2], [3, 2])\n"
    )
    return ContextualExerciseSpec(
        topic_tag="algo_hash_zip_counter",
        target_code=code,
        expected_output="items=[1, 2], counts=[3, 2]",
        test_code=test,
        problem_note=f"원서 p.{context.page}의 해시 빈도 집계 및 `zip(*)` 시퀀스 언패킹 패턴을 직접 구현합니다.",
        pitfalls=(
            "zip()에 리스트 하나를 그대로 넘기면 1개짜리 튜플만 나오므로 내부 시퀀스들을 풀어서 넘기려면 반드시 별표(*pairs) 언패킹을 써야 합니다.",
        ),
    )


def _build_linked_list_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    sample_values = [1, 2, 3, context.context_seed + 3]
    reversed_values = list(reversed(sample_values))
    code = (
        "from __future__ import annotations\n"
        "from dataclasses import dataclass\n\n\n"
        "@dataclass\n"
        "class ListNode:\n"
        "    value: int\n"
        "    next_node: ListNode | None = None\n\n\n"
        "def reverse_linked_list(values: list[int]) -> list[int]:\n"
        '    """단일 연결 리스트를 생성한 뒤 포인터(previous, current) 역전으로 O(N) 시간·O(1) 공간에 뒤집는다."""\n'
        "    head: ListNode | None = None\n"
        "    for value in reversed(values):\n"
        "        head = ListNode(value, head)\n"
        "    previous: ListNode | None = None\n"
        "    current = head\n"
        "    while current is not None:\n"
        "        saved_next = current.next_node\n"
        "        current.next_node = previous\n"
        "        previous = current\n"
        "        current = saved_next\n"
        "    result: list[int] = []\n"
        "    while previous is not None:\n"
        "        result.append(previous.value)\n"
        "        previous = previous.next_node\n"
        "    return result\n\n\n"
        'if __name__ == "__main__":\n'
        f"    print(reverse_linked_list({sample_values!r}))\n"
    )
    test = (
        "def test_reverse_linked_list():\n"
        "    mod = load_main()\n"
        f"    assert mod.reverse_linked_list({sample_values!r}) == {reversed_values!r}\n"
    )
    return ContextualExerciseSpec(
        topic_tag="algo_linked_list",
        target_code=code,
        expected_output=repr(reversed_values),
        test_code=test,
        problem_note=f"원서 p.{context.page}의 연결 리스트 포인터 조작·역순 변환 원리를 `ListNode`로 직접 구현합니다.",
        pitfalls=(
            "current.next_node = previous를 대입하기 전에 원래의 다음 노드(saved_next)를 임시 변수에 먼저 백업하지 않으면 나머지 리스트가 유실됩니다.",
        ),
    )


def _build_stack_deque_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    code = (
        "from collections import deque\n\n\n"
        "def is_valid_brackets_and_rotate(expression: str, steps: int) -> tuple[bool, list[int]]:\n"
        '    """스택으로 괄호 쌍 유효성을 검사하고 collections.deque로 O(1) 양방향 회전을 수행한다."""\n'
        '    pairs = {")": "(", "]": "[", "}": "{"}\n'
        "    stack: list[str] = []\n"
        "    valid = True\n"
        "    for char in expression:\n"
        "        if char in pairs.values():\n"
        "            stack.append(char)\n"
        "        elif char in pairs:\n"
        "            if not stack or stack.pop() != pairs[char]:\n"
        "                valid = False\n"
        "                break\n"
        "    valid = valid and not stack\n"
        "    buffer = deque([1, 2, 3, 4])\n"
        "    buffer.rotate(steps)\n"
        "    return valid, list(buffer)\n\n\n"
        'if __name__ == "__main__":\n'
        '    is_valid, rotated = is_valid_brackets_and_rotate("{[()]}", 1)\n'
        '    print(f"valid={is_valid}, rotated={rotated}")\n'
    )
    test = (
        "def test_is_valid_brackets_and_rotate():\n"
        "    mod = load_main()\n"
        '    assert mod.is_valid_brackets_and_rotate("{[()]}", 1) == (True, [4, 1, 2, 3])\n'
        '    assert mod.is_valid_brackets_and_rotate("{[(])}", 1)[0] is False\n'
    )
    return ContextualExerciseSpec(
        topic_tag="algo_stack_deque",
        target_code=code,
        expected_output="valid=True, rotated=[4, 1, 2, 3]",
        test_code=test,
        problem_note=f"원서 p.{context.page}의 스택·큐(데크) 자료구조 연산을 괄호 검증과 양방향 회전으로 실습합니다.",
        pitfalls=(
            "파이썬 list.pop(0)은 O(N) 메모리 이동이 발생하므로 큐 연산에는 반드시 양끝 연산이 O(1)인 collections.deque를 사용해야 합니다.",
        ),
    )


def _build_graph_bfs_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    code = (
        "from collections import deque\n\n\n"
        "def bfs_shortest_hops(adjacency: dict[int, list[int]], start: int, target: int) -> tuple[list[int], int]:\n"
        '    """인접 리스트 그래프에서 BFS(너비 우선 탐색) 방문 순서와 최단 간선 거리를 구한다."""\n'
        "    visited = {start}\n"
        "    queue = deque([(start, 0)])\n"
        "    order: list[int] = []\n"
        "    best_distance = -1\n"
        "    while queue:\n"
        "        node, distance = queue.popleft()\n"
        "        order.append(node)\n"
        "        if node == target and best_distance == -1:\n"
        "            best_distance = distance\n"
        "        for neighbor in adjacency.get(node, []):\n"
        "            if neighbor not in visited:\n"
        "                visited.add(neighbor)\n"
        "                queue.append((neighbor, distance + 1))\n"
        "    return order, best_distance\n\n\n"
        'if __name__ == "__main__":\n'
        "    graph = {1: [2, 3], 2: [4], 3: [4, 5], 4: [5], 5: []}\n"
        "    order, hops = bfs_shortest_hops(graph, 1, 5)\n"
        '    print(f"order={order}, hops={hops}")\n'
    )
    test = (
        "def test_bfs_shortest_hops():\n"
        "    mod = load_main()\n"
        "    graph = {1: [2, 3], 2: [4], 3: [4, 5], 4: [5], 5: []}\n"
        "    assert mod.bfs_shortest_hops(graph, 1, 5) == ([1, 2, 3, 4, 5], 2)\n"
    )
    return ContextualExerciseSpec(
        topic_tag="algo_graph_bfs",
        target_code=code,
        expected_output="order=[1, 2, 3, 4, 5], hops=2",
        test_code=test,
        problem_note=f"원서 p.{context.page}의 그래프·트리 탐색 맥락에 맞춰 큐 기반 BFS 방문 순서와 무가중치 최단 경로를 구현합니다.",
        pitfalls=(
            "BFS에서 노드를 큐에서 꺼낼 때가 아니라 큐에 넣을 때(enqueue 시점) visited에 추가해야 중복 삽입으로 인한 메모리 폭발을 막을 수 있습니다.",
        ),
    )


def _build_binary_search_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    target_value = 2 * context.context_seed + 1
    sorted_array = [1, 3, 5, 7, 9, 11, 13, 15]
    expected_index = sorted_array.index(target_value)
    code = (
        "from bisect import bisect_left\n\n\n"
        "def binary_search_index(sorted_numbers: list[int], target: int) -> int:\n"
        '    """정렬된 배열에서 이진 검색으로 target의 인덱스를 O(log N)에 탐색한다."""\n'
        "    index = bisect_left(sorted_numbers, target)\n"
        "    if index < len(sorted_numbers) and sorted_numbers[index] == target:\n"
        "        return index\n"
        "    return -1\n\n\n"
        'if __name__ == "__main__":\n'
        f"    found_index = binary_search_index({sorted_array!r}, {target_value})\n"
        f'    print(f"target={target_value}, index={{found_index}}")\n'
    )
    expected = f"target={target_value}, index={expected_index}"
    test = (
        "def test_binary_search_index():\n"
        "    mod = load_main()\n"
        f"    assert mod.binary_search_index({sorted_array!r}, {target_value}) == {expected_index}\n"
        f"    assert mod.binary_search_index({sorted_array!r}, 999) == -1\n"
    )
    return ContextualExerciseSpec(
        topic_tag="algo_binary_search",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 분할 탐색·알고리즘 최적화 원리에 맞춰 `bisect_left` 기반 이진 검색을 구현합니다.",
        pitfalls=(
            "bisect_left는 원소가 없을 때도 삽입 위치 인덱스를 반환하므로 반드시 경계 검사(index < len)와 값 일치 여부를 함께 확인해야 합니다.",
        ),
    )


def _rule_algo_domain(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if "알고리즘" not in context.book_name and not _ALGO_DOMAIN_RE.search(context.combined_text):
        return None
    if re.search(r"\bzip\s*\(|most_common|빈도|애너그램|Counter|해시", context.combined_text):
        return _build_hash_zip_spec(context)
    if re.search(r"연결\s*리스트|ListNode|노드.*뒤집|역순", context.combined_text):
        return _build_linked_list_spec(context)
    if re.search(r"스택|괄호|큐|데크|deque|우선순위\s*큐|힙|heapq", context.combined_text):
        return _build_stack_deque_spec(context)
    if re.search(r"그래프|DFS|BFS|최단\s*경로|다익스트라|백트래킹|트리|순회|이진\s*트리", context.combined_text, re.I):
        return _build_graph_bfs_spec(context)
    return _build_binary_search_spec(context)


def _build_abc_container_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    seed = context.context_seed
    code = (  # ---- 1
        "from collections.abc import Iterable\n\n\n"
        "class DeterministicBox:\n"
        '    """임의의 반복형(Iterable)을 받아 사본 리스트로 보관하고 비어 있을 때 LookupError를 발생시킨다."""\n\n'
        "    def __init__(self, items: Iterable[int]) -> None:\n"
        "        self._balls = list(items)\n\n"
        "    def loaded(self) -> bool:\n"
        "        return bool(self._balls)\n\n"
        "    def pick_last(self) -> int:\n"
        "        if not self._balls:\n"
        '            raise LookupError("empty container")\n'
        "        return self._balls.pop()\n\n"
        "    def inspect(self) -> tuple[int, ...]:\n"
        "        return tuple(sorted(self._balls))\n\n\n"
        "def verify_container_interface() -> tuple[tuple[int, ...], int, bool]:\n"
        f"    box = DeterministicBox(({seed + 3}, 1, {seed}))\n"
        "    snapshot = box.inspect()\n"
        "    picked = box.pick_last()\n"
        "    return snapshot, picked, box.loaded()\n\n\n"
        'if __name__ == "__main__":\n'
        "    snapshot, picked, loaded = verify_container_interface()\n"
        '    print(f"inspect={snapshot}, picked={picked}, loaded={loaded}")\n'
    )
    snapshot = tuple(sorted((seed + 3, 1, seed)))
    expected = f"inspect={snapshot}, picked={seed}, loaded=True"
    test = (
        "def test_verify_container_interface():\n"
        "    mod = load_main()\n"
        f"    assert mod.verify_container_interface() == ({snapshot!r}, {seed}, True)\n"
    )
    return ContextualExerciseSpec(
        topic_tag="py_abc_container",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 컨테이너 초기화(`list(iterable)`) 및 인터페이스 규약(`LookupError`, 불변 스냅샷 `tuple`)을 구현합니다.",
        pitfalls=(
            "인수로 받은 반복형을 self._balls = items로 그대로 참조하면 호출자의 원본 리스트가 함께 변경되는 앨리어싱 버그가 발생하므로 반드시 list(items)로 사본을 만들어야 합니다.",
        ),
    )


def _build_closure_decorator_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    seed = context.context_seed
    code = (
        "from functools import wraps\n\n\n"
        "def count_calls(func):\n"
        '    """클로저 상태(nonlocal calls)와 @wraps 메타데이터 보존을 결합한 호출 횟수 기록 데코레이터."""\n'
        "    calls = 0\n\n"
        "    @wraps(func)\n"
        "    def wrapper(*args, **kwargs):\n"
        "        nonlocal calls\n"
        "        calls += 1\n"
        "        wrapper.calls = calls\n"
        "        return func(*args, **kwargs)\n\n"
        "    wrapper.calls = 0\n"
        "    return wrapper\n\n\n"
        "@count_calls\n"
        "def add_offset(value: int) -> int:\n"
        f"    return value + {seed}\n\n\n"
        'if __name__ == "__main__":\n'
        "    first_result, second_result = add_offset(10), add_offset(20)\n"
        '    print(f"name={add_offset.__name__}, results={(first_result, second_result)}, calls={add_offset.calls}")\n'
    )
    expected = f"name=add_offset, results=({10 + seed}, {20 + seed}), calls=2"
    test = (
        "def test_count_calls_decorator():\n"
        "    mod = load_main()\n"
        '    assert mod.add_offset.__name__ == "add_offset"\n'
        f"    assert mod.add_offset(5) == {5 + seed}\n"
    )
    return ContextualExerciseSpec(
        topic_tag="py_closure_decorator",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 일급 함수·클로저(`nonlocal`)·`@functools.wraps` 데코레이터 동작을 직접 구현합니다.",
        pitfalls=(
            "클로저 내부에서 외부 자유 변수에 재대입(calls += 1)할 때 nonlocal 선언을 빠뜨리면 지역 변수로 간주되어 UnboundLocalError가 발생합니다.",
        ),
    )


def _build_generator_yield_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    upper_limit = 2 * context.context_seed + 1
    running_sums: list[int] = []
    accumulator = 0
    for number in range(1, upper_limit + 1, 2):
        accumulator += number
        running_sums.append(accumulator)
    code = (
        "from collections.abc import Iterator\n\n\n"
        "def windowed_sums(limit: int, step: int) -> Iterator[int]:\n"
        '    """전체 리스트를 메모리에 올리지 않고 yield로 누적 부분합을 지연 생성(Lazy Evaluation)한다."""\n'
        "    running_total = 0\n"
        "    for value in range(1, limit + 1, step):\n"
        "        running_total += value\n"
        "        yield running_total\n\n\n"
        'if __name__ == "__main__":\n'
        f"    generated_values = list(windowed_sums({upper_limit}, 2))\n"
        '    print(f"generated={generated_values}")\n'
    )
    expected = f"generated={running_sums}"
    test = (
        "def test_windowed_sums():\n"
        "    mod = load_main()\n"
        f"    assert list(mod.windowed_sums({upper_limit}, 2)) == {running_sums!r}\n"
    )
    return ContextualExerciseSpec(
        topic_tag="py_generator_yield",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 반복자 프로토콜 및 `yield` 제너레이터 지연 평가 메커니즘을 구현합니다.",
        pitfalls=(
            "제너레이터 객체는 한 번 끝까지 소비(exhaust)되면 두 번째 순회부터는 빈 결과를 내므로 재순회가 필요하면 이터러블 클래스를 정의해야 합니다.",
        ),
    )


def _build_datamodel_vector_spec(context: ExerciseContext) -> ContextualExerciseSpec:
    seed = context.context_seed
    y_sum = float(seed + 3)
    l1_norm = 3.0 + y_sum
    code = (
        "from dataclasses import dataclass\n\n\n"
        "@dataclass(frozen=True)\n"
        "class Vector2D:\n"
        '    """불변성(frozen=True), 벡터 덧셈(__add__), 크기 비교를 지원하는 파이썬 데이터 모델 클래스."""\n'
        "    x: float\n"
        "    y: float\n\n"
        '    def __add__(self, other: "Vector2D") -> "Vector2D":\n'
        "        return Vector2D(self.x + other.x, self.y + other.y)\n\n"
        "    def manhattan(self) -> float:\n"
        "        return abs(self.x) + abs(self.y)\n\n\n"
        'if __name__ == "__main__":\n'
        f"    combined_vector = Vector2D(1.0, {float(seed)}) + Vector2D(2.0, 3.0)\n"
        '    print(f"vec=({combined_vector.x}, {combined_vector.y}), l1={combined_vector.manhattan()}")\n'
    )
    expected = f"vec=(3.0, {y_sum}), l1={l1_norm}"
    test = (
        "def test_vector2d_datamodel():\n"
        "    mod = load_main()\n"
        f"    combined_vector = mod.Vector2D(1.0, {float(seed)}) + mod.Vector2D(2.0, 3.0)\n"
        f"    assert (combined_vector.x, combined_vector.y) == (3.0, {y_sum})\n"
        f"    assert combined_vector.manhattan() == {l1_norm}\n"
    )
    return ContextualExerciseSpec(
        topic_tag="py_datamodel_vector",
        target_code=code,
        expected_output=expected,
        test_code=test,
        problem_note=f"원서 p.{context.page}의 파이썬 데이터 모델과 불변 레코드(`@dataclass(frozen=True)` + 특별 메서드 `__add__`) 패턴을 구현합니다.",
        pitfalls=(
            "__add__ 같은 중위 연산자 특별 메서드는 피연산자(self)를 제자리 수정하지 않고 항상 새로운 인스턴스를 생성해 반환해야 합니다.",
        ),
    )


def _rule_python_core_domain(context: ExerciseContext) -> ContextualExerciseSpec | None:
    if context.book_name not in _PYTHON_CORE_BOOKS:
        return None
    if re.search(r"Tombola|ABC|Protocol|추상\s*베이스|인터페이스|서브타이핑|오버라이드|반복형.*초기화", context.combined_text, re.I):
        return _build_abc_container_spec(context)
    if re.search(r"데코레이터|클로저|nonlocal|일급\s*함수|wraps|고차\s*함수", context.combined_text):
        return _build_closure_decorator_spec(context)
    if re.search(r"제너레이터|yield|반복자|__iter__|__next__|itertools|코루틴|async|await", context.combined_text):
        return _build_generator_yield_spec(context)
    return _build_datamodel_vector_spec(context)


ALGO_PYTHON_RULES: tuple[ExerciseRule, ...] = (
    _rule_algo_domain,
    _rule_python_core_domain,
)

# ======== 노트 ========
# 1 PEP 8 CapWords 및 방어적 복사 컨테이너 규약
#   설명: 학습자 코드가 PEP 8 클래스 명명(DeterministicBox)과 반복형 인수의 방어적 복사(list(items))를 모범 사례로 익히도록 구성한다.
#   관련: https://peps.python.org/pep-0008/#class-names, 『전문가를 위한 파이썬』 Ch.13
#   개념: Defensive Copy · PEP 8 Naming
