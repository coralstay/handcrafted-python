# ==============================================================================
# @file: 파이토치-넘파이-판다스-사이킷런-핸드크래프티드-04_PyTorch_TensorImpl과_Autograd_엔진_002_pytorch_dynamic_autograd_graph_and_custom_function_test.py
# @path: practice/파이토치-넘파이-판다스-사이킷런-핸드크래프티드/04_PyTorch_TensorImpl과_Autograd_엔진/002_pytorch_dynamic_autograd_graph_and_custom_function/test.py
# @book: 《파이토치 넘파이 판다스 사이킷런 핸드크래프티드》
# ==============================================================================

# Forwarder for backward compatibility with unittest / doctree practice --check
import pathlib
import subprocess
import sys

if __name__ == "__main__":
    target = pathlib.Path(__file__).resolve().parent / "test_main.py"
    sys.exit(subprocess.call([sys.executable, str(target)]))
