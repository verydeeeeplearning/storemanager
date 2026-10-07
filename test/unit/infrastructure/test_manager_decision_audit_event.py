"""PLAN68 rounds Phase 4 REFACTOR: one builder for the `decision.accepted` audit.

Five writers (plan publication, single and recurring acceptance, K08-A reassessment, round head)
record a person's audit of a decision. The fields the repository and the DB triggers compare
with the decision come from the decision itself, so a writer cannot bind the audit to another
version, clock or payload.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest
from src.domain.entities.manager_events import ManagerEventType
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.interfaces.ports import ManagerRepositoryActor
from src.infrastructure.persistence.manager_decision_repository import (
    PostgresManagerDecisionRepository,
    decision_audit_event,
    decision_digest,
)
from test.unit.domain.test_manager_next_action_contracts import NOW, TENANT, _action

ACTOR = ManagerRepositoryActor(
    TENANT,
    "membership:66666666-6666-4666-8666-666666666666",
    "human",
    "authorization:owner",
    NOW,
    0,
)


def _event(action):
    return decision_audit_event(
        action,
        actor_ref=ACTOR.principal_id,
        event_id="77777777-7777-4777-8777-777777777777",
        source="manager.rounds",
        source_event_id="round:append",
        causation_id="manager-round:round",
        correlation_ref=f"case:{action.subject_id}",
        evidence_refs=("responsibility-round:key",),
    )


def test_the_audit_fields_the_repository_checks_come_from_the_decision():
    action = _action(decision_version=3, created_at=NOW + timedelta(minutes=5))

    event = _event(action)

    assert event.event_type is ManagerEventType.DECISION_ACCEPTED
    assert event.scope == action.scope
    assert event.aggregate_ref == event.payload_ref == f"decision:{action.decision_id}"
    assert event.aggregate_version == 3
    assert event.payload_hash == decision_digest(action)
    assert event.occurred_at == event.observed_at == action.created_at
    assert event.policy_ref == action.policy.policy_ref
    assert (event.actor_kind, event.actor_ref) == ("product_user", ACTOR.principal_id)
    assert event.evidence_refs == ("responsibility-round:key",)
    PostgresManagerDecisionRepository._audit(action, ACTOR, event)


def test_an_audit_built_for_one_decision_does_not_bind_another():
    action = _action()
    event = _event(action)

    with pytest.raises(ManagerContractConflict, match="exact payload"):
        PostgresManagerDecisionRepository._audit(replace(action, decision_version=2), ACTOR, event)
