from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from src.infrastructure.api.manager_contracts import DelegationPolicyVersionRequestDTO


def _request(**changes):
    values = {
        "scope_kind": "FEATURE",
        "feature_id": "F01",
        "expected_version": 0,
        "goal": "Ask before external action.",
        "thresholds": {},
        "digest_schedule": [],
        "escalation_chain": ["owner"],
        "allowed_a0_actions": [],
        "a1_bundle_limits": {},
        "forbidden_actions": ["external_notify"],
        "effective_from": datetime(2026, 7, 14, tzinfo=UTC),
        "idempotency_key": "policy-contract-1",
    }
    return DelegationPolicyVersionRequestDTO(**{**values, **changes})


def test_delegation_policy_contract_accepts_exact_feature_scope() -> None:
    request = _request()

    assert request.feature_id == "F01"
    assert request.expected_version == 0


@pytest.mark.parametrize(
    "changes",
    (
        {"store_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"},
        {"thresholds": {"amount": -1}},
        {"effective_from": datetime(2026, 7, 14)},
        {"tenant_id": "attacker"},
    ),
)
def test_delegation_policy_contract_rejects_scope_limit_and_authority_drift(changes) -> None:
    with pytest.raises(ValidationError):
        _request(**changes)
