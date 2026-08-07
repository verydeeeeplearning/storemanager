from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_case import (
    CaseFreshness,
    CaseLifecycle,
    CaseSeverity,
    CompletionContract,
    CompletionEvidence,
    ManagerCaseKind,
    NextUserAction,
    acknowledge_manager_case,
    assign_manager_case,
    attach_case_evidence,
    open_manager_case,
    record_manual_case_result,
    resume_manager_case_monitoring,
    revise_manager_case_plan,
    transition_manager_case,
)
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import (
    CaseOwnerKind,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    NextActionKind,
    UserAttention,
)

TENANT_ID = "11111111-1111-4111-8111-111111111111"
OTHER_TENANT_ID = "22222222-2222-4222-8222-222222222222"
STORE_ID = "33333333-3333-4333-8333-333333333333"
OTHER_STORE_ID = "44444444-4444-4444-8444-444444444444"
CASE_ID = "55555555-5555-4555-8555-555555555555"
NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)


def _open(**overrides):
    values = {
        "case_id": CASE_ID,
        "tenant_id": TENANT_ID,
        "store_id": STORE_ID,
        "kind": ManagerCaseKind.TASK,
        "feature_id": "F02",
        "primary_capability_id": "exe01",
        "contributing_capability_refs": ("peo01:run/run-1",),
        "source_type": "domain_event",
        "source_ref": "event:opening-check-1",
        "source_fingerprint": "a" * 64,
        "goal_ref": "policy:opening/v1",
        "title": "오픈 체크리스트 확인",
        "severity": CaseSeverity.ATTENTION,
        "user_attention": UserAttention.DIGEST,
        "next_user_action": None,
        "owner_kind": CaseOwnerKind.AGENT,
        "owner_ref": "service:manager-case",
        "due_at": NOW + timedelta(hours=1),
        "next_check_at": NOW + timedelta(minutes=15),
        "confidence": 0.9,
        "confidence_basis": "opening checklist sensor",
        "freshness": CaseFreshness(
            observed_at=NOW,
            source_watermark="watermark:opening-1",
            stale_after=NOW + timedelta(minutes=30),
        ),
        "delivery_evidence_level": DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        "data_source_mode": DataSourceMode.LIVE,
        "effect_capability": EffectCapability.INTERNAL_WRITE,
        "canonical_refs": ("manual-session:session-1",),
        "run_refs": (),
        "approval_refs": (),
        "outbox_refs": (),
        "receipt_refs": (),
        "evidence_refs": ("evidence:photo-1",),
        "opened_at": NOW,
        "event_id": "66666666-6666-4666-8666-666666666666",
        "idempotency_key": "case-open:event-1",
        "actor_type": "agent",
        "actor_ref": "service:manager-case",
    }
    values.update(overrides)
    return open_manager_case(**values)


def _transition(case, target, *, minute=1, **overrides):
    values = {
        "case": case,
        "expected_tenant_id": TENANT_ID,
        "expected_store_id": STORE_ID,
        "target": target,
        "event_id": f"77777777-7777-4777-8777-{minute:012d}",
        "idempotency_key": f"case-transition:{minute}",
        "actor_type": "store_manager",
        "actor_ref": "actor:manager-1",
        "occurred_at": NOW + timedelta(minutes=minute),
    }
    values.update(overrides)
    return transition_manager_case(**values)


def test_open_case_binds_scope_source_feature_capability_and_audit_event():
    change = _open()

    case = change.case
    assert case.tenant_id == TENANT_ID
    assert case.store_id == STORE_ID
    assert case.feature_id == "F02"
    assert case.primary_capability_id == "exe01"
    assert case.owner_kind is CaseOwnerKind.AGENT
    assert case.freshness.source_watermark == "watermark:opening-1"
    assert case.delivery_evidence_level is DeliveryEvidenceLevel.LOCAL_INTEGRATED
    assert case.lifecycle is CaseLifecycle.DETECTED
    assert case.version == 1
    assert change.event.tenant_id == TENANT_ID
    assert change.event.payload_hash
    assert change.event.evidence_refs == ("evidence:photo-1",)

    with pytest.raises(FrozenInstanceError):
        case.tenant_id = OTHER_TENANT_ID  # type: ignore[misc]


