# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-05_PyTorch_nn_Module_DataLoader와_학습루프_001_pytorch_nn_module_state_dict_buffers_and_hooks_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/05_PyTorch_nn_Module_DataLoader와_학습루프/001_pytorch_nn_module_state_dict_buffers_and_hooks/main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [5장. PyTorch nn.Module 내부 구조 · Hook · DataLoader · 학습 루프]
# 001. nn.Module (`_parameters` vs `_buffers`) 레지스트리와 Forward Hook 해부 (p.50 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 예상 실행 결과 ---
# params=['scale'], buffers=['running_mean'], hook_shape=(2, 3)


def main() -> None:
    # Step 1: nn.Parameter('scale')와 register_buffer('running_mean')을 가진 AffineWithRunningMean을 구현합니다.
    # Step 2: register_forward_hook으로 출력 텐서 shape를 캡처하고 named_parameters와 named_buffers 목록을 검증합니다.
    pass


if __name__ == "__main__":
    main()
