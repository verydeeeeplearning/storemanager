"""Pure F08 application helpers; no connector or external-effect execution.

`intake_manual_inquiry`, `intake_review_issue`, and `prepare_review_reply_draft` had no caller in
`src/` and were removed in PLAN_70 Phase 2. `intake_manual_customer_case` is the live intake path.
"""

from __future__ import annotations

from datetime import datetime

from src.domain.entities.customer_case import (
    FACT_REQUEST_CHANNEL_PREFIX,
    FACT_REQUEST_REF_PREFIX,
    FACT_RESPONSE_CHANNEL_PREFIX,
    FACT_RESPONSE_EVIDENCE_CHANNEL,
    FACT_RESPONSE_EVIDENCE_REF_PREFIX,
    FACT_RESPONSE_REF_PREFIX,
    CustomerCase,
    CustomerCaseSensitivity,
    CustomerCaseState,
    CustomerCaseType,
    CustomerInteraction,
    CustomerResolution,
    CustomerResolutionCode,
    InteractionDirection,
    ManualPublishAttestation,
    ManualResponseKind,
    open_customer_case,
    record_customer_fact_request,
    record_customer_fact_response,
    record_manual_publish_attestation,
    reopen_customer_case,
    resolve_customer_case,
    transition_customer_case,
)
from src.domain.entities.manager_case import CompletionContract
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.manager import CaseOwnerKind, CaseSeverity


def intake_manual_customer_case(
    *,
    case_id: str,
    tenant_id: str,
    store_id: str,
    case_type: CustomerCaseType,
    source_ref: str,
    channel_ref: str,
    interaction_ref: str,
    redacted_body_ref: str,
    occurred_at: datetime,
    sla_due_at: datetime,
    owner_kind: CaseOwnerKind,
    owner_ref: str,
    severity: CaseSeverity = CaseSeverity.NORMAL,
    sensitivity: CustomerCaseSensitivity = CustomerCaseSensitivity.NORMAL,
    customer_subject_ref: str | None = None,
    order_or_reservation_refs: tuple[str, ...] = (),
    external_message_id: str | None = None,
) -> CustomerCase:
    interaction = CustomerInteraction(
        interaction_ref=interaction_ref,
        direction=InteractionDirection.INBOUND,
        channel=channel_ref,
        occurred_at=occurred_at,
        redacted_body_ref=redacted_body_ref,
        source_ref=source_ref,
        external_message_id=external_message_id,
    )
    return open_customer_case(
        case_id=case_id,
        tenant_id=tenant_id,
        store_id=store_id,
        case_type=case_type,
        customer_subject_ref=customer_subject_ref,
        order_or_reservation_refs=order_or_reservation_refs,
        source_refs=(source_ref,),
        channel_refs=(channel_ref,),
        severity=severity,
        sensitivity=sensitivity,
        sla_due_at=sla_due_at,
        owner_kind=owner_kind,
        owner_ref=owner_ref,
        intake_interaction=interaction,
        opened_at=occurred_at,
    )


def triage_customer_case(
    case: CustomerCase,
    *,
    tenant_id: str,
    store_id: str,
    occurred_at: datetime,
) -> CustomerCase:
    return transition_customer_case(
        case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        target=CustomerCaseState.TRIAGED,
        occurred_at=occurred_at,
    )


def await_customer_response(
    case: CustomerCase,
    *,
    tenant_id: str,
    store_id: str,
    occurred_at: datetime,
) -> CustomerCase:
    """응답을 기록한 사건을 고객 확인 대기 상태로 옮긴다. 외부 발송은 하지 않는다."""

    return transition_customer_case(
        case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        target=CustomerCaseState.WAITING_CUSTOMER,
        occurred_at=occurred_at,
    )


def request_customer_case_facts(
    case: CustomerCase,
    *,
    tenant_id: str,
    store_id: str,
    request_id: str,
    requested_from: str,
    question_bundle_ref: str,
    purpose_ref: str,
    requested_by: str,
    occurred_at: datetime,
) -> CustomerCase:
    return record_customer_fact_request(
        case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        request=CustomerInteraction(
            interaction_ref=f"{FACT_REQUEST_REF_PREFIX}{request_id}",
            direction=InteractionDirection.OUTBOUND,
            channel=f"{FACT_REQUEST_CHANNEL_PREFIX}{requested_from}",
            occurred_at=occurred_at,
            redacted_body_ref=question_bundle_ref,
            source_ref=purpose_ref,
            manual_attestation_ref=f"actor:{requested_by}",
        ),
    )


