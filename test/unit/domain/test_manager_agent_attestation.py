from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_agent_attestation import (
    ManagerAgentHumanAttestation,
    manager_completion_contract_hash,
)
from src.domain.entities.manager_intent_acceptance import ManagerAgentAcceptedIntentSnapshot
from src.domain.errors import InvalidValue

from test.unit.domain.test_manager_agent_intent_provenance import snapshot_values


def accepted_snapshot():
    values = snapshot_values()
    values["initial_decision_id"] = None
    values["reviewed_payload"] = replace(
        values["reviewed_payload"],
        policy=replace(values["reviewed_payload"].policy, policy_ref="manager-internal-v1"),
        tool_arguments={"autonomous_declaration": {"completion_conditions": ["근거를 확인합니다"]}},
    )
    return ManagerAgentAcceptedIntentSnapshot(**values)


def test_confirmation_hash_binds_the_exact_reviewed_conditions_and_contract():
    snapshot = accepted_snapshot()
    original = manager_completion_contract_hash(snapshot)
    assert len(original) == 64 and original == manager_completion_contract_hash(snapshot)
    for changed in (
        replace(snapshot, snapshot_id=str(uuid4())),
        replace(snapshot, review_hash="b" * 64),
        replace(
            snapshot,
            reviewed_payload=replace(
                snapshot.reviewed_payload,
                tool_arguments={"autonomous_declaration": {"completion_conditions": ["다른 조건"]}},
            ),
        ),
        replace(
            snapshot,
            reviewed_payload=replace(
                snapshot.reviewed_payload,
                completion_contract=replace(
                    snapshot.reviewed_payload.completion_contract,
                    human_attestation_required=(
                        not snapshot.reviewed_payload.completion_contract.human_attestation_required
                    ),
                ),
            ),
        ),
    ):
        assert manager_completion_contract_hash(changed) != original


def attestation(**changes):
    now = datetime.now(UTC)
    token = str(uuid4())
    values = dict(
        attestation_id=token,
        tenant_id=str(uuid4()),
        store_id=str(uuid4()),
        case_id=str(uuid4()),
        accepted_snapshot_id=str(uuid4()),
        contract_hash="a" * 64,
        case_version=2,
        confirmed=True,
        actor_id=str(uuid4()),
        evidence_ref=f"manager-completion-attestation:{token}",
        recorded_at=now,
        expires_at=now + timedelta(hours=1),
    )
    values.update(changes)
    return ManagerAgentHumanAttestation(**values)


@pytest.mark.parametrize(
    "changes",
    [
        {"confirmed": "yes"},
        {"confirmed": 1},
        {"case_version": True},
        {"case_version": 0},
        {"actor_id": "model-chosen-actor"},
        {"contract_hash": "unverified"},
        {"evidence_ref": "user-supplied-receipt"},
        {"recorded_at": datetime.now()},
        {"expires_at": datetime(2000, 1, 1, tzinfo=UTC)},
    ],
)
def test_confirmation_proof_rejects_forged_or_unbounded_fields(changes):
    with pytest.raises(InvalidValue):
        attestation(**changes)


def test_negative_human_confirmation_is_a_record_not_completion_authority():
    assert attestation(confirmed=False).confirmed is False
