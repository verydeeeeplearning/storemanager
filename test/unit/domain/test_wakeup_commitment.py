"""PLAN68 K05: the wakeup ledger, not a case's `next_check_at`, owns when work resumes."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone

import pytest
from src.domain.entities.wakeup_commitment import (
    CASE_AGENT_FOLLOWUP,
    CASE_MONITORING_RECHECK,
    CASE_REASSESSMENT,
    MAX_WAKEUP_HORIZON,
    MIN_RECURRENCE_SECONDS,
    RESPONSIBILITY_ROUND,
    WAKEUP_PURPOSES,
    NextCheckState,
    WakeupStatus,
    WakeupSubjectKind,
    cancel_wakeup,
    consume_wakeup,
    next_check_state,
    schedule_wakeup,
)
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue

TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "99999999-9999-4999-8999-999999999999"
STORE = "22222222-2222-4222-8222-222222222222"
CASE = "33333333-3333-4333-8333-333333333333"
NOW = datetime(2026, 10, 4, 6, 0, tzinfo=UTC)
KST = timezone(timedelta(hours=9))


def _schedule(current=None, *, commitment_id="44444444-4444-4444-8444-444444444441", **overrides):
    values = {
        "current": current,
        "tenant_id": TENANT,
        "commitment_id": commitment_id,
        "subject_kind": WakeupSubjectKind.MANAGER_CASE,
        "subject_id": CASE,
        "store_id": STORE,
        "purpose": CASE_MONITORING_RECHECK,
        "due_at": NOW + timedelta(hours=4),
        "recurrence_seconds": None,
        "source_ref": "case-event:1",
        "reason_code": "monitoring_resumed",
        "created_by": "00000000-0000-4000-8000-0000000000a1",
        "now": NOW,
    }
    values.update(overrides)
    return schedule_wakeup(**values)


def test_first_schedule_creates_one_active_commitment_without_predecessor() -> None:
    change = _schedule()
    assert change.superseded is None
    commitment = change.commitment
    assert commitment.status is WakeupStatus.ACTIVE
    assert commitment.version == 1
    assert commitment.supersedes_id is None
    assert commitment.closed_at is None
    assert not commitment.is_recurring


def test_rescheduling_supersedes_the_active_commitment_and_links_it() -> None:
    first = _schedule().commitment
    change = _schedule(
        first,
        commitment_id="44444444-4444-4444-8444-444444444442",
        due_at=NOW + timedelta(days=1),
        source_ref="case-event:2",
    )
    assert change.superseded is not None
    assert change.superseded.status is WakeupStatus.SUPERSEDED
    assert change.superseded.closed_at == NOW
    assert change.superseded.version == first.version + 1
    assert change.commitment.supersedes_id == first.commitment_id
    assert change.commitment.status is WakeupStatus.ACTIVE


@pytest.mark.parametrize(
    ("override", "error"),
    [
        ({"tenant_id": OTHER_TENANT}, CrossTenantAccess),
        ({"subject_id": "55555555-5555-4555-8555-555555555555"}, InvalidValue),
        ({"store_id": None}, CrossTenantAccess),
    ],
)
def test_rescheduling_rejects_a_predecessor_from_another_scope(override, error) -> None:
    first = _schedule().commitment
    with pytest.raises(error):
        _schedule(first, commitment_id="44444444-4444-4444-8444-444444444442", **override)


def test_a_closed_commitment_cannot_be_superseded() -> None:
    first = _schedule().commitment
    cancelled = cancel_wakeup(first, reason_code="stop_requested", now=NOW)
    with pytest.raises(IllegalTransition):
        _schedule(cancelled, commitment_id="44444444-4444-4444-8444-444444444442")


@pytest.mark.parametrize(
    "override",
    [
        {"due_at": NOW},
        {"due_at": NOW - timedelta(seconds=1)},
        {"due_at": NOW + MAX_WAKEUP_HORIZON + timedelta(seconds=1)},
        {"due_at": datetime(2026, 10, 4, 10, 0)},
        {"now": datetime(2026, 10, 4, 6, 0)},
        {"purpose": "invented_purpose"},
        {"recurrence_seconds": MIN_RECURRENCE_SECONDS - 1},
        {"recurrence_seconds": 0},
        {"source_ref": " "},
        {"reason_code": "Not A Code"},
        {"subject_id": "not-a-uuid"},
    ],
)
def test_invalid_schedule_requests_are_rejected(override) -> None:
    with pytest.raises(InvalidValue):
        _schedule(**override)


def test_single_and_recurring_commitments_are_distinguished() -> None:
    single = _schedule().commitment
    recurring = _schedule(recurrence_seconds=24 * 3600).commitment
    assert not single.is_recurring
    assert recurring.is_recurring
    assert recurring.recurrence_seconds == 24 * 3600


def test_cancel_closes_only_an_active_commitment() -> None:
    first = _schedule().commitment
    cancelled = cancel_wakeup(first, reason_code="stop_requested", now=NOW)
    assert cancelled.status is WakeupStatus.CANCELLED
    assert cancelled.closed_at == NOW
    assert cancelled.version == first.version + 1
    with pytest.raises(IllegalTransition):
        cancel_wakeup(cancelled, reason_code="stop_requested", now=NOW)


def test_consume_closes_only_an_active_commitment() -> None:
    """PLAN68 K06: a recheck that completes the work consumes its occurrence."""
    first = _schedule().commitment
    consumed = consume_wakeup(first, now=NOW)
    assert (consumed.status, consumed.closed_at, consumed.version) == (
        WakeupStatus.CONSUMED,
        NOW,
        first.version + 1,
    )
    with pytest.raises(IllegalTransition):
        consume_wakeup(consumed, now=NOW)


def test_closed_and_active_status_must_agree_with_closed_at() -> None:
    first = _schedule().commitment
    with pytest.raises(InvalidValue):
        replace(first, closed_at=NOW)
    with pytest.raises(InvalidValue):
        replace(first, status=WakeupStatus.CANCELLED)


def test_kst_and_utc_spellings_of_the_same_instant_are_the_same_due() -> None:
    # 2026-10-05 00:00 KST is 2026-10-04 15:00 UTC: a date boundary in one zone only.
    kst_midnight = datetime(2026, 10, 5, 0, 0, tzinfo=KST)
    commitment = _schedule(due_at=kst_midnight).commitment
    assert commitment.due_at == datetime(2026, 10, 4, 15, 0, tzinfo=UTC)
    assert commitment.due_at.utcoffset() == timedelta(0)
    state = next_check_state(
        next_check_at=datetime(2026, 10, 4, 15, 0, tzinfo=UTC), active=commitment, now=NOW
    )
    assert state is NextCheckState.SCHEDULED


def test_next_check_state_detects_drift_between_case_and_ledger() -> None:
    commitment = _schedule().commitment
    due = commitment.due_at
    assert next_check_state(next_check_at=None, active=None, now=NOW) is NextCheckState.NONE
    assert next_check_state(next_check_at=due, active=None, now=NOW) is NextCheckState.UNREGISTERED
    assert (
        next_check_state(next_check_at=None, active=commitment, now=NOW) is NextCheckState.ORPHANED
    )
    assert (
        next_check_state(next_check_at=due + timedelta(minutes=1), active=commitment, now=NOW)
        is NextCheckState.MISMATCH
    )
    assert next_check_state(next_check_at=due, active=commitment, now=due) is NextCheckState.OVERDUE
    assert next_check_state(next_check_at=due, active=commitment, now=NOW) is (
        NextCheckState.SCHEDULED
    )


def test_next_check_state_ignores_a_closed_commitment() -> None:
    cancelled = cancel_wakeup(_schedule().commitment, reason_code="stop_requested", now=NOW)
    with pytest.raises(InvalidValue):
        next_check_state(next_check_at=None, active=cancelled, now=NOW)


def test_the_purpose_vocabulary_is_closed_and_owned_by_the_ledger() -> None:
    # PLAN68 K08-A: the model reassessment is scheduled on the same ledger as the recheck.
    # PLAN70 Phase 6: the native agent's own follow-up check is a ledger promise as well.
    assert set(WAKEUP_PURPOSES) == {
        CASE_MONITORING_RECHECK,
        CASE_REASSESSMENT,
        CASE_AGENT_FOLLOWUP,
        RESPONSIBILITY_ROUND,
    }
    assert all(owner == "manager_wakeup_ledger" for owner in WAKEUP_PURPOSES.values())


def test_the_cron_scheduler_does_not_own_any_wakeup_purpose() -> None:
    """K05 execution ownership: the minute cron must not recreate ledger commitments."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    scheduler = (root / "src/infrastructure/runtime/automation_scheduler.py").read_text("utf-8")
    assert scheduler, "the cron scheduler source was not read"
    assert "agent_wakeup_commitments" not in scheduler
    assert not any(purpose in scheduler for purpose in WAKEUP_PURPOSES)


def test_a_reassessment_commitment_is_scheduled_like_a_recheck() -> None:
    change = _schedule(purpose=CASE_REASSESSMENT, source_ref="reassess:case:digest")
    assert change.commitment.purpose == CASE_REASSESSMENT
