"""스케줄 생성 — 제약 충족 draft + 가중치 동적조정 + 미충족 명시 + 입력부족 사람요청.

PLAN: PLAN_05 Phase 3 · SPEC §8.2 · §14.2
수용 기준:
  - 제약 충족 Shift[] draft 생성(근로기준법 위반 0 보장)
  - 직원별 가중치·선호도 반영(동적 조정)
  - 인력 부족 시 미충족 슬롯 명시 + 대체 추천
  - 룰엔진 입력 부족 시 사람 요청(LLM 추정 금지)
"""

from datetime import datetime

import pytest
from src.application.use_cases.collect_scheduling_input import SchedulingInput
from src.application.use_cases.generate_schedule import generate_schedule
from src.domain.entities.shift import (
    Availability,
    StaffingDemand,
    StaffPreference,
    StaffProfile,
    TimeWindow,
)
from src.domain.errors import InsufficientInputError
from src.domain.services.labor_constraints import check_labor_constraints
from src.domain.value_objects.enums import AutonomyLevel

pytestmark = [pytest.mark.integration]


def _win(start_h: int, end_h: int, *, day: int = 15) -> TimeWindow:
    return TimeWindow(
        start_at=datetime(2026, 6, day, start_h, 0),
        end_at=datetime(2026, 6, day, end_h, 0),
    )


def test_generated_draft_has_zero_violations():
    """성인 1명 09-18 슬롯 → 배정 1건, 위반 0(독립 재검증), 완전 충원."""
    si = SchedulingInput(
        availabilities=(Availability("a", (_win(9, 18),)),),
        demands=(StaffingDemand(_win(9, 18), required_headcount=1),),
    )
    draft = generate_schedule(scheduling_input=si, profiles={"a": StaffProfile("a")})
    assert len(draft.shifts) == 1
    assert draft.violations == ()
    assert draft.is_fully_staffed is True
    # 독립 재검증: 산출 draft를 룰엔진에 다시 통과시켜도 위반 0
    assert check_labor_constraints(draft.shifts, profiles={"a": StaffProfile("a")}) == ()


def test_higher_weight_assigned_first():
    """동일 가용·헤드카운트 1 → 가중치 높은 직원 우선 배정(동적 조정, D5)."""
    si = SchedulingInput(
        availabilities=(Availability("a", (_win(9, 18),)), Availability("b", (_win(9, 18),))),
        preferences=(StaffPreference("a", weight=1.0), StaffPreference("b", weight=2.0)),
        demands=(StaffingDemand(_win(9, 18), required_headcount=1),),
    )
    draft = generate_schedule(
        scheduling_input=si, profiles={"a": StaffProfile("a"), "b": StaffProfile("b")}
    )
    assert {s.staff_id for s in draft.shifts} == {"b"}  # 높은 가중치
    assert draft.weights_applied is True


def test_preferred_window_prioritized():
    """선호 직원의 staff_id가 알파벳상 뒤('z')라도 선호 로직이 타이브레이크를 이김."""
    si = SchedulingInput(
        availabilities=(Availability("a", (_win(9, 13),)), Availability("z", (_win(9, 13),))),
        preferences=(StaffPreference("a"), StaffPreference("z", preferred=(_win(9, 13),))),
        demands=(StaffingDemand(_win(9, 13), required_headcount=1),),
    )
    draft = generate_schedule(
        scheduling_input=si, profiles={"a": StaffProfile("a"), "z": StaffProfile("z")}
    )
    assert {s.staff_id for s in draft.shifts} == {"z"}  # 선호가 'a'<'z' 타이브레이크를 이김


def test_avoid_window_deprioritized():
    """기피(avoid) 구간을 가진 직원은 후순위 — staff_id상 앞이라도 다른 직원 우선."""
    si = SchedulingInput(
        availabilities=(Availability("a", (_win(9, 13),)), Availability("b", (_win(9, 13),))),
        preferences=(StaffPreference("a", avoid=(_win(9, 13),)), StaffPreference("b")),
        demands=(StaffingDemand(_win(9, 13), required_headcount=1),),
    )
    draft = generate_schedule(
        scheduling_input=si, profiles={"a": StaffProfile("a"), "b": StaffProfile("b")}
    )
    assert {s.staff_id for s in draft.shifts} == {"b"}  # 'a' 기피 → 'b' 우선


def test_no_double_booking_on_overlapping_demands():
    """겹치는 두 수요에 단일 직원만 가용 → 중복배정 없이 두 번째 슬롯 미충족."""
    si = SchedulingInput(
        availabilities=(Availability("a", (_win(9, 21),)),),
        demands=(
            StaffingDemand(_win(9, 17), required_headcount=1),
            StaffingDemand(_win(13, 21), required_headcount=1),  # 13~17 겹침
        ),
    )
    draft = generate_schedule(scheduling_input=si, profiles={"a": StaffProfile("a")})
    assert len(draft.shifts) == 1  # 동시에 두 교대 배정 안 함
    assert draft.conflicts == ()  # 중복배정 0
    assert len(draft.unfilled) == 1  # 겹치는 두 번째 슬롯은 미충족
    assert "a" in draft.unfilled[0].suggested_substitutes


def test_understaffed_marks_unfilled_slot():
    """수요 2명인데 가용 1명 → 미충족 슬롯(shortfall 1) 명시."""
    si = SchedulingInput(
        availabilities=(Availability("a", (_win(9, 18),)),),
        demands=(StaffingDemand(_win(9, 18), required_headcount=2),),
    )
    draft = generate_schedule(scheduling_input=si, profiles={"a": StaffProfile("a")})
    assert draft.is_fully_staffed is False
    assert len(draft.unfilled) == 1
    assert draft.unfilled[0].shortfall == 1


def test_constraint_excludes_minor_and_suggests_substitute():
    """연소자만 가용한 9h 슬롯 → 제약(1일 7h 초과)으로 배제, 미충족 + 대체 추천."""
    si = SchedulingInput(
        availabilities=(Availability("minor", (_win(9, 18),)),),
        demands=(StaffingDemand(_win(9, 18), required_headcount=1),),
    )
    draft = generate_schedule(
        scheduling_input=si, profiles={"minor": StaffProfile("minor", is_minor=True)}
    )
    assert draft.shifts == ()  # 위반 배정 채택 안 함
    assert draft.violations == ()  # 위반 0 유지(배정 자체를 안 함)
    assert len(draft.unfilled) == 1
    assert "minor" in draft.unfilled[0].suggested_substitutes  # 대체 추천에 노출


def test_insufficient_input_raises_no_llm_fallback():
    """가용시간 직원에 프로필 부재 → InsufficientInputError(추정 금지)."""
    si = SchedulingInput(
        availabilities=(Availability("ghost", (_win(9, 18),)),),
        demands=(StaffingDemand(_win(9, 18), required_headcount=1),),
    )
    with pytest.raises(InsufficientInputError):
        generate_schedule(scheduling_input=si, profiles={})  # 'ghost' 프로필 없음


def test_default_autonomy_is_l1_opinion():
    """기본 자율성은 L1(의견 제공) — 확정은 사람(L2, Phase 4)."""
    si = SchedulingInput(
        availabilities=(Availability("a", (_win(9, 18),)),),
        demands=(StaffingDemand(_win(9, 18), required_headcount=1),),
    )
    draft = generate_schedule(scheduling_input=si, profiles={"a": StaffProfile("a")})
    assert draft.autonomy_level is AutonomyLevel.L1
