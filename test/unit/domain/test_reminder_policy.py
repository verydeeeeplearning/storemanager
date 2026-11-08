"""반복 알림의 횟수·간격과 실제 발송 시각 경계를 확인합니다."""

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services import reminder_policy

NOW = datetime(2026, 10, 19, 0, tzinfo=UTC)


def test_first_delivery_is_allowed_even_when_repeats_are_disabled() -> None:
    result = reminder_policy.evaluate_reminder(
        successful_deliveries=(), now=NOW, policy=reminder_policy.ReminderPolicy(max_repeats=0)
    )
    assert (result.allowed, result.reason, result.repeats_sent, result.retry_at) == (
        True,
        "initial",
        0,
        None,
    )


def test_default_cadence_waits_six_hours_after_the_first_success() -> None:
    result = reminder_policy.evaluate_reminder(
        successful_deliveries=(NOW - timedelta(hours=5, minutes=59),), now=NOW
    )
    assert (result.allowed, result.reason, result.repeats_sent, result.retry_at) == (
        False,
        "cooldown",
        0,
        NOW + timedelta(minutes=1),
    )


def test_exact_interval_boundary_allows_a_repeat() -> None:
    result = reminder_policy.evaluate_reminder(
        successful_deliveries=(NOW - timedelta(hours=6),), now=NOW
    )
    assert (result.allowed, result.reason, result.repeats_sent, result.retry_at) == (
        True,
        "due",
        0,
        None,
    )


def test_last_repeat_is_allowed_but_a_third_repeat_is_not() -> None:
    history = (NOW - timedelta(hours=24), NOW - timedelta(hours=12))
    last = reminder_policy.evaluate_reminder(successful_deliveries=history, now=NOW)
    assert (last.allowed, last.reason, last.repeats_sent) == (True, "due", 1)
    exhausted = reminder_policy.evaluate_reminder(
        successful_deliveries=(*history, NOW - timedelta(hours=6)), now=NOW
    )
    assert (exhausted.allowed, exhausted.reason, exhausted.repeats_sent, exhausted.retry_at) == (
        False,
        "repeat_limit",
        2,
        None,
    )


def test_elapsed_days_do_not_reset_the_same_topic_budget() -> None:
    result = reminder_policy.evaluate_reminder(
        successful_deliveries=tuple(NOW - timedelta(days=day) for day in (90, 60, 30)),
        now=NOW,
    )
    assert result.allowed is False and result.reason == "repeat_limit"


def test_custom_rule_controls_both_interval_and_repeat_count() -> None:
    rule = reminder_policy.ReminderPolicy(max_repeats=1, minimum_interval=timedelta(hours=24))
    waiting = reminder_policy.evaluate_reminder(
        successful_deliveries=(NOW - timedelta(hours=23),), now=NOW, policy=rule
    )
    assert waiting.allowed is False and waiting.retry_at == NOW + timedelta(hours=1)
    stopped = reminder_policy.evaluate_reminder(
        successful_deliveries=(NOW - timedelta(days=3), NOW - timedelta(days=2)),
        now=NOW,
        policy=rule,
    )
    assert stopped.allowed is False and stopped.reason == "repeat_limit"


def test_history_order_does_not_change_the_latest_delivery() -> None:
    result = reminder_policy.evaluate_reminder(
        successful_deliveries=(NOW - timedelta(minutes=10), NOW - timedelta(hours=12)),
        now=NOW,
    )
    assert result.allowed is False
    assert result.retry_at == NOW + timedelta(hours=5, minutes=50)


def test_timezones_do_not_create_an_extra_wait_or_reset() -> None:
    from datetime import timezone

    result = reminder_policy.evaluate_reminder(
        successful_deliveries=(
            (NOW - timedelta(hours=6)).astimezone(timezone(timedelta(hours=9))),
        ),
        now=NOW,
    )
    assert result.allowed is True and result.reason == "due"


@pytest.mark.parametrize("count", [-1, True, 1.5, "2"])
def test_invalid_repeat_limit_is_rejected(count: object) -> None:
    with pytest.raises(InvalidValue):
        reminder_policy.ReminderPolicy(max_repeats=count)


@pytest.mark.parametrize("interval", [timedelta(0), timedelta(seconds=-1), 6, None])
def test_invalid_interval_is_rejected(interval: object) -> None:
    with pytest.raises(InvalidValue):
        reminder_policy.ReminderPolicy(minimum_interval=interval)


@pytest.mark.parametrize(
    "history,now",
    [
        ((), NOW.replace(tzinfo=None)),
        ((NOW.replace(tzinfo=None),), NOW),
        ((NOW + timedelta(microseconds=1),), NOW),
        ((NOW - timedelta(days=3), NOW - timedelta(days=2), NOW + timedelta(seconds=1)), NOW),
    ],
)
def test_unreliable_clock_is_rejected_even_if_the_repeat_limit_would_stop_it(
    history: tuple[datetime, ...], now: datetime
) -> None:
    with pytest.raises(InvalidValue):
        reminder_policy.evaluate_reminder(successful_deliveries=history, now=now)


def test_interval_overflow_is_a_policy_error() -> None:
    latest = datetime.max.replace(tzinfo=UTC)
    with pytest.raises(InvalidValue):
        reminder_policy.evaluate_reminder(successful_deliveries=(latest,), now=latest)
