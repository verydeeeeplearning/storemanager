import pytest
from src.domain.errors import PermissionDenied
from src.domain.services.manager_authority import (
    MANAGER_AUTHORITY,
    AuthorityPath,
    ManagerField,
    plan_run_cancellation,
    require_write_authority,
    select_case_control_target,
)
from src.domain.value_objects.manager import CaseLifecycle
from src.domain.value_objects.run_state import RunStatus


def test_authority_matrix_covers_every_manager_field_once():
    assert set(MANAGER_AUTHORITY) == set(ManagerField)
    assert MANAGER_AUTHORITY[ManagerField.GRAPH_RUN_STATUS].projection_only
    assert MANAGER_AUTHORITY[ManagerField.APPROVAL_DECISION].projection_only
    assert MANAGER_AUTHORITY[ManagerField.OUTBOX_LIFECYCLE].projection_only
    assert MANAGER_AUTHORITY[ManagerField.PROVIDER_OUTCOME].projection_only


@pytest.mark.parametrize(
    ("field", "owner"),
    [
        (ManagerField.ASSIGNEE, AuthorityPath.MANAGER_CASE_CAS),
        (ManagerField.CAPABILITY_RESULT, AuthorityPath.CAPABILITY_AGGREGATE),
        (ManagerField.GRAPH_RUN_STATUS, AuthorityPath.GRAPH_RUNTIME),
        (ManagerField.APPROVAL_DECISION, AuthorityPath.APPROVAL_SERVICE),
        (ManagerField.OUTBOX_LIFECYCLE, AuthorityPath.OUTBOX_SERVICE),
        (ManagerField.PROVIDER_OUTCOME, AuthorityPath.NORMALIZED_RECEIPT_STORE),
        (ManagerField.BUSINESS_RESOLVED, AuthorityPath.COMPLETION_CONTRACT),
    ],
)
def test_only_canonical_owner_can_write(field: ManagerField, owner: AuthorityPath):
    require_write_authority(field, owner)
    if owner is not AuthorityPath.MANAGER_CASE_CAS:
        with pytest.raises(PermissionDenied, match="manager projection cannot write"):
            require_write_authority(field, AuthorityPath.MANAGER_CASE_CAS)


def test_case_api_cannot_directly_mark_runtime_or_provider_completion():
    for field in (
        ManagerField.GRAPH_RUN_STATUS,
        ManagerField.APPROVAL_DECISION,
        ManagerField.OUTBOX_LIFECYCLE,
        ManagerField.PROVIDER_OUTCOME,
        ManagerField.BUSINESS_RESOLVED,
    ):
        with pytest.raises(PermissionDenied):
            require_write_authority(field, AuthorityPath.MANAGER_CASE_CAS)


@pytest.mark.parametrize(
    ("current", "target", "confirmed"),
    [
        (RunStatus.CREATED, RunStatus.CANCELLED, True),
        (RunStatus.WAITING_APPROVAL, RunStatus.CANCELLED, True),
        (RunStatus.RUNNING, RunStatus.CANCELLING, False),
        (RunStatus.CANCELLING, None, False),
        (RunStatus.COMPLETED, None, True),
        (RunStatus.FAILED, None, True),
        (RunStatus.CONTEXT_LOADING, RunStatus.CANCELLING, False),
        (RunStatus.PLANNING, RunStatus.CANCELLING, False),
        (RunStatus.RESUMING, RunStatus.CANCELLING, False),
        (RunStatus.DISPATCHING, RunStatus.CANCELLING, False),
    ],
)
def test_run_cancellation_only_uses_safe_runtime_transitions(current, target, confirmed):
    assert plan_run_cancellation(current) == (target, confirmed)


def test_case_control_never_claims_cancelled_while_authority_is_in_flight():
    assert (
        select_case_control_target(
            CaseLifecycle.AWAITING_APPROVAL,
            "stop",
            cancellation_confirmed=True,
        )
        is CaseLifecycle.CANCELLED
    )
    assert (
        select_case_control_target(
            CaseLifecycle.AWAITING_APPROVAL,
            "stop",
            cancellation_confirmed=False,
        )
        is CaseLifecycle.NEEDS_TAKEOVER
    )
    assert (
        select_case_control_target(
            CaseLifecycle.EXECUTING,
            "takeover",
            cancellation_confirmed=False,
        )
        is CaseLifecycle.NEEDS_TAKEOVER
    )
