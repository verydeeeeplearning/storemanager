"""계획서를 쓰면 **레지스트리에 꽂혔는가** (`PLAN_00_index.md §1.1`).

## 왜 이 센서가 필요한가

`AGENTS.md` 의 "다음 작업 찾기" 4단계는 **레지스트리에서 출발한다.** 그래서 계획서가
레지스트리에 없으면 그 작업은 라우팅에 **존재하지 않는다** — 파일이 있어도 아무도 못 찾는다.

이 실패는 이 레포에서 **두 번** 일어났다:

| 언제 | 무엇 |
|---|---|
| 2026-08-17 | `PLAN_48`·`PLAN_49` 행이 없어, 4단계가 **한 달 전 작업(PLAN_40 WP4)에 착지**했다 |
| 2026-08-19 | `PLAN_52` 가 6 Phase 를 구현·검증·push 하고도 행이 없었다 (인수인계 준비 중 발견) |

첫 번째 때 레지스트리에 *"계획서를 쓰는 것과 그것을 레지스트리에 꽂는 것은 별개의 일이다"*
라는 정정 문단이 추가됐다. **그리고 두 달 뒤 같은 일이 또 일어났다.**
🔒 주의로는 재발을 못 막는다 — 그것이 이 파일이 존재하는 이유다.

## 레지스트리가 쓰는 표기

행 id 는 단일(`| PLAN_49 |`)일 수도 **범위**(`| PLAN_05~05B |`·`| PLAN_08~23 |`)일 수도 있다.
범위를 펼치지 않으면 14개가 거짓 양성으로 뜬다.
"""

from __future__ import annotations

import re
from pathlib import Path

_PLANS_DIR = Path(__file__).resolve().parents[2] / "docs" / "plans"
_REGISTRY = _PLANS_DIR / "PLAN_00_index.md"

_PLAN_FILE = re.compile(r"^(PLAN_\d+[A-Z]?)_.*\.md$")
_ROW_ID = re.compile(r"^\|\s*(PLAN_\d+[A-Z]?)(?:~(\d+[A-Z]?))?\s*\|")

_FOLDED_INTO_NEIGHBOURING_ROWS = frozenset(
    {
        "PLAN_07",  # Phase 2 총괄 — 개별 행 대신 `PLAN_08~23` 묶음 행이 상태를 말한다
        "PLAN_32A",  # PLAN_32 의 하위 계획(인입 품질). 상태는 PLAN_32 행이 소유한다
        "PLAN_32B",  # PLAN_32 의 하위 계획(공식 코퍼스). 위와 같다
    }
)
"""자기 행이 없지만 **이웃 행이 상태를 소유하는** 계획서.

⚠️ 새 계획서를 여기 넣기 전에 물어라 — *"이 계획의 gate_status 를 누가 말하나?"* 에
답할 이웃 행이 실제로 있어야 한다. 없으면 행을 만드는 것이 맞다. 이 목록은 면제가 아니라
**소유권 이전 선언**이다.
"""


def _plan_ids_on_disk() -> set[str]:
    return {m.group(1) for p in _PLANS_DIR.glob("PLAN_*.md") if (m := _PLAN_FILE.match(p.name))}


def _registered_ids() -> set[str]:
    """행 id 를 펼쳐 반환한다. `PLAN_08~23` → PLAN_08 … PLAN_23."""
    covered: set[str] = set()
    for line in _REGISTRY.read_text(encoding="utf-8").splitlines():
        m = _ROW_ID.match(line)
        if m is None:
            continue
        start, end = m.group(1), m.group(2)
        covered.add(start)
        if end is None:
            continue
        lo = int(re.sub(r"\D", "", start))
        hi = int(re.sub(r"\D", "", end))
        covered.update(f"PLAN_{n:02d}" for n in range(lo, hi + 1))
        covered.add(f"PLAN_{end}" if end[0].isdigit() else end)
    return covered


def test_enumeration_is_not_vacuous() -> None:
    """양성 대조 — 어느 한쪽이 비면 아래 단언이 공허하게 통과한다.

    파일명 규칙이나 행 표기가 바뀌면 "누락 없음" 과 "아무것도 못 읽음" 이 같은 초록이 된다.
    """
    on_disk, registered = _plan_ids_on_disk(), _registered_ids()
    assert len(on_disk) >= 40, f"계획서를 {len(on_disk)}개만 찾았다 — 파일명 매칭이 깨졌다"
    assert len(registered) >= 40, f"레지스트리 행을 {len(registered)}개만 찾았다 — 행 매칭이 깨졌다"
    assert "PLAN_52" in registered, (
        "가장 최근 계획서가 레지스트리에서 안 보인다 — 이 센서 자체가 대상을 놓치고 있다"
    )


def test_every_plan_document_has_a_registry_row() -> None:
    """`docs/plans/PLAN_NN_*.md` 는 전부 레지스트리에 행이 있어야 한다."""
    unregistered = _plan_ids_on_disk() - _registered_ids() - _FOLDED_INTO_NEIGHBOURING_ROWS
    assert not unregistered, (
        f"계획서는 있는데 레지스트리 행이 없다: {sorted(unregistered)}.\n"
        "`docs/plans/PLAN_00_index.md §1.1 Active Plan Registry` 에 행을 추가하라 "
        "(`doc_status`·`implementation_status`·`gate_status`·`blocking_gate`·`next_action`). "
        "행이 없으면 `AGENTS.md` 의 결정론적 4단계가 이 계획을 **찾지 못한다** — "
        "파일이 있어도 라우팅에는 존재하지 않는다.\n"
        "이웃 행이 상태를 소유하는 하위 계획이라면 `_FOLDED_INTO_NEIGHBOURING_ROWS` 에 "
        "그 이웃을 주석으로 밝히고 등재하라."
    )


def test_folded_plans_still_exist() -> None:
    """면제 목록이 실물보다 오래 살아남지 않게 한다."""
    on_disk = _plan_ids_on_disk()
    stale = {name for name in _FOLDED_INTO_NEIGHBOURING_ROWS if name not in on_disk}
    assert not stale, (
        f"등재된 하위 계획 파일이 사라졌다: {sorted(stale)}. "
        "`_FOLDED_INTO_NEIGHBOURING_ROWS` 에서도 지워라 — "
        "남겨 두면 다음에 같은 번호가 재사용될 때 근거 없이 면제된다."
    )
