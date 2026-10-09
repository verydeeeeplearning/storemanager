"""PLAN70 Phase 6 rules keep scheduling and completion under canonical contracts."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_agent_followup import (
    complete_manager_agent_case,
    manager_source_wakeup_problem,
    plan_manager_agent_next_check,
    require_manager_case_for_agent,
)
from src.domain.entities.manager_case import CompletionContract, CompletionEvidence
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue, PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle, CaseOwnerKind

from test.manager_case_support import make_case_change
from test.unit.domain.test_source_event_receipt import _receipt

_NOW = datetime(2026, 10, 5, 4, tzinfo=UTC)
_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "22222222-2222-4222-8222-222222222222"


def case(**changes):
    value = replace(
        make_case_change(_TENANT, _STORE, opened_at=_NOW - timedelta(hours=1)).case,
        lifecycle=CaseLifecycle.MONITORING,
    )
    return replace(value, **changes)


def schedule(value=None, *, seconds=300):
    return plan_manager_agent_next_check(
        case=value or case(),
        tenant_id=_TENANT,
        store_id=_STORE,
        due_at=_NOW + timedelta(seconds=seconds),
        now=_NOW,
        run_ref="manager-run:run-one",
        evidence_ref="source-receipt:receipt-one",
        event_id=str(uuid4()),
        idempotency_key="check-one",
    )


@pytest.mark.parametrize("seconds", [300, 366 * 86_400])
def test_schedule_keeps_monitoring_and_exact_authoritative_due_time(seconds):
    change = schedule(seconds=seconds)
    assert change.case.lifecycle is CaseLifecycle.MONITORING
    assert change.case.next_check_at == _NOW + timedelta(seconds=seconds)
    assert change.case.version == case().version + 1


@pytest.mark.parametrize("seconds", [-1, 0, 299, 366 * 86_400 + 1])
def test_schedule_rejects_past_too_short_or_over_horizon_requests(seconds):
    with pytest.raises(InvalidValue):
        schedule(seconds=seconds)


def test_human_owned_or_stopped_case_cannot_be_woken_or_scheduled():
    with pytest.raises(PermissionDenied):
        schedule(case(owner_kind=CaseOwnerKind.OWNER))
    with pytest.raises(IllegalTransition):
        schedule(case(lifecycle=CaseLifecycle.CANCELLED))
    with pytest.raises(IllegalTransition):
        schedule(case(lifecycle=CaseLifecycle.PLANNED))


def test_scope_mismatch_is_a_domain_failure_not_a_broader_model_permission():
    with pytest.raises(CrossTenantAccess):
        require_manager_case_for_agent(case(), tenant_id=str(uuid4()), store_id=_STORE)


def complete(contract, evidence):
    return complete_manager_agent_case(
        case=case(),
        tenant_id=_TENANT,
        store_id=_STORE,
        contract=contract,
        evidence=evidence,
        evidence_refs=("evidence:verified-result",),
        run_ref="manager-run:run-one",
        event_id=str(uuid4()),
        idempotency_key="complete-one",
        actor_ref="service:manager",
        now=_NOW,
    )


def test_completion_reuses_contract_predicate_and_requires_real_human_attestation():
    contract = CompletionContract(
        required_facts=frozenset({"result_verified"}), human_attestation_required=True
    )
    with pytest.raises(IllegalTransition, match="human_attestation"):
        complete(contract, CompletionEvidence(facts=frozenset({"result_verified"})))
    result = complete(
        contract,
        CompletionEvidence(
            facts=frozenset({"result_verified"}), human_attestation_ref="attestation:verified"
        ),
    )
    assert result.case.lifecycle is CaseLifecycle.RESOLVED
    assert result.case.evidence_refs[-1] == "evidence:verified-result"


def test_receipt_source_is_checked_before_work_routing_and_human_work_is_not_woken():
    receipt = _receipt()
    assert manager_source_wakeup_problem(receipt, case()) is None
    assert (
        manager_source_wakeup_problem(replace(receipt, source="pos.sales"), case())
        == "unsupported_source"
    )
    assert (
        manager_source_wakeup_problem(receipt, case(owner_kind=CaseOwnerKind.STAFF))
        == "human_owned"
    )
    assert (
        manager_source_wakeup_problem(receipt, case(lifecycle=CaseLifecycle.CANCELLED))
        == "inactive_case"
    )
    with pytest.raises(CrossTenantAccess):
        manager_source_wakeup_problem(receipt, case(store_id=str(uuid4())))
