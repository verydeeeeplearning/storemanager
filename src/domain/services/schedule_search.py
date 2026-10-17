"""결원 슬롯의 제한된 재배치 탐색 (PLAN71 R3-A, RM-07).

한 번의 탐욕 배정은 선호가 높은 직원을 먼저 쓰기 때문에, 다시 배치하면 채울 수 있는 슬롯을 못
채울 수 있다. 이 모듈은 탐욕 결과를 출발점으로 삼아, 근로 제약을 그대로 지키면서 더 많은 슬롯을
채우는 배정이 있는지 깊이 우선으로 찾는다.

## 결과의 의미

- 모든 슬롯을 채운 배정을 찾으면 `complete`다.
- 탐색을 끝까지 했는데 더 나은 배정이 없으면 `exhausted`다. 이때의 최선 배정이 최대 충원이며,
  남은 슬롯은 근로 제약과 가용시간으로 실제 채울 수 없다는 증명이다.
- 노드 한도에 닿으면 둘 다 아니다. 찾은 최선만 돌려주고, 채울 수 없다고 말하지 않는다.

## 불변식

근로 제약은 직원별로 독립이고 교대를 더하면 위반이 줄지 않는다(단조). 그래서 후보 직원의
교대만 독립 검사기에 넣어도 전체 검사와 같고, 부분 배정에서 위반이면 그 가지는 더 볼 필요가 없다.
탐색은 제약을 풀지 않는다. 사용하는 검사기는 탐욕 배정과 같은 `check_labor_constraints`다.

도메인 서비스이며 외부 호출이 없고 결과가 결정적이다. 후보 순서는 호출자가 정한 순위를 따른다.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from src.domain.entities.shift import Shift, StaffProfile, TimeWindow
from src.domain.services.labor_constraints import LaborLimits, check_labor_constraints

DEFAULT_SEARCH_NODES = 20_000


class ScheduleSearchOutcome(StrEnum):
    """탐욕 배정 뒤 결원을 어떻게 판단했는지. 실제 불가능과 탐색 미완을 구분한다."""

    GREEDY_COMPLETE = "greedy_complete"
    SEARCH_COMPLETED = "search_completed"
    PROVEN_INFEASIBLE = "proven_infeasible"
    SEARCH_INCOMPLETE = "search_incomplete"


@dataclass(frozen=True)
class SlotDemand:
    """수요 하나. 후보는 호출자가 정한 우선순위 순서이며 탐색은 이 순서를 따른다."""

    index: int
    window: TimeWindow
    headcount: int
    candidates: tuple[str, ...]


@dataclass(frozen=True)
class SearchResult:
    assignment: tuple[tuple[int, str], ...]
    filled: int
    complete: bool
    exhausted: bool
    nodes: int


class _BudgetExhausted(Exception):
    pass


def _overlaps(a: Shift, b: Shift) -> bool:
    return a.start_at < b.end_at and b.start_at < a.end_at


def search_assignment(
    demands: Sequence[SlotDemand],
    *,
    incumbent: Sequence[tuple[int, str]],
    profiles: Mapping[str, StaffProfile],
    limits: LaborLimits,
    make_shift: Callable[[str, TimeWindow, int], Shift],
    node_budget: int,
) -> SearchResult:
    """`incumbent`보다 많이 채우는 배정을 찾는다. 없으면 `incumbent`를 그대로 돌려준다."""

    if node_budget < 0:
        raise ValueError("node budget cannot be negative")
    by_index = {demand.index: demand for demand in demands}
    total = sum(demand.headcount for demand in demands)
    # 후보가 적은 수요를 먼저 풀면 막다른 길을 일찍 알아챈다. 순서는 입력만으로 정해져 결정적이다.
    order = sorted(
        demands,
        key=lambda d: (len(d.candidates) - d.headcount, d.window.start_at, d.index),
    )
    ceiling = [min(d.headcount, len(d.candidates)) for d in order]
    suffix = [0] * (len(order) + 1)
    for position in range(len(order) - 1, -1, -1):
        suffix[position] = suffix[position + 1] + ceiling[position]

    best: list[tuple[int, str]] = sorted(incumbent)
    best_filled = len(best)
    nodes = 0
    assigned: dict[str, list[tuple[int, Shift]]] = {}
    chosen: list[tuple[int, str]] = []
    memo: dict[tuple[str, tuple[int, ...]], bool] = {}

    def feasible(staff: str, demand_index: int) -> bool:
        current = assigned.get(staff, [])
        key = (staff, tuple(sorted([index for index, _ in current] + [demand_index])))
        cached = memo.get(key)
        if cached is not None:
            return cached
        shift = make_shift(staff, by_index[demand_index].window, demand_index)
        shifts = [existing for _, existing in current]
        ok = not any(_overlaps(shift, existing) for existing in shifts) and not (
            check_labor_constraints([*shifts, shift], profiles=profiles, limits=limits)
        )
        memo[key] = ok
        return ok

    def record() -> None:
        nonlocal best, best_filled
        if len(chosen) > best_filled:
            best, best_filled = sorted(chosen), len(chosen)

    def visit(position: int, offset: int, picked: int) -> None:
        nonlocal nodes
        nodes += 1
        if nodes > node_budget:
            raise _BudgetExhausted
        if best_filled >= total:
            return
        if position == len(order):
            record()
            return
        demand = order[position]
        reachable = min(demand.headcount - picked, len(demand.candidates) - offset)
        if len(chosen) + reachable + suffix[position + 1] <= best_filled:
            return
        if picked == demand.headcount or offset == len(demand.candidates):
            visit(position + 1, 0, 0)
            return
        staff = demand.candidates[offset]
        if feasible(staff, demand.index):
            shift = make_shift(staff, demand.window, demand.index)
            assigned.setdefault(staff, []).append((demand.index, shift))
            chosen.append((demand.index, staff))
            visit(position, offset + 1, picked + 1)
            chosen.pop()
            assigned[staff].pop()
        visit(position, offset + 1, picked)

    # 재귀 깊이는 (수요 수 + 후보 수의 합)까지 간다. 큰 주간 입력에서 기본 한도를 넘지 않게 맞춘다.
    previous_limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(previous_limit, sum(len(d.candidates) + 1 for d in demands) + 200))
    exhausted = True
    try:
        visit(0, 0, 0)
    except _BudgetExhausted:
        exhausted = False
    finally:
        sys.setrecursionlimit(previous_limit)
    return SearchResult(
        assignment=tuple(best),
        filled=best_filled,
        complete=best_filled >= total,
        exhausted=exhausted,
        nodes=min(nodes, node_budget),
    )


__all__ = [
    "DEFAULT_SEARCH_NODES",
    "ScheduleSearchOutcome",
    "SearchResult",
    "SlotDemand",
    "search_assignment",
]