def test_approval_case_and_awaiting_approval_require_approval_link():
    with pytest.raises(InvalidValue, match="approval_ref"):
        _open(kind=ManagerCaseKind.APPROVAL)

    case = _open().case
    case = _transition(case, CaseLifecycle.ASSESSING).case
    case = _transition(case, CaseLifecycle.PLANNED, minute=2).case

    with pytest.raises(IllegalTransition, match="approval_ref"):
        _transition(case, CaseLifecycle.AWAITING_APPROVAL, minute=3)

    waiting = _transition(
        case,
        CaseLifecycle.AWAITING_APPROVAL,
        minute=4,
        approval_ref="approval:ap-1",
    ).case
    assert waiting.approval_refs == ("approval:ap-1",)

    executing = _transition(
        waiting,
        CaseLifecycle.EXECUTING,
        minute=5,
        approval_ref="approval:ap-2",
    ).case
    assert waiting.approval_refs == ("approval:ap-1",)
    assert executing.approval_refs == ("approval:ap-1", "approval:ap-2")


def test_transition_rejects_cross_tenant_and_cross_store_scope():
    case = _open().case

    with pytest.raises(CrossTenantAccess):
        _transition(
            case,
            CaseLifecycle.ASSESSING,
            expected_tenant_id=OTHER_TENANT_ID,
        )

    with pytest.raises(CrossTenantAccess):
        _transition(
            case,
            CaseLifecycle.ASSESSING,
            expected_store_id=OTHER_STORE_ID,
        )


def test_invalid_lifecycle_jump_fails_closed():
    case = _open().case

    with pytest.raises(IllegalTransition):
        _transition(case, CaseLifecycle.RESOLVED)

    with pytest.raises(IllegalTransition, match="audit clock"):
        _transition(
            case,
            CaseLifecycle.ASSESSING,
            occurred_at=NOW - timedelta(seconds=1),
        )


def test_resolution_requires_registered_completion_contract_evidence():
    case = _open().case
    case = _transition(case, CaseLifecycle.ASSESSING).case
    case = _transition(case, CaseLifecycle.PLANNED, minute=2).case
    case = _transition(case, CaseLifecycle.EXECUTING, minute=3).case
    contract = CompletionContract(
        required_facts=frozenset({"checklist_complete"}),
        required_external_receipts=frozenset({"opening_receipt"}),
        forbidden_claims=("store_opened_externally",),
    )

    with pytest.raises(IllegalTransition, match="completion evidence"):
        _transition(
            case,
            CaseLifecycle.RESOLVED,
            minute=4,
            completion_contract=contract,
            completion_evidence=CompletionEvidence(
                facts=frozenset({"checklist_complete"}),
            ),
        )

    resolved = _transition(
        case,
        CaseLifecycle.RESOLVED,
        minute=5,
        completion_contract=contract,
        completion_evidence=CompletionEvidence(
            facts=frozenset({"checklist_complete"}),
            external_receipts=frozenset({"opening_receipt"}),
        ),
        evidence_refs=("receipt:opening-1",),
    )
    assert resolved.case.resolved_at == NOW + timedelta(minutes=5)
    assert resolved.case.evidence_refs == (
        "evidence:photo-1",
        "receipt:opening-1",
    )


def test_external_effect_resolution_requires_normalized_receipt_link():
    case = _open(effect_capability=EffectCapability.EXTERNAL_EFFECT).case
    case = _transition(case, CaseLifecycle.ASSESSING).case
    case = _transition(case, CaseLifecycle.PLANNED, minute=2).case
    case = _transition(case, CaseLifecycle.EXECUTING, minute=3).case
    contract = CompletionContract(required_external_receipts=frozenset({"provider_completed"}))
    evidence = CompletionEvidence(external_receipts=frozenset({"provider_completed"}))

    with pytest.raises(IllegalTransition, match="receipt"):
        _transition(
            case,
            CaseLifecycle.RESOLVED,
            minute=4,
            completion_contract=contract,
            completion_evidence=evidence,
        )

    resolved = _transition(
        case,
        CaseLifecycle.RESOLVED,
        minute=5,
        completion_contract=contract,
        completion_evidence=evidence,
        receipt_refs=("receipt:provider-1",),
    ).case
    assert resolved.receipt_refs == ("receipt:provider-1",)


