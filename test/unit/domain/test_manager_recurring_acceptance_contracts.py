"""Scheduled is a real finite reservation; a parent receipt never invents a Case."""

from dataclasses import asdict, replace
from datetime import date, timedelta
from uuid import UUID

import pytest
from src.domain.entities.manager_intent_acceptance import IntentAcceptanceStatus
from src.domain.entities.manager_next_action import NextActionSubjectKind
from src.domain.entities.manager_responsibility import (
    ManagerWorkScope,
    ResponsibilityState,
    transition_manager_responsibility,
)
from src.domain.errors import IllegalTransition, InvalidValue

from test.unit.domain.test_manager_next_action_contracts import _action
from test.unit.domain.test_manager_recurring_review import recurring_payload
from test.unit.domain.test_responsibility_contracts import NOW, POLICY, SCOPE, _responsibility

pytestmark = pytest.mark.security


def test_future_reservation_has_actual_acceptance_and_registered_wakeup_but_is_not_active():
    scheduled = _responsibility(
        state=ResponsibilityState.SCHEDULED,
        starts_at=NOW + timedelta(days=1),
        ends_at=NOW + timedelta(days=8),
        acceptance_ref="accepted-responsibility:one",
        wakeup_ref="wakeup:registered-one",
    )
    assert scheduled.state.value == "SCHEDULED"
    assert scheduled.state is not ResponsibilityState.ACTIVE
    assert scheduled.stop_epoch == 0 and scheduled.completion_ref is None
    for field in ("acceptance_ref", "wakeup_ref"):
        with pytest.raises(InvalidValue):
            replace(scheduled, **{field: None})


def test_scheduling_and_first_activation_bind_the_same_review_without_a_restart_epoch():
    proposed = _responsibility(starts_at=NOW + timedelta(days=1), ends_at=NOW + timedelta(days=8))
    reserved = transition_manager_responsibility(
        responsibility=proposed,
        scope=SCOPE,
        expected_version=1,
        expected_stop_epoch=0,
        target=ResponsibilityState.SCHEDULED,
        at=NOW + timedelta(minutes=1),
        policy=POLICY,
        acceptance_ref="accepted-responsibility:original",
        wakeup_ref="wakeup:original",
    )
    args = dict(
        responsibility=reserved,
        scope=SCOPE,
        expected_version=reserved.version,
        expected_stop_epoch=0,
        target=ResponsibilityState.ACTIVE,
        policy=POLICY,
        acceptance_ref=reserved.acceptance_ref,
        wakeup_ref=reserved.wakeup_ref,
    )
    with pytest.raises(IllegalTransition):
        transition_manager_responsibility(**args, at=proposed.starts_at - timedelta(microseconds=1))
    active = transition_manager_responsibility(**args, at=proposed.starts_at)
    assert active.state is ResponsibilityState.ACTIVE and active.stop_epoch == 0
    assert active.acceptance_ref == reserved.acceptance_ref


def test_future_reservation_can_establish_a_stop_barrier_before_any_round():
    future = _responsibility(
        state=ResponsibilityState.SCHEDULED,
        starts_at=NOW + timedelta(days=1),
        ends_at=NOW + timedelta(days=8),
        acceptance_ref="accepted-responsibility:one",
        wakeup_ref="wakeup:one",
    )
    stopped = transition_manager_responsibility(
        responsibility=future,
        scope=SCOPE,
        expected_version=future.version,
        expected_stop_epoch=0,
        target=ResponsibilityState.STOP_REQUESTED,
        at=NOW + timedelta(minutes=1),
    )
    assert stopped.state is ResponsibilityState.STOP_REQUESTED
    assert stopped.stop_epoch == 1 and stopped.wakeup_ref is None
    assert stopped.completion_ref is None


def outcome(**changes):
    from src.domain.entities.manager_recurring_acceptance import ManagerRecurringItemOutcome

    fields = dict(
        intent_id=str(UUID(int=1)),
        draft_version=1,
        status=IntentAcceptanceStatus.ACCEPTED,
        reason_code=None,
        snapshot_id=str(UUID(int=2)),
        case_id=None,
        decision_id=str(UUID(int=3)),
        accepted_at=NOW,
        responsibility_id=str(UUID(int=4)),
    )
    return ManagerRecurringItemOutcome(**(fields | changes))


def test_parent_acceptance_outcome_has_real_provenance_and_parent_without_any_case():
    result = outcome()
    assert result.case_id is None and result.responsibility_id == str(UUID(int=4))
    assert result.status is IntentAcceptanceStatus.ACCEPTED
    assert asdict(result)["snapshot_id"] == str(UUID(int=2))


