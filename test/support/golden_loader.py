"""golden 코퍼스 로더 — JSON 디렉터리 → GoldenDoc[] (PLAN_32B §3).

2026-10-07 PLAN_70 B5: `src/` 에서 import 하는 곳이 없고 `test/unit/okf/test_golden_runner.py` 만
써서 `test/support/` 아래로 옮겼다(품질 평가 러너 `domain/services/golden_runner.py` 는 `src/` 에
남는다).

각 *.json = {"form": str, "held_out": bool, "content_list": [parse 블록...]}. 형태별 1파일.
실제 golden셋(공개 법령·공고·합성 표/이미지)을 언어중립 JSON으로 보관·확장한다.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.domain.services.golden_runner import GoldenDoc


def load_golden_dir(path: str | Path) -> list[GoldenDoc]:
    """디렉터리의 *.json(파일명 정렬)을 GoldenDoc 목록으로 로드."""
    docs: list[GoldenDoc] = []
    for file in sorted(Path(path).glob("*.json")):
        data = json.loads(file.read_text(encoding="utf-8"))
        docs.append(
            GoldenDoc(
                form=data["form"],
                content_list=data["content_list"],
                held_out=bool(data.get("held_out", False)),
            )
        )
    return docs