def test_reopen_requires_contract_signal_and_preserves_audit_history():
    case = _open().case
    case = _transition(case, CaseLifecycle.ASSESSING).case
    case = _transition(case, CaseLifecycle.PLANNED, minute=2).case
    case = _transition(case, CaseLifecycle.EXECUTING, minute=3).case
    contract = CompletionContract(reopen_signals=frozenset({"new_missing_item"}))
    case = _transition(
        case,
        CaseLifecycle.RESOLVED,
        minute=4,
        completion_contract=contract,
        completion_evidence=CompletionEvidence(),
    ).case

    with pytest.raises(IllegalTransition, match="reopen signal"):
        _transition(
            case,
            CaseLifecycle.ASSESSING,
            minute=5,
            completion_contract=contract,
            reopen_signal="unregistered_signal",
        )

    reopened = _transition(
        case,
        CaseLifecycle.ASSESSING,
        minute=6,
        completion_contract=contract,
        reopen_signal="new_missing_item",
    )
    assert reopened.case.resolved_at is None
    assert reopened.case.version == case.version + 1
    assert reopened.event.event_type == "case.reopened"


def test_manager_commands_preserve_state_machine_and_manual_receipt_boundary():
    acknowledged = acknowledge_manager_case(
        case=_open(effect_capability=EffectCapability.PROPOSAL_ONLY).case,
        expected_tenant_id=TENANT_ID,
        expected_store_id=STORE_ID,
        event_id="88888888-8888-4888-8888-888888888881",
        idempotency_key="manager-ack-1",
        actor_ref="manager-1",
        occurred_at=NOW + timedelta(minutes=1),
    )
    assigned = assign_manager_case(
        case=acknowledged.case,
        expected_tenant_id=TENANT_ID,
        expected_store_id=STORE_ID,
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="manager-2",
        event_id="88888888-8888-4888-8888-888888888882",
        idempotency_key="manager-assign-1",
        actor_ref="manager-1",
        occurred_at=NOW + timedelta(minutes=2),
    )
    attested = record_manual_case_result(
        case=assigned.case,
        expected_tenant_id=TENANT_ID,
        expected_store_id=STORE_ID,
        result="performed",
        human_attestation_ref="attestation:manual:1",
        event_id="88888888-8888-4888-8888-888888888883",
        idempotency_key="manager-manual-1",
        actor_ref="manager-1",
        occurred_at=NOW + timedelta(minutes=3),
        evidence_refs=("evidence:manual:1",),
    )

    assert acknowledged.event.event_type == "case.acknowledged"
    assert assigned.case.lifecycle is CaseLifecycle.PLANNED
    assert assigned.case.owner_ref == "manager-2"
    assert attested.case.lifecycle is CaseLifecycle.MONITORING
    assert attested.event.event_type == "case.manual_result_attested"
    assert attested.case.receipt_refs == ()
    assert attested.case.evidence_refs[-2:] == (
        "evidence:manual:1",
        "attestation:manual:1",
    )


def test_plan_revision_replaces_only_current_plan_and_preserves_execution_history():
    case = replace(
        _open(effect_capability=EffectCapability.EXTERNAL_EFFECT).case,
        lifecycle=CaseLifecycle.PLANNED,
        canonical_refs=("fact:store:1", "plan:case:v1"),
        run_refs=("run:executed:1",),
        approval_refs=("approval:accepted:1",),
        outbox_refs=("outbox:dispatched:1",),
        receipt_refs=("receipt:provider:1",),
        evidence_refs=("evidence:step:executed",),
    )

    revised = revise_manager_case_plan(
        case=case,
        expected_tenant_id=TENANT_ID,
        expected_store_id=STORE_ID,
        superseded_plan_ref="plan:case:v1",
        replacement_plan_ref="plan:case:v2",
        event_id="88888888-8888-4888-8888-888888888884",
        idempotency_key="manager-revise-plan-1",
        actor_ref="manager-1",
        occurred_at=NOW + timedelta(minutes=1),
        evidence_refs=("evidence:revision:1",),
    )

    assert revised.case.canonical_refs == ("fact:store:1", "plan:case:v2")
    assert revised.case.evidence_refs == (
        "evidence:step:executed",
        "evidence:revision:1",
        "plan:case:v1",
    )
    assert revised.case.run_refs == case.run_refs
    assert revised.case.approval_refs == case.approval_refs
    assert revised.case.outbox_refs == case.outbox_refs
    assert revised.case.receipt_refs == case.receipt_refs
    assert revised.event.event_type == "case.plan_revised"
    assert revised.event.evidence_refs == (
        "evidence:revision:1",
        "plan:case:v1",
    )

    with pytest.raises(InvalidValue, match="current canonical"):
        revise_manager_case_plan(
            case=case,
            expected_tenant_id=TENANT_ID,
            expected_store_id=STORE_ID,
            superseded_plan_ref="plan:case:stale",
            replacement_plan_ref="plan:case:v3",
            event_id="88888888-8888-4888-8888-888888888885",
            idempotency_key="manager-revise-plan-stale",
            actor_ref="manager-1",
            occurred_at=NOW + timedelta(minutes=1),
        )


