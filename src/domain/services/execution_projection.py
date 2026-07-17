"""Deterministic projection from authority evidence to product execution status."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from src.domain.errors import InvalidValue
from src.domain.value_objects.manager import (
    CancelOutcome,
    ExecutionStatus,
    RetryState,
    StatusBasis,
)


class ApprovalProjectionState(StrEnum):
    NONE = "none"
    PREVIEW_READY = "preview_ready"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class OutboxProjectionState(StrEnum):
    NONE = "none"
    CREATED = "created"
    READY = "ready"
    LEASED = "leased"
    IN_FLIGHT = "in_flight"
    RETRY_SCHEDULED = "retry_scheduled"
    FAILED_TERMINAL = "failed_terminal"
    OUTCOME_UNKNOWN = "outcome_unknown"
    CANCEL_REQUESTED = "cancel_requested"
    CANCELLED = "cancelled"


class ProviderReceiptState(StrEnum):
    NONE = "none"
    ACCEPTED = "accepted"
    DELIVERED = "delivered"
    CANCEL_CONFIRMED = "cancel_confirmed"


@dataclass(frozen=True)
class ExecutionEvidence:
    approval_state: ApprovalProjectionState = ApprovalProjectionState.NONE
    outbox_state: OutboxProjectionState = OutboxProjectionState.NONE
    provider_receipt: ProviderReceiptState = ProviderReceiptState.NONE
    nonce_consumed: bool = False
    resume_completed: bool = False
    completion_predicate_satisfied: bool = False
    required_receipts_satisfied: bool = False
    manual_attestation: bool = False
    execute_before_expired: bool = False


@dataclass(frozen=True)
class ExecutionProjection:
    status: ExecutionStatus
    status_basis: StatusBasis
    retry_state: RetryState = RetryState.NONE
    cancel_outcome: CancelOutcome = CancelOutcome.NONE


def project_execution(evidence: ExecutionEvidence) -> ExecutionProjection:
    """Map only durable authority facts; never infer provider or business completion."""

    if evidence.completion_predicate_satisfied and not evidence.required_receipts_satisfied:
        raise InvalidValue("completion predicate cannot bypass required receipts")
    if evidence.provider_receipt is ProviderReceiptState.CANCEL_CONFIRMED and (
        evidence.completion_predicate_satisfied or evidence.manual_attestation
    ):
        raise InvalidValue("cancel confirmation conflicts with completion evidence")
    if evidence.nonce_consumed and evidence.approval_state is not ApprovalProjectionState.APPROVED:
        raise InvalidValue("approval nonce cannot be consumed without approval")
    if evidence.resume_completed and not evidence.nonce_consumed:
        raise InvalidValue("resume completion requires consumed approval nonce")

    if evidence.completion_predicate_satisfied and evidence.required_receipts_satisfied:
        return ExecutionProjection(
            ExecutionStatus.BUSINESS_COMPLETED,
            StatusBasis.COMPLETION_PREDICATE,
        )
    if evidence.provider_receipt is ProviderReceiptState.CANCEL_CONFIRMED:
        return ExecutionProjection(
            ExecutionStatus.CANCEL_CONFIRMED,
            StatusBasis.PROVIDER_RECEIPT,
            cancel_outcome=CancelOutcome.CONFIRMED,
        )
    if evidence.manual_attestation:
        return ExecutionProjection(
            ExecutionStatus.MANUAL_ATTESTED,
            StatusBasis.MANUAL_ATTESTATION,
        )
    if evidence.provider_receipt is ProviderReceiptState.DELIVERED:
        return ExecutionProjection(
            ExecutionStatus.PROVIDER_DELIVERED,
            StatusBasis.PROVIDER_RECEIPT,
        )
    if evidence.provider_receipt is ProviderReceiptState.ACCEPTED:
        return ExecutionProjection(
            ExecutionStatus.PROVIDER_ACCEPTED,
            StatusBasis.PROVIDER_RECEIPT,
        )
    if evidence.outbox_state is OutboxProjectionState.CANCEL_REQUESTED:
        return ExecutionProjection(
            ExecutionStatus.CANCEL_REQUESTED,
            StatusBasis.OUTBOX,
            cancel_outcome=CancelOutcome.REQUESTED,
        )
    if evidence.outbox_state is OutboxProjectionState.CANCELLED:
        return ExecutionProjection(
            ExecutionStatus.CANCEL_CONFIRMED,
            StatusBasis.OUTBOX,
            cancel_outcome=CancelOutcome.CONFIRMED,
        )
    if evidence.outbox_state is OutboxProjectionState.OUTCOME_UNKNOWN:
        return ExecutionProjection(
            ExecutionStatus.OUTCOME_UNKNOWN,
            StatusBasis.OUTBOX,
            retry_state=RetryState.MANUAL_REQUIRED,
            cancel_outcome=CancelOutcome.UNKNOWN,
        )
    if evidence.execute_before_expired:
        if evidence.outbox_state in {
            OutboxProjectionState.LEASED,
            OutboxProjectionState.IN_FLIGHT,
        }:
            return ExecutionProjection(
                ExecutionStatus.OUTCOME_UNKNOWN,
                StatusBasis.OUTBOX,
                retry_state=RetryState.MANUAL_REQUIRED,
                cancel_outcome=CancelOutcome.UNKNOWN,
            )
        return ExecutionProjection(
            ExecutionStatus.EXPIRED_UNEXECUTED,
            StatusBasis.APPROVAL,
        )
    if evidence.outbox_state is OutboxProjectionState.RETRY_SCHEDULED:
        return ExecutionProjection(
            ExecutionStatus.FAILED_RETRYABLE,
            StatusBasis.OUTBOX,
            retry_state=RetryState.SCHEDULED,
        )
    if evidence.outbox_state is OutboxProjectionState.FAILED_TERMINAL:
        return ExecutionProjection(
            ExecutionStatus.FAILED_TAKEOVER,
            StatusBasis.OUTBOX,
            retry_state=RetryState.EXHAUSTED,
        )
    if evidence.outbox_state in {
        OutboxProjectionState.LEASED,
        OutboxProjectionState.IN_FLIGHT,
    }:
        return ExecutionProjection(
            ExecutionStatus.DISPATCHED_UNCONFIRMED,
            StatusBasis.OUTBOX,
        )
    if (
        evidence.approval_state is ApprovalProjectionState.APPROVED
        and evidence.nonce_consumed
        and evidence.resume_completed
        and evidence.outbox_state is OutboxProjectionState.READY
    ):
        return ExecutionProjection(
            ExecutionStatus.READY_FOR_DISPATCH,
            StatusBasis.OUTBOX,
        )
    if evidence.approval_state is ApprovalProjectionState.APPROVED and evidence.outbox_state in {
        OutboxProjectionState.CREATED,
        OutboxProjectionState.READY,
    }:
        return ExecutionProjection(
            ExecutionStatus.APPROVED_QUEUED,
            StatusBasis.APPROVAL,
        )
    if evidence.approval_state is ApprovalProjectionState.AWAITING_APPROVAL:
        return ExecutionProjection(
            ExecutionStatus.APPROVAL_REQUIRED,
            StatusBasis.APPROVAL,
        )
    return ExecutionProjection(
        ExecutionStatus.NOT_EXECUTED,
        StatusBasis.INTERNAL_STATE,
    )
