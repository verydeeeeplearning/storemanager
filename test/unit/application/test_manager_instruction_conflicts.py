from dataclasses import replace
from datetime import timedelta
from uuid import UUID

import pytest
from src.application.use_cases.manager_instruction_conflicts import RecordManagerReassignment
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.manager_instruction_conflicts import (
    REASSIGN_ACTION,
    CaseReassignCommand,
    CaseReassignRequest,
    ReassignHead,
    ReassignHeadState,
    assess_reassign_requests,
    reassignment_value_hash,
    require_reassign_apply,
)
from src.domain.value_objects.manager import CaseOwnerKind

from test.unit.domain.test_manager_instruction_conflicts import (
    NOW,
    TENANT,
    authority,
    policy,
    target,
)


def proposal(number, author, *, assignee=30, owner_kind=CaseOwnerKind.OWNER, goal="goal:original"):
    return CaseReassignRequest(
        request_id=str(UUID(int=number)),
        target=target(),
        actor=author.actor,
        owner_kind=owner_kind,
        owner_ref=str(UUID(int=assignee)),
        goal_ref=goal,
        canonical_refs=(f"canonical:{number}",),
        approval_refs=(f"approval:original-{number}",),
        source_hash=f"{number:064x}",
        created_at=NOW,
        expires_at=NOW + timedelta(minutes=15),
    )


def head(requests, state=ReassignHeadState.COMPATIBLE):
    return ReassignHead(target(), len(requests), state, requests)


def test_command_canonicalizes_uuid_but_accepts_no_caller_policy_hash_or_role():
    value = CaseReassignCommand(str(UUID(int=4)).upper(), 7, 0, UUID(int=30).hex, "proposal-key")
    assert value.assignee_ref == str(UUID(int=30))
    assert not hasattr(value, "policy")
    assert not hasattr(value, "owner_kind")
    with pytest.raises(TypeError):
        CaseReassignCommand(
            str(UUID(int=4)), 7, 0, str(UUID(int=30)), "proposal-key", desired_hash="a" * 64
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("expected_case_version", 0),
        ("expected_head_version", -1),
        ("expected_head_version", True),
        ("assignee_ref", "staff:private reason"),
        ("idempotency_key", "bad"),
    ],
)
def test_closed_command_rejects_invalid_values(field, value):
    values = dict(
        case_id=str(UUID(int=4)),
        expected_case_version=7,
        expected_head_version=0,
        assignee_ref=str(UUID(int=30)),
        idempotency_key="proposal-key",
    )
    values[field] = value
    with pytest.raises(InvalidValue):
        CaseReassignCommand(**values)


def test_desired_hash_ignores_source_author_and_original_provenance():
    a, b = authority(10), authority(11, "hq_admin")
    first, second = proposal(20, a), proposal(21, b, goal="goal:second")
    assert first.value_hash == second.value_hash
    assert first.value_hash == reassignment_value_hash(CaseOwnerKind.OWNER, UUID(int=30).hex)
    assert first.value_hash != reassignment_value_hash(CaseOwnerKind.HQ_ADMIN, str(UUID(int=30)))
    assessment = assess_reassign_requests(
        target(), policy(), (first, second), {a.actor.principal_id: a, b.actor.principal_id: b}
    )
    assert not assessment.holds_effect(REASSIGN_ACTION)
    assert assessment.request_refs == (first.reference, second.reference)
    assert first.approval_refs != second.approval_refs


@pytest.mark.parametrize("role", [CaseOwnerKind.STAFF, CaseOwnerKind.AGENT])
def test_server_assignment_catalog_excludes_non_manager_targets(role):
    with pytest.raises(InvalidValue):
        reassignment_value_hash(role, str(UUID(int=30)))


def test_conflict_holds_reassign_without_automatic_owner_or_hq_winner():
    a, b = authority(10), authority(11, "hq_admin")
    requests = (proposal(20, a), proposal(21, b, assignee=31))
    result = assess_reassign_requests(
        target(), policy(), requests, {a.actor.principal_id: a, b.actor.principal_id: b}
    )
    assert result.holds_effect(REASSIGN_ACTION)
    assert result.holds[0].request_refs == tuple(r.reference for r in requests)
    assert not hasattr(result, "winner")
    with pytest.raises(ManagerContractConflict):
        require_reassign_apply(
            head(requests, ReassignHeadState.HOLD), target(), requests[0].value_hash, NOW
        )


def test_revoked_participant_rejects_equal_desired_value_before_compatibility():
    a, b = authority(10), authority(11)
    with pytest.raises(PermissionDenied):
        assess_reassign_requests(
            target(), policy(), (proposal(20, a), proposal(21, b)), {a.actor.principal_id: a}
        )


@pytest.mark.parametrize(
    "change",
    [{"version": 8}, {"stop_epoch": 3}, {"compiled_authorization_digest": "sha256:" + "a" * 64}],
)
def test_apply_never_rebases_old_target(change):
    first = proposal(20, authority(10))
    with pytest.raises(ManagerContractConflict):
        require_reassign_apply(head((first,)), replace(target(), **change), first.value_hash, NOW)


def test_compatible_apply_requires_original_desired_value_and_unexpired_provenance():
    first = proposal(20, authority(10))
    require_reassign_apply(head((first,)), target(), first.value_hash, NOW)
    with pytest.raises(ManagerContractConflict):
        require_reassign_apply(head((first,)), target(), "c" * 64, NOW)
    with pytest.raises(ManagerContractConflict):
        require_reassign_apply(head((first,)), target(), first.value_hash, first.expires_at)
    with pytest.raises(ManagerContractConflict):
        require_reassign_apply(
            head((first,), ReassignHeadState.APPLIED), target(), first.value_hash, NOW
        )


def test_source_privacy_and_aware_time_are_closed_values():
    first = proposal(20, authority(10))
    assert not hasattr(first, "reason")
    with pytest.raises(InvalidValue):
        replace(first, created_at=NOW.replace(tzinfo=None))
    with pytest.raises(InvalidValue):
        replace(first, expires_at=NOW)


def test_usecase_passes_verified_identity_and_closed_command_without_minting_authority():
    class Repository:
        def record(self, identity, command):
            self.seen = (identity, command)
            return "server-result"

    repository = Repository()
    command = CaseReassignCommand(str(UUID(int=4)), 7, 0, str(UUID(int=30)), "proposal-key")
    identity = ProductIdentity(TENANT, str(UUID(int=10)), "owner")
    assert RecordManagerReassignment(repository).execute(identity, command) == "server-result"
    assert repository.seen == (identity, command)
    with pytest.raises(PermissionDenied):
        RecordManagerReassignment(repository).execute(replace(identity, role="staff"), command)
