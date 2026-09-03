"""이슈 하나를 읽어 자동 대응을 기동할지 판정한다 (PLAN_62 Phase 6 · `.infra` §12.5).

입력은 `gh issue view --json labels,comments,body` 의 출력이고, 출력은 워크플로가 읽는
`$GITHUB_OUTPUT` 항목 셋(`attempt`·`branch`·`verdict`)이다.

## 🔴 판정 자체는 여기 없다

이 스크립트는 **읽고 세는 일**만 한다. 기동 여부는 `src.domain.ops.remediation.decide` 가
정하고, 그것은 순수 함수라 단위 테스트가 전부 덮는다. 규칙을 여기로 옮기면 라벨 게이팅과
시도 상한이 **CI 에서만 실행되는 코드**가 되고, 그러면 아무도 그것을 다시 돌려 보지 않는다.

## ⚠️ 시도는 코멘트로 센다

`.infra` §12.5 가 "이슈 코멘트/라벨로 시도 횟수 추적" 이라고 정했다. 워크플로가 시도마다
표지 코멘트를 남기고 여기서 그것을 센다.

🔒 **성공한 시도만 세면 안 된다.** 계속 실패하는 이슈가 영원히 재시도된다. 그래서 표지는
결과와 무관하게 남고(`if: always()`), 여기서는 표지의 **개수**만 본다.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.domain.ops.defect import DEFECT_LABEL_PREFIX  # noqa: E402
from src.domain.ops.remediation import decide  # noqa: E402

#: 워크플로가 시도마다 남기는 표지. 이 문자열을 바꾸면 과거 시도가 **세어지지 않는다.**
ATTEMPT_MARKER = "<!-- storeos-remediation-attempt -->"


def _label_names(payload: Mapping[str, Any]) -> tuple[str, ...]:
    raw = payload.get("labels")
    if not isinstance(raw, list):
        return ()
    names: list[str] = []
    for item in raw:
        # `gh` 는 객체를 주지만 다른 경로로 온 입력이 문자열일 수 있다.
        if isinstance(item, Mapping):
            name = item.get("name")
        else:
            name = item
        if isinstance(name, str):
            names.append(name)
    return tuple(names)


def _attempt_count(payload: Mapping[str, Any]) -> int:
    raw = payload.get("comments")
    if not isinstance(raw, list):
        return 0
    return sum(
        1
        for item in raw
        if isinstance(item, Mapping) and ATTEMPT_MARKER in str(item.get("body", ""))
    )


def _fingerprint(labels: Sequence[str]) -> str:
    """`defect:<fingerprint>` 라벨에서 지문을 꺼낸다.

    ⚠️ 없으면 빈 문자열을 돌려준다. 지어내지 않는다. 지문이 없는 이슈는 이 자동화가
    만든 것이 아니므로 `decide` 가 `unusable_fingerprint` 로 떨어뜨린다.
    """
    for label in labels:
        if label.startswith(DEFECT_LABEL_PREFIX):
            return label[len(DEFECT_LABEL_PREFIX) :].strip()
    return ""


def _emit(values: Mapping[str, str]) -> None:
    lines = [f"{key}={value}" for key, value in values.items()]
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with Path(target).open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    # 🔒 로컬에서도 읽히도록 stdout 에도 적는다. CI 전용 출력만 쓰면 손으로 돌려 볼 수 없고,
    #    돌려 볼 수 없는 게이트는 고칠 때마다 CI 를 한 번씩 태워야 한다.
    print("\n".join(lines))


def main(argv: Sequence[str]) -> int:
    if len(argv) != 2:
        print("usage: remediation_gate.py <issue.json>", file=sys.stderr)
        return 2

    payload = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    labels = _label_names(payload)
    decision = decide(
        labels=labels,
        attempts=_attempt_count(payload),
        fingerprint=_fingerprint(labels),
    )
    _emit(
        {
            "attempt": "true" if decision.should_attempt else "false",
            "branch": decision.branch or "",
            "verdict": decision.verdict.value,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
