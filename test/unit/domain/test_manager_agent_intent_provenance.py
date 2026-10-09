"""Autonomous provenance stays separate from exact legacy review bytes."""

import json
from dataclasses import asdict, fields, replace
from uuid import uuid4

import pytest
from src.domain.entities.manager_intent import (
    intent_json_metadata,
    intent_payload,
    intent_preview_hash,
)
from src.domain.entities.manager_intent_acceptance import (
    IntentAcceptanceStatus,
    ManagerAcceptedIntentSnapshot,
    ManagerAgentAcceptedIntentSnapshot,
    ManagerIntentItemOutcome,
)
from src.domain.errors import InvalidValue

from test.unit.domain.test_manager_recurring_review import legacy


def test_autonomous_draft_binds_run_and_goal_without_changing_legacy_serialization():
    raw, old, _ = legacy()
    assert intent_payload(old) == raw["draft_payload"]
    assert intent_preview_hash(old) == raw["preview_hash"]
    run_id, goal_id = str(uuid4()), str(uuid4())
    draft = replace(old, producer_run_id=run_id, producer_run_version=0, goal_id=goal_id)
    assert intent_payload(draft)["producer_run_id"] == run_id
    assert intent_payload(draft)["producer_run_version"] == 0
    assert intent_payload(draft)["goal_id"] == goal_id
    for changed in (
        replace(draft, producer_run_id=str(uuid4())),
        replace(draft, producer_run_version=1),
        replace(draft, goal_id=str(uuid4())),
    ):
        assert intent_preview_hash(changed) != intent_preview_hash(draft)


@pytest.mark.parametrize(
    "changes",
    [
        {"goal_id": str(uuid4())},
        {"producer_run_id": str(uuid4())},
        {"producer_run_version": 0},
        {"producer_run_id": "bad", "producer_run_version": 0},
        {"producer_run_id": str(uuid4()), "producer_run_version": True},
        {"producer_run_id": str(uuid4()), "producer_run_version": -1},
    ],
)
def test_draft_rejects_unbound_or_invalid_autonomous_provenance(changes):
    _, old, _ = legacy()
    with pytest.raises(InvalidValue):
        replace(old, **changes)


def outcome(**changes):
    _, draft, accepted = legacy()
    values = {
        "intent_id": draft.intent_id,
        "draft_version": draft.version,
        "status": IntentAcceptanceStatus.ACCEPTED,
        "reason_code": None,
        "snapshot_id": accepted.snapshot_id,
        "case_id": accepted.case_id,
        "accepted_at": accepted.accepted_at,
        "producer_run_id": accepted.producer_run_id,
    }
    values.update(changes)
    return ManagerIntentItemOutcome(**values)


def test_accepted_outcome_requires_actual_work_and_decision_or_bound_producer():
    assert outcome().decision_id is None
    assert outcome(goal_id=str(uuid4())).goal_id is not None
    for changes in (
        {"producer_run_id": None},
        {"producer_run_id": "bad"},
        {"snapshot_id": None},
        {"case_id": None},
        {"accepted_at": None},
        {"goal_id": "bad"},
    ):
        with pytest.raises(InvalidValue):
            outcome(**changes)


def test_nonaccepted_outcome_cannot_claim_autonomous_provenance():
    _, draft, _ = legacy()
    for field in ("producer_run_id", "goal_id"):
        with pytest.raises(InvalidValue):
            ManagerIntentItemOutcome(
                draft.intent_id,
                draft.version,
                IntentAcceptanceStatus.NEEDS_REVIEW,
                "stale",
                **{field: str(uuid4())},
            )


def snapshot_values():
    _, _, accepted = legacy()
    return {field.name: getattr(accepted, field.name) for field in fields(accepted)}


def test_decisionless_snapshot_requires_autonomous_type_and_internal_policy():
    values = snapshot_values()
    values["initial_decision_id"] = None
    with pytest.raises(InvalidValue):
        ManagerAcceptedIntentSnapshot(**values)
    with pytest.raises(InvalidValue):
        ManagerAgentAcceptedIntentSnapshot(**values)
    values["reviewed_payload"] = replace(
        values["reviewed_payload"],
        policy=replace(values["reviewed_payload"].policy, policy_ref="manager-internal-v1"),
    )
    assert ManagerAgentAcceptedIntentSnapshot(**values).initial_decision_id is None
    assert ManagerAgentAcceptedIntentSnapshot(**values, goal_id=str(uuid4())).goal_id
    with pytest.raises(InvalidValue):
        ManagerAgentAcceptedIntentSnapshot(**values, goal_id="bad")


def test_retained_snapshot_reader_round_trips_the_actual_autonomous_subtype():
    from src.infrastructure.persistence.manager_intent_acceptance_repository import (
        decode_accepted_snapshot,
    )

    values = snapshot_values()
    values["initial_decision_id"] = None
    values["reviewed_payload"] = replace(
        values["reviewed_payload"],
        policy=replace(values["reviewed_payload"].policy, policy_ref="manager-internal-v1"),
    )
    original = ManagerAgentAcceptedIntentSnapshot(**values, goal_id=str(uuid4()))
    raw = json.loads(json.dumps(asdict(original), default=intent_json_metadata))
    restored = decode_accepted_snapshot(raw)
    assert type(restored) is ManagerAgentAcceptedIntentSnapshot
    assert restored == original
    _, _, old = legacy()
    old_raw = json.loads(json.dumps(asdict(old), default=intent_json_metadata))
    assert type(decode_accepted_snapshot(old_raw)) is ManagerAcceptedIntentSnapshot
