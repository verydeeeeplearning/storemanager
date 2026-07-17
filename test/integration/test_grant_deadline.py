"""D-7/D-3 마감 알림 + 만료 처리 (PLAN_04 Phase 4 · SPEC §9.4).

GREEN: 잔여일이 알림 시점(D-7·D-3)인 공고만 알림, 마감 경과는 EXPIRED 전이, 그 외는 무알림.
"""

from datetime import date

import pytest
from src.application.use_cases.notify_deadline import (
    DeadlineItem,
    expire_status,
    notify_deadlines,
)
from src.infrastructure.drivers.notify import InAppNotifyDriver

pytestmark = [pytest.mark.integration]

_TODAY = date(2026, 6, 24)


def test_deadline_alerts_and_expiry():
    sent: list = []
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: sent.append(m))
    items = [
        DeadlineItem("d7", "D-7 공고", "20260701"),  # 잔여 7 → 알림
        DeadlineItem("d3", "D-3 공고", "20260627"),  # 잔여 3 → 알림
        DeadlineItem("d5", "D-5 공고", "20260629"),  # 잔여 5 → 무알림
        DeadlineItem("past", "마감 경과", "20260620"),  # 음수 → 만료
        DeadlineItem("none", "마감 미상", None),  # None → 무시
    ]
    sweep = notify_deadlines(
        items=items,
        target={"id": "admin"},
        notifier=notifier,
        today=_TODAY,
        link="https://ml/grants",
    )
    notified_ids = {m["grant_id"] for m in sent}
    assert notified_ids == {"d7", "d3"}
    assert {m["d_minus"] for m in sent} == {7, 3}
    assert sweep.expired == ("past",)
    assert len(sweep.notified) == 2


def test_expire_status_is_expired_only():
    # 만료 전이는 EXPIRED만 — 제출/확정 상태로 가는 경로 없음(T3).
    assert expire_status() == "expired"
