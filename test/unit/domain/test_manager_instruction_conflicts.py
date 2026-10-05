from dataclasses import asdict, replace
from datetime import UTC, datetime
from uuid import UUID

import pytest
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_next_action import NextActionSubjectKind
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor
from src.domain.services.delegation_policy import (
    DelegationScope,
    SafetyDenyOverlay,
    compile_delegation_policy,
    create_delegation_policy_version,
)
from src.domain.services.manager_authority import AuthorityPath, ManagerField
from src.domain.services.manager_instruction_conflicts import (
    CurrentInstructionAuthority,
    InstructionAction,
    InstructionHoldReason,
    InstructionRequest,
    InstructionTarget,
    StaffConstraint,
    StaffConstraintKind,
    assess_instruction_conflicts,
)

TENANT = str(UUID(int=1))
STORE = str(UUID(int=2))
NOW = datetime(2026, 10, 5, tzinfo=UTC)
ASSIGN = InstructionAction(ManagerField.ASSIGNEE, "staff_task_auto_assign")
GOAL = InstructionAction(ManagerField.USER_GOAL, "revise_goal")


def policy(*, denied=()):
    version = create_delegation_policy_version(
        policy_id=str(UUID(int=3)),
        tenant_id=TENANT,
        scope_kind=DelegationScope.STORE,
        store_id=STORE,
        feature_id=None,
        version=1,
        goal="Verify facts before action",
        thresholds={},
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=(ASSIGN.name,),
        a1_bundle_limits={},
        forbidden_actions=denied,
        retention_days=30,
        effective_from=NOW,
        expires_at=None,
        created_by="owner",
        approved_by="owner",
        supersedes_version=None,
    )
    return compile_delegation_policy(
        tenant_id=TENANT,
        store_id=STORE,
        feature_id="F01",
        policies=(version,),
        platform_hard_denies=frozenset(),
        safety_overlay=SafetyDenyOverlay((), 0),
        now=NOW,
    )


def target(compiled=None):
    compiled = compiled or policy()
    return InstructionTarget(
        scope=ManagerWorkScope(TENANT, STORE),
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=str(UUID(int=4)),
        version=7,
        stop_epoch=2,
        policy=ResponsibilityPolicyBinding(
            compiled.delegation_policy_ref,
            compiled.delegation_policy_version,
            compiled.delegation_policy_hash,
        ),
        compiled_authorization_digest=compiled.compiled_authorization_digest,
    )


def authority(number, role="owner"):
    actor = ManagerRepositoryActor(
        TENANT,
        str(UUID(int=number)),
        "human",
        f"membership:{UUID(int=number + 100)}",
        NOW,
        0,
    )
    return CurrentInstructionAuthority(
        actor,
        ConversationAccess(TENANT, actor.principal_id, frozenset({STORE}), role),
    )


def request(number, author, *, action=ASSIGN, digest="a" * 64, current_target=None):
    return InstructionRequest(
        request_id=str(UUID(int=number)),
        request_version=1,
        source="intent",
        target=current_target or target(),
        action=action,
        value_hash=digest,
        actor=author.actor,
        writer=AuthorityPath.MANAGER_CASE_CAS,
    )


def assess(requests=(), *, authorities=(), current_target=None, compiled=None, constraints=()):
    compiled = compiled or policy()
    return assess_instruction_conflicts(
        current_target=current_target or target(compiled),
        current_policy=compiled,
        requests=requests,
        current_authorities={a.actor.principal_id: a for a in authorities},
        staff_constraints=constraints,
    )


