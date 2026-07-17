"""Pure F08 application helpers; no connector or external-effect execution."""

from __future__ import annotations

from datetime import datetime

from src.application.use_cases.phase2_growth import draft_review_reply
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
    ResponseDraftVersion,
    open_customer_case,
    record_customer_fact_request,
    record_customer_fact_response,
    record_manual_publish_attestation,
    reopen_customer_case,
    resolve_customer_case,
    save_response_draft,
    transition_customer_case,
)
from src.domain.entities.manager_case import CompletionContract
from src.domain.entities.phase2_growth import BrandVoice, Review, ReviewReply
from src.domain.errors import CrossTenantAccess, InvalidValue
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.manager import CaseOwnerKind, CaseSeverity


def _review_scope(review: Review, tenant_id: str, store_id: str) -> None:
    if review.tenant_id != tenant_id or review.store_id != store_id:
        raise CrossTenantAccess("review tenant/store scope does not match customer case")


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


def intake_manual_inquiry(
    *,
    case_id: str,
    tenant_id: str,
    store_id: str,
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
    return intake_manual_customer_case(
        case_id=case_id,
        tenant_id=tenant_id,
        store_id=store_id,
        case_type=CustomerCaseType.INQUIRY,
        source_ref=source_ref,
        channel_ref=channel_ref,
        interaction_ref=interaction_ref,
        redacted_body_ref=redacted_body_ref,
        occurred_at=occurred_at,
        sla_due_at=sla_due_at,
        owner_kind=owner_kind,
        owner_ref=owner_ref,
        severity=severity,
        sensitivity=sensitivity,
        customer_subject_ref=customer_subject_ref,
        order_or_reservation_refs=order_or_reservation_refs,
        external_message_id=external_message_id,
    )


def intake_review_issue(
    *,
    case_id: str,
    tenant_id: str,
    store_id: str,
    review: Review,
    interaction_ref: str,
    redacted_body_ref: str,
    occurred_at: datetime,
    sla_due_at: datetime,
    owner_kind: CaseOwnerKind,
    owner_ref: str,
    severity: CaseSeverity = CaseSeverity.ATTENTION,
    sensitivity: CustomerCaseSensitivity = CustomerCaseSensitivity.NORMAL,
    customer_subject_ref: str | None = None,
    order_or_reservation_refs: tuple[str, ...] = (),
) -> CustomerCase:
    _review_scope(review, tenant_id, store_id)
    source_ref = f"review:{review.platform}:{review.review_id}"
    channel_ref = f"review-platform:{review.platform}"
    interaction = CustomerInteraction(
        interaction_ref=interaction_ref,
        direction=InteractionDirection.INBOUND,
        channel=review.platform,
        occurred_at=occurred_at,
        redacted_body_ref=redacted_body_ref,
        source_ref=source_ref,
        external_message_id=review.review_id,
    )
    return open_customer_case(
        case_id=case_id,
        tenant_id=tenant_id,
        store_id=store_id,
        case_type=CustomerCaseType.REVIEW_ISSUE,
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


def prepare_review_reply_draft(
    case: CustomerCase,
    *,
    tenant_id: str,
    store_id: str,
    review: Review,
    brand_voice: BrandVoice,
    draft_ref: str,
    body_ref: str,
    brand_voice_version: str,
    model_or_rule_version: str,
    created_by: str,
    created_at: datetime,
    factual_claim_refs: tuple[str, ...] = (),
    policy_warnings: tuple[str, ...] = (),
) -> tuple[CustomerCase, ReviewReply]:
    _review_scope(review, tenant_id, store_id)
    if case.case_type is not CustomerCaseType.REVIEW_ISSUE:
        raise InvalidValue("review reply draft requires a review_issue customer case")
    if f"review:{review.platform}:{review.review_id}" not in case.source_refs:
        raise InvalidValue("review reply draft source is not linked to the customer case")
    reply = draft_review_reply(tenant_id, review, brand_voice)
    version = len(case.drafts) + 1
    preview_hash = canonical_payload_hash(
        {
            "body": reply.draft,
            "case_id": case.case_id,
            "channel": reply.platform,
            "draft_version": version,
            "review_id": reply.review_id,
        }
    )
    draft = ResponseDraftVersion(
        draft_ref=draft_ref,
        version=version,
        channel=reply.platform,
        brand_voice_version=brand_voice_version,
        body_ref=body_ref,
        factual_claim_refs=factual_claim_refs,
        policy_warnings=policy_warnings,
        model_or_rule_version=model_or_rule_version,
        created_by=created_by,
        created_at=created_at,
        preview_hash=preview_hash,
    )
    return (
        save_response_draft(
            case,
            expected_tenant_id=tenant_id,
            expected_store_id=store_id,
            draft=draft,
        ),
        reply,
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
    reopen_signal_ref: str,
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
        reopen_signal_ref=reopen_signal_ref,
        completion_contract=completion_contract,
    )


__all__ = [
    "attest_manual_case_response",
    "close_customer_case",
    "customer_fact_response_ref",
    "intake_manual_customer_case",
    "intake_manual_inquiry",
    "intake_review_issue",
    "prepare_review_reply_draft",
    "record_customer_response",
    "request_customer_case_facts",
    "respond_to_customer_case_fact_request",
    "triage_customer_case",
]
