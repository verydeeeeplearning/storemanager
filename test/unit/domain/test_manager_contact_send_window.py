"""Approved staff contact waits through KST night without extending its reviewed window."""

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.manager_contact_send_window import manager_contact_dispatch_at


def moment(value):
    return datetime.fromisoformat(value)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("2026-10-09T07:59:59+09:00", "2026-10-08T23:00:00+00:00"),
        ("2026-10-09T08:00:00+09:00", "2026-10-08T23:00:00+00:00"),
        ("2026-10-09T21:59:59+09:00", "2026-10-09T12:59:59+00:00"),
        ("2026-10-09T22:00:00+09:00", "2026-10-09T23:00:00+00:00"),
        ("2026-10-10T00:00:00+09:00", "2026-10-09T23:00:00+00:00"),
        ("2026-10-09T00:00:00+00:00", "2026-10-09T00:00:00+00:00"),
        ("2026-10-09T13:00:00+00:00", "2026-10-09T23:00:00+00:00"),
    ],
)
def test_every_dispatch_attempt_uses_korean_night_boundaries(now, expected):
    actual = moment(now)
    result = manager_contact_dispatch_at(
        actual, not_before=actual - timedelta(days=1), execute_before=actual + timedelta(days=2)
    )
    assert result == moment(expected) and result.tzinfo == UTC


@pytest.mark.parametrize(
    ("not_before", "end", "expected"),
    [
        ("2026-10-09T23:00:00+09:00", "2026-10-10T10:00:00+09:00", "2026-10-10T08:00:00+09:00"),
        ("2026-10-10T10:00:00+09:00", "2026-10-10T11:00:00+09:00", "2026-10-10T10:00:00+09:00"),
        ("2026-10-09T23:00:00+09:00", "2026-10-10T07:59:59+09:00", None),
        ("2026-10-09T23:00:00+09:00", "2026-10-10T08:00:00+09:00", None),
    ],
)
def test_quiet_hold_respects_exact_reviewed_start_and_exclusive_expiry(not_before, end, expected):
    result = manager_contact_dispatch_at(
        moment("2026-10-09T12:00:00+09:00"),
        not_before=moment(not_before),
        execute_before=moment(end),
    )
    assert result == (None if expected is None else moment(expected))


def test_a_daytime_claim_cannot_authorize_a_later_night_dispatch():
    start, end = moment("2026-10-09T20:00:00+09:00"), moment("2026-10-10T10:00:00+09:00")
    before, after = moment("2026-10-09T21:59:59+09:00"), moment("2026-10-09T22:00:00+09:00")
    assert manager_contact_dispatch_at(before, not_before=start, execute_before=end) == before
    assert manager_contact_dispatch_at(after, not_before=start, execute_before=end) == moment(
        "2026-10-10T08:00:00+09:00"
    )


def test_expired_contact_cannot_gain_a_new_window():
    end = moment("2026-10-10T08:30:00+09:00")
    assert (
        manager_contact_dispatch_at(end, not_before=end - timedelta(days=1), execute_before=end)
        is None
    )


def test_empty_reviewed_window_is_invalid():
    at = moment("2026-10-09T09:00:00+09:00")
    with pytest.raises(InvalidValue):
        manager_contact_dispatch_at(at, not_before=at, execute_before=at)


@pytest.mark.parametrize("field", ["now", "not_before", "execute_before"])
def test_ambiguous_local_clocks_are_rejected(field):
    values = {
        "now": moment("2026-10-09T23:00:00+09:00"),
        "not_before": moment("2026-10-09T20:00:00+09:00"),
        "execute_before": moment("2026-10-10T10:00:00+09:00"),
    }
    values[field] = datetime(2026, 10, 9)
    with pytest.raises(InvalidValue):
        manager_contact_dispatch_at(**values)
