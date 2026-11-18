# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-04_PyTorch_TensorImpl과_Autograd_엔진_001_pytorch_tensorimpl_storage_offset_and_strides_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/04_PyTorch_TensorImpl과_Autograd_엔진/001_pytorch_tensorimpl_storage_offset_and_strides/main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [4장. PyTorch 텐서 메모리 모델(TensorImpl)과 동적 Autograd 엔진]
# 001. PyTorch TensorImpl · StorageImpl C++ 구조체와 Contiguity 해부 (p.40 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 원서 원본 코드 (CPP) ---
# // PyTorch: c10/core/TensorImpl.h & StorageImpl.h
# struct C10_API TensorImpl : public c10::intrusive_ptr_target {
#  protected:
#   Storage storage_;
#   int64_t storage_offset_ = 0;
#   int64_t numel_ = 1;
#   caffe2::TypeMeta data_type_;
#   c10::SizesAndStrides sizes_and_strides_;
#   bool is_contiguous_ : 1;
# };
# (README.md에 수록된 위 원서 코드를 파이썬으로 해석·변환한 목표 코드를 보며 타이핑하세요.)
#
# --- 예상 실행 결과 ---
# same_ptr=True, strides=(1, 4), contiguous=False, offset=6


def main() -> None:
    # Step 1: (3, 4) 텐서를 transpose(0, 1)하여 untyped_storage().data_ptr() 일치 여부를 확인합니다.
    # Step 2: 전치 텐서의 stride(), is_contiguous(), 그리고 부분 슬라이스 base[1:, 2:]의 storage_offset()을 반환합니다.
    pass


if __name__ == "__main__":
    main()
