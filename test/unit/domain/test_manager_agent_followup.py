"""PLAN70 Phase 6 rules keep scheduling and completion under canonical contracts."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_agent_followup import (
    ManagerAgentCaseNote,
    activate_manager_agent_check,
    complete_manager_agent_case,
    hold_manager_agent_case,
    manager_source_wakeup_problem,
    plan_contact_wait_due,
    plan_manager_agent_next_check,
    prepare_manager_agent_assessment,
    require_manager_case_for_agent,
)
from src.domain.entities.manager_case import CompletionContract, CompletionEvidence
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue, PermissionDenied
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseOwnerKind,
    EffectCapability,
    UserAttention,
)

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


@pytest.mark.parametrize("seconds", [1, 299, 300])
def test_already_signed_check_preserves_short_original_due_without_new_approval(seconds):
    value = case(lifecycle=CaseLifecycle.DETECTED, version=1)
    change = activate_manager_agent_check(
        case=value,
        tenant_id=_TENANT,
        store_id=_STORE,
        due_at=_NOW + timedelta(seconds=seconds),
        now=_NOW,
        accepted_at=_NOW - timedelta(seconds=1),
        evidence_ref="accepted-intent:checked",
        event_id=str(uuid4()),
        idempotency_key="activation",
    )
    assert change.case.lifecycle is CaseLifecycle.MONITORING
    assert change.case.next_check_at == _NOW + timedelta(seconds=seconds)


def test_overdue_signed_check_catches_up_once_without_moving_its_due():
    due = _NOW - timedelta(seconds=1)
    result = activate_manager_agent_check(
        case=case(lifecycle=CaseLifecycle.DETECTED, version=1),
        tenant_id=_TENANT,
        store_id=_STORE,
        due_at=due,
        now=_NOW,
        accepted_at=_NOW - timedelta(seconds=2),
        evidence_ref="accepted-intent:checked",
        event_id=str(uuid4()),
        idempotency_key="activation",
    )
    assert result.case.next_check_at == due and result.event.occurred_at == _NOW


def test_signed_check_recovery_never_overrides_later_case_instructions():
    with pytest.raises(IllegalTransition):
        activate_manager_agent_check(
            case=case(lifecycle=CaseLifecycle.ASSESSING, version=2),
            tenant_id=_TENANT,
            store_id=_STORE,
            due_at=_NOW + timedelta(hours=1),
            now=_NOW,
            accepted_at=_NOW,
            evidence_ref="accepted-intent:checked",
            event_id=str(uuid4()),
            idempotency_key="activation",
        )


@pytest.mark.parametrize(
    ("feature", "effect", "allowed"),
    [
        ("F05", EffectCapability.READ_ONLY, True),
        ("F05", EffectCapability.PROPOSAL_ONLY, True),
        ("F07", EffectCapability.READ_ONLY, True),
        ("F05", EffectCapability.EXTERNAL_EFFECT, False),
        ("F05", EffectCapability.INTERNAL_WRITE, False),
        ("F03", EffectCapability.READ_ONLY, False),
    ],
)
def test_immediate_task_keeps_supported_feature_and_effect_boundary(feature, effect, allowed):
    accepted = _NOW - timedelta(seconds=1)
    args = dict(
        case=case(
            feature_id=feature,
            effect_capability=effect,
            source_type="manager_intent",
            primary_capability_id={"F05": "mon02", "F07": "exe02", "F03": "peo01"}[feature],
            lifecycle=CaseLifecycle.DETECTED,
            version=1,
        ),
        tenant_id=_TENANT,
        store_id=_STORE,
        accepted_at=accepted,
        due_at=accepted + timedelta(microseconds=1),
        now=_NOW,
        evidence_ref="accepted-intent:task",
        event_id=str(uuid4()),
        idempotency_key="activate-task",
        immediate_task=True,
    )
    if allowed:
        result = activate_manager_agent_check(**args)
        assert result.event.event_type == "case.accepted_task_activated"
        assert result.case.next_check_at == args["due_at"]
    else:
        with pytest.raises(InvalidValue):
            activate_manager_agent_check(**args)


def test_read_only_assessment_audits_all_stages_without_inventing_a_future_check():
    value = case(
        lifecycle=CaseLifecycle.DETECTED,
        version=1,
        effect_capability=EffectCapability.READ_ONLY,
        next_check_at=None,
    )
    changes = prepare_manager_agent_assessment(
        case=value,
        tenant_id=_TENANT,
        store_id=_STORE,
        receipt_id=str(uuid4()),
        actor_ref="service-manager",
        now=_NOW,
    )
    assert [change.case.lifecycle for change in changes] == [
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.EXECUTING,
    ]
    assert [change.case.version for change in changes] == [2, 3, 4]
    assert all(change.case.next_check_at is None for change in changes)
    assert len({change.event.event_id for change in changes}) == 3
    assert (
        prepare_manager_agent_assessment(
            case=replace(value, effect_capability=EffectCapability.EXTERNAL_EFFECT),
            tenant_id=_TENANT,
            store_id=_STORE,
            receipt_id=str(uuid4()),
            actor_ref="service",
            now=_NOW,
        )
        == ()
    )


def test_owner_question_is_decision_wait_without_an_approval_request_or_human_ack():
    result = hold_manager_agent_case(
        case=case(),
        tenant_id=_TENANT,
        store_id=_STORE,
        event_id=str(uuid4()),
        idempotency_key="question",
        actor_ref="service",
        evidence_ref="question:private",
        run_ref="run:one",
        now=_NOW,
        question=True,
    )
    assert result.case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
    assert result.case.user_attention is UserAttention.DECISION
    assert result.case.owner_kind is CaseOwnerKind.AGENT
    assert result.case.approval_refs == case().approval_refs


def test_artifact_feedback_has_its_own_wait_and_durable_evidence():
    from src.domain.services.manager_case_decisions import project_case_execution

    artifact = f"manager-agent-case-result:{uuid4()}"
    question = f"manager-agent-case-question:{uuid4()}"
    result = hold_manager_agent_case(
        case=replace(case(), evidence_refs=(*case().evidence_refs, artifact)),
        tenant_id=_TENANT,
        store_id=_STORE,
        event_id=str(uuid4()),
        idempotency_key="feedback-wait",
        actor_ref="service",
        evidence_ref=question,
        run_ref="run:one",
        now=_NOW,
        question=True,
        feedback_artifact_ref=artifact,
        feedback_interaction_version=2,
    )
    assert result.case.next_user_action.kind.value == "PROVIDE_FEEDBACK"
    assert project_case_execution(result.case).status.value == "waiting_for_feedback"
    assert result.event.event_type == "case.feedback_requested"
    assert {
        artifact,
        question,
        f"manager-feedback-wait:{result.case.version}",
        "manager-interaction-version:2",
    } <= set(result.event.evidence_refs)
    assert result.case.approval_refs == case().approval_refs


def _note(kind="question", **extra):
    note_id = str(uuid4())
    return ManagerAgentCaseNote(
        note_id,
        str(uuid4()),
        str(uuid4()),
        kind,
        f"manager-agent-case-{kind}:{note_id}",
        "어느 지시를 먼저 적용할까요?",
        _NOW,
        **extra,
    )


def test_private_note_defaults_to_an_ordinary_question_and_may_flag_a_conflict():
    assert _note().conflicting_instructions is False
    assert _note(conflicting_instructions=True).conflicting_instructions is True


@pytest.mark.parametrize("value", [1, "true", None])
def test_conflict_flag_must_be_a_real_boolean(value):
    with pytest.raises(InvalidValue):
        _note(conflicting_instructions=value)


def test_only_a_question_can_be_a_conflict_question():
    with pytest.raises(InvalidValue):
        _note("result", conflicting_instructions=True)


# --- ctp: the promise that waits for a staff contact approval ---------------------------------

_RETAINED = _NOW + timedelta(days=7)


def test_contact_wait_promise_is_due_when_the_contact_window_ends():
    window_end = _NOW + timedelta(hours=36)
    due = plan_contact_wait_due(wait_until=window_end, now=_NOW, retained_until=_RETAINED)
    assert due == window_end


@pytest.mark.parametrize("seconds", [-3600, 0, 60, 299])
def test_a_window_that_ends_too_soon_waits_the_minimum_check_interval(seconds):
    due = plan_contact_wait_due(
        wait_until=_NOW + timedelta(seconds=seconds), now=_NOW, retained_until=_RETAINED
    )
    assert due == _NOW + timedelta(seconds=300)


def test_a_window_past_the_retention_waits_until_just_before_it_ends():
    due = plan_contact_wait_due(
        wait_until=_RETAINED + timedelta(days=1), now=_NOW, retained_until=_RETAINED
    )
    assert due == _RETAINED - timedelta(seconds=1)


def test_a_window_past_the_scheduling_horizon_waits_the_horizon():
    retained = _NOW + timedelta(days=800)
    due = plan_contact_wait_due(
        wait_until=_NOW + timedelta(days=700), now=_NOW, retained_until=retained
    )
    assert due == _NOW + timedelta(days=366)


@pytest.mark.parametrize("seconds", [0, 200, 300])
def test_no_promise_is_planned_when_the_retention_ends_before_the_minimum_interval(seconds):
    # The caller then leaves the run's promise alone (a human takes the Case over, as before).
    assert (
        plan_contact_wait_due(
            wait_until=_NOW + timedelta(hours=1),
            now=_NOW,
            retained_until=_NOW + timedelta(seconds=seconds),
        )
        is None
    )


def test_planned_wait_always_passes_the_next_check_rules():
    for hours in (0, 1, 36, 24 * 400):
        due = plan_contact_wait_due(
            wait_until=_NOW + timedelta(hours=hours), now=_NOW, retained_until=_RETAINED
        )
        assert due is not None and due < _RETAINED
        plan_manager_agent_next_check(
            case=case(),
            tenant_id=_TENANT,
            store_id=_STORE,
            due_at=due,
            now=_NOW,
            run_ref="manager-run:r",
            evidence_ref="manager-agent-tool:e",
            event_id=str(uuid4()),
            idempotency_key="key",
        )


def test_contact_wait_requires_timezone_aware_times():
    with pytest.raises(InvalidValue):
        plan_contact_wait_due(wait_until=datetime(2026, 10, 6), now=_NOW, retained_until=_RETAINED)
