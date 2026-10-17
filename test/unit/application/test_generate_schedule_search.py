"""한 번의 탐욕 배정을 최종 결원 판단으로 쓰지 않는다 (PLAN71 R3-A, RM-07).

## 무엇을 고정하나

- 탐욕 배정이 못 채운 슬롯이 있어도 다시 배치하면 채울 수 있는 입력(반례)을, 제한된 탐색이 채운다.
- 결과는 세 가지로 구분한다. 탐욕으로 충분했는지, 탐색이 채웠는지, 채울 수 없음을 증명했는지,
  한도 안에서 끝내지 못했는지. 한도 안에서 끝내지 못한 것을 "채울 수 없음"으로 말하지 않는다.
- 어느 경우에도 근로 제약을 푸는 일은 없다. 결과 교대는 독립 검사기를 통과한다.
- 작은 입력에서는 전수 탐색한 최대 충원과 같아야 한다(독립 기준).
"""

from __future__ import annotations

import itertools
import random
from datetime import datetime

from src.application.use_cases.collect_scheduling_input import SchedulingInput
from src.application.use_cases.generate_schedule import (
    ScheduleSearchOutcome,
    generate_schedule,
)
from src.domain.entities.shift import (
    Availability,
    Shift,
    StaffingDemand,
    StaffPreference,
    StaffProfile,
    TimeWindow,
)
from src.domain.services.labor_constraints import (
    DEFAULT_LIMITS,
    check_labor_constraints,
    required_break_minutes,
)


def win(start_h: int, end_h: int, *, day: int = 15) -> TimeWindow:
    return TimeWindow(
        start_at=datetime(2026, 6, day, start_h, 0), end_at=datetime(2026, 6, day, end_h, 0)
    )


def make_shift_for_oracle(person: str, window: TimeWindow, index: int) -> Shift:
    gross = round((window.end_at - window.start_at).total_seconds() / 3600, 6)
    return Shift(
        shift_id=f"oracle-{index}-{person}",
        staff_id=person,
        start_at=window.start_at,
        end_at=window.end_at,
        break_minutes=required_break_minutes(gross, limits=DEFAULT_LIMITS),
    )


def profiles(*ids: str) -> dict[str, StaffProfile]:
    return {staff: StaffProfile(staff) for staff in ids}


def plan(draft) -> dict[tuple[int, int], str]:
    """(시작 시, 종료 시) -> 배정된 직원들. 같은 슬롯에 둘 이상이면 이름을 정렬해 잇는다."""
    result: dict[tuple[int, int], list[str]] = {}
    for shift in draft.shifts:
        result.setdefault((shift.start_at.hour, shift.end_at.hour), []).append(shift.staff_id)
    return {key: "+".join(sorted(value)) for key, value in result.items()}


# ── 해가 있는 반례를 탐색이 채운다 ───────────────────────────────────────────────────────


def preference_blocked_input() -> SchedulingInput:
    """선호가 높은 A를 먼저 쓰면 두 번째 슬롯을 채울 사람이 없어진다. B에게 첫 슬롯을 주면 된다."""
    return SchedulingInput(
        availabilities=(Availability("a", (win(9, 15),)), Availability("b", (win(9, 13),))),
        preferences=(StaffPreference("a", weight=2.0), StaffPreference("b", weight=1.0)),
        demands=(
            StaffingDemand(win(9, 13), required_headcount=1),
            StaffingDemand(win(11, 15), required_headcount=1),
        ),
    )


def test_a_greedy_dead_end_is_resolved_by_search():
    draft = generate_schedule(
        scheduling_input=preference_blocked_input(), profiles=profiles("a", "b")
    )

    assert draft.unfilled == () and draft.is_fully_staffed
    assert plan(draft) == {(9, 13): "b", (11, 15): "a"}
    assert draft.search_outcome is ScheduleSearchOutcome.SEARCH_COMPLETED
    assert draft.violations == () and draft.conflicts == ()


