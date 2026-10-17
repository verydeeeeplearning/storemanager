"""스케줄 생성 use case — 제약 충족 draft + 가중치 동적조정 (PLAN_05 PEO-01 Phase 3).

SPEC §8.2 · §14.2.

핵심 불변식:
- 생성된 draft는 **근로기준법 위반 0건**(MUST). 각 배정 전에 결정적 룰엔진
  (`check_labor_constraints`)으로 검증하고, 위반을 만드는 배정은 채택하지 않는다.
- 기본 자율성 **L1(의견 제공)** — draft는 제안일 뿐 확정은 사람(L2, Phase 4).
- 직원별 **가중치·선호도**로 배정 우선순위를 동적 조정(현장제약 수용, D5).
- 인력 부족 슬롯은 **미충족(UnfilledSlot)** 으로 명시 + 대체 인력 추천.
- 룰엔진 입력 부족(프로필 부재) → InsufficientInputError. **LLM 추정 대체 금지**(사람 요청).

도메인 서비스(labor_constraints)와 포트에만 의존(Clean Arch). LLM/외부 호출 없음(결정적).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

from src.application.use_cases.collect_scheduling_input import SchedulingInput
from src.domain.entities.shift import (
    ConstraintViolation,
    ScheduleConflict,
    Shift,
    StaffingDemand,
    StaffPreference,
    StaffProfile,
    TimeWindow,
)
from src.domain.errors import InsufficientInputError
from src.domain.services.labor_constraints import (
    DEFAULT_LIMITS,
    LaborLimits,
    check_labor_constraints,
    detect_conflicts,
    required_break_minutes,
)
from src.domain.services.schedule_search import (
    DEFAULT_SEARCH_NODES,
    ScheduleSearchOutcome,
    SlotDemand,
    search_assignment,
)
from src.domain.value_objects.enums import AutonomyLevel


@dataclass(frozen=True)
class UnfilledSlot:
    """미충족 수요 슬롯 — 부족 인원 + 대체 인력 추천(제약으로 배제된 후보)."""

    window: TimeWindow
    shortfall: int
    suggested_substitutes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScheduleDraft:
    """스케줄 생성 결과(제안). autonomy_level L1 = 의견제공, 확정은 사람(L2)."""

    shifts: tuple[Shift, ...]
    unfilled: tuple[UnfilledSlot, ...]
    autonomy_level: AutonomyLevel
    violations: tuple[ConstraintViolation, ...]
    weights_applied: bool
    conflicts: tuple[ScheduleConflict, ...] = ()  # 중복배정·휴게미준수(항상 () 이어야 함)
    # 결원을 어떻게 판단했는지(RM-07). `unfilled`가 실제 불가능인지, 탐색을 못 끝낸 것인지 구분한다.
    search_outcome: ScheduleSearchOutcome = ScheduleSearchOutcome.GREEDY_COMPLETE
    search_nodes: int = 0

    @property
    def is_fully_staffed(self) -> bool:
        return not self.unfilled


def _eligible(windows: tuple[TimeWindow, ...], demand_window: TimeWindow) -> bool:
    """가용시간 중 하나가 수요 슬롯 전체를 포함하면 배정 가능."""
    return any(window.contains(demand_window) for window in windows)


def _overlaps(a: Shift, b: Shift) -> bool:
    """두 교대가 시간상 겹치는가(중복 배정 방지용)."""
    return a.start_at < b.end_at and b.start_at < a.end_at


def _rank_key(
    staff_id: str, pref: StaffPreference | None, demand_window: TimeWindow
) -> tuple[int, int, float, str]:
    """후보 정렬키(작을수록 우선): 선호 우선 → 기피 후순위 → 높은 가중치 → 안정 tiebreak."""
    prefers = pref is not None and any(w.overlaps(demand_window) for w in pref.preferred)
    avoids = pref is not None and any(w.overlaps(demand_window) for w in pref.avoid)
    weight = pref.weight if pref else 1.0
    return (0 if prefers else 1, 0 if not avoids else 1, -weight, staff_id)


def _make_shift(staff_id: str, window: TimeWindow, idx: int, limits: LaborLimits) -> Shift:
    """수요 슬롯을 채우는 교대 생성. 법정 휴게를 미리 배정해 휴게 위반을 원천 차단."""
    gross = round((window.end_at - window.start_at).total_seconds() / 3600, 6)
    return Shift(
        shift_id=f"draft-{idx}-{staff_id}",
        staff_id=staff_id,
        start_at=window.start_at,
        end_at=window.end_at,
        break_minutes=required_break_minutes(gross, limits=limits),
    )


def generate_schedule(
    *,
    scheduling_input: SchedulingInput,
    profiles: Mapping[str, StaffProfile],
    limits: LaborLimits = DEFAULT_LIMITS,
    max_search_nodes: int = DEFAULT_SEARCH_NODES,
) -> ScheduleDraft:
    """제약을 충족하는 스케줄 draft를 결정적으로 생성(위반 0 보장).

    탐욕 배정으로 모든 슬롯이 차면 그대로 쓴다. 못 채운 슬롯이 있으면 같은 제약으로 제한된 재배치를
    탐색한다. 탐색이 모두 채우면 그 배정을, 더 낫게 못 채우면 증명된 최대 충원을, 한도 안에서 끝내지
    못하면 지금까지의 최선을 돌려주며 어느 경우인지 `search_outcome`에 남긴다.

    가용시간 있는 직원에 프로필이 없으면 추정하지 않고 InsufficientInputError(사람 요청).
    """
    # 입력 부족 fail-closed: 가용시간 있는 직원은 프로필(연소자 여부)이 반드시 있어야 한다.
    for availability in scheduling_input.availabilities:
        if availability.staff_id not in profiles:
            raise InsufficientInputError(
                f"가용시간 직원 프로필 없음: {availability.staff_id} — 추정 금지, 사람 입력 필요"
            )

    pref_by_staff = {p.staff_id: p for p in scheduling_input.preferences}
    avail_by_staff = {a.staff_id: a.windows for a in scheduling_input.availabilities}

    assigned: dict[str, list[Shift]] = defaultdict(list)
    all_shifts: list[Shift] = []
    unfilled: list[UnfilledSlot] = []
    sorted_demands = _sorted_demands(scheduling_input.demands)
    ranked: list[tuple[str, ...]] = []

    for idx, demand in enumerate(sorted_demands):
        candidates = sorted(
            (sid for sid, windows in avail_by_staff.items() if _eligible(windows, demand.window)),
            key=lambda sid: _rank_key(sid, pref_by_staff.get(sid), demand.window),
        )
        ranked.append(tuple(candidates))
        filled = 0
        constrained_out: list[str] = []
        for staff_id in candidates:
            if filled >= demand.required_headcount:
                break
            shift = _make_shift(staff_id, demand.window, idx, limits)
            # 중복 배정 방지: 같은 직원의 기배정 교대와 시간이 겹치면 채택 거부.
            if any(_overlaps(shift, existing) for existing in assigned[staff_id]):
                constrained_out.append(staff_id)
                continue
            # 채택 전 결정적 검증: 이 배정이 위반을 만들면 채택하지 않는다.
            if check_labor_constraints(all_shifts + [shift], profiles=profiles, limits=limits):
                constrained_out.append(staff_id)
                continue
            assigned[staff_id].append(shift)
            all_shifts.append(shift)
            filled += 1
        if filled < demand.required_headcount:
            unfilled.append(
                UnfilledSlot(
                    window=demand.window,
                    shortfall=demand.required_headcount - filled,
                    suggested_substitutes=tuple(constrained_out),
                )
            )

    outcome, nodes = ScheduleSearchOutcome.GREEDY_COMPLETE, 0
    if unfilled:
        searched = search_assignment(
            [
                SlotDemand(idx, demand.window, demand.required_headcount, ranked[idx])
                for idx, demand in enumerate(sorted_demands)
            ],
            incumbent=[(_demand_index(shift), shift.staff_id) for shift in all_shifts],
            profiles=profiles,
            limits=limits,
            make_shift=lambda staff, window, index: _make_shift(staff, window, index, limits),
            node_budget=max_search_nodes,
        )
        nodes = searched.nodes
        if searched.filled > len(all_shifts):
            all_shifts = _shifts_from_assignment(
                searched.assignment, sorted_demands, ranked, limits
            )
            unfilled = _unfilled_from_assignment(searched.assignment, sorted_demands, ranked)
        if searched.complete:
            outcome = ScheduleSearchOutcome.SEARCH_COMPLETED
        elif searched.exhausted:
            outcome = ScheduleSearchOutcome.PROVEN_INFEASIBLE
        else:
            outcome = ScheduleSearchOutcome.SEARCH_INCOMPLETE

    # 최종 불변식 재확인 — violations·conflicts 모두 항상 빈 튜플이어야 한다(사후 보증).
    final_violations = check_labor_constraints(all_shifts, profiles=profiles, limits=limits)
    final_conflicts = detect_conflicts(all_shifts, limits=limits)
    return ScheduleDraft(
        shifts=tuple(all_shifts),
        unfilled=tuple(unfilled),
        autonomy_level=AutonomyLevel.L1,
        violations=final_violations,
        conflicts=final_conflicts,
        weights_applied=bool(scheduling_input.preferences),
        search_outcome=outcome,
        search_nodes=nodes,
    )


def _demand_index(shift: Shift) -> int:
    """`draft-{수요 번호}-{직원}` 형식의 교대 번호에서 수요 번호를 읽는다."""
    return int(shift.shift_id.split("-")[1])


def _shifts_from_assignment(
    assignment: tuple[tuple[int, str], ...],
    demands: list[StaffingDemand],
    ranked: list[tuple[str, ...]],
    limits: LaborLimits,
) -> list[Shift]:
    """탐색이 고른 (수요 번호, 직원)을 교대로 만든다. 순서는 수요 순서 다음 후보 순위다."""
    ordered = sorted(assignment, key=lambda item: (item[0], ranked[item[0]].index(item[1])))
    return [_make_shift(staff, demands[idx].window, idx, limits) for idx, staff in ordered]


def _unfilled_from_assignment(
    assignment: tuple[tuple[int, str], ...],
    demands: list[StaffingDemand],
    ranked: list[tuple[str, ...]],
) -> list[UnfilledSlot]:
    """탐색 배정에서 모자라는 수요. 대체 후보는 그 수요에 배정되지 않은 가용 직원이다."""
    assigned_to: dict[int, set[str]] = defaultdict(set)
    for idx, staff in assignment:
        assigned_to[idx].add(staff)
    result = []
    for idx, demand in enumerate(demands):
        shortfall = demand.required_headcount - len(assigned_to[idx])
        if shortfall > 0:
            result.append(
                UnfilledSlot(
                    window=demand.window,
                    shortfall=shortfall,
                    suggested_substitutes=tuple(
                        staff for staff in ranked[idx] if staff not in assigned_to[idx]
                    ),
                )
            )
    return result


def _sorted_demands(demands: tuple[StaffingDemand, ...]) -> list[StaffingDemand]:
    """수요를 시간순으로 안정 정렬(결정적 배정 순서)."""
    return sorted(demands, key=lambda d: (d.window.start_at, d.window.end_at))