@pytest.mark.parametrize("roles", [("hq_admin", "owner"), ("store_manager", "store_manager")])
def test_legitimate_disagreement_holds_only_affected_action_and_preserves_both_refs(roles):
    a, b = authority(10, roles[0]), authority(11, roles[1])
    first, second = request(20, a), request(21, b, digest="b" * 64)
    unrelated = request(22, a, action=GOAL)
    result = assess((first, second, unrelated), authorities=(a, b))

    assert result.target == first.target
    assert result.request_refs == (first.reference, second.reference, unrelated.reference)
    assert result.holds_effect(ASSIGN)
    assert not result.holds_effect(GOAL)
    assert len(result.holds) == 1
    hold = result.holds[0]
    assert hold.request_refs == (first.reference, second.reference)
    assert hold.authority_refs == (a.actor.authorization_ref, b.actor.authorization_ref)
    assert hold.authority_bindings == (
        (first.reference, a.actor.authorization_ref),
        (second.reference, b.actor.authorization_ref),
    )
    assert hold.reasons == (InstructionHoldReason.INCOMPATIBLE_REQUESTS,)
    assert not hasattr(result, "winner")
    # The assessment carries no run, outbox, lifecycle or tool-execution permission.
    assert set(asdict(result)) == {"target", "request_refs", "holds"}


def test_equal_payloads_preserve_distinct_approval_requests_without_duplicate_conflict():
    a, b = authority(10), authority(11, "hq_admin")
    first, second = request(20, a), request(21, b)
    result = assess((second, first, first), authorities=(a, b))
    assert result.request_refs == (first.reference, second.reference)
    assert result.holds == ()


def test_same_request_reference_cannot_be_rebound_to_a_different_payload():
    a = authority(10)
    first = request(20, a)
    with pytest.raises(ManagerContractConflict, match="request reference"):
        assess((first, replace(first, value_hash="b" * 64)), authorities=(a,))


@pytest.mark.parametrize("change", [dict(version=8), dict(stop_epoch=3)])
def test_stale_target_or_stop_barrier_is_rejected_before_conflict_evaluation(change):
    a = authority(10)
    first = request(20, a)
    with pytest.raises(ManagerContractConflict, match="target"):
        assess((first,), authorities=(a,), current_target=replace(first.target, **change))


def test_changed_policy_binding_is_not_silently_used_for_an_old_instruction():
    a = authority(10)
    first = request(20, a)
    with pytest.raises(ManagerContractConflict, match="policy"):
        assess((first,), authorities=(a,), compiled=policy(denied=(ASSIGN.name,)))


def test_authority_must_be_resolved_again_instead_of_trusting_the_historical_ref():
    with pytest.raises(PermissionDenied, match="current authority"):
        assess((request(20, authority(10)),))


@pytest.mark.parametrize(
    "change", [dict(authorization_ref=f"membership:{UUID(int=999)}"), dict(revocation_epoch=1)]
)
def test_membership_replacement_and_revocation_epoch_change_reject_old_request(change):
    a = authority(10)
    now = replace(a, actor=replace(a.actor, **change))
    with pytest.raises(PermissionDenied, match="current authority"):
        assess((request(20, a),), authorities=(now,))


def test_current_role_and_store_scope_cannot_be_overridden_by_request_role():
    a = authority(10)
    for access in (
        replace(a.access, role="staff"),
        replace(a.access, authorized_store_ids=frozenset()),
    ):
        with pytest.raises(PermissionDenied):
            assess((request(20, a),), authorities=(replace(a, access=access),))


def test_cross_tenant_authority_cannot_be_used_to_hold_another_tenants_action():
    a = authority(10)
    other = replace(
        a,
        actor=replace(a.actor, tenant_id=str(UUID(int=99))),
        access=replace(a.access, tenant_id=str(UUID(int=99))),
    )
    with pytest.raises(CrossTenantAccess):
        assess((request(20, other),), authorities=(other,))


def test_case_projection_cannot_override_a_canonical_provider_result_writer():
    a = authority(10, "store_manager")
    instruction = request(
        20, a, action=InstructionAction(ManagerField.PROVIDER_OUTCOME, "revise_outcome")
    )
    with pytest.raises(PermissionDenied, match="owned by"):
        assess((instruction,), authorities=(a,))


def test_current_policy_deny_wins_even_for_a_legitimate_owner_request():
    a = authority(10)
    compiled = policy(denied=(ASSIGN.name,))
    instruction = request(20, a, current_target=target(compiled))
    with pytest.raises(PermissionDenied, match="policy forbids"):
        assess((instruction,), authorities=(a,), compiled=compiled)


