"""마감 미수신 → 관리자 대시보드 + 직원 모바일웹 링크 (notify_send), opt-out.

PLAN: PLAN_03 Phase 4
GREEN: notify_missing이 직원(magiclink)·관리자(app)에 알림. opt-out 직원은 NotifyPort가 건너뜀.
"""

import pytest
from src.application.use_cases.notify_missing import notify_missing
from src.infrastructure.drivers.notify import InAppNotifyDriver

pytestmark = [pytest.mark.integration]


def test_manual_missing_notify():
    delivered: list = []
    driver = InAppNotifyDriver(deliver=lambda t, m, c: delivered.append(c), opt_out={"staff-1"})
    results = notify_missing(
        store_id="s1",
        manual_id="m1",
        staff_target={"id": "staff-1"},
        admin_target={"id": "admin-1"},
        notifier=driver,
        link="https://ml/abc",
    )
    by_target = {r.target_id: r.status for r in results}
    # 직원은 opt-out → 건너뜀, 관리자는 전달.
    assert by_target["staff-1"] == "skipped_opt_out"
    assert by_target["admin-1"] == "delivered"
    assert delivered == ["app"]  # 실제 전달은 관리자(app)만


def test_manual_missing_notify_both_when_not_opted_out():
    delivered: list = []
    driver = InAppNotifyDriver(deliver=lambda t, m, c: delivered.append(c))
    results = notify_missing(
        store_id="s1",
        manual_id="m1",
        staff_target={"id": "staff-9"},
        admin_target={"id": "admin-1"},
        notifier=driver,
        link="https://ml/xyz",
    )
    assert [r.status for r in results] == ["delivered", "delivered"]
    assert delivered == ["magiclink", "app"]  # 직원 모바일웹 + 관리자 대시보드
