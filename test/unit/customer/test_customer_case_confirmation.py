"""P71-F035: 재오픈 신호 검증과 고객 확인 상태 도달 (도메인·유스케이스 시험).

요청자가 고른 문자열은 신호가 되지 못한다. 신호는 서버가 기록과 대조해 확인한 고객 상호작용에서
유도한다. 응답을 기록하면 사건이 `waiting_customer`로 가고, 고객 회신 없이 답변류 사유로
종결하지 못한다.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.customer_cases import (
    attest_manual_case_response,
    await_customer_response,
    close_customer_case,
    record_customer_response,
    request_customer_case_facts,
    respond_to_customer_case_fact_request,
    triage_customer_case,
)
from src.domain.entities.customer_case import (
    CUSTOMER_REPLY_SIGNAL,
    CustomerCase,
    CustomerCaseSensitivity,
    CustomerCaseState,
    CustomerCaseType,
    CustomerInteraction,
    CustomerResolutionCode,
    InteractionDirection,
    ManualResponseKind,
    ResponseDraftVersion,
    customer_reply_signal_ref,
    has_customer_reply_since_last_response,
    open_customer_case,
    save_response_draft,
    transition_customer_case,
)
from src.domain.entities.manager_case import CompletionContract
from src.domain.errors import IllegalTransition
from src.domain.value_objects.manager import CaseOwnerKind, CaseSeverity

TENANT = "11111111-1111-4111-8111-111111111111"
STORE = "33333333-3333-4333-8333-333333333333"
CASE_ID = "55555555-5555-4555-8555-555555555555"
NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)
REOPEN_CONTRACT = CompletionContract(reopen_signals=frozenset({CUSTOMER_REPLY_SIGNAL}))


def _minutes(value: int) -> datetime:
    return NOW + timedelta(minutes=value)


def _case() -> CustomerCase:
    return open_customer_case(
        case_id=CASE_ID,
        tenant_id=TENANT,
        store_id=STORE,
        case_type=CustomerCaseType.REVIEW_ISSUE,
        customer_subject_ref="customer:masked-1",
        order_or_reservation_refs=("order:1",),
        source_refs=("review:google:google-review-1",),
        channel_refs=("google",),
        severity=CaseSeverity.ATTENTION,
        sensitivity=CustomerCaseSensitivity.NORMAL,
        sla_due_at=NOW + timedelta(hours=24),
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="actor:manager-1",
        intake_interaction=CustomerInteraction(
            interaction_ref=f"interaction:{CASE_ID}",
            direction=InteractionDirection.INBOUND,
            channel="google",
            occurred_at=NOW,
            redacted_body_ref="redacted:review-1",
            source_ref="review:google:google-review-1",
            external_message_id="google-review-1",
        ),
        opened_at=NOW,
    )


def _draft(case: CustomerCase, *, version: int = 1, minute: int = 2) -> CustomerCase:
    if case.state is CustomerCaseState.RECEIVED:
        case = triage_customer_case(case, tenant_id=TENANT, store_id=STORE, occurred_at=_minutes(1))
    return save_response_draft(
        case,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        draft=ResponseDraftVersion(
            draft_ref=f"draft:{version}",
            version=version,
            channel="google",
            brand_voice_version="brand:v1",
            body_ref=f"body:draft-{version}",
            factual_claim_refs=("fact:order-1",),
            policy_warnings=(),
            model_or_rule_version="rule:v1",
            created_by="service:gro01",
            created_at=_minutes(minute),
            preview_hash="a" * 64,
        ),
    )


def _attest(case: CustomerCase, *, minute: int = 3, version: int = 1) -> CustomerCase:
    return attest_manual_case_response(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        channel="google",
        actor_ref="actor:manager-1",
        occurred_at=_minutes(minute),
        external_reference=f"https://example.invalid/reviews/1#reply-{version}",
        draft_version=version,
        action=ManualResponseKind.PUBLISH,
    )


def _waiting(case: CustomerCase | None = None, *, minute: int = 3) -> CustomerCase:
    attested = _attest(_draft(case or _case()), minute=minute)
    return await_customer_response(
        attested, tenant_id=TENANT, store_id=STORE, occurred_at=_minutes(minute)
    )


def _reply(
    case: CustomerCase,
    *,
    minute: int,
    channel: str = "google",
    body: str = "redacted:reply-2",
    source: str = "review:google:google-review-1:reply-2",
    external_id: str | None = "google-reply-2",
    contract: CompletionContract = REOPEN_CONTRACT,
) -> CustomerCase:
    return record_customer_response(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        interaction_ref=f"interaction:reply-{minute}",
        channel=channel,
        redacted_body_ref=body,
        source_ref=source,
        occurred_at=_minutes(minute),
        completion_contract=contract,
        external_message_id=external_id,
    )


def _close(case: CustomerCase, code: CustomerResolutionCode, *, minute: int) -> CustomerCase:
    return close_customer_case(
        case,
        tenant_id=TENANT,
        store_id=STORE,
        code=code,
        actor_ref="actor:manager-1",
        human_attestation_ref="attestation:closure-1",
        occurred_at=_minutes(minute),
        completion_contract=CompletionContract(human_attestation_required=True),
    )


# ---------------------------------------------------------------- 고객 확인 상태 도달


def test_recording_a_response_moves_the_case_to_waiting_customer():
    attested = _attest(_draft(_case()))
    assert attested.state is CustomerCaseState.PUBLISHED_MANUALLY_ATTESTED

    waiting = await_customer_response(
        attested, tenant_id=TENANT, store_id=STORE, occurred_at=_minutes(3)
    )

    assert waiting.state is CustomerCaseState.WAITING_CUSTOMER
    assert waiting.version == attested.version + 1
    assert waiting.manual_publish_attestations == attested.manual_publish_attestations


def test_a_case_without_a_recorded_response_cannot_wait_for_the_customer():
    with pytest.raises(IllegalTransition):
        await_customer_response(
            _draft(_case()), tenant_id=TENANT, store_id=STORE, occurred_at=_minutes(3)
        )


def test_answered_closure_is_rejected_while_waiting_for_the_customer():
    waiting = _waiting()

    with pytest.raises(IllegalTransition, match="customer confirmation"):
        _close(waiting, CustomerResolutionCode.ANSWERED, minute=4)
    for code in (
        CustomerResolutionCode.CORRECTED,
        CustomerResolutionCode.REPLACED_MANUALLY,
        CustomerResolutionCode.REFUNDED_MANUALLY,
    ):
        with pytest.raises(IllegalTransition, match="customer confirmation"):
            _close(waiting, code, minute=4)


def test_published_state_cannot_skip_the_customer_confirmation_either():
    attested = _attest(_draft(_case()))

    with pytest.raises(IllegalTransition, match="customer confirmation"):
        _close(attested, CustomerResolutionCode.ANSWERED, minute=4)


def test_no_response_closes_a_waiting_case_with_the_existing_vocabulary():
    resolved = _close(_waiting(), CustomerResolutionCode.NO_RESPONSE, minute=4)

    assert resolved.state is CustomerCaseState.RESOLVED
    assert resolved.resolutions[-1].code is CustomerResolutionCode.NO_RESPONSE


def test_no_response_is_rejected_when_the_case_is_not_waiting():
    attested = _attest(_draft(_case()))

    with pytest.raises(IllegalTransition, match="waiting_customer"):
        _close(attested, CustomerResolutionCode.NO_RESPONSE, minute=4)


def test_invalid_closure_does_not_need_customer_confirmation():
    resolved = _close(_waiting(), CustomerResolutionCode.INVALID, minute=4)

    assert resolved.state is CustomerCaseState.RESOLVED


def test_answered_closure_is_allowed_after_the_customer_replied_to_the_last_response():
    reopened = _reply(_waiting(), minute=4)
    asked = request_customer_case_facts(
        reopened,
        tenant_id=TENANT,
        store_id=STORE,
        request_id="request-1",
        requested_from="staff",
        question_bundle_ref="redacted:fact-questions:1",
        purpose_ref="purpose:customer-response-grounding",
        requested_by="manager-1",
        occurred_at=_minutes(5),
    )
    triaged = respond_to_customer_case_fact_request(
        asked,
        tenant_id=TENANT,
        store_id=STORE,
        fact_request_ref="fact-request:request-1",
        redacted_value_ref="redacted:fact-value:1",
        redacted_evidence_refs=("redacted:fact-evidence:1",),
        responded_by="staff-1",
        responded_as="staff",
        occurred_at=_minutes(6),
        idempotency_key="idempotency-key-1",
    )
    assert triaged.state is CustomerCaseState.TRIAGED
    assert has_customer_reply_since_last_response(triaged)

    resolved = _close(triaged, CustomerResolutionCode.ANSWERED, minute=7)

    assert resolved.state is CustomerCaseState.RESOLVED


def test_a_reply_older_than_the_latest_response_is_not_a_confirmation():
    reopened = _reply(_waiting(), minute=4)
    second = _attest(_draft(reopened, version=2, minute=5), minute=6, version=2)

    assert has_customer_reply_since_last_response(second) is False
    with pytest.raises(IllegalTransition, match="customer confirmation"):
        _close(second, CustomerResolutionCode.ANSWERED, minute=7)


def test_internal_fact_answers_are_not_customer_confirmation():
    waiting = _waiting()
    internal = CustomerInteraction(
        interaction_ref="fact-response:internal-1",
        direction=InteractionDirection.INBOUND,
        channel="internal_fact_response:staff",
        occurred_at=_minutes(5),
        redacted_body_ref="redacted:fact-value:1",
        source_ref="fact-request:request-1",
        manual_attestation_ref="actor:staff-1",
    )
    evidence = CustomerInteraction(
        interaction_ref="fact-response-evidence:internal-1:1",
        direction=InteractionDirection.INBOUND,
        channel="internal_fact_response_evidence",
        occurred_at=_minutes(5),
        redacted_body_ref="redacted:fact-evidence:1",
        source_ref="fact-response:internal-1",
        manual_attestation_ref="actor:staff-1",
    )
    with_internal = replace(waiting, interactions=(*waiting.interactions, internal, evidence))

    assert has_customer_reply_since_last_response(with_internal) is False


# ---------------------------------------------------------------- 재오픈 신호 검증


def test_reopen_signal_is_derived_from_the_verified_customer_interaction():
    resolved = _close(_waiting(), CustomerResolutionCode.NO_RESPONSE, minute=4)

    reopened = _reply(resolved, minute=5)

    assert reopened.state is CustomerCaseState.REOPENED
    assert reopened.reopen_signal_refs == ("customer_reply:google:google-reply-2",)
    assert reopened.reopen_signal_refs == (customer_reply_signal_ref(reopened.interactions[-1]),)


def test_signal_without_external_message_id_uses_the_server_interaction_identity():
    resolved = _close(_waiting(), CustomerResolutionCode.NO_RESPONSE, minute=4)

    reopened = _reply(resolved, minute=5, external_id=None)

    assert reopened.reopen_signal_refs == ("customer_reply:google:interaction:reply-5",)


def test_reopen_is_rejected_when_the_contract_does_not_register_the_customer_reply_signal():
    resolved = _close(_waiting(), CustomerResolutionCode.NO_RESPONSE, minute=4)

    with pytest.raises(IllegalTransition, match="reopen signal"):
        _reply(resolved, minute=5, contract=CompletionContract(reopen_signals=frozenset({"x"})))


def test_reply_from_a_channel_the_case_does_not_know_is_not_a_customer_signal():
    resolved = _close(_waiting(), CustomerResolutionCode.NO_RESPONSE, minute=4)

    with pytest.raises(IllegalTransition, match="channel"):
        _reply(resolved, minute=5, channel="naver")


def test_internal_channels_cannot_carry_a_customer_signal():
    resolved = _close(_waiting(), CustomerResolutionCode.NO_RESPONSE, minute=4)

    with pytest.raises(IllegalTransition, match="channel"):
        _reply(resolved, minute=5, channel="internal_fact_response:staff")


def test_reply_that_is_not_newer_than_the_closure_is_rejected():
    resolved = _close(_waiting(), CustomerResolutionCode.NO_RESPONSE, minute=4)

    with pytest.raises(IllegalTransition, match="newer"):
        _reply(resolved, minute=4)


def test_reply_that_replays_an_earlier_message_is_rejected():
    resolved = _close(_waiting(), CustomerResolutionCode.NO_RESPONSE, minute=4)

    with pytest.raises(IllegalTransition, match="replay"):
        _reply(resolved, minute=5, body="redacted:review-1")
    with pytest.raises(IllegalTransition, match="replay"):
        _reply(resolved, minute=5, source="review:google:google-review-1")


def test_the_same_signal_cannot_reopen_twice():
    resolved = _close(_waiting(), CustomerResolutionCode.NO_RESPONSE, minute=4)
    reopened = _reply(resolved, minute=5)
    triaged = transition_customer_case(
        reopened,
        expected_tenant_id=TENANT,
        expected_store_id=STORE,
        target=CustomerCaseState.TRIAGED,
        occurred_at=_minutes(6),
    )
    answered = _attest(_draft(triaged, version=2, minute=7), minute=8, version=2)
    closed_again = _close(answered, CustomerResolutionCode.INVALID, minute=9)

    with pytest.raises(IllegalTransition, match="unique"):
        _reply(closed_again, minute=10, body="redacted:reply-3", source="source:reply-3")
