"""Private review drafts carry no accepted-work or effect authority."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_case import CompletionContract
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    ManagerIntentKind,
    ManagerIntentPayload,
    intent_preview_hash,
    validate_intent_review,
)
from src.domain.entities.manager_next_action import ManagerActionBasis
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied


def draft(**changes):
    now = datetime.now(UTC)
    tenant, store, owner = str(uuid4()), str(uuid4()), str(uuid4())
    payload = ManagerIntentPayload(
        ManagerIntentKind.TASK,
        ManagerWorkScope(tenant, store),
        "F06",
        "mon03",
        f"private-conversation:{uuid4()}",
        (f"store:{store}",),
        (ManagerActionBasis("source:reviewed", 1, now, now + timedelta(hours=1)),),
        (),
        None,
        ResponsibilityPolicyBinding("policy:synthetic", 1, "a" * 64),
        "sha256:" + "b" * 64,
        "검토한 자료와 누락된 조건을 정리합니다.",
        CompletionContract(required_facts=frozenset({"result:reviewed_assessment"})),
        f"manager-observation:{store}:F06",
    )
    values = dict(
        intent_id=str(uuid4()),
        conversation_id=str(uuid4()),
        source_message_id=str(uuid4()),
        owner_actor_id=owner,
        item_index=0,
        version=1,
        source_claim_generation=1,
        payload=payload,
        created_at=now,
        expires_at=now + timedelta(minutes=15),
    )
    values.update(changes)
    return ManagerIntentDraft(**values)


def review(value, **changes):
    args = dict(
        access=ConversationAccess(
            value.payload.scope.tenant_id,
            value.owner_actor_id,
            frozenset([value.payload.scope.store_id]),
            "owner",
        ),
        expected_version=value.version,
        preview_hash=intent_preview_hash(value),
        resolved_target_refs=value.payload.target_refs,
        now=datetime.now(UTC),
    )
    args.update(changes)
    return validate_intent_review(value, **args)


def test_review_hash_covers_payload_scope_version_and_source_provenance():
    value = draft()
    original = intent_preview_hash(value)
    for changed in (
        replace(value, version=2),
        replace(value, source_claim_generation=2),
        replace(value, payload=replace(value.payload, due_at=value.created_at + timedelta(days=1))),
        replace(value, payload=replace(value.payload, target_refs=("store:" + str(uuid4()),))),
    ):
        assert intent_preview_hash(changed) != original
    review(value)


@pytest.mark.parametrize(
    "changes",
    [
        dict(expected_version=2),
        dict(preview_hash="a" * 64),
        dict(resolved_target_refs=("store:incorrect",)),
    ],
)
def test_stale_or_rebound_review_fails(changes):
    with pytest.raises(ManagerContractConflict):
        review(draft(), **changes)


def test_question_or_ambiguous_draft_cannot_be_reviewed_as_accepted_work():
    value = draft()
    with pytest.raises(IllegalTransition):
        review(replace(value, payload=replace(value.payload, kind=ManagerIntentKind.QUESTION)))
    with pytest.raises(ManagerContractConflict):
        review(replace(value, payload=replace(value.payload, ambiguity_codes=("missing_date",))))


def test_private_owner_revoked_scope_and_expiry_reject_review():
    value = draft()
    access = ConversationAccess(value.payload.scope.tenant_id, str(uuid4()), frozenset(), "owner")
    with pytest.raises(PermissionDenied):
        review(value, access=access)
    with pytest.raises(PermissionDenied):
        review(value, now=value.expires_at)


@pytest.mark.parametrize(
    "field,value",
    [("item_index", True), ("item_index", 20), ("version", 0), ("source_claim_generation", 0)],
)
def test_draft_versions_and_item_indexes_are_bounded(field, value):
    with pytest.raises(InvalidValue):
        draft(**{field: value})


def test_external_url_or_raw_text_cannot_replace_private_objective_reference():
    value = draft()
    with pytest.raises(InvalidValue):
        replace(value.payload, objective_ref="https://untrusted.example/raw")


def test_review_hash_covers_operational_goal_completion_and_observation_contract():
    value = draft()
    for changed in (
        replace(value, payload=replace(value.payload, work_summary="다른 결과를 확인합니다.")),
        replace(
            value,
            payload=replace(
                value.payload,
                completion_contract=CompletionContract(
                    required_facts=frozenset({"result:changed"})
                ),
            ),
        ),
    ):
        assert intent_preview_hash(value) != intent_preview_hash(changed)
    with pytest.raises(InvalidValue):
        replace(value.payload, completion_contract=CompletionContract())
    with pytest.raises(InvalidValue):
        replace(value.payload, observation_scope_ref="unowned:scope")