def test_among_complete_assignments_the_search_keeps_the_stronger_preference():
    """완전한 배정이 여럿이면 탐욕이 쓰던 우선순위(선호, 가중치)를 탐색도 그대로 따른다."""
    si = SchedulingInput(
        availabilities=(
            Availability("a", (win(9, 15),)),
            Availability("b", (win(9, 13),)),
            Availability("c", (win(9, 13),)),
        ),
        preferences=(
            StaffPreference("a", weight=3.0),
            StaffPreference("b", weight=2.0),
            StaffPreference("c", weight=1.0),
        ),
        demands=(
            StaffingDemand(win(9, 13), required_headcount=1),
            StaffingDemand(win(11, 15), required_headcount=1),
        ),
    )

    draft = generate_schedule(scheduling_input=si, profiles=profiles("a", "b", "c"))

    assert plan(draft) == {(9, 13): "b", (11, 15): "a"}
    assert draft.search_outcome is ScheduleSearchOutcome.SEARCH_COMPLETED


def test_the_search_result_passes_the_independent_labor_checker():
    draft = generate_schedule(
        scheduling_input=preference_blocked_input(), profiles=profiles("a", "b")
    )

    assert check_labor_constraints(draft.shifts, profiles=profiles("a", "b")) == ()


def test_a_complete_greedy_result_is_kept_as_is_without_searching():
    si = SchedulingInput(
        availabilities=(Availability("a", (win(9, 18),)), Availability("b", (win(9, 18),))),
        preferences=(StaffPreference("a", weight=1.0), StaffPreference("b", weight=2.0)),
        demands=(StaffingDemand(win(9, 18), required_headcount=1),),
    )

    draft = generate_schedule(scheduling_input=si, profiles=profiles("a", "b"))

    assert plan(draft) == {(9, 18): "b"}
    assert draft.search_outcome is ScheduleSearchOutcome.GREEDY_COMPLETE
    assert draft.search_nodes == 0


# ── 채울 수 없음은 증명했을 때만 말한다 ──────────────────────────────────────────────────


def test_a_real_shortage_is_reported_as_proven_infeasible():
    si = SchedulingInput(
        availabilities=(Availability("a", (win(9, 18),)),),
        demands=(StaffingDemand(win(9, 18), required_headcount=2),),
    )

    draft = generate_schedule(scheduling_input=si, profiles=profiles("a"))

    assert draft.search_outcome is ScheduleSearchOutcome.PROVEN_INFEASIBLE
    assert [(item.shortfall) for item in draft.unfilled] == [1]
    assert plan(draft) == {(9, 18): "a"}


def test_when_it_cannot_be_filled_the_search_still_fills_as_many_slots_as_possible():
    """탐욕은 3칸 중 1칸만 채운다. 다시 배치하면 2칸을 채우고, 3칸 전부는 불가능하다."""
    si = SchedulingInput(
        availabilities=(Availability("a", (win(9, 13),)), Availability("b", (win(9, 12),))),
        preferences=(StaffPreference("a", weight=2.0), StaffPreference("b", weight=1.0)),
        demands=(
            StaffingDemand(win(9, 12), required_headcount=1),
            StaffingDemand(win(10, 13), required_headcount=1),
            StaffingDemand(win(10, 13), required_headcount=1),
        ),
    )

    draft = generate_schedule(scheduling_input=si, profiles=profiles("a", "b"))

    assert len(draft.shifts) == 2
    assert sum(item.shortfall for item in draft.unfilled) == 1
    assert draft.search_outcome is ScheduleSearchOutcome.PROVEN_INFEASIBLE


def test_a_search_that_runs_out_of_budget_never_claims_impossibility():
    draft = generate_schedule(
        scheduling_input=preference_blocked_input(),
        profiles=profiles("a", "b"),
        max_search_nodes=1,
    )

    assert draft.search_outcome is ScheduleSearchOutcome.SEARCH_INCOMPLETE
    # 한도 때문에 못 채운 것이므로 부족 슬롯은 남기되, 불가능 판정은 하지 않는다.
    assert draft.unfilled != ()
    assert draft.violations == () and draft.conflicts == ()


def test_the_same_input_always_gives_the_same_draft():
    first = generate_schedule(
        scheduling_input=preference_blocked_input(), profiles=profiles("a", "b")
    )
    second = generate_schedule(
        scheduling_input=preference_blocked_input(), profiles=profiles("a", "b")
    )

    assert first == second


