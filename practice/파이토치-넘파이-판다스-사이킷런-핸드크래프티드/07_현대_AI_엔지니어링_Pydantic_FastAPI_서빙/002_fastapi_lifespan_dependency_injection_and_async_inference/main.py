# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-07_현대_AI_엔지니어링_Pydantic_FastAPI_서빙_002_fastapi_lifespan_dependency_injection_and_async_inference_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/07_현대_AI_엔지니어링_Pydantic_FastAPI_서빙/002_fastapi_lifespan_dependency_injection_and_async_inference/main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [7장. 현대 AI 엔지니어링 스택 — Pydantic v2 · FastAPI 비동기 서빙 · BPE & KV-Cache]
# 002. FastAPI 비동기 PyTorch 추론 서버와 ASGI 인메모리 테스트(`httpx`) (p.71 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 예상 실행 결과 ---
# status=200, score=3.0, label=1, invalid_status=422


def main() -> None:
    # Step 1: PredictRequest(길이 3 리스트 제약)와 PyTorch 내적 추론을 수행하는 /v1/predict 엔드포인트를 작성합니다.
    # Step 2: httpx.ASGITransport로 정상 요청(200, score=3.0)과 길이 위반 요청(422)을 비동기 테스트합니다.
    pass


if __name__ == "__main__":
    main()