def test_monitoring_resume_requires_takeover_and_preserves_all_authority_refs():
    planned = replace(
        _open(effect_capability=EffectCapability.EXTERNAL_EFFECT).case,
        lifecycle=CaseLifecycle.PLANNED,
        run_refs=("run:stopped:1",),
        approval_refs=("approval:cancelled:1",),
        outbox_refs=("outbox:cancelled:1",),
        receipt_refs=("receipt:accepted:1",),
        evidence_refs=("evidence:step:executed",),
    )
    with pytest.raises(IllegalTransition, match="only after takeover"):
        resume_manager_case_monitoring(
            case=planned,
            expected_tenant_id=TENANT_ID,
            expected_store_id=STORE_ID,
            monitoring_ref="monitoring:case:follow-up",
            next_check_at=NOW + timedelta(minutes=30),
            event_id="88888888-8888-4888-8888-888888888886",
            idempotency_key="manager-resume-too-soon",
            actor_ref="manager-1",
            occurred_at=NOW + timedelta(minutes=1),
        )

    takeover = replace(planned, lifecycle=CaseLifecycle.NEEDS_TAKEOVER)
    resumed = resume_manager_case_monitoring(
        case=takeover,
        expected_tenant_id=TENANT_ID,
        expected_store_id=STORE_ID,
        monitoring_ref="monitoring:case:follow-up",
        next_check_at=NOW + timedelta(minutes=30),
        event_id="88888888-8888-4888-8888-888888888887",
        idempotency_key="manager-resume-monitoring-1",
        actor_ref="manager-1",
        occurred_at=NOW + timedelta(minutes=2),
        evidence_refs=("evidence:takeover:confirmed",),
    )

    assert resumed.case.lifecycle is CaseLifecycle.MONITORING
    assert resumed.case.next_check_at == NOW + timedelta(minutes=30)
    assert resumed.case.run_refs == takeover.run_refs
    assert resumed.case.approval_refs == takeover.approval_refs
    assert resumed.case.outbox_refs == takeover.outbox_refs
    assert resumed.case.receipt_refs == takeover.receipt_refs
    assert resumed.event.event_type == "case.monitoring_resumed"
    assert resumed.event.evidence_refs == (
        "evidence:takeover:confirmed",
        "monitoring:case:follow-up",
    )


def test_attach_case_evidence_appends_without_moving_lifecycle():
    executing = replace(
        _open(effect_capability=EffectCapability.PROPOSAL_ONLY).case,
        lifecycle=CaseLifecycle.EXECUTING,
        evidence_refs=("state:order_proposal_exports:1",),
    )

    attached = attach_case_evidence(
        case=executing,
        expected_tenant_id=TENANT_ID,
        expected_store_id=STORE_ID,
        evidence_refs=("attestation:state:manual_order_attestations:1",),
        event_id="88888888-8888-4888-8888-888888888890",
        idempotency_key="manager-evidence-1",
        actor_type="product_user",
        actor_ref="manager-1",
        occurred_at=executing.updated_at + timedelta(minutes=1),
    )

    assert attached.case.lifecycle is CaseLifecycle.EXECUTING
    assert attached.case.version == executing.version + 1
    assert attached.case.evidence_refs == (
        "state:order_proposal_exports:1",
        "attestation:state:manual_order_attestations:1",
    )
    assert attached.event.event_type == "case.evidence_attached"
    assert attached.event.evidence_refs == ("attestation:state:manual_order_attestations:1",)


