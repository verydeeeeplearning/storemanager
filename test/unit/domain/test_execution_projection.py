import pytest
from src.domain.errors import InvalidValue
from src.domain.services.execution_projection import (
    ApprovalProjectionState,
    ExecutionEvidence,
    OutboxProjectionState,
    ProviderReceiptState,
    project_execution,
)
from src.domain.value_objects.manager import ExecutionStatus, RetryState, StatusBasis


@pytest.mark.parametrize(
    ("evidence", "expected"),
    (
        (ExecutionEvidence(), ExecutionStatus.NOT_EXECUTED),
        (
            ExecutionEvidence(approval_state=ApprovalProjectionState.AWAITING_APPROVAL),
            ExecutionStatus.APPROVAL_REQUIRED,
        ),
        (
            ExecutionEvidence(
                approval_state=ApprovalProjectionState.APPROVED,
                outbox_state=OutboxProjectionState.CREATED,
            ),
            ExecutionStatus.APPROVED_QUEUED,
        ),
        (
            ExecutionEvidence(
                approval_state=ApprovalProjectionState.APPROVED,
                outbox_state=OutboxProjectionState.READY,
                nonce_consumed=True,
                resume_completed=True,
            ),
            ExecutionStatus.READY_FOR_DISPATCH,
        ),
        (
            ExecutionEvidence(outbox_state=OutboxProjectionState.IN_FLIGHT),
            ExecutionStatus.DISPATCHED_UNCONFIRMED,
        ),
        (
            ExecutionEvidence(provider_receipt=ProviderReceiptState.ACCEPTED),
            ExecutionStatus.PROVIDER_ACCEPTED,
        ),
        (
            ExecutionEvidence(provider_receipt=ProviderReceiptState.DELIVERED),
            ExecutionStatus.PROVIDER_DELIVERED,
        ),
        (
            ExecutionEvidence(manual_attestation=True),
            ExecutionStatus.MANUAL_ATTESTED,
        ),
        (
            ExecutionEvidence(
                completion_predicate_satisfied=True,
                required_receipts_satisfied=True,
            ),
            ExecutionStatus.BUSINESS_COMPLETED,
        ),
    ),
)
def test_canonical_status_projection(evidence, expected) -> None:
    assert project_execution(evidence).status is expected


def test_completion_requires_receipt_and_manual_is_a_distinct_basis() -> None:
    with pytest.raises(InvalidValue, match="required receipts"):
        project_execution(ExecutionEvidence(completion_predicate_satisfied=True))

    manual = project_execution(ExecutionEvidence(manual_attestation=True))
    assert manual.status_basis is StatusBasis.MANUAL_ATTESTATION


def test_unknown_outcome_never_schedules_an_automatic_retry() -> None:
    projection = project_execution(
        ExecutionEvidence(outbox_state=OutboxProjectionState.OUTCOME_UNKNOWN)
    )

    assert projection.status is ExecutionStatus.OUTCOME_UNKNOWN
    assert projection.retry_state is RetryState.MANUAL_REQUIRED


def test_expiry_after_dispatch_cannot_claim_effect_zero() -> None:
    projection = project_execution(
        ExecutionEvidence(
            outbox_state=OutboxProjectionState.IN_FLIGHT,
            execute_before_expired=True,
        )
    )

    assert projection.status is ExecutionStatus.OUTCOME_UNKNOWN
