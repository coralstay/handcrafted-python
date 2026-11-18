# ==============================================================================
# @file: CPython-앤-AI-툴콜링-핸드크래프티드-06_파이썬_생태계_표준_아키텍처_001_pep621_pyproject_and_entry_points_plugin_main.py
# @path: practice/CPython-앤-AI-툴콜링-핸드크래프티드/06_파이썬_생태계_표준_아키텍처/001_pep621_pyproject_and_entry_points_plugin/main.py
# @book: 《CPython 앤 AI 툴콜링 핸드크래프티드》
# ==============================================================================

# [6장. 현대 파이썬 생태계 표준 (PEP 517/621 패키징 · asyncio · C-ABI)]
# 001. PEP 517/518/621 pyproject.toml 생태계와 importlib.metadata 플러그인 디스커버리 (p.236 L1)
# 같은 폴더 README.md의 개념 해설과 목표 코드를 보며 직접 타이핑해서 완성해 보세요.
#
# --- 예상 실행 결과 ---
# version=0.1.0, hc_entrypoint=True


def main() -> None:
    # Step 1: importlib.metadata.version('handcrafted-python')으로 현재 프로젝트의 PEP 621 버전을 읽습니다.
    # Step 2: metadata.entry_points(group='console_scripts')에서 'hc' 명령어가 등록되어 있는지 확인합니다.
    pass


if __name__ == "__main__":
    main()
