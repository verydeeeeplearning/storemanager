"""스케줄 확정 + 공유 — store_mgr+ 권한, 위반0 draft만, commit→직원 알림, audit.

PLAN: PLAN_05 Phase 4 · SPEC §8.2 · §5.4
수용 기준:
  - 1-click 확정(L2/R3, store_mgr+ 권한) → notify_send 직원 모바일웹
  - 확정 전 사람 승인(권한 게이트) + audit
  - 위반 있는 스케줄은 확정 불가(maker≠checker 안전장치)
"""

from datetime import datetime

import pytest
from src.application.use_cases.collect_scheduling_input import SchedulingInput
from src.application.use_cases.confirm_schedule import confirm_schedule
from src.application.use_cases.generate_schedule import ScheduleDraft, generate_schedule
from src.domain.entities.shift import (
    Availability,
    ConflictCode,
    ConstraintCode,
    ConstraintViolation,
    ScheduleConflict,
    Shift,
    StaffingDemand,
    StaffProfile,
    TimeWindow,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.value_objects.enums import AutonomyLevel
from src.infrastructure.drivers.notify import InAppNotifyDriver

from test.fakes import FakeActor, FakeTenantScope, InMemoryStateRepository

pytestmark = [pytest.mark.integration]

_TENANT = "11111111-1111-1111-1111-111111111111"


def _win(start_h: int, end_h: int) -> TimeWindow:
    return TimeWindow(
        start_at=datetime(2026, 6, 15, start_h, 0),
        end_at=datetime(2026, 6, 15, end_h, 0),
    )


def _valid_draft() -> ScheduleDraft:
    si = SchedulingInput(
        availabilities=(Availability("a", (_win(9, 18),)),),
        demands=(StaffingDemand(_win(9, 18), required_headcount=1),),
    )
    return generate_schedule(scheduling_input=si, profiles={"a": StaffProfile("a")})


def _setup():
    repo = InMemoryStateRepository()
    scope = FakeTenantScope(_TENANT)
    sent: list[tuple] = []
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: sent.append((t, m, c)))
    return repo, scope, notifier, sent


def test_store_mgr_confirms_commits_and_notifies():
    """store_mgr 확정 → 교대 commit + 직원 인앱 알림 + audit, autonomy L2."""
    repo, scope, notifier, sent = _setup()
    actor = FakeActor(id="mgr1", role="store_mgr", tenant_id=_TENANT)
    result = confirm_schedule(
        actor=actor,
        draft=_valid_draft(),
        repo=repo,
        scope=scope,
        notifier=notifier,
        link="https://ml/sched",
        store_id="s1",
    )
    assert len(result.committed_shifts) == 1
    assert len(repo.query("shifts", {}, scope)) == 1
    assert result.committed_shifts[0]["status"] == "committed"
    assert len(result.notified) == 1
    assert result.notified[0].status == "delivered"
    assert len(sent) == 1  # 직원에게 실제 전달
    assert result.audit["action"] == "schedule_confirm"
    assert result.autonomy_level is AutonomyLevel.L2


def test_staff_cannot_confirm():
    """staff 권한은 확정 불가(PermissionDenied) — 커밋·알림 모두 발생 안 함."""
    repo, scope, notifier, sent = _setup()
    staff_actor = FakeActor(id="s1", role="staff", tenant_id=_TENANT)
    with pytest.raises(PermissionDenied):
        confirm_schedule(
            actor=staff_actor,
            draft=_valid_draft(),
            repo=repo,
            scope=scope,
            notifier=notifier,
            link="https://ml/sched",
            store_id="s1",
        )
    assert repo.query("shifts", {}, scope) == []  # 미커밋
    assert sent == []  # 미알림


def test_violating_draft_cannot_be_confirmed():
    """위반 있는 draft는 확정 불가(InvalidValue) — 안전장치(maker≠checker)."""
    repo, scope, notifier, _ = _setup()
    actor = FakeActor(id="mgr1", role="store_mgr", tenant_id=_TENANT)
    bad_shift = Shift(
        shift_id="x",
        staff_id="a",
        start_at=datetime(2026, 6, 15, 9, 0),
        end_at=datetime(2026, 6, 15, 18, 0),
        break_minutes=0,
    )
    bad_draft = ScheduleDraft(
        shifts=(bad_shift,),
        unfilled=(),
        autonomy_level=AutonomyLevel.L1,
        violations=(
            ConstraintViolation(ConstraintCode.INSUFFICIENT_BREAK, "a", "휴게 0<60", "제54조"),
        ),
        weights_applied=False,
    )
    with pytest.raises(InvalidValue):
        confirm_schedule(
            actor=actor,
            draft=bad_draft,
            repo=repo,
            scope=scope,
            notifier=notifier,
            link="https://ml/sched",
            store_id="s1",
        )
    assert repo.query("shifts", {}, scope) == []  # 위반 스케줄 미커밋


def test_double_booked_draft_cannot_be_confirmed():
    """중복배정(conflicts) 있는 draft도 확정 불가(InvalidValue)."""
    repo, scope, notifier, _ = _setup()
    actor = FakeActor(id="mgr1", role="store_mgr", tenant_id=_TENANT)
    shift = Shift(
        shift_id="x",
        staff_id="a",
        start_at=datetime(2026, 6, 15, 9, 0),
        end_at=datetime(2026, 6, 15, 18, 0),
        break_minutes=60,
    )
    draft = ScheduleDraft(
        shifts=(shift,),
        unfilled=(),
        autonomy_level=AutonomyLevel.L1,
        violations=(),
        weights_applied=False,
        conflicts=(ScheduleConflict(ConflictCode.DOUBLE_BOOKING, "a", "중복"),),
    )
    with pytest.raises(InvalidValue):
        confirm_schedule(
            actor=actor,
            draft=draft,
            repo=repo,
            scope=scope,
            notifier=notifier,
            link="https://ml/sched",
            store_id="s1",
        )
    assert repo.query("shifts", {}, scope) == []


def test_admin_roles_can_confirm():
    """tenant/platform 등 admin role도 확정 가능(store_mgr+)."""
    for role in ("tenant", "platform"):
        repo, scope, notifier, _ = _setup()
        actor = FakeActor(id=f"{role}1", role=role, tenant_id=_TENANT)
        result = confirm_schedule(
            actor=actor,
            draft=_valid_draft(),
            repo=repo,
            scope=scope,
            notifier=notifier,
            link="https://ml/sched",
            store_id="s1",
        )
        assert len(result.committed_shifts) == 1