def test_staff_personal_preference_cannot_revise_an_organizational_goal():
    staff = authority(10, "staff")
    with pytest.raises(PermissionDenied, match="role"):
        assess((request(20, staff, action=GOAL),), authorities=(staff,))


@pytest.mark.parametrize("kind", list(StaffConstraintKind))
def test_staff_constraint_holds_only_its_action_without_personal_reason_fields(kind):
    owner, staff = authority(10), authority(11, "staff")
    instruction = request(20, owner)
    constraint = StaffConstraint(
        request_id=str(UUID(int=30)),
        request_version=1,
        target=instruction.target,
        action=ASSIGN,
        actor=staff.actor,
        kind=kind,
    )
    result = assess((instruction,), authorities=(owner, staff), constraints=(constraint,))
    hold = result.holds[0]
    assert result.holds_effect(ASSIGN)
    assert not result.holds_effect(GOAL)
    assert hold.constraint_refs == (constraint.reference,)
    assert hold.constraint_states == ((constraint.reference, kind),)
    assert hold.reasons == (InstructionHoldReason.STAFF_CONSTRAINT,)
    assert hold.request_refs == (instruction.reference,)
    assert staff.actor.authorization_ref in hold.authority_refs
    assert "reason" not in asdict(constraint)
    assert "body" not in asdict(constraint)
    assert "private" not in repr(result)


def test_staff_constraint_cannot_be_submitted_as_another_role_or_unresolved_actor():
    owner = authority(10)
    constraint = StaffConstraint(
        str(UUID(int=30)), 1, target(), ASSIGN, owner.actor, StaffConstraintKind.UNAVAILABLE
    )
    with pytest.raises(PermissionDenied, match="staff"):
        assess(authorities=(owner,), constraints=(constraint,))
    with pytest.raises(PermissionDenied, match="current authority"):
        assess(constraints=(constraint,))


@pytest.mark.parametrize(
    "change",
    [
        dict(version=True),
        dict(stop_epoch=-1),
        dict(subject_kind=NextActionSubjectKind.INTENT_DRAFT),
        dict(subject_kind=NextActionSubjectKind.RESPONSIBILITY),
        dict(scope=ManagerWorkScope(TENANT)),
    ],
)
def test_target_is_a_versioned_store_work_subject_not_an_unconfirmed_or_tenant_wide_scope(change):
    with pytest.raises(InvalidValue):
        replace(target(), **change)


def test_reference_and_action_fields_cannot_carry_free_form_personal_reasons():
    a = authority(10)
    with pytest.raises(InvalidValue):
        replace(request(20, a), request_id="cannot work because of a medical diagnosis")
    with pytest.raises(InvalidValue):
        InstructionAction(ManagerField.ASSIGNEE, "cannot work because of a medical diagnosis")
    with pytest.raises(InvalidValue):
        replace(request(20, a), value_hash="raw private utterance")


def test_bounded_immutable_inputs_do_not_allow_mutable_request_lists():
    with pytest.raises(InvalidValue):
        assess(requests=[])


def test_same_field_with_distinct_action_keys_does_not_create_a_blanket_case_hold():
    a, b = authority(10), authority(11)
    first = request(20, a)
    other_action = InstructionAction(ManagerField.ASSIGNEE, "prepare_shift_alternative")
    other = request(21, b, action=other_action, digest="b" * 64)
    result = assess((first, other), authorities=(a, b))
    assert result.holds == ()


def test_no_conflict_does_not_expand_absent_autonomous_delegation():
    a = authority(10)
    compiled = compile_delegation_policy(
        tenant_id=TENANT,
        store_id=STORE,
        feature_id="F01",
        policies=(),
        platform_hard_denies=frozenset(),
        safety_overlay=SafetyDenyOverlay((), 0),
        now=NOW,
    )
    result = assess(
        (request(20, a, current_target=target(compiled)),), authorities=(a,), compiled=compiled
    )
    assert result.holds == ()
    assert compiled.allowed_a0_actions == ()
    assert not hasattr(result, "allowed_actions")
