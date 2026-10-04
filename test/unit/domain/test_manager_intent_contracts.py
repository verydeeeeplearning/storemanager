"""Private review drafts carry no accepted-work or effect authority."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_case import CompletionContract
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    ManagerIntentKind,
    ManagerIntentPayload,
    intent_preview_hash,
    validate_intent_dismissal,
    validate_intent_review,
)
from src.domain.entities.manager_intent_acceptance import (
    IntentReviewState,
    ManagerIntentDismissal,
    ManagerIntentDismissRequest,
    ManagerIntentReviewItem,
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


def dismiss(value, **changes):
    store = value.payload.scope.store_id
    args = dict(
        access=ConversationAccess(
            value.payload.scope.tenant_id,
            value.owner_actor_id,
            frozenset([store] if store else []),
            "owner",
        ),
        expected_version=value.version,
        preview_hash=intent_preview_hash(value),
        now=datetime.now(UTC),
    )
    args.update(changes)
    return validate_intent_dismissal(value, **args)


def test_dismissal_requires_private_owner_scope_and_unexpired_draft():
    value = draft()
    tenant, store = value.payload.scope.tenant_id, value.payload.scope.store_id
    for access in (
        ConversationAccess(tenant, str(uuid4()), frozenset([store]), "owner"),
        ConversationAccess(str(uuid4()), value.owner_actor_id, frozenset([store]), "owner"),
        ConversationAccess(tenant, value.owner_actor_id, frozenset(), "owner"),
        ConversationAccess(tenant, value.owner_actor_id, frozenset([store]), "staff"),
    ):
        with pytest.raises(PermissionDenied):
            dismiss(value, access=access)
    with pytest.raises(PermissionDenied):
        dismiss(value, now=value.expires_at)
    dismiss(value)


@pytest.mark.parametrize("changes", [dict(expected_version=2), dict(preview_hash="a" * 64)])
def test_dismissal_rejects_stale_version_or_preview_hash(changes):
    with pytest.raises(ManagerContractConflict):
        dismiss(draft(), **changes)


def test_ambiguous_question_or_stale_basis_draft_can_still_be_dismissed():
    value = draft()
    now = datetime.now(UTC)
    stale = (ManagerActionBasis("source:reviewed", 1, now - timedelta(hours=2), now),)
    for payload in (
        replace(value.payload, kind=ManagerIntentKind.QUESTION),
        replace(value.payload, ambiguity_codes=("missing_date",)),
        replace(value.payload, basis=stale),
    ):
        changed = replace(value, payload=payload)
        dismiss(changed, preview_hash=intent_preview_hash(changed))


def test_storeless_draft_dismissal_checks_owner_not_store():
    value = draft()
    scope = ManagerWorkScope(value.payload.scope.tenant_id, None)
    storeless = replace(
        value,
        payload=replace(
            value.payload,
            kind=ManagerIntentKind.QUESTION,
            scope=scope,
            target_refs=(),
            observation_scope_ref=f"manager-observation:*:{value.payload.feature_id}",
        ),
    )
    access = ConversationAccess(scope.tenant_id, value.owner_actor_id, frozenset(), "owner")
    dismiss(storeless, access=access, preview_hash=intent_preview_hash(storeless))
    stranger = ConversationAccess(scope.tenant_id, str(uuid4()), frozenset(), "owner")
    with pytest.raises(PermissionDenied):
        dismiss(storeless, access=stranger, preview_hash=intent_preview_hash(storeless))


def test_dismiss_request_and_review_item_are_bounded_and_consistent():
    value = draft()
    now = datetime.now(UTC)
    ManagerIntentDismissRequest(value.intent_id, 1, 1, "a" * 64)
    for bad in (
        dict(intent_id="not-a-uuid"),
        dict(draft_version=0),
        dict(expected_version=True),
        dict(preview_hash="short"),
    ):
        args = dict(intent_id=value.intent_id, draft_version=1, expected_version=1)
        args["preview_hash"] = "a" * 64
        args.update(bad)
        with pytest.raises(InvalidValue):
            ManagerIntentDismissRequest(**args)
    record = dict(
        dismissal_id=str(uuid4()),
        tenant_id=value.payload.scope.tenant_id,
        actor_id=value.owner_actor_id,
        intent_id=value.intent_id,
        draft_version=1,
        idempotency_key="manager-dismiss-key",
        request_hash="c" * 64,
        dismissed_at=now,
    )
    ManagerIntentDismissal(**record)
    for bad in (dict(dismissed_at=now.replace(tzinfo=None)), dict(idempotency_key=" ")):
        with pytest.raises(InvalidValue):
            ManagerIntentDismissal(**{**record, **bad})
    ManagerIntentReviewItem(value, IntentReviewState.OPEN, None)
    ManagerIntentReviewItem(value, IntentReviewState.DISMISSED, now)
    for state, at in (
        (IntentReviewState.OPEN, now),
        (IntentReviewState.DISMISSED, None),
        ("dismissed", now),
    ):
        with pytest.raises(InvalidValue):
            ManagerIntentReviewItem(value, state, at)


def test_review_item_business_date_is_a_plain_date_or_absent():
    value = draft()
    item = ManagerIntentReviewItem(
        value, IntentReviewState.OPEN, None, business_date=date(2026, 7, 16)
    )
    assert item.business_date == date(2026, 7, 16)
    assert ManagerIntentReviewItem(value, IntentReviewState.OPEN, None).business_date is None
    for bad in (datetime(2026, 7, 16, tzinfo=UTC), "2026-07-16"):
        with pytest.raises(InvalidValue):
            ManagerIntentReviewItem(value, IntentReviewState.OPEN, None, business_date=bad)
