"""R-1 평가 증거를 run마다 한 줄로 요약한다.

종료 상태, 실패 분류, 도구 호출 수, 보류 사유를 보여 준다.
"""

from __future__ import annotations

import collections
import glob
import json
import re
import sys
from pathlib import Path

_CODES = re.compile(r'reason_codes\\?": \[([^\]]*)\]')
_SERVICE_PREFIXES = ("manager_", "memory_")


def describe(path: str) -> str:
    evidence = json.loads(Path(path).read_text(encoding="utf-8"))
    calls = evidence["model_calls"]
    names = collections.Counter(t["name"] for c in calls for t in c["tool_calls"])
    service = sum(n for name, n in names.items() if name.startswith(_SERVICE_PREFIXES))
    answers = sum(n for name, n in names.items() if name == "manager_answer")
    withheld: list[str] = []
    for call in calls:
        text = json.dumps(call.get("last_input") or {}, ensure_ascii=False)
        for match in _CODES.findall(text):
            withheld.append(match.replace("\\", "").replace('"', ""))
    blocks = [c["reason"] for c in calls if c["decision"] == "BLOCK"]
    run = evidence["runs"][0] if evidence["runs"] else {}
    failure = json.loads(run["last_failure"])["failure_class"] if run.get("last_failure") else None
    published = [m["text"] for m in evidence["messages"] if m["role"] == "assistant"]
    kind = "-"
    if published:
        kind = "보류안내" if "보류 사유 코드" in published[-1] else "답변"
    stage = Path(path).parent.name[:6]
    return (
        f"{stage} {evidence['label'][:4]} {evidence['case']}{evidence['rep']} "
        f"run={run.get('status')} fail={failure} calls={len(calls)} service_tools={service} "
        f"answer_calls={answers} withheld={withheld} blocks={blocks} -> {kind}"
    )


def main() -> int:
    pattern = sys.argv[1] if len(sys.argv) > 1 else "stage[12]/*-?-?.json"
    base = sys.argv[2] if len(sys.argv) > 2 else "."
    for path in sorted(glob.glob(f"{base}/{pattern}")):
        print(describe(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
