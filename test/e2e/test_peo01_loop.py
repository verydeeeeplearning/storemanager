"""PEO-01 운영 루프 — 등록(시드)→입력→생성→확정→공유 (Phase 5).

PLAN: PLAN_05 Phase 5 · SPEC §8.2 · PLAN_31 T8-F7 · PLAN_70 Phase 2 C3
수용 기준:
  - 입력→생성→확정→공유 전체 루프가 1개 capability에서 닫힘

telemetry 와 규칙 개선 제안 단계를 재던 `improve_scheduling` 은 호출처가 없어 2026-10-07
PLAN_70 에서 지웠다. 직원 등록은 `api/invitations.py` 가 소유하므로 이 시험은 `staff` 행만 시드한다.
"""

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

from test.fakes import FakeActor, FakeTenantScope, InMemoryStateRepository
from test.support.staff_seed import staff_row

pytestmark = [pytest.mark.e2e_loop]

_TENANT = "11111111-1111-1111-1111-111111111111"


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
    #    제품 경로는 api/invitations.py 라서 여기서는 행을 시드한다.
    repo.insert("staff", staff_row(tenant_id=_TENANT), scope)

    # 2) 입력 수집: 가용시간 + 가중치/선호(동적조정 입력).
    si = collect_scheduling_input(
        availabilities=(Availability("a", (_win(15, 9, 18),)),),
        preferences=(StaffPreference("a", weight=1.2, preferred=(_win(15, 9, 18),)),),
        demands=(StaffingDemand(_win(15, 9, 18), required_headcount=1),),
        store_rules_loaded=True,
        peak_from_pos=False,  # POS 부재 → USER-INPUT 대체(강등 표시)
    )
    assert "store_rules" not in si.missing

    # 3) 생성(L1 의견제공): 위반 0 보장.
    draft = generate_schedule(scheduling_input=si, profiles={"a": StaffProfile("a")})
    assert draft.violations == ()
    assert draft.autonomy_level is AutonomyLevel.L1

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
