"""미완료 알림 use case — 마감 미수신 → 관리자 + 직원 (PLAN_03 Phase 4).

마감 cron이 미수신 manual check를 발견하면 관리자 대시보드(app)와 직원 모바일웹(magiclink)에
알린다. opt-out은 NotifyPort 구현이 존중한다(여기선 send만 호출). 포트에만 의존.
"""

from __future__ import annotations

from typing import Any

from src.domain.interfaces.ports import DeliveryResult, NotifyPort


def notify_missing(
    *,
    store_id: str,
    manual_id: str,
    staff_target: Any,
    admin_target: Any,
    notifier: NotifyPort,
    link: str,
) -> list[DeliveryResult]:
    """직원(모바일웹 링크) + 관리자(대시보드)에게 미완료 알림. 결과 목록 반환."""
    staff_msg = {
        "type": "manual_missing_staff",
        "store_id": store_id,
        "manual_id": manual_id,
        "link": link,
    }
    admin_msg = {"type": "manual_missing_admin", "store_id": store_id, "manual_id": manual_id}
    return [
        notifier.send(staff_target, staff_msg, "magiclink"),
        notifier.send(admin_target, admin_msg, "app"),
    ]
