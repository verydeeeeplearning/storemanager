"""마감 임박 알림 + 만료 처리 use case (PLAN_04 Phase 4 · SPEC §9.4·§6.3).

D-7/D-3 cron이 매칭 공고의 잔여일을 계산해 임박 알림을 보낸다(notify). 마감 경과 공고는
EXPIRED로 전이한다(만료 처리). 알림 채널/opt-out은 NotifyPort 구현이 존중한다(여기선 send만).

T3: 이 use case는 '알림'과 '만료 전이'까지만 — 제출/자격확정 경로는 존재하지 않는다(SPEC §9.4).
포트/도메인에만 의존.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from src.domain.entities.grant import ApplicationStatus
from src.domain.interfaces.ports import DeliveryResult, NotifyPort
from src.domain.services.grant_match import days_to_deadline

# D-n 알림 시점(잔여일).
DEADLINE_ALERT_DAYS = (7, 3)


@dataclass(frozen=True)
class DeadlineItem:
    """마감 점검 대상 — 공고ID·제목·마감일 문자열.

    ⚠️ 마감일 형식은 하나가 아니다 — 실 공고는 `2026-08-28` 도 쓴다.
       해석은 `grant_match.parse_apply_end` 하나가 한다(PLAN_54 C9 Phase 1).
    """

    grant_id: str
    title: str
    apply_end: str | None


@dataclass(frozen=True)
class DeadlineSweep:
    """마감 스윕 결과 — 보낸 알림 + 만료 전이된 공고ID."""

    notified: tuple[DeliveryResult, ...]
    expired: tuple[str, ...]


def notify_deadlines(
    *,
    items: Sequence[DeadlineItem],
    target: Any,
    notifier: NotifyPort,
    today: date,
    link: str,
    alert_days: tuple[int, ...] = DEADLINE_ALERT_DAYS,
) -> DeadlineSweep:
    """D-n 임박 알림 발송 + 마감 경과 공고 EXPIRED 전이."""
    notified: list[DeliveryResult] = []
    expired: list[str] = []
    for item in items:
        days = days_to_deadline(item.apply_end, today=today)
        if days is None:
            continue
        if days < 0:
            expired.append(item.grant_id)  # 만료 처리 → EXPIRED
            continue
        if days in alert_days:
            msg = {
                "type": "grant_deadline",
                "grant_id": item.grant_id,
                "title": item.title,
                "d_minus": days,
                "link": link,
            }
            notified.append(notifier.send(target, msg, "app"))
    return DeadlineSweep(notified=tuple(notified), expired=tuple(expired))


def expire_status() -> str:
    """만료 전이 상태값 — EXPIRED만 반환(제출/확정 상태는 부재, T3)."""
    return ApplicationStatus.EXPIRED.value
