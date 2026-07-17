"""Canonical write ownership for ManagerCase projections."""

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Literal

from src.domain.errors import IllegalTransition, PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle
from src.domain.value_objects.run_state import TERMINAL_STATES, RunStatus


class ManagerField(StrEnum):
    ASSIGNEE = "assignee"
    NEXT_CHECK = "next_check"
    USER_GOAL = "user_goal"
    MANUAL_RESOLUTION_REASON = "manual_resolution_reason"
    CAPABILITY_RESULT = "capability_result"
    GRAPH_RUN_STATUS = "graph_run_status"
    APPROVAL_DECISION = "approval_decision"
    OUTBOX_LIFECYCLE = "outbox_lifecycle"
    PROVIDER_OUTCOME = "provider_outcome"
    BUSINESS_RESOLVED = "business_resolved"


class AuthorityPath(StrEnum):
    MANAGER_CASE_CAS = "manager_case_cas"
    CAPABILITY_AGGREGATE = "capability_aggregate"
    GRAPH_RUNTIME = "graph_runtime"
    APPROVAL_SERVICE = "approval_service"
    OUTBOX_SERVICE = "outbox_service"
    NORMALIZED_RECEIPT_STORE = "normalized_receipt_store"
    COMPLETION_CONTRACT = "completion_contract"


@dataclass(frozen=True)
class AuthorityRule:
    owner: AuthorityPath
    projection_only: bool


MANAGER_AUTHORITY = MappingProxyType(
    {
        ManagerField.ASSIGNEE: AuthorityRule(AuthorityPath.MANAGER_CASE_CAS, False),
        ManagerField.NEXT_CHECK: AuthorityRule(AuthorityPath.MANAGER_CASE_CAS, False),
        ManagerField.USER_GOAL: AuthorityRule(AuthorityPath.MANAGER_CASE_CAS, False),
        ManagerField.MANUAL_RESOLUTION_REASON: AuthorityRule(AuthorityPath.MANAGER_CASE_CAS, False),
        ManagerField.CAPABILITY_RESULT: AuthorityRule(AuthorityPath.CAPABILITY_AGGREGATE, True),
        ManagerField.GRAPH_RUN_STATUS: AuthorityRule(AuthorityPath.GRAPH_RUNTIME, True),
        ManagerField.APPROVAL_DECISION: AuthorityRule(AuthorityPath.APPROVAL_SERVICE, True),
        ManagerField.OUTBOX_LIFECYCLE: AuthorityRule(AuthorityPath.OUTBOX_SERVICE, True),
        ManagerField.PROVIDER_OUTCOME: AuthorityRule(AuthorityPath.NORMALIZED_RECEIPT_STORE, True),
        ManagerField.BUSINESS_RESOLVED: AuthorityRule(AuthorityPath.COMPLETION_CONTRACT, False),
    }
)


def require_write_authority(field: ManagerField, path: AuthorityPath) -> None:
    rule = MANAGER_AUTHORITY[field]
    if path is not rule.owner:
        raise PermissionDenied(
            f"{field.value} is owned by {rule.owner.value}; manager projection cannot write it"
        )


def plan_run_cancellation(current: RunStatus) -> tuple[RunStatus | None, bool]:
    """Return a legal runtime transition and whether automatic work is stopped."""

    if current in TERMINAL_STATES:
        return None, True
    if current in {RunStatus.CREATED, RunStatus.WAITING_APPROVAL}:
        return RunStatus.CANCELLED, True
    if current in {
        RunStatus.CONTEXT_LOADING,
        RunStatus.PLANNING,
        RunStatus.RUNNING,
        RunStatus.RESUMING,
        RunStatus.DISPATCHING,
    }:
        return RunStatus.CANCELLING, False
    if current is RunStatus.CANCELLING:
        return None, False
    return None, False


def select_case_control_target(
    lifecycle: CaseLifecycle,
    command: Literal["stop", "takeover"],
    *,
    cancellation_confirmed: bool,
) -> CaseLifecycle:
    """Choose a case state without overstating linked-authority cancellation."""

    takeover_sources = {
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.AWAITING_APPROVAL,
        CaseLifecycle.EXECUTING,
        CaseLifecycle.MONITORING,
        CaseLifecycle.FAILED,
    }
    if command == "takeover":
        if lifecycle not in takeover_sources:
            raise IllegalTransition("case cannot be taken over from its current lifecycle")
        return CaseLifecycle.NEEDS_TAKEOVER
    if command != "stop":
        raise ValueError("unknown manager case control command")
    if lifecycle in {
        CaseLifecycle.EXECUTING,
        CaseLifecycle.MONITORING,
        CaseLifecycle.FAILED,
    }:
        return CaseLifecycle.NEEDS_TAKEOVER
    if lifecycle not in {
        CaseLifecycle.DETECTED,
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.AWAITING_APPROVAL,
    }:
        raise IllegalTransition("case cannot be stopped from its current lifecycle")
    if cancellation_confirmed:
        return CaseLifecycle.CANCELLED
    if lifecycle is CaseLifecycle.DETECTED:
        raise IllegalTransition("linked cancellation is not confirmed for a detected case")
    return CaseLifecycle.NEEDS_TAKEOVER


__all__ = [
    "AuthorityPath",
    "AuthorityRule",
    "MANAGER_AUTHORITY",
    "ManagerField",
    "plan_run_cancellation",
    "require_write_authority",
    "select_case_control_target",
]
