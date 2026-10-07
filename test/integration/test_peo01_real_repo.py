"""PEO-01 영속 — 실 PostgresStateRepository(로컬 storeos-db)로 시드→생성→확정→영속.

fake가 가렸던 실 스키마 정합을 검증한다: staff 행은 staff 테이블, confirm_schedule은
shifts(복합 FK·store_id NOT NULL)와 audit_log에 실제로 적재되어야 한다. app role + RLS 경로.
직원 등록의 제품 경로는 api/invitations.py 라서 staff 행은 시드한다
(register_staff 는 2026-10-07 PLAN_70 에서 제거).
DB 미가용 시 graceful skip. PLAN_05 PEO-01 Phase 2·4.
"""

import uuid
from datetime import datetime

import pytest
from src.application.use_cases.collect_scheduling_input import collect_scheduling_input
from src.application.use_cases.confirm_schedule import confirm_schedule
from src.application.use_cases.generate_schedule import generate_schedule
from src.domain.entities.shift import (
    Availability,
    StaffingDemand,
    StaffPreference,
    StaffProfile,
    TimeWindow,
)
from src.domain.value_objects.enums import AutonomyLevel
from src.infrastructure.drivers.notify import InAppNotifyDriver

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.fakes import FakeActor
from test.support.staff_seed import staff_row

pytestmark = pytest.mark.integration


def _win(start_h: int, end_h: int) -> TimeWindow:
    return TimeWindow(
        start_at=datetime(2026, 6, 15, start_h, 0), end_at=datetime(2026, 6, 15, end_h, 0)
    )


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A1')",
        (DB_STORE_A, DB_TENANT_A),
    )


def test_peo01_confirm_persists_shifts_and_audit_on_real_pg(_seed, pg_repo, scope_a):
    pg_repo.insert("staff", staff_row(tenant_id=DB_TENANT_A), scope_a)
    si = collect_scheduling_input(
        availabilities=(Availability("a", (_win(9, 18),)),),
        preferences=(StaffPreference("a", weight=1.2, preferred=(_win(9, 18),)),),
        demands=(StaffingDemand(_win(9, 18), required_headcount=1),),
        store_rules_loaded=True,
        peak_from_pos=False,
    )
    draft = generate_schedule(scheduling_input=si, profiles={"a": StaffProfile("a")})
    assert draft.violations == ()

    mgr = FakeActor(id=str(uuid.uuid4()), role="store_mgr", tenant_id=DB_TENANT_A)
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: None)
    result = confirm_schedule(
        actor=mgr,
        draft=draft,
        repo=pg_repo,
        scope=scope_a,
        notifier=notifier,
        link="https://ml/s",
        store_id=DB_STORE_A,
    )
    assert len(result.committed_shifts) == 1
    assert result.autonomy_level is AutonomyLevel.L2

    # 실 PG에 commit된 shift·audit를 app role read로 확인(복합 FK·RLS 통과).
    shifts = pg_repo.query("shifts", {"status": "committed"}, scope_a)
    assert len(shifts) == 1
    assert shifts[0]["staff_id"] == "a"
    assert str(shifts[0]["store_id"]) == DB_STORE_A

    audits = pg_repo.query("audit_log", {"action": "schedule_confirm"}, scope_a)
    assert len(audits) == 1
    assert audits[0]["target"] == "schedule"