def test_attach_case_evidence_rejects_scope_backwards_duplicate_and_terminal():
    executing = replace(
        _open(effect_capability=EffectCapability.PROPOSAL_ONLY).case,
        lifecycle=CaseLifecycle.EXECUTING,
        evidence_refs=("evidence:existing:1",),
    )

    def _attach(**overrides):
        values = {
            "case": executing,
            "expected_tenant_id": TENANT_ID,
            "expected_store_id": STORE_ID,
            "evidence_refs": ("evidence:new:1",),
            "event_id": "88888888-8888-4888-8888-888888888891",
            "idempotency_key": "manager-evidence-2",
            "actor_type": "product_user",
            "actor_ref": "manager-1",
            "occurred_at": executing.updated_at + timedelta(minutes=1),
        }
        values.update(overrides)
        return attach_case_evidence(**values)

    with pytest.raises(CrossTenantAccess):
        _attach(expected_tenant_id=OTHER_TENANT_ID)
    with pytest.raises(IllegalTransition, match="backwards"):
        _attach(occurred_at=executing.updated_at - timedelta(minutes=1))
    with pytest.raises(InvalidValue, match="at least one new ref"):
        _attach(evidence_refs=("evidence:existing:1",))
    with pytest.raises(InvalidValue, match="at least one ref"):
        _attach(evidence_refs=())

    cancelled = replace(executing, lifecycle=CaseLifecycle.CANCELLED)
    with pytest.raises(IllegalTransition, match="terminal"):
        _attach(case=cancelled)


@pytest.mark.parametrize("feature_id", ["F00", "F11", "f01", ""])
def test_unknown_feature_fails_closed(feature_id):
    with pytest.raises(InvalidValue, match="feature_id"):
        _open(feature_id=feature_id)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"primary_capability_id": "unknown"}, "unknown capability"),
        (
            {"contributing_capability_refs": ("unknown:run/run-1",)},
            "unknown capability",
        ),
        (
            {"feature_id": "F06", "primary_capability_id": "exe01"},
            "does not own feature",
        ),
    ],
)
def test_unknown_or_mismatched_capability_fails_closed(overrides, message):
    with pytest.raises(InvalidValue, match=message):
        _open(**overrides)


def test_next_user_action_is_one_typed_value_and_validates_choices():
    action = NextUserAction(
        kind=NextActionKind.CHOOSE,
        label="담당자를 선택하세요",
        choices=("owner", "store_manager"),
        required_role="owner",
        risk_tier=ActionRiskTier.R1,
        approval_contract=ApprovalContract.A0,
        preview_hash=None,
        expires_at=NOW + timedelta(hours=1),
        inaction_behavior="선택하지 않고 요약에 남김",
    )

    case = _open(next_user_action=action).case
    assert case.next_user_action is action

    with pytest.raises(InvalidValue, match="one NextUserAction"):
        _open(next_user_action=(action, action))

    with pytest.raises(InvalidValue, match="choices"):
        NextUserAction(
            kind=NextActionKind.CHOOSE,
            label="선택",
            choices=("only-one",),
            required_role="owner",
            risk_tier=ActionRiskTier.R1,
            approval_contract=ApprovalContract.A0,
            preview_hash=None,
            expires_at=None,
            inaction_behavior="변경 없음",
        )


def test_terminal_or_takeover_transition_clears_stale_next_action():
    action = NextUserAction(
        kind=NextActionKind.REVIEW,
        label="review evidence",
        choices=(),
        required_role="owner",
        risk_tier=ActionRiskTier.R1,
        approval_contract=ApprovalContract.A0,
        preview_hash=None,
        expires_at=None,
        inaction_behavior="case remains open",
    )
    assessing = _transition(_open(next_user_action=action).case, CaseLifecycle.ASSESSING).case

    takeover = _transition(assessing, CaseLifecycle.NEEDS_TAKEOVER, minute=2).case

    assert takeover.next_user_action is None


def test_naive_due_time_and_duplicate_refs_are_rejected():
    with pytest.raises(InvalidValue, match="due_at"):
        _open(due_at=datetime(2026, 7, 14, 10))

    with pytest.raises(InvalidValue, match="contributing_capability_refs"):
        _open(contributing_capability_refs=("peo01:run/1", "peo01:run/1"))
