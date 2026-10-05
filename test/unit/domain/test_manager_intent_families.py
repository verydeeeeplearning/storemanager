"""A correction creates a new immutable v1; only a person changes the logical head."""

from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intent import ManagerIntentKind, intent_preview_hash
from src.domain.entities.manager_intent_family import (
    IntentFamilyState,
    ManagerIntentFamily,
    ManagerIntentFamilyAdoption,
    ManagerIntentSourceWitness,
    adopt_intent_candidate,
    family_preview_hash,
    require_family_candidate,
    require_family_head,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied

from test.unit.domain.test_manager_intent_contracts import draft


@pytest.fixture
def scenario():
    original = draft()
    source = ManagerIntentSourceWitness(
        original.source_message_id,
        original.payload.objective_ref,
        "c" * 64,
        1,
        original.expires_at,
    )
    family = ManagerIntentFamily(
        str(uuid4()),
        original.payload.scope.tenant_id,
        original.owner_actor_id,
        original.conversation_id,
        (original.payload.scope.store_id,),
        original,
        source,
        1,
        original.intent_id,
        intent_preview_hash(original),
        original.created_at,
        original.expires_at,
    )
    candidate = replace(
        original,
        intent_id=str(uuid4()),
        source_message_id=str(uuid4()),
        created_at=original.created_at + timedelta(seconds=1),
        payload=replace(
            original.payload,
            objective_ref=f"private-conversation:{uuid4()}",
            work_summary="새 날짜의 자료를 확인합니다.",
        ),
    )
    correction = ManagerIntentSourceWitness(
        candidate.source_message_id,
        candidate.payload.objective_ref,
        "d" * 64,
        2,
        original.expires_at + timedelta(minutes=5),
    )
    access = ConversationAccess(
        family.tenant_id, family.owner_actor_id, frozenset(family.store_ids), "owner"
    )
    request = ManagerIntentFamilyAdoption(
        family.family_id,
        1,
        original.intent_id,
        family.head_preview_hash,
        family_preview_hash(family),
        candidate.intent_id,
        intent_preview_hash(candidate),
    )
    return family, candidate, correction, access, request


def adopt(scenario, **changes):
    family, candidate, correction, access, request = scenario
    args = dict(
        family=family,
        candidate=candidate,
        source=correction,
        access=access,
        request=request,
        now=candidate.created_at,
    )
    args.update(changes)
    return adopt_intent_candidate(**args)


def test_prepare_does_not_select_and_adopt_distinguishes_logical_and_actual_versions(scenario):
    family, candidate, source, access, _ = scenario
    require_family_candidate(family, candidate, source, access, now=candidate.created_at)
    assert family.logical_version == 1 and family.head_intent_id == family.original.intent_id
    selected = adopt(scenario)
    assert selected.logical_version == 2 and selected.head_intent_id == candidate.intent_id
    assert candidate.version == family.original.version == 1
    assert selected.expires_at == family.expires_at
    assert selected.original == family.original
    require_family_head(selected, candidate.intent_id, intent_preview_hash(candidate))
    with pytest.raises(ManagerContractConflict):
        require_family_head(selected, family.original.intent_id, family.head_preview_hash)


@pytest.mark.parametrize(
    "field,value",
    [
        ("expected_logical_version", 2),
        ("expected_head_intent_id", str(uuid4())),
        ("expected_head_preview_hash", "e" * 64),
        ("family_preview_hash", "e" * 64),
        ("candidate_intent_id", str(uuid4())),
        ("candidate_preview_hash", "e" * 64),
    ],
)
def test_two_tabs_and_changed_candidate_are_rejected(scenario, field, value):
    with pytest.raises(ManagerContractConflict):
        adopt(scenario, request=replace(scenario[-1], **{field: value}))


@pytest.mark.parametrize(
    "field,value",
    [
        ("version", 2),
        ("item_index", 1),
        ("conversation_id", str(uuid4())),
        ("owner_actor_id", str(uuid4())),
    ],
)
def test_candidate_identity_cannot_reuse_revision_or_expand_to_siblings(scenario, field, value):
    with pytest.raises(ManagerContractConflict):
        adopt(scenario, candidate=replace(scenario[1], **{field: value}))


@pytest.mark.parametrize(
    "field,value",
    [
        ("target_refs", ("store:" + str(uuid4()),)),
        ("kind", ManagerIntentKind.RESPONSIBILITY),
        ("ambiguity_codes", ("missing_date",)),
        ("compiled_authorization_digest", "sha256:" + "f" * 64),
    ],
)
def test_policy_target_and_ambiguous_expansion_fail_closed(scenario, field, value):
    candidate = scenario[1]
    with pytest.raises(ManagerContractConflict):
        adopt(
            scenario,
            candidate=replace(candidate, payload=replace(candidate.payload, **{field: value})),
        )


@pytest.mark.parametrize(
    "change", ["other_owner", "partial_scope", "staff", "expired_original", "expired_correction"]
)
def test_current_private_authority_and_both_source_deadlines_are_required(scenario, change):
    family, candidate, source, access, _ = scenario
    changes = {}
    if change == "other_owner":
        changes["access"] = replace(access, actor_id=str(uuid4()))
    elif change == "partial_scope":
        changes["access"] = replace(access, authorized_store_ids=frozenset())
    elif change == "staff":
        changes["access"] = replace(access, role="staff")
    elif change == "expired_original":
        changes["now"] = family.expires_at
    else:
        changes["source"] = replace(source, expires_at=candidate.created_at)
    with pytest.raises(PermissionDenied):
        adopt(scenario, **changes)


@pytest.mark.parametrize("state", [IntentFamilyState.ACCEPTED, IntentFamilyState.DISMISSED])
def test_terminal_family_never_reopens_or_accepts_a_late_candidate(scenario, state):
    with pytest.raises(IllegalTransition):
        adopt(scenario, family=replace(scenario[0], state=state))


def test_actual_source_ref_hash_and_sequence_are_bound(scenario):
    with pytest.raises(ManagerContractConflict):
        adopt(scenario, source=replace(scenario[2], message_id=str(uuid4())))
    with pytest.raises(ManagerContractConflict):
        adopt(scenario, source=replace(scenario[2], body_ref=f"private-conversation:{uuid4()}"))
    with pytest.raises(ManagerContractConflict):
        adopt(scenario, source=replace(scenario[2], sequence=1))


def test_family_preview_is_sensitive_to_logical_head_and_ttl_without_raw_body(scenario):
    family = scenario[0]
    assert family_preview_hash(family) != family_preview_hash(adopt(scenario))
    assert family_preview_hash(family) != family_preview_hash(
        replace(family, expires_at=family.expires_at - timedelta(seconds=1))
    )
    with pytest.raises(InvalidValue):
        replace(family, logical_version=True)
