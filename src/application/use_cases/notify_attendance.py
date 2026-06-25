"""PEO-02 근태 알림 use case — 점주/대표 통지 (PLAN_35 §7 Phase 5).

직원의 근무 입력이 분류되면(submit_work_session) 점주·대표에게 NotifyPort로 알린다.
메시지는 도메인 빌더가 결정론으로 만들고, 본 use case는 수신자별 발송만 오케스트레이션한다.
opt-out 존중·결정적 순서(수신자 id 정렬)는 NotifyPort 어댑터/여기서 보장한다.

Clean Arch: NotifyPort(포트)·도메인에만 의존. StateRepository 불필요(영속은 submit_work_session).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from src.domain.entities.attendance import AttendanceRecord, WorkSession
from src.domain.interfaces.ports import DeliveryResult, NotifyPort
from src.domain.services.attendance_notice import build_attendance_message


def _target_id(target: Any) -> str:
    if isinstance(target, Mapping):
        return str(target.get("id") or target.get("user_id") or "")
    return str(getattr(target, "id", target))


def notify_attendance(
    *,
    session: WorkSession,
    record: AttendanceRecord,
    targets: Sequence[Any],
    notifier: NotifyPort,
    staff_name: str | None = None,
    link: str = "",
    channel: str = "app",
) -> tuple[DeliveryResult, ...]:
    """근태 기록을 점주/대표에게 통지. 수신자 id 정렬(결정적), 동일 메시지 발송."""
    message = build_attendance_message(session, record, staff_name=staff_name, link=link)
    ordered = sorted(targets, key=_target_id)
    return tuple(notifier.send(target, message, channel) for target in ordered)
