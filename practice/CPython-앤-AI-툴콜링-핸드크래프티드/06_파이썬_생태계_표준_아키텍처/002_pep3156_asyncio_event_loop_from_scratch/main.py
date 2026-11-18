# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-06_파이썬_생태계_표준_아키텍처_002_pep3156_asyncio_event_loop_from_scratch_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/06_파이썬_생태계_표준_아키텍처/002_pep3156_asyncio_event_loop_from_scratch/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [6장. 현대 파이썬 생태계 표준 (PEP 517/621 패키징 · asyncio · C-ABI)]
# 002. PEP 492 / PEP 3156 비동기 생태계(FastAPI·httpx·vLLM)의 코어: 미니 이벤트 루프 구현 (p.252 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 예상 실행 결과 ---
# A:1 -> B:1 -> A:2 -> B:2


def main() -> None:
    # Step 1: deque(coroutines)로 ready_queue를 초기화하고 큐가 빌 때까지 popleft()로 코루틴을 꺼냅니다.
    # Step 2: next(coro)로 산출된 이벤트를 기록하고 아직 끝나지 않은 코루틴은 큐 맨 뒤에 다시 넣습니다.
    pass


if __name__ == "__main__":
    main()
