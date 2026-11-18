<!--
==============================================================================
@file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-06_PyTorch_Transformer_Attention과_LoRA_002_pytorch_scaled_dot_product_and_causal_multihead_attention_PITFALLS.md
@path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/06_PyTorch_Transformer_Attention과_LoRA/002_pytorch_scaled_dot_product_and_causal_multihead_attention/PITFALLS.md
@book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
==============================================================================
-->

# 주의할 점 (Pitfalls)

- PyTorch 역전파 시 기울기가 기본 누적(+=)되므로 학습 루프에서는 매 스텝 zero_grad() 호출과 평가 시 torch.no_grad() 적용을 확인해야 합니다.
