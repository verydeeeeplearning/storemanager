"""새 run 생성 시 재알림 설정을 기록하고 기존 snapshot은 유지합니다."""

from datetime import timedelta

from src.domain.services.reminder_policy import ReminderPolicy
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from test.builders import make_identity
from test.unit.policy.test_postgres_policy_provider import _Cursor, _provider


def test_provisional_defaults_are_written_to_the_frozen_policy() -> None:
    snapshot = _provider().snapshot_from_cursor(
        _Cursor(["grant_api_fetch"]), make_identity(model_name="model-a"), capability="mon03"
    )
    assert snapshot.autonomy_limits["max_notification_reminders"] == 2
    assert snapshot.autonomy_limits["notification_reminder_interval_seconds"] == 21600


def test_a_new_provider_configuration_does_not_rewrite_an_existing_snapshot() -> None:
    old = _provider().snapshot_from_cursor(
        _Cursor(["grant_api_fetch"]), make_identity(model_name="model-a"), capability="mon03"
    )
    provider = PostgresPolicyProvider(
        lambda: None,
        registry=_provider()._registry,
        notification_reminder_policy=ReminderPolicy(
            max_repeats=0, minimum_interval=timedelta(days=1)
        ),
    )
    new = provider.snapshot_from_cursor(
        _Cursor(["grant_api_fetch"]), make_identity(model_name="model-a"), capability="mon03"
    )
    assert new.autonomy_limits["max_notification_reminders"] == 0
    assert new.autonomy_limits["notification_reminder_interval_seconds"] == 86400
    assert old.autonomy_limits["max_notification_reminders"] == 2