def customer_fact_response_ref(*, case_id: str, fact_request_ref: str, idempotency_key: str) -> str:
    digest = canonical_payload_hash(
        {
            "case_id": case_id,
            "fact_request_ref": fact_request_ref,
            "idempotency_key": idempotency_key,
        }
    )
    return f"{FACT_RESPONSE_REF_PREFIX}{digest}"


def respond_to_customer_case_fact_request(
    case: CustomerCase,
    *,
    tenant_id: str,
    store_id: str,
    fact_request_ref: str,
    redacted_value_ref: str,
    redacted_evidence_refs: tuple[str, ...],
    responded_by: str,
    responded_as: str,
    occurred_at: datetime,
    idempotency_key: str,
) -> CustomerCase:
    response_ref = customer_fact_response_ref(
        case_id=case.case_id,
        fact_request_ref=fact_request_ref,
        idempotency_key=idempotency_key,
    )
    actor_ref = f"actor:{responded_by}"
    return record_customer_fact_response(
        case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        response=CustomerInteraction(
            interaction_ref=response_ref,
            direction=InteractionDirection.INBOUND,
            channel=f"{FACT_RESPONSE_CHANNEL_PREFIX}{responded_as}",
            occurred_at=occurred_at,
            redacted_body_ref=redacted_value_ref,
            source_ref=fact_request_ref,
            manual_attestation_ref=actor_ref,
        ),
        evidence=tuple(
            CustomerInteraction(
                interaction_ref=(
                    f"{FACT_RESPONSE_EVIDENCE_REF_PREFIX}"
                    f"{response_ref.removeprefix(FACT_RESPONSE_REF_PREFIX)}:{index}"
                ),
                direction=InteractionDirection.INBOUND,
                channel=FACT_RESPONSE_EVIDENCE_CHANNEL,
                occurred_at=occurred_at,
                redacted_body_ref=evidence_ref,
                source_ref=response_ref,
                manual_attestation_ref=actor_ref,
            )
            for index, evidence_ref in enumerate(redacted_evidence_refs, start=1)
        ),
    )


def attest_manual_case_response(
    case: CustomerCase,
    *,
    tenant_id: str,
    store_id: str,
    channel: str,
    actor_ref: str,
    occurred_at: datetime,
    external_reference: str,
    draft_version: int,
    action: ManualResponseKind,
) -> CustomerCase:
    return record_manual_publish_attestation(
        case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        attestation=ManualPublishAttestation(
            channel=channel,
            published_by=actor_ref,
            published_at=occurred_at,
            external_reference=external_reference,
            draft_version=draft_version,
            action=action,
        ),
    )


def close_customer_case(
    case: CustomerCase,
    *,
    tenant_id: str,
    store_id: str,
    code: CustomerResolutionCode,
    actor_ref: str,
    human_attestation_ref: str,
    occurred_at: datetime,
    completion_contract: CompletionContract,
    facts: frozenset[str] = frozenset(),
) -> CustomerCase:
    return resolve_customer_case(
        case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        resolution=CustomerResolution(
            code=code,
            human_attestation_ref=human_attestation_ref,
            resolved_by=actor_ref,
            resolved_at=occurred_at,
        ),
        completion_contract=completion_contract,
        facts=facts,
    )


def record_customer_response(
    case: CustomerCase,
    *,
    tenant_id: str,
    store_id: str,
    interaction_ref: str,
    channel: str,
    redacted_body_ref: str,
    source_ref: str,
    occurred_at: datetime,
    completion_contract: CompletionContract,
    external_message_id: str | None = None,
) -> CustomerCase:
    return reopen_customer_case(
        case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        interaction=CustomerInteraction(
            interaction_ref=interaction_ref,
            direction=InteractionDirection.INBOUND,
            channel=channel,
            occurred_at=occurred_at,
            redacted_body_ref=redacted_body_ref,
            source_ref=source_ref,
            external_message_id=external_message_id,
        ),
        completion_contract=completion_contract,
    )


__all__ = [
    "attest_manual_case_response",
    "await_customer_response",
    "close_customer_case",
    "customer_fact_response_ref",
    "intake_manual_customer_case",
    "record_customer_response",
    "request_customer_case_facts",
    "respond_to_customer_case_fact_request",
    "triage_customer_case",
]
