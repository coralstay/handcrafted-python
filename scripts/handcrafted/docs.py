"""오프라인 파이썬 문서 조회 (표준 pydoc 사용).

scripts/hc doc <이름>          python3 -m pydoc <이름>   (예: itertools, collections.Counter, str.split)
scripts/hc doc --list <키워드>  python3 -m pydoc -k <키워드>
"""

from __future__ import annotations

import subprocess
import sys


def show(name: str) -> int:
    return subprocess.call([sys.executable, "-m", "pydoc", name])


def search(keyword: str) -> int:
    return subprocess.call([sys.executable, "-m", "pydoc", "-k", keyword])
