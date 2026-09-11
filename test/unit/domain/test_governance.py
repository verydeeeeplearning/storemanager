"""PLAN_66 GOV-01~03 pure contract tests."""

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.governance import (
    ConsentEvent,
    counts_for_statuses,
    fold_consent_events,
    normalize_kinds,
    validate_digest,
)


def _event(event_id: str, status: str, seconds: int) -> ConsentEvent:
    return ConsentEvent(
        event_id=event_id,
        subject_id="person-a",
        purpose="attendance",
        channel="web",
        terms_version="2026-09",
        event_type=status,  # type: ignore[arg-type]
        actor_id="person-a",
        occurred_at=datetime(2026, 9, 10, tzinfo=UTC) + timedelta(seconds=seconds),
    )


def test_consent_projection_replays_grant_revoke_regrant_in_order() -> None:
    projection = fold_consent_events(
        [_event("2", "revoked", 2), _event("1", "granted", 1), _event("3", "granted", 3)]
    )
    assert projection is not None
    assert projection.status == "granted"
    assert projection.event_id == "3"


def test_consent_projection_rejects_mixed_subject_purpose_channel() -> None:
    first = _event("1", "granted", 1)
    second = ConsentEvent(**{**first.__dict__, "event_id": "2", "purpose": "location"})
    with pytest.raises(InvalidValue):
        fold_consent_events([first, second])


def test_digest_requires_lowercase_sha256_reference() -> None:
    digest = "a" * 64
    assert validate_digest(digest) == digest
    with pytest.raises(InvalidValue):
        validate_digest("A" * 64)
    with pytest.raises(InvalidValue):
        validate_digest("a" * 63)


def test_resource_kinds_are_unique_and_allowlisted() -> None:
    assert normalize_kinds(
        ["sales", "sales", "attendance"], allowed=frozenset({"sales", "attendance"})
    ) == (
        "sales",
        "attendance",
    )
    with pytest.raises(InvalidValue):
        normalize_kinds(["unknown"], allowed=frozenset({"sales"}))


def test_purge_counts_must_reconcile_every_item() -> None:
    counts = counts_for_statuses(["completed", "held", "failed", "pending", "skipped"])
    assert counts.total == 5
    assert counts.completed == 2
    assert counts.status == "partial"
    with pytest.raises(InvalidValue):
        # The helper receives statuses, so an unknown bucket cannot disappear.
        counts_for_statuses(["completed", "not-a-status"])