# ── 근로 제약은 풀리지 않는다 ───────────────────────────────────────────────────────────


def test_a_slot_that_would_break_the_consecutive_day_rule_stays_unfilled():
    si = SchedulingInput(
        availabilities=(Availability("a", tuple(win(9, 18, day=day) for day in range(8, 15))),),
        demands=tuple(
            StaffingDemand(win(9, 18, day=day), required_headcount=1) for day in range(8, 15)
        ),
    )

    draft = generate_schedule(scheduling_input=si, profiles=profiles("a"))

    assert len(draft.shifts) == 6
    assert [item.window.start_at.day for item in draft.unfilled] == [14]
    assert draft.search_outcome is ScheduleSearchOutcome.PROVEN_INFEASIBLE
    assert check_labor_constraints(draft.shifts, profiles=profiles("a")) == ()


# ── 독립 기준: 전수 탐색한 최대 충원과 같다 ────────────────────────────────────────────


def random_input(seed: int) -> tuple[SchedulingInput, list[str]]:
    rng = random.Random(seed)
    staff = ["a", "b", "c"][: rng.randint(2, 3)]
    slots = [(9, 12), (10, 13), (11, 14), (12, 15), (9, 15), (13, 16)]
    demands = tuple(
        StaffingDemand(win(*rng.choice(slots)), required_headcount=1)
        for _ in range(rng.randint(2, 5))
    )
    availabilities = []
    for person in staff:
        windows = tuple(win(*slot) for slot in slots if rng.random() < 0.6)
        if windows:
            availabilities.append(Availability(person, windows))
    preferences = tuple(
        StaffPreference(person, weight=float(rng.randint(1, 3))) for person in staff
    )
    return (
        SchedulingInput(
            availabilities=tuple(availabilities), demands=demands, preferences=preferences
        ),
        staff,
    )


def oracle_best_fill(si: SchedulingInput, staff_profiles) -> int:
    """모든 배정 조합을 직접 훑어 근로 제약을 지키는 최대 충원 칸 수를 구한다."""
    demands = si.demands
    options = []
    for demand in demands:
        eligible = [
            a.staff_id
            for a in si.availabilities
            if any(w.contains(demand.window) for w in a.windows)
        ]
        options.append([None, *eligible])
    best = 0
    for choice in itertools.product(*options):
        shifts = [
            make_shift_for_oracle(person, demands[index].window, index)
            for index, person in enumerate(choice)
            if person is not None
        ]
        by_person: dict[str, list] = {}
        for shift in shifts:
            by_person.setdefault(shift.staff_id, []).append(shift)
        if any(
            a.start_at < b.end_at and b.start_at < a.end_at
            for group in by_person.values()
            for a, b in itertools.combinations(group, 2)
        ):
            continue
        if check_labor_constraints(shifts, profiles=staff_profiles, limits=DEFAULT_LIMITS):
            continue
        best = max(best, len(shifts))
    return best


def test_search_matches_the_exhaustive_oracle_on_small_random_inputs():
    checked = improved = 0
    for seed in range(60):
        si, staff = random_input(seed)
        if not si.availabilities:
            continue
        staff_profiles = profiles(*[a.staff_id for a in si.availabilities])
        draft = generate_schedule(scheduling_input=si, profiles=staff_profiles)
        expected = oracle_best_fill(si, staff_profiles)

        assert len(draft.shifts) == expected, f"seed {seed}"
        assert draft.search_outcome is not ScheduleSearchOutcome.SEARCH_INCOMPLETE, f"seed {seed}"
        assert (draft.unfilled == ()) == (expected == len(si.demands)), f"seed {seed}"
        assert draft.violations == () and draft.conflicts == (), f"seed {seed}"
        checked += 1
        improved += draft.search_outcome is ScheduleSearchOutcome.SEARCH_COMPLETED
    assert checked >= 40
    assert improved >= 1, (
        "탐욕이 막히는 반례가 한 번도 나오지 않으면 이 비교는 탐색을 시험하지 않는다"
    )