@pytest.mark.parametrize(
    "changes",
    [
        {"snapshot_id": None},
        {"decision_id": None},
        {"accepted_at": None},
        {"responsibility_id": "made-up"},
        {"case_id": str(UUID(int=5))},
        {"status": IntentAcceptanceStatus.NEEDS_REVIEW},
    ],
)
def test_parent_outcome_cannot_claim_a_missing_provenance_or_an_umbrella_case(changes):
    with pytest.raises(InvalidValue):
        outcome(**changes)


def snapshot(**changes):
    from src.domain.entities.manager_recurring_acceptance import (
        ManagerAcceptedResponsibilitySnapshot,
    )

    payload = recurring_payload()
    accepted = payload.schedule.starts_at - timedelta(hours=1)
    fields = dict(
        snapshot_id=str(UUID(int=1)),
        scope=payload.scope,
        accepted_by=str(UUID(int=2)),
        command_receipt_id=str(UUID(int=3)),
        intent_id=str(UUID(int=4)),
        draft_version=1,
        item_index=0,
        source_message_tombstone_id=str(UUID(int=5)),
        review_hash="a" * 64,
        initial_decision_id=str(UUID(int=6)),
        producer_run_id=str(UUID(int=7)),
        producer_run_version=1,
        responsibility_id=str(UUID(int=8)),
        accepted_at=accepted,
        expires_at=payload.schedule.ends_at + timedelta(days=1),
        retention_policy_ref="retention:synthetic-operational",
        reviewed_payload=payload,
    )
    return ManagerAcceptedResponsibilitySnapshot(**(fields | changes))


def test_operational_parent_snapshot_preserves_exact_terms_and_its_original_provenance():
    value = snapshot()
    assert value.reviewed_payload == recurring_payload()
    assert value.expires_at >= value.reviewed_payload.schedule.ends_at
    assert not hasattr(value, "case_id")


@pytest.mark.parametrize(
    "changes",
    [
        {"expires_at": NOW},
        {"responsibility_id": "opaque-parent"},
        {"draft_version": 0},
        {"source_message_tombstone_id": "raw private message"},
        {"review_hash": "not-a-hash"},
    ],
)
def test_parent_operational_snapshot_is_bounded_and_not_a_private_ttl_extension(changes):
    with pytest.raises(InvalidValue):
        snapshot(**changes)


def round_plan(**changes):
    """The original private plan decision that a 0173 acceptance freezes for its rounds."""
    values = dict(
        decision_id=str(UUID(int=6)),
        scope=recurring_payload().scope,
        subject_kind=NextActionSubjectKind.INTENT_DRAFT,
        subject_id=str(UUID(int=4)),
        subject_version=1,
        stop_epoch=0,
        producer_run_id=str(UUID(int=7)),
        producer_run_version=1,
    )
    return _action(**(values | changes))


def test_a_snapshot_accepted_before_0173_has_no_frozen_round_plan_or_business_date():
    value = snapshot()
    assert value.round_plan is None and value.business_date is None


def test_the_frozen_round_plan_and_business_date_are_the_reviewed_acceptance_values():
    value = snapshot(round_plan=round_plan(), business_date=date(2026, 10, 7))
    assert value.round_plan == round_plan() and value.business_date == date(2026, 10, 7)
    assert snapshot(round_plan=round_plan()).business_date is None


@pytest.mark.parametrize(
    "changes",
    [
        {"decision_id": str(UUID(int=9))},
        {"subject_kind": NextActionSubjectKind.CASE},
        {"subject_id": str(UUID(int=9))},
        {"subject_version": 2},
        {"producer_run_id": str(UUID(int=9))},
        {"producer_run_version": 2},
        {"scope": "another store"},
    ],
)
def test_the_frozen_round_plan_must_be_the_original_initial_decision(changes):
    if "scope" in changes:
        changes = {
            "scope": ManagerWorkScope(recurring_payload().scope.tenant_id, str(UUID(int=99)))
        }
    # The plan itself is valid, so only the snapshot's original-decision rule can refuse it.
    plan = round_plan(**changes)
    with pytest.raises(InvalidValue):
        snapshot(round_plan=plan)


def test_a_business_date_needs_its_frozen_plan_and_is_a_calendar_date():
    with pytest.raises(InvalidValue):
        snapshot(business_date=date(2026, 10, 7))
    with pytest.raises(InvalidValue):
        snapshot(round_plan=round_plan(), business_date=NOW)
    with pytest.raises(InvalidValue):
        snapshot(round_plan=round_plan(), business_date="2026-10-07")
