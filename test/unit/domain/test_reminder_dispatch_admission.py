"""결과 미확인 발송과 재알림의 횟수 제한을 구분합니다."""

from datetime import UTC, datetime, timedelta

from src.domain.services import reminder_policy as policy

NOW = datetime(2026, 10, 19, tzinfo=UTC)


def test_pending_outcome_blocks_a_new_reminder_without_consuming_a_success() -> None:
    result = policy.evaluate_dispatch_reminder(
        attempts=(policy.ReminderAttempt(attempt_ref="a" * 64, successful_at=None),), now=NOW
    )
    assert result.allowed is False and result.reason == "pending_outcome"
    assert result.repeats_sent == 0 and result.retry_at is None


def test_confirmed_publication_uses_the_existing_interval_policy() -> None:
    result = policy.evaluate_dispatch_reminder(
        attempts=(
            policy.ReminderAttempt(attempt_ref="a" * 64, successful_at=NOW - timedelta(hours=1)),
        ),
        now=NOW,
    )
    assert result.allowed is False and result.reason == "cooldown"
    assert result.retry_at == NOW + timedelta(hours=5)


def test_two_repeats_end_the_same_topic_budget() -> None:
    result = policy.evaluate_dispatch_reminder(
        attempts=tuple(
            policy.ReminderAttempt(
                attempt_ref=str(i) * 64, successful_at=NOW - timedelta(days=3 - i)
            )
            for i in range(3)
        ),
        now=NOW,
    )
    assert result.allowed is False and result.reason == "repeat_limit"


def test_pending_after_a_confirmed_delivery_still_blocks_a_new_attempt() -> None:
    result = policy.evaluate_dispatch_reminder(
        attempts=(
            policy.ReminderAttempt(attempt_ref="a" * 64, successful_at=NOW - timedelta(days=3)),
            policy.ReminderAttempt(attempt_ref="b" * 64, successful_at=None),
        ),
        now=NOW,
    )
    assert result.allowed is False and result.reason == "pending_outcome"


def test_an_empty_topic_keeps_its_initial_delivery() -> None:
    result = policy.evaluate_dispatch_reminder(attempts=(), now=NOW)
    assert result.allowed is True and result.reason == "initial"
