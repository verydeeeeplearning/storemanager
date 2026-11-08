"""PLAN_68 K01: durable receipt, private access and fenced message recovery."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from src.domain.entities.manager_conversation import (
    ConversationAccess,
    ConversationMessage,
    ManagerConversation,
    MessageAcceptedReceipt,
    MessageProcessingReceipt,
    MessageProcessingStatus,
    PreparedConversationContent,
    claim_message_processing,
    complete_message_processing,
    fail_message_processing,
    require_conversation_access,
    retire_message_processing,
)
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied

NOW = datetime(2026, 10, 3, 6, tzinfo=UTC)
TENANT, OWNER, STORE, CONVERSATION, MESSAGE, CLIENT, RESULT = (
    str(UUID(int=n)) for n in range(1, 8)
)


def conversation() -> ManagerConversation:
    return ManagerConversation(
        conversation_id=CONVERSATION,
        tenant_id=TENANT,
        owner_actor_id=OWNER,
        store_ids=(STORE,),
        version=1,
        last_sequence=0,
        created_at=NOW,
        updated_at=NOW,
        expires_at=NOW + timedelta(days=1),
        retention_policy_ref="retention:synthetic-test",
    )


def access(**changes: object) -> ConversationAccess:
    return replace(ConversationAccess(TENANT, OWNER, frozenset({STORE}), "owner"), **changes)


def pending() -> MessageProcessingReceipt:
    return MessageProcessingReceipt(
        tenant_id=TENANT,
        conversation_id=CONVERSATION,
        message_id=MESSAGE,
        status=MessageProcessingStatus.PENDING,
        available_at=NOW,
    )


def test_private_conversation_requires_owner_and_current_store_membership():
    require_conversation_access(conversation(), access(), now=NOW)
    for denied in (
        access(actor_id=str(UUID(int=20))),
        access(tenant_id=str(UUID(int=21))),
        access(authorized_store_ids=frozenset()),
    ):
        with pytest.raises(PermissionDenied):
            require_conversation_access(conversation(), denied, now=NOW)


def test_access_carries_the_authenticated_role_for_current_membership_revalidation():
    with pytest.raises(InvalidValue):
        replace(access(), role="invented_admin")


def test_retention_expiry_revokes_read_and_write_without_claiming_purge():
    with pytest.raises(PermissionDenied):
        require_conversation_access(conversation(), access(), now=NOW + timedelta(days=1))
    assert conversation().expires_at == NOW + timedelta(days=1)


@pytest.mark.parametrize(
    "changes",
    [
        {"store_ids": ()},
        {"store_ids": (STORE, STORE)},
        {"store_ids": [STORE]},
        {"version": True},
        {"last_sequence": -1},
        {"expires_at": NOW},
        {"created_at": NOW.replace(tzinfo=None)},
        {"updated_at": NOW - timedelta(seconds=1)},
    ],
)
def test_invalid_conversation_boundaries_are_rejected(changes):
    with pytest.raises(InvalidValue):
        replace(conversation(), **changes)


def test_content_holds_only_reviewed_reference_hash_and_retention_scope():
    content = PreparedConversationContent("content:1", "a" * 64, "retention:1", NOW)
    message = ConversationMessage(TENANT, CONVERSATION, MESSAGE, CLIENT, 1, "user", content, NOW)
    assert message.content.body_ref == "content:1"
    assert not hasattr(message, "body")
    with pytest.raises(InvalidValue):
        replace(content, content_sha256="not-a-hash")
    with pytest.raises(InvalidValue):
        replace(message, role="system")


def test_claim_is_due_bounded_and_only_one_unexpired_lease_can_work():
    claim = claim_message_processing(pending(), owner="worker-a", now=NOW, lease_seconds=30)
    assert claim.status is MessageProcessingStatus.PROCESSING
    assert claim.claim_generation == 1
    assert claim.attempts == 1
    with pytest.raises(IllegalTransition):
        claim_message_processing(claim, owner="worker-b", now=NOW, lease_seconds=30)
    with pytest.raises(IllegalTransition):
        claim_message_processing(
            replace(pending(), available_at=NOW + timedelta(seconds=1)),
            owner="worker-a",
            now=NOW,
            lease_seconds=30,
        )


def test_expired_claim_recovery_fences_the_old_worker_and_preserves_identity():
    first = claim_message_processing(pending(), owner="worker-a", now=NOW, lease_seconds=10)
    second = claim_message_processing(
        first, owner="worker-b", now=NOW + timedelta(seconds=10), lease_seconds=30
    )
    assert second.message_id == first.message_id
    assert second.claim_generation == 2
    with pytest.raises(IllegalTransition):
        complete_message_processing(
            second,
            owner="worker-a",
            generation=1,
            now=NOW + timedelta(seconds=11),
            result_message_id=RESULT,
        )
    done = complete_message_processing(
        second,
        owner="worker-b",
        generation=2,
        now=NOW + timedelta(seconds=11),
        result_message_id=RESULT,
    )
    assert done.status is MessageProcessingStatus.COMPLETED
    assert done.result_message_id == RESULT
    assert done.lease_owner is None
    assert not hasattr(done, "case_completed")


def test_expired_worker_cannot_publish_a_result_before_reclaim():
    claim = claim_message_processing(pending(), owner="a", now=NOW, lease_seconds=1)
    with pytest.raises(IllegalTransition):
        complete_message_processing(
            claim,
            owner="a",
            generation=1,
            now=NOW + timedelta(seconds=1),
            result_message_id=RESULT,
        )


def test_repeated_worker_crashes_do_not_create_an_unbounded_claim_loop():
    first = claim_message_processing(pending(), owner="a", now=NOW, lease_seconds=1, max_attempts=2)
    second = claim_message_processing(
        first, owner="b", now=NOW + timedelta(seconds=1), lease_seconds=1, max_attempts=2
    )
    stopped = claim_message_processing(
        second, owner="c", now=NOW + timedelta(seconds=2), lease_seconds=1, max_attempts=2
    )
    assert stopped.status is MessageProcessingStatus.FAILED
    assert stopped.attempts == 2
    assert stopped.error_code == "attempt_limit"
    assert stopped.lease_owner is None


def test_transient_failure_can_retry_without_becoming_an_accepted_work():
    claim = claim_message_processing(pending(), owner="a", now=NOW, lease_seconds=30)
    retry = fail_message_processing(
        claim,
        owner="a",
        generation=1,
        now=NOW,
        error_code="model_unavailable",
        retry_at=NOW + timedelta(seconds=10),
        max_attempts=2,
    )
    assert retry.status is MessageProcessingStatus.PENDING
    assert retry.available_at == NOW + timedelta(seconds=10)
    second = claim_message_processing(
        retry, owner="b", now=NOW + timedelta(seconds=10), lease_seconds=30
    )
    final = fail_message_processing(
        second,
        owner="b",
        generation=2,
        now=NOW + timedelta(seconds=11),
        error_code="model_unavailable",
        retry_at=NOW + timedelta(seconds=20),
        max_attempts=2,
    )
    assert final.status is MessageProcessingStatus.FAILED
    with pytest.raises(IllegalTransition):
        claim_message_processing(final, owner="c", now=NOW, lease_seconds=30)


def test_error_contract_never_uses_provider_exception_text():
    claim = claim_message_processing(pending(), owner="a", now=NOW, lease_seconds=30)
    with pytest.raises(InvalidValue):
        fail_message_processing(
            claim,
            owner="a",
            generation=1,
            now=NOW,
            error_code="provider said: secret customer message",
            max_attempts=2,
        )


def test_retry_request_future_is_distinct_from_current_lease_observation():
    claim = claim_message_processing(pending(), owner="a", now=NOW, lease_seconds=30)
    due = NOW + timedelta(microseconds=1)
    retry = fail_message_processing(
        claim,
        owner="a",
        generation=1,
        now=NOW + timedelta(seconds=2),
        retry_requested_at=NOW,
        error_code="model_timeout",
        retry_at=due,
        max_attempts=3,
    )
    assert retry.status is MessageProcessingStatus.PENDING
    assert retry.available_at == due
    assert (retry.claim_generation, retry.attempts) == (1, 1)


def test_earlier_retry_request_cannot_authorize_an_expired_current_lease():
    claim = claim_message_processing(pending(), owner="a", now=NOW, lease_seconds=1)
    with pytest.raises(IllegalTransition):
        fail_message_processing(
            claim,
            owner="a",
            generation=1,
            now=NOW + timedelta(seconds=2),
            retry_requested_at=NOW,
            error_code="model_timeout",
            retry_at=NOW + timedelta(seconds=3),
            max_attempts=3,
        )


def test_retry_must_follow_original_request_even_when_db_observation_is_earlier():
    claim = claim_message_processing(pending(), owner="a", now=NOW, lease_seconds=30)
    with pytest.raises(InvalidValue):
        fail_message_processing(
            claim,
            owner="a",
            generation=1,
            now=NOW + timedelta(seconds=1),
            retry_requested_at=NOW + timedelta(minutes=15),
            error_code="model_timeout",
            retry_at=NOW + timedelta(minutes=14),
            max_attempts=3,
        )


def test_retry_request_time_requires_a_timezone():
    claim = claim_message_processing(pending(), owner="a", now=NOW, lease_seconds=30)
    with pytest.raises(InvalidValue):
        fail_message_processing(
            claim,
            owner="a",
            generation=1,
            now=NOW,
            retry_requested_at=NOW.replace(tzinfo=None),
            error_code="model_timeout",
            retry_at=NOW + timedelta(seconds=1),
            max_attempts=3,
        )


def test_acceptance_receipt_cannot_reference_another_message_or_conversation():
    receipt = MessageAcceptedReceipt(
        message_id=MESSAGE,
        client_message_id=CLIENT,
        conversation_id=CONVERSATION,
        sequence=1,
        conversation_version=2,
        accepted_at=NOW,
        processing=pending(),
    )
    assert receipt.processing.status is MessageProcessingStatus.PENDING
    with pytest.raises(InvalidValue):
        replace(receipt, message_id=RESULT)
    with pytest.raises(InvalidValue):
        replace(receipt, conversation_id=RESULT)


def test_revoked_or_expired_pending_processing_can_be_retired_without_a_user_lease():
    for reason in ("access_revoked", "retention_expired"):
        stopped = retire_message_processing(pending(), reason=reason, now=NOW)
        assert stopped.status is MessageProcessingStatus.FAILED
        assert stopped.error_code == reason
        assert stopped.attempts == 0
        assert stopped.claim_generation == 1


def test_retirement_invalidates_live_claim_and_preserves_terminal_history():
    claimed = claim_message_processing(pending(), owner="a", now=NOW, lease_seconds=30)
    stopped = retire_message_processing(claimed, reason="access_revoked", now=NOW)
    assert stopped.claim_generation == claimed.claim_generation + 1
    with pytest.raises(IllegalTransition):
        complete_message_processing(
            stopped,
            owner="a",
            generation=claimed.claim_generation,
            now=NOW,
            result_message_id=RESULT,
        )
    completed = complete_message_processing(
        claimed,
        owner="a",
        generation=claimed.claim_generation,
        now=NOW,
        result_message_id=RESULT,
    )
    assert retire_message_processing(completed, reason="retention_expired", now=NOW) is completed
    with pytest.raises(InvalidValue):
        retire_message_processing(pending(), reason="model_requested", now=NOW)


def test_existing_task_message_cannot_also_declare_a_new_task_choice():
    content = PreparedConversationContent("content:1", "a" * 64, "retention:1", NOW)
    message = ConversationMessage(
        TENANT,
        CONVERSATION,
        MESSAGE,
        CLIENT,
        1,
        "user",
        content,
        NOW,
        target_case_id=str(UUID(int=30)),
    )
    assert message.target_case_id == str(UUID(int=30))
    for changes in (
        {"target_case_id": "invented"},
        {"interaction_mode": "autonomous"},
        {"interaction_choice_required": True},
        {"role": "assistant"},
    ):
        with pytest.raises(InvalidValue):
            replace(message, **changes)


def test_pending_message_keeps_its_exact_task_and_excludes_reply_target():
    from src.domain.entities.manager_conversation_draft import (
        ConversationDraft,
        ConversationReplyTarget,
        PendingConversationSend,
    )

    target = str(UUID(int=30))
    pending_send = PendingConversationSend(
        CLIENT, "send:one", "이 업무는 알아서 진행해 주세요.", 1, target_case_id=target
    )
    draft = ConversationDraft(
        CONVERSATION,
        "수정 중",
        (pending_send,),
        STORE,
        None,
        1,
        NOW,
        NOW + timedelta(hours=1),
        target_case_id=target,
    )
    assert draft.pending[0].target_case_id == draft.target_case_id
    for changes in (
        {"target_case_id": "invented"},
        {"interaction_mode": "autonomous"},
        {"interaction_choice_required": True},
    ):
        with pytest.raises(InvalidValue):
            replace(pending_send, **changes)
    with pytest.raises(InvalidValue):
        replace(draft, reply_target=ConversationReplyTarget("facts", MESSAGE, target, STORE))
