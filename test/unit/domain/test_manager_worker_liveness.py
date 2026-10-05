"""PLAN68 D68-17: only a recent successful tick counts as a live manager worker."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.manager_worker_liveness import is_worker_delayed

NOW = datetime(2026, 10, 5, 3, 0, tzinfo=UTC)
WINDOW = timedelta(minutes=5)


def test_a_worker_that_never_succeeded_is_delayed():
    assert is_worker_delayed(None, now=NOW, stale_after=WINDOW) is True


def test_a_recent_success_is_live_and_an_old_one_is_delayed():
    assert is_worker_delayed(NOW - WINDOW, now=NOW, stale_after=WINDOW) is False
    assert is_worker_delayed(NOW - WINDOW - timedelta(seconds=1), now=NOW, stale_after=WINDOW)


@pytest.mark.parametrize("ahead", [timedelta(microseconds=1), timedelta(hours=1)])
def test_a_success_in_the_future_is_delayed_until_the_database_clock_catches_up(ahead):
    assert is_worker_delayed(NOW + ahead, now=NOW, stale_after=WINDOW) is True
    assert is_worker_delayed(NOW + ahead, now=NOW + ahead, stale_after=WINDOW) is False


@pytest.mark.parametrize(
    "changes",
    [
        {"now": NOW.replace(tzinfo=None)},
        {"last_success_at": NOW.replace(tzinfo=None)},
        {"stale_after": timedelta(seconds=30)},
        {"stale_after": timedelta(days=2)},
    ],
)
def test_inputs_are_explicit_and_bounded(changes):
    values = {"last_success_at": NOW, "now": NOW, "stale_after": WINDOW, **changes}
    with pytest.raises(InvalidValue):
        is_worker_delayed(**values)
