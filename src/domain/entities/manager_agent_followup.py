"""Autonomous followup admission reuses canonical Case lifecycle and completion rules."""

from datetime import datetime, timedelta
from typing import Literal

from src.domain.entities.manager_case import (
    CaseChange,
    CompletionContract,
    CompletionEvidence,
    ManagerCase,
    reschedule_manager_case_recheck,
    transition_manager_case,
)
from src.domain.entities.source_event_receipt import SourceEventReceipt, is_supported_receipt_source
from src.domain.entities.wakeup_commitment import MAX_WAKEUP_HORIZON, MIN_RECURRENCE_SECONDS
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue, PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle, CaseOwnerKind

CASE_AGENT_FOLLOWUP = "case_agent_followup"

_AGENT_ACTIVE_CASES = frozenset(
    {
        CaseLifecycle.DETECTED,
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.EXECUTING,
        CaseLifecycle.MONITORING,
    }
)


def require_manager_case_for_agent(case: ManagerCase, *, tenant_id: str, store_id: str) -> None:
    if case.tenant_id != tenant_id or case.store_id != store_id:
        raise CrossTenantAccess("manager agent case tenant/store scope differs")
    if case.owner_kind is not CaseOwnerKind.AGENT:
        raise PermissionDenied("human-owned work does not grant manager execution authority")
    if case.lifecycle not in _AGENT_ACTIVE_CASES:
        raise IllegalTransition(
            "stopped, handed-over or approval-waiting work cannot wake an agent"
        )


def plan_manager_agent_next_check(
    *,
    case: ManagerCase,
    tenant_id: str,
    store_id: str,
    due_at: datetime,
    now: datetime,
    run_ref: str,
    evidence_ref: str,
    event_id: str,
    idempotency_key: str,
) -> CaseChange:
    require_manager_case_for_agent(case, tenant_id=tenant_id, store_id=store_id)
    if (
        due_at.tzinfo is None
        or now.tzinfo is None
        or due_at.utcoffset() is None
        or now.utcoffset() is None
    ):
        raise InvalidValue("manager next check must use timezone-aware timestamps")
    if not now + timedelta(seconds=MIN_RECURRENCE_SECONDS) <= due_at <= now + MAX_WAKEUP_HORIZON:
        raise InvalidValue("manager next check must be between 300 seconds and 366 days ahead")
    return reschedule_manager_case_recheck(
        case=case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        next_check_at=due_at,
        run_ref=run_ref,
        evidence_ref=evidence_ref,
        event_id=event_id,
        idempotency_key=idempotency_key,
        occurred_at=now,
    )


def complete_manager_agent_case(
    *,
    case: ManagerCase,
    tenant_id: str,
    store_id: str,
    contract: CompletionContract,
    evidence: CompletionEvidence,
    evidence_refs: tuple[str, ...],
    run_ref: str,
    event_id: str,
    idempotency_key: str,
    actor_ref: str,
    now: datetime,
) -> CaseChange:
    """Contract and evidence come from verified server readers, never tool arguments."""
    require_manager_case_for_agent(case, tenant_id=tenant_id, store_id=store_id)
    if not evidence_refs:
        raise InvalidValue("verified manager completion requires canonical evidence references")
    return transition_manager_case(
        case=case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        target=CaseLifecycle.RESOLVED,
        event_id=event_id,
        idempotency_key=idempotency_key,
        actor_type="platform_service_account",
        actor_ref=actor_ref,
        occurred_at=now,
        run_refs=(run_ref,),
        evidence_refs=evidence_refs,
        completion_contract=contract,
        completion_evidence=evidence,
    )


def manager_source_wakeup_problem(
    receipt: SourceEventReceipt,
    case: ManagerCase,
) -> Literal["unsupported_source", "human_owned", "inactive_case"] | None:
    """Check support before routing; source target readers still own feature/date binding."""
    if not is_supported_receipt_source(receipt.source):
        return "unsupported_source"
    if receipt.tenant_id != case.tenant_id or receipt.store_id != case.store_id:
        raise CrossTenantAccess("source receipt targets another case tenant/store")
    if case.owner_kind is not CaseOwnerKind.AGENT:
        return "human_owned"
    if case.lifecycle not in _AGENT_ACTIVE_CASES:
        return "inactive_case"
    return None
