"""같은 주제·수신자의 실제 발송 이력으로 재알림 횟수와 간격을 판단합니다.

호출자는 테넌트·매장·원인·요청 행동·수신자가 같은 발송 성공 이력만 전달합니다.
한 알림의 채널별 기록과 재시도는 한 번으로 셉니다. 준비·실패·결과 불명은 성공이
아닙니다. 이 판단은 업무 카드의 표시나 도달·열람 사실을 바꾸지 않습니다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from src.domain.errors import InvalidValue


@dataclass(frozen=True)
class ReminderPolicy:
    # 인계에서 위임된 임시 기본값입니다. 실제 접촉 결과로 평가한 뒤 조정합니다.
    max_repeats: int = 2
    minimum_interval: timedelta = timedelta(hours=6)

    @classmethod
    def from_limits(cls, limits: Mapping[str, int]) -> ReminderPolicy:
        interval = limits.get("notification_reminder_interval_seconds", 21600)
        if not isinstance(interval, int) or isinstance(interval, bool) or interval <= 0:
            raise InvalidValue("notification reminder interval must be positive integer seconds")
        return cls(
            max_repeats=limits.get("max_notification_reminders", 2),
            minimum_interval=timedelta(seconds=interval),
        )

    def __post_init__(self) -> None:
        if (
            not isinstance(self.max_repeats, int)
            or isinstance(self.max_repeats, bool)
            or self.max_repeats < 0
        ):
            raise InvalidValue("reminder repeat limit must be a non-negative integer")
        if not isinstance(self.minimum_interval, timedelta) or self.minimum_interval <= timedelta(
            0
        ):
            raise InvalidValue("reminder interval must be positive")


@dataclass(frozen=True)
class ReminderDecision:
    allowed: bool
    reason: Literal["initial", "due", "cooldown", "repeat_limit", "pending_outcome"]
    repeats_sent: int
    retry_at: datetime | None = None


_DEFAULT_POLICY = ReminderPolicy()


def evaluate_reminder(
    *,
    successful_deliveries: tuple[datetime, ...],
    now: datetime,
    policy: ReminderPolicy = _DEFAULT_POLICY,
) -> ReminderDecision:
    """발송하지 않고 판단만 돌려줍니다. 횟수는 날짜가 바뀌어도 초기화하지 않습니다."""
    for at in (now, *successful_deliveries):
        if at.tzinfo is None or at.utcoffset() is None:
            raise InvalidValue("reminder timestamps must be timezone-aware")
        if at > now:
            raise InvalidValue("successful reminder delivery cannot be in the future")
    if not successful_deliveries:
        return ReminderDecision(allowed=True, reason="initial", repeats_sent=0)
    repeats_sent = len(successful_deliveries) - 1
    if repeats_sent >= policy.max_repeats:
        return ReminderDecision(allowed=False, reason="repeat_limit", repeats_sent=repeats_sent)
    try:
        retry_at = max(successful_deliveries) + policy.minimum_interval
    except OverflowError as exc:
        raise InvalidValue("reminder interval exceeds the supported clock range") from exc
    if now < retry_at:
        return ReminderDecision(
            allowed=False, reason="cooldown", repeats_sent=repeats_sent, retry_at=retry_at
        )
    return ReminderDecision(allowed=True, reason="due", repeats_sent=repeats_sent)


@dataclass(frozen=True)
class ReminderAttempt:
    attempt_ref: str
    successful_at: datetime | None

    def __post_init__(self) -> None:
        if not isinstance(self.attempt_ref, str) or not re.fullmatch(
            "[0-9a-f]{64}", self.attempt_ref
        ):
            raise InvalidValue("reminder attempt requires its server digest")


def evaluate_dispatch_reminder(
    *,
    attempts: tuple[ReminderAttempt, ...],
    now: datetime,
    policy: ReminderPolicy = _DEFAULT_POLICY,
) -> ReminderDecision:
    if len({a.attempt_ref for a in attempts}) != len(attempts):
        raise InvalidValue("reminder history contains duplicate attempts")
    decision = evaluate_reminder(
        successful_deliveries=tuple(
            a.successful_at for a in attempts if a.successful_at is not None
        ),
        now=now,
        policy=policy,
    )
    if any(a.successful_at is None for a in attempts):
        return ReminderDecision(
            allowed=False, reason="pending_outcome", repeats_sent=decision.repeats_sent
        )
    return decision


__all__ = [
    "ReminderAttempt",
    "ReminderDecision",
    "ReminderPolicy",
    "evaluate_dispatch_reminder",
    "evaluate_reminder",
]
