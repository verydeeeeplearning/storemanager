"""PLAN68 K06: a recheck keeps a monitoring case in monitoring and only moves its next round.

The 0147 guard allows exactly this shape of monitoring self-update (next_check_at moves,
run_refs/evidence_refs grow, nothing else changes); this pins the domain side of it.
"""

from __future__ import annotations

from dataclasses import fields, replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_case import reschedule_manager_case_recheck
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue
from src.domain.value_objects.manager import CaseLifecycle

from test.manager_case_support import make_case_change

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
RUN = "manager-run:55555555-5555-4555-8555-555555555555"
EVIDENCE = "manager-recheck:55555555-5555-4555-8555-555555555555"
NOW = datetime(2026, 7, 14, 6, 0, tzinfo=UTC)


def _monitoring():
    case = make_case_change(TENANT, STORE).case
    return replace(
        case,
        lifecycle=CaseLifecycle.MONITORING,
        next_check_at=NOW,
        updated_at=NOW - timedelta(hours=1),
    )


def _reschedule(case=None, **changes):
    values = dict(
        case=case or _monitoring(),
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        next_check_at=NOW + timedelta(hours=4),
        run_ref=RUN,
        evidence_ref=EVIDENCE,
        event_id="66666666-6666-4666-8666-666666666666",
        idempotency_key="wakeup-recheck:1",
        occurred_at=NOW,
    )
    values.update(changes)
    return reschedule_manager_case_recheck(**values)


def test_only_the_next_check_and_appended_links_change():
    before = _monitoring()
    change = _reschedule(before)
    after = change.case
    assert after.lifecycle is CaseLifecycle.MONITORING
    assert after.next_check_at == NOW + timedelta(hours=4)
    assert after.run_refs == (*before.run_refs, RUN)
    assert after.evidence_refs == (*before.evidence_refs, EVIDENCE)
    assert (after.version, after.updated_at) == (before.version + 1, NOW)
    moved = {"next_check_at", "run_refs", "evidence_refs", "version", "updated_at"}
    for field in fields(before):
        if field.name not in moved:
            assert getattr(after, field.name) == getattr(before, field.name), field.name
    assert change.event.event_type == "case.recheck_scheduled"
    assert change.event.actor_type == "manager_agent"
    assert change.event.evidence_refs == (EVIDENCE,)


def test_a_case_that_is_not_monitoring_is_not_rescheduled():
    for lifecycle in (CaseLifecycle.NEEDS_TAKEOVER, CaseLifecycle.EXECUTING, CaseLifecycle.PLANNED):
        with pytest.raises(IllegalTransition):
            _reschedule(replace(_monitoring(), lifecycle=lifecycle))


def test_the_next_round_must_be_a_new_future_time():
    with pytest.raises(InvalidValue):
        _reschedule(next_check_at=NOW)
    with pytest.raises(InvalidValue):
        _reschedule(replace(_monitoring(), next_check_at=NOW + timedelta(hours=4)))
    with pytest.raises(InvalidValue):
        _reschedule(next_check_at=(NOW + timedelta(hours=1)).replace(tzinfo=None))


def test_scope_and_audit_clock_are_enforced():
    with pytest.raises(CrossTenantAccess):
        _reschedule(expected_store_id=None)
    with pytest.raises(IllegalTransition):
        _reschedule(occurred_at=NOW - timedelta(hours=2))
    with pytest.raises(InvalidValue):
        _reschedule(run_ref=" ")
