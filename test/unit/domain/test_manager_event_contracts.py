"""PLAN_68 K01: normalized events retain scope and immutable source identity."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_events import (
    ManagerEvent,
    ManagerEventType,
    validate_manager_event_replay,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.errors import CrossTenantAccess, InvalidValue

NOW = datetime(2026, 10, 3, 9, tzinfo=UTC)
SCOPE = ManagerWorkScope(
    "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
)


def _event(**changes):
    values = dict(
        event_id="33333333-3333-4333-8333-333333333333",
        scope=SCOPE,
        source="finance.menu_costs",
        source_event_id="menu-cost:one:v2",
        event_type=ManagerEventType.SOURCE_FACT_CHANGED,
        schema_version=1,
        aggregate_ref="case:margin-one",
        aggregate_version=2,
        causation_id="command:human-entry-one",
        correlation_ref="responsibility:margin-one",
        actor_kind="product_user",
        actor_ref="actor:owner-one",
        payload_ref="redacted:menu-cost-one-v2",
        payload_hash="a" * 64,
        evidence_refs=("evidence:menu-cost-one-v2",),
        occurred_at=NOW,
        observed_at=NOW + timedelta(seconds=1),
    )
    values.update(changes)
    return ManagerEvent(**values)


def test_replay_uses_source_identity_not_delivery_id_or_received_timestamp():
    event = _event()
    replay = replace(
        event,
        event_id="44444444-4444-4444-8444-444444444444",
        observed_at=NOW + timedelta(minutes=1),
    )
    validate_manager_event_replay(event, replay)
    assert event.source_key == (SCOPE.tenant_id, "finance.menu_costs", "menu-cost:one:v2")


@pytest.mark.parametrize(
    "changes",
    [
        {"payload_hash": "b" * 64},
        {"aggregate_version": 3},
        {"event_type": ManagerEventType.SOURCE_REPLY_RECEIVED},
        {"actor_ref": "actor:someone-else"},
        {"schema_version": 2},
        {"source_event_id": "menu-cost:different"},
        {"payload_ref": "redacted:other"},
    ],
)
def test_same_delivery_key_cannot_smuggle_different_event_content(changes):
    with pytest.raises(ManagerContractConflict):
        validate_manager_event_replay(_event(), _event(**changes))


def test_event_replay_cannot_cross_tenant_or_store():
    with pytest.raises(CrossTenantAccess):
        validate_manager_event_replay(_event(), _event(scope=ManagerWorkScope(SCOPE.tenant_id)))


@pytest.mark.parametrize(
    "changes",
    [
        {"schema_version": True},
        {"aggregate_version": 0},
        {"event_type": "source.fact_changed"},
        {"occurred_at": NOW.replace(tzinfo=None)},
        {"observed_at": NOW - timedelta(seconds=1)},
        {"payload_hash": "a" * 63},
        {"source_event_id": ""},
        {"source": " "},
        {"actor_kind": "unknown-authority"},
        {"evidence_refs": ("evidence:one", "evidence:one")},
    ],
)
def test_invalid_event_envelopes_are_rejected(changes):
    with pytest.raises(InvalidValue):
        _event(**changes)
