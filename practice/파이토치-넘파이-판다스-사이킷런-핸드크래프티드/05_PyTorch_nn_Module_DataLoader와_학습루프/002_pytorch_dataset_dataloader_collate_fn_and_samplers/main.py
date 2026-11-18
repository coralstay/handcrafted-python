# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-05_PyTorch_nn_Module_DataLoader와_학습루프_002_pytorch_dataset_dataloader_collate_fn_and_samplers_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/05_PyTorch_nn_Module_DataLoader와_학습루프/002_pytorch_dataset_dataloader_collate_fn_and_samplers/main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [5장. PyTorch nn.Module 내부 구조 · Hook · DataLoader · 학습 루프]
# 002. 가변 길이 시퀀스 동적 패딩(Dynamic Padding) `collate_fn`과 DataLoader (p.51 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 예상 실행 결과 ---
# batch_shape=(3, 4), valid_tokens=[2, 4, 1]


def main() -> None:
    # Step 1: 가변 길이 토큰 리스트를 반환하는 TokenSequenceDataset과 dynamic_pad_collate 함수를 작성합니다.
    # Step 2: DataLoader에서 첫 배치의 input_ids shape가 (3, 4)이고 attention_mask 합계가 [2, 4, 1]인지 확인합니다.
    pass


if __name__ == "__main__":
    main()
