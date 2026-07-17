"""본사 커스텀 매뉴얼 버전 배포(L2).

PLAN: PLAN_03 Phase 4
GREEN: distribute_manual이 admin 권한으로 버전을 올려 대상 매장에 배포. 비-admin은 거부.
"""

import pytest
from src.application.use_cases.distribute_manual import distribute_manual
from src.domain.entities.manual import ChecklistItem, Manual
from src.domain.errors import PermissionDenied

pytestmark = [pytest.mark.integration]


def _manual() -> Manual:
    return Manual(
        id="m1",
        tenant_id="t1",
        space="홀",
        slot="오픈",
        items=(ChecklistItem("i1", "점등", required=True),),
        version=2,
    )


def test_manual_distribute_version(make_actor):
    admin = make_actor(role="tenant", actor_id="hq-1")
    new_manual, targets = distribute_manual(
        actor=admin, manual=_manual(), target_store_ids=["s1", "s2"]
    )
    assert new_manual.version == 3  # 버전 증가(추적 가능)
    assert targets == ["s1", "s2"]

    # 비-admin(직원)은 배포 거부(L2 게이트).
    staff = make_actor(role="staff", actor_id="staff-1")
    with pytest.raises(PermissionDenied):
        distribute_manual(actor=staff, manual=_manual(), target_store_ids=["s1"])
