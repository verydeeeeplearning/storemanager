"""PLAN68 K07: new source data moves a case's next recheck, and never more than that.

Two shapes exist. A monitoring case moves its next check earlier. An agent-owned case that is
not yet monitoring (detected, assessing, planned) starts data-waiting monitoring; this is the
user's 2026-10-05 choice. A case a person took over, and a closed case, are never touched.
"""

from __future__ import annotations

from dataclasses import fields, replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_case import (
    advance_manager_case_recheck,
    await_manager_case_source_data,
)
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue
from src.domain.value_objects.manager import CaseLifecycle, CaseOwnerKind

from test.manager_case_support import make_case_change

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
EVIDENCE = "source-event:77777777-7777-4777-8777-777777777777"
NOW = datetime(2026, 7, 14, 6, 0, tzinfo=UTC)
SOON = NOW + timedelta(seconds=1)


def _case(lifecycle=CaseLifecycle.MONITORING, next_check_at=NOW + timedelta(hours=4)):
    case = make_case_change(TENANT, STORE).case
    # Lifecycles with their own invariants get the minimum fields that make them valid.
    extra = {
        CaseLifecycle.RESOLVED: {"resolved_at": NOW - timedelta(hours=1)},
        CaseLifecycle.AWAITING_APPROVAL: {"approval_refs": ("approval:1",)},
    }.get(lifecycle, {})
    return replace(
        case,
        lifecycle=lifecycle,
        next_check_at=next_check_at,
        updated_at=NOW - timedelta(hours=1),
        **extra,
    )


def _common(case, **changes):
    values = dict(
        case=case,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        next_check_at=SOON,
        evidence_ref=EVIDENCE,
        event_id="66666666-6666-4666-8666-666666666666",
        idempotency_key="source-event:1",
        occurred_at=NOW,
    )
    values.update(changes)
    return values


def _unchanged_except(before, after, moved):
    for field in fields(before):
        if field.name not in moved:
            assert getattr(after, field.name) == getattr(before, field.name), field.name


def test_advance_moves_only_the_next_check_earlier_and_links_the_evidence():
    before = _case()
    change = advance_manager_case_recheck(**_common(before))
    after = change.case
    assert after.lifecycle is CaseLifecycle.MONITORING and after.next_check_at == SOON
    assert after.evidence_refs == (*before.evidence_refs, EVIDENCE)
    assert (after.version, after.updated_at) == (before.version + 1, NOW)
    _unchanged_except(before, after, {"next_check_at", "evidence_refs", "version", "updated_at"})
    assert change.event.event_type == "case.recheck_advanced"
    assert change.event.actor_type == "manager_agent"
    assert change.event.source_type == "manager_source_event"
    assert change.event.evidence_refs == (EVIDENCE,)


def test_advance_never_postpones_or_keeps_the_same_time():
    with pytest.raises(IllegalTransition):
        advance_manager_case_recheck(**_common(_case(next_check_at=SOON)))
    with pytest.raises(IllegalTransition):
        advance_manager_case_recheck(
            **_common(_case(next_check_at=NOW + timedelta(milliseconds=500)))
        )
    with pytest.raises(InvalidValue):
        advance_manager_case_recheck(**_common(_case(), next_check_at=NOW))


def test_advance_needs_a_monitoring_case():
    for lifecycle in (CaseLifecycle.PLANNED, CaseLifecycle.NEEDS_TAKEOVER, CaseLifecycle.RESOLVED):
        with pytest.raises(IllegalTransition):
            advance_manager_case_recheck(**_common(_case(lifecycle=lifecycle)))


@pytest.mark.parametrize(
    "lifecycle", [CaseLifecycle.DETECTED, CaseLifecycle.ASSESSING, CaseLifecycle.PLANNED]
)
def test_an_agent_case_starts_data_waiting_monitoring(lifecycle):
    before = _case(lifecycle=lifecycle, next_check_at=None)
    change = await_manager_case_source_data(**_common(before))
    after = change.case
    assert after.lifecycle is CaseLifecycle.MONITORING and after.next_check_at == SOON
    assert after.evidence_refs == (*before.evidence_refs, EVIDENCE)
    moved = {"lifecycle", "next_check_at", "evidence_refs", "version", "updated_at"}
    _unchanged_except(before, after, moved)
    assert change.event.event_type == "case.source_data_awaited"
    assert change.event.actor_type == "manager_agent"


@pytest.mark.parametrize(
    "lifecycle",
    [
        CaseLifecycle.MONITORING,
        CaseLifecycle.NEEDS_TAKEOVER,
        CaseLifecycle.AWAITING_APPROVAL,
        CaseLifecycle.EXECUTING,
        CaseLifecycle.FAILED,
        CaseLifecycle.CANCELLED,
        CaseLifecycle.RESOLVED,
    ],
)
def test_other_lifecycles_are_not_switched(lifecycle):
    with pytest.raises(IllegalTransition):
        await_manager_case_source_data(**_common(_case(lifecycle=lifecycle, next_check_at=None)))


def test_a_case_a_person_owns_is_not_switched():
    case = replace(
        _case(lifecycle=CaseLifecycle.ASSESSING, next_check_at=None),
        owner_kind=CaseOwnerKind.OWNER,
        owner_ref="actor-1",
    )
    with pytest.raises(IllegalTransition):
        await_manager_case_source_data(**_common(case))


def test_both_shapes_check_scope_clock_and_refs():
    for function, case in (
        (advance_manager_case_recheck, _case()),
        (await_manager_case_source_data, _case(CaseLifecycle.DETECTED, None)),
    ):
        with pytest.raises(CrossTenantAccess):
            function(**_common(case, expected_store_id="22222222-2222-4222-8222-222222222223"))
        with pytest.raises(IllegalTransition):
            function(**_common(case, occurred_at=NOW - timedelta(hours=2)))
        with pytest.raises(InvalidValue):
            function(**_common(case, evidence_ref=" "))
