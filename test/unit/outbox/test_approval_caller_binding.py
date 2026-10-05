"""Dispatch binding: reserved authorship never replaces current human/service authority."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateDispatchAuthorizationDenied,
    AggregateSagaToolSpec,
    PostgresAggregateDispatchAuthorizer,
)

_AGENT = "b6d8da0e-6bea-533c-a9d9-65b19d2fd797"
_HUMAN = "11111111-1111-4111-8111-111111111111"
_OTHER = "22222222-2222-4222-8222-222222222222"
_SPEC = AggregateSagaToolSpec(
    "schedule_shift_version_commit",
    "sha256:test",
    "R3",
    lambda *_: "receipt",
    policy_tool_name="schedule_confirm",
)
_CLAIM = SimpleNamespace(tool_name="schedule_shift_version_commit", risk_tier="R3")


def _row(**overrides):
    row = {
        "snapshot_schema_version": ACTIVE_SNAPSHOT_SCHEMA_VERSION,
        "policy_snapshot": {"allowed_tools": {"schedule_confirm": "R3"}},
        "runtime_identity": {
            "actor_id": _HUMAN,
            "auth_type": "on_behalf_of",
            "caller_actor_id": _HUMAN,
        },
        "allowed_tools": ["schedule_confirm"],
        "effect_kill_switch": False,
        "action_risk_tier": "R3",
        "requester_actor_id": _AGENT,
        "auth_type": "on_behalf_of",
        "caller_actor_id": _HUMAN,
    }
    row.update(overrides)
    return row


def _check(row):
    before = deepcopy(row)
    PostgresAggregateDispatchAuthorizer._validate_frozen_and_current_tool(row, _CLAIM, _SPEC)
    assert row == before


def test_reserved_agent_proposal_binds_the_original_human_caller_without_mutating_authority():
    _check(_row())


def test_original_immutable_human_envelopes_keep_the_original_binding():
    _check(_row(requester_actor_id=_HUMAN, auth_type=None, caller_actor_id=None))


@pytest.mark.parametrize(
    "changed",
    [
        {"requester_actor_id": _HUMAN, "caller_actor_id": _OTHER},
        {"requester_actor_id": _HUMAN, "auth_type": None, "caller_actor_id": _HUMAN},
        {"requester_actor_id": _HUMAN, "auth_type": "unknown"},
        {
            "requester_actor_id": _HUMAN,
            "auth_type": "platform_service_account",
            "caller_actor_id": None,
        },
    ],
)
def test_new_metadata_cannot_silently_fall_back_to_a_matching_requester(changed):
    with pytest.raises(AggregateDispatchAuthorizationDenied):
        _check(_row(**changed))


def test_platform_service_retains_its_own_principal_and_no_human_caller():
    _check(
        _row(
            requester_actor_id=_HUMAN,
            auth_type="platform_service_account",
            caller_actor_id=None,
            runtime_identity={
                "actor_id": _HUMAN,
                "auth_type": "platform_service_account",
                "caller_actor_id": None,
            },
        )
    )


@pytest.mark.parametrize(
    "actor", [_AGENT, _AGENT.upper(), "{" + _AGENT + "}", _AGENT.replace("-", "")]
)
def test_reserved_proposer_cannot_supply_a_runtime_caller_in_any_uuid_form(actor):
    with pytest.raises(AggregateDispatchAuthorizationDenied):
        _check(
            _row(
                requester_actor_id=actor,
                auth_type=None,
                caller_actor_id=None,
                runtime_identity={
                    "actor_id": actor,
                    "auth_type": "on_behalf_of",
                    "caller_actor_id": actor,
                },
            )
        )
