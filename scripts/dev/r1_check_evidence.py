"""평가 실행 증거(JSON)의 일관성 검사 결과를 파일마다 출력한다 (PLAN71 R0).

판정 규칙은 `src/infrastructure/evaluation/run_evidence.py`가 정본이다. 이 스크립트는 파일을
찾아 읽고 결과를 표로 보여 줄 뿐이다. `integrity` 항목이 하나라도 있으면 종료 코드 1이다.

    uv run --frozen --no-sync python scripts/dev/r1_check_evidence.py <증거 폴더>...
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.infrastructure.evaluation.run_evidence import (  # noqa: E402
    check_run_evidence,
    load_evidence,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="+", type=Path)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    totals: Counter[str] = Counter()
    integrity = 0
    files = [
        path
        for root in args.directories
        for path in sorted(root.rglob("*-?-?.json"))
        if "first-run-" not in str(path)
    ]
    for path in files:
        findings = check_run_evidence(load_evidence(path))
        integrity += sum(1 for f in findings if f.severity == "integrity")
        totals.update(f.code for f in findings)
        label = ", ".join(f"{f.severity}:{f.code}" for f in findings) or "-"
        print(f"{path.parent.name}/{path.name}: {label}")
    print(f"\n파일 {len(files)}건, 항목별 건수: {dict(sorted(totals.items()))}")
    return 1 if integrity else 0


if __name__ == "__main__":
    raise SystemExit(main())
