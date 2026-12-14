# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-05_PyTorch_nn_Module_DataLoader와_학습루프_003_pytorch_adamw_weight_decay_and_cosine_lr_scheduler_test_main.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/05_PyTorch_nn_Module_DataLoader와_학습루프/003_pytorch_adamw_weight_decay_and_cosine_lr_scheduler/test_main.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# [5장. PyTorch nn.Module 내부 구조 · Hook · DataLoader · 학습 루프]
# 003. AdamW 분리형 가중치 감쇠(Decoupled Weight Decay)와 표준 학습·검증 루프 (p.52 L1)
# pytest 표준에 맞춰 테스트를 작성해 검증하세요 (pytest test_main.py).
import importlib.util
import pathlib
import sys

try:
    import pytest
except ImportError:
    pytest = None

HERE = pathlib.Path(__file__).resolve().parent


def _is_untouched_stub() -> bool:
    src = (HERE / "main.py").read_text(encoding="utf-8")
    code_lines = [line.strip() for line in src.splitlines() if line.strip() and not line.strip().startswith("#")]
    return code_lines == ["def main() -> None:", "pass", 'if __name__ == "__main__":', "main()"]


def load_main():
    """같은 폴더의 main.py를 모듈로 동적 로드한다 (미작성 스켈레톤이면 pytest.skip)."""
    if _is_untouched_stub():
        if pytest is not None:
            pytest.skip("TODO: main.py에 목표 코드를 타이핑하여 실습을 완성하세요.")
    spec = importlib.util.spec_from_file_location("kata_main", HERE / "main.py")
    if spec is None or spec.loader is None:
        raise ImportError("main.py를 로드할 수 없습니다.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# --- 추천 검증 테스트 ---
def test_train_with_adamw_and_verify():
    mod = load_main()
    converged, f_loss, pred_val = mod.train_with_adamw_and_verify()
    assert converged is True
    assert f_loss < 0.1
    assert pred_val == 5.0


if __name__ == "__main__":
    if pytest is not None:
        sys.exit(pytest.main([__file__]))
    else:
        for name, func in list(globals().items()):
            if name.startswith("test_") and callable(func):
                func()
        print("OK")
