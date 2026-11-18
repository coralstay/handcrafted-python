<!--
==============================================================================
@file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-07_현대_AI_엔지니어링_Pydantic_FastAPI_서빙_002_fastapi_lifespan_dependency_injection_and_async_inference_PITFALLS.md
@path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/07_현대_AI_엔지니어링_Pydantic_FastAPI_서빙/002_fastapi_lifespan_dependency_injection_and_async_inference/PITFALLS.md
@book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
==============================================================================
-->

# 주의할 점 (Pitfalls)

- PyTorch 역전파 시 기울기가 기본 누적(+=)되므로 학습 루프에서는 매 스텝 zero_grad() 호출과 평가 시 torch.no_grad() 적용을 확인해야 합니다.
