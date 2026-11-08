"""합성 원천만 쓰는 Windows 평가 파일의 원자적 교체입니다."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any
from uuid import uuid4


def replace_json(path: Path, data: Any) -> None:
    pending = path.with_suffix(f".{uuid4()}.swap")
    pending.write_text(json.dumps(data), encoding="utf-8")
    # A Windows reader can briefly deny replacement. Retry only the metadata swap;
    # this never repeats an Agent run, model call or business effect.
    for attempt in range(40):
        try:
            pending.replace(path)
            return
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.005)
