"""PEO-01 전체 운영 루프 — 등록→입력→생성→확정→공유→telemetry→Learn (Phase 5).

PLAN: PLAN_05 Phase 5 · SPEC §8.2 · PLAN_31 T8-F7·T12-F9
수용 기준:
  - 입력→생성→확정→공유 전체 루프가 1개 capability에서 닫힘
  - telemetry(작성시간 절감) 최소 필드 스키마 + 규칙 개선 propose(approval_required)
  - PEO-01 eval 차원 rule_constraint_satisfied = binary, 위반 즉시 FAIL
"""

from datetime import datetime

import pytest
from src.application.use_cases.collect_scheduling_input import collect_scheduling_input
from src.application.use_cases.confirm_schedule import confirm_schedule
from src.application.use_cases.generate_schedule import ScheduleDraft, generate_schedule
from src.application.use_cases.improve_scheduling import (
    SchedulingTelemetry,
    improve_scheduling,
    rule_constraint_satisfied_grade,
    schedule_draft_event,
)
from src.application.use_cases.register_staff import register_staff
from src.domain.entities.shift import (
    Availability,
    ConstraintCode,
    ConstraintViolation,
    StaffingDemand,
    StaffPreference,
    StaffProfile,
    TimeWindow,
)
from src.domain.errors import InvalidValue
from src.domain.value_objects.enums import AutonomyLevel
from src.infrastructure.drivers.notify import InAppNotifyDriver

from test.fakes import FakeActor, FakeTenantScope, InMemoryStateRepository

pytestmark = [pytest.mark.e2e_loop]

_TENANT = "11111111-1111-1111-1111-111111111111"

# T12-F9 최소 필드 스키마.
_DRAFT_EVENT_FIELDS = {
    "event_type",
    "tenant_id",
    "run_id",
    "policy_snapshot_hash",
    "draft_generation_ms",
    "constraint_violations_found",
    "staff_preference_weight_applied",
}
_IMPROVE_EVENT_FIELDS = {
    "event_type",
    "tenant_id",
    "run_id",
    "policy_snapshot_hash",
    "proposed_rule_ref",
    "approval_required",
}


def _win(day: int, start_h: int, end_h: int) -> TimeWindow:
    return TimeWindow(
        start_at=datetime(2026, 6, day, start_h, 0),
        end_at=datetime(2026, 6, day, end_h, 0),
    )


def test_peo01_full_loop():
    repo = InMemoryStateRepository()
    scope = FakeTenantScope(_TENANT)
    mgr = FakeActor(id="mgr1", role="store_mgr", tenant_id=_TENANT)

    # 1) 등록: 고용 직원 + 본인 동의(개인정보보호법 게이트).
    register_staff(
        staff_id="a",
        name="김직원",
        employment_status="employed",
        self_consent_ref="consent:a",
        repo=repo,
        scope=scope,
    )

    # 2) 입력 수집: 가용시간 + 가중치/선호(동적조정 입력).
    si = collect_scheduling_input(
        availabilities=(Availability("a", (_win(15, 9, 18),)),),
        preferences=(StaffPreference("a", weight=1.2, preferred=(_win(15, 9, 18),)),),
        demands=(StaffingDemand(_win(15, 9, 18), required_headcount=1),),
        store_rules_loaded=True,
        peak_from_pos=False,  # POS 부재 → USER-INPUT 대체(강등 표시)
    )
    assert "store_rules" not in si.missing

    # 3) 생성(L1 의견제공): 위반 0 보장 + eval 차원 PASS.
    draft = generate_schedule(scheduling_input=si, profiles={"a": StaffProfile("a")})
    assert draft.violations == ()
    assert draft.autonomy_level is AutonomyLevel.L1
    assert rule_constraint_satisfied_grade(draft) == "PASS"

    # 4) 확정(L2, store_mgr+) + 직원 모바일웹 공유.
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: None)
    result = confirm_schedule(
        actor=mgr,
        draft=draft,
        repo=repo,
        scope=scope,
        notifier=notifier,
        link="https://ml/s",
        store_id="s1",
    )
    assert len(result.committed_shifts) == 1
    assert result.autonomy_level is AutonomyLevel.L2

    # 5) telemetry(작성시간 절감) — 최소 필드 스키마 + 위반 0.
    draft_ev = schedule_draft_event(
        draft=draft,
        tenant_id=_TENANT,
        run_id="run-1",
        policy_snapshot_hash="snap-1",
        draft_generation_ms=42,
    )
    assert set(draft_ev) >= _DRAFT_EVENT_FIELDS
    assert draft_ev["constraint_violations_found"] == 0
    assert draft_ev["staff_preference_weight_applied"] is True

    # 6) Learn: 반복 미충족 telemetry → 규칙 개선 제안(propose→approve, 자동 commit 0).
    telem = [
        SchedulingTelemetry(
            tenant_id=_TENANT,
            run_id=f"r{i}",
            policy_snapshot_hash="snap",
            draft_generation_ms=40,
            constraint_violations_found=0,
            staff_preference_weight_applied=True,
            unfilled_slots=1,
            demand_slots=1,
        )
        for i in range(3)
    ]
    captured: dict = {}

    def _propose(event):
        captured.update(event)
        return "pw-sched-1"

    proposals = improve_scheduling(telemetry=telem, propose=_propose)
    assert proposals == ["pw-sched-1"]
    assert set(captured) >= _IMPROVE_EVENT_FIELDS
    assert captured["approval_required"] is True  # LLM 자동 commit 금지
    assert "근로기준법" not in captured["proposed_rule_ref"]  # 법은 개선 대상 아님


def test_rule_constraint_dimension_is_binary_fail_on_violation():
    """eval 차원: 위반이 1건이라도 있으면 즉시 FAIL(binary, 단락)."""
    bad = ScheduleDraft(
        shifts=(),
        unfilled=(),
        autonomy_level=AutonomyLevel.L1,
        violations=(
            ConstraintViolation(ConstraintCode.WEEKLY_HOURS_EXCEEDED, "a", "주 54h", "제53조"),
        ),
        weights_applied=False,
    )
    assert rule_constraint_satisfied_grade(bad) == "FAIL"


def test_telemetry_not_null_contract():
    """telemetry run_id/tenant_id/policy_snapshot_hash NOT NULL 위반 → InvalidValue."""
    draft = ScheduleDraft(
        shifts=(),
        unfilled=(),
        autonomy_level=AutonomyLevel.L1,
        violations=(),
        weights_applied=False,
    )
    with pytest.raises(InvalidValue):
        schedule_draft_event(
            draft=draft,
            tenant_id="",
            run_id="r",
            policy_snapshot_hash="s",
            draft_generation_ms=1,
        )


def test_no_proposal_when_insufficient_samples():
    """표본 부족(<3)이면 개선 제안하지 않음(노이즈 방지)."""
    telem = [
        SchedulingTelemetry(
            tenant_id=_TENANT,
            run_id="r0",
            policy_snapshot_hash="snap",
            draft_generation_ms=40,
            constraint_violations_found=0,
            staff_preference_weight_applied=True,
            unfilled_slots=1,
            demand_slots=1,
        )
    ]
    assert improve_scheduling(telemetry=telem, propose=lambda _e: "x") == []
