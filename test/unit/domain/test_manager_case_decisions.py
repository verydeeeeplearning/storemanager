"""매니저 케이스 실행 증거 위계·제시 액션 — 진단 #21 추출분.

두 규칙 다 제품 정직성 문제라 도메인에서 검증한다:
- outbox에 실린 것을 "전달됨"이라 말하지 않는다(배달 추론 금지)
- 제시하는 액션은 상태머신이 허용하는 것뿐이다(눌러도 거부되는 버튼 금지)
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_case import (
    CaseFreshness,
    CaseLifecycle,
    CaseSeverity,
    ManagerCase,
    ManagerCaseKind,
    NextUserAction,
    open_manager_case,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.manager_case_decisions import (
    ACTION_ACKNOWLEDGE,
    ACTION_ASSIGN,
    ACTION_MANUAL_RESULT,
    ACTION_REOPEN,
    ACTION_RESUME_MONITORING,
    ACTION_REVISE_PLAN,
    ACTION_STOP,
    ACTION_TAKEOVER,
    STOPPABLE_LIFECYCLES,
    available_case_actions,
    is_manual_attestation_ref,
    manual_attestation_ref,
    project_case_execution,
)
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import (
    CancelOutcome,
    CaseOwnerKind,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    ExecutionStatus,
    NextActionKind,
    RetryState,
    StatusBasis,
    UserAttention,
)

TENANT_ID = "11111111-1111-4111-8111-111111111111"
STORE_ID = "33333333-3333-4333-8333-333333333333"
CASE_ID = "55555555-5555-4555-8555-555555555555"
NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)


def test_internal_effect_is_applied_without_claiming_business_or_provider_completion() -> None:
    case = _case(
        feature_id="F07",
        primary_capability_id="exe02",
        effect_capability=EffectCapability.INTERNAL_WRITE,
    )
    projection = project_case_execution(case, internal_effect_recorded=True)
    assert projection.status.value == "internal_applied"
    assert projection.status_basis is StatusBasis.INTERNAL_STATE
    assert projection.status not in {
        ExecutionStatus.BUSINESS_COMPLETED,
        ExecutionStatus.PROVIDER_ACCEPTED,
    }


def test_private_result_text_cannot_establish_an_internal_effect() -> None:
    case = _case(evidence_refs=("manager-agent-case-result:synthetic",))
    assert project_case_execution(case).status is ExecutionStatus.NOT_EXECUTED


def test_internal_effect_evidence_cannot_upgrade_a_read_only_case() -> None:
    with pytest.raises(InvalidValue, match="internal-write"):
        project_case_execution(
            _case(effect_capability=EffectCapability.READ_ONLY), internal_effect_recorded=True
        )


def _case(**overrides: object) -> ManagerCase:
    values: dict[str, object] = {
        "case_id": CASE_ID,
        "tenant_id": TENANT_ID,
        "store_id": STORE_ID,
        "kind": ManagerCaseKind.TASK,
        "feature_id": "F02",
        "primary_capability_id": "exe01",
        "contributing_capability_refs": (),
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
    return open_manager_case(**values).case


def _at(lifecycle: CaseLifecycle, **overrides: object) -> ManagerCase:
    """상태를 직접 치환한다 — 판정 함수만 검증하므로 전이 경로는 무관하다.

    단 엔티티 불변식은 지킨다: RESOLVED는 resolved_at을, AWAITING_APPROVAL은
    approval_refs를 요구한다(우회하면 실제로 불가능한 상태를 테스트하게 된다).
    """
    if lifecycle is CaseLifecycle.AWAITING_APPROVAL:
        overrides.setdefault("approval_refs", ("approval:pending-1",))
    case = _case(**overrides)
    changes: dict[str, object] = {"lifecycle": lifecycle}
    if lifecycle is CaseLifecycle.RESOLVED:
        changes["resolved_at"] = NOW + timedelta(minutes=30)
    return replace(case, **changes)


class TestExecutionEvidenceHierarchy:
    def test_provider_receipt_outranks_outbox_and_attestation(self) -> None:
        """가장 강한 증거가 이긴다 — 영수증이 있으면 그걸로 말한다."""
        projection = project_case_execution(
            _at(
                CaseLifecycle.EXECUTING,
                receipt_refs=("receipt:provider-1",),
                outbox_refs=("outbox:1",),
                evidence_refs=("attestation:manual-1",),
            )
        )
        assert projection.status is ExecutionStatus.PROVIDER_ACCEPTED
        assert projection.status_basis is StatusBasis.PROVIDER_RECEIPT

    def test_manual_attestation_outranks_outbox(self) -> None:
        projection = project_case_execution(
            _at(
                CaseLifecycle.EXECUTING,
                outbox_refs=("outbox:1",),
                evidence_refs=("attestation:manual-1",),
            )
        )
        assert projection.status is ExecutionStatus.MANUAL_ATTESTED
        assert projection.status_basis is StatusBasis.MANUAL_ATTESTATION

    def test_outbox_alone_is_never_claimed_as_delivered(self) -> None:
        """핵심: 발송 대기를 '전달됨'으로 승격하지 않는다."""
        projection = project_case_execution(_at(CaseLifecycle.EXECUTING, outbox_refs=("outbox:1",)))
        assert projection.status is ExecutionStatus.DISPATCHED_UNCONFIRMED
        assert projection.status_basis is StatusBasis.OUTBOX

    def test_no_evidence_means_not_executed(self) -> None:
        projection = project_case_execution(_at(CaseLifecycle.EXECUTING))
        assert projection.status is ExecutionStatus.NOT_EXECUTED
        assert projection.status_basis is StatusBasis.INTERNAL_STATE

    def test_resolved_case_reports_business_completion(self) -> None:
        projection = project_case_execution(_at(CaseLifecycle.RESOLVED))
        assert projection.status is ExecutionStatus.BUSINESS_COMPLETED
        assert projection.status_basis is StatusBasis.COMPLETION_PREDICATE

    def test_cancelled_case_reports_a_confirmed_cancel(self) -> None:
        projection = project_case_execution(_at(CaseLifecycle.CANCELLED))
        assert projection.status is ExecutionStatus.CANCEL_CONFIRMED
        assert projection.cancel_outcome is CancelOutcome.CONFIRMED

    @pytest.mark.parametrize("lifecycle", [CaseLifecycle.FAILED, CaseLifecycle.NEEDS_TAKEOVER])
    def test_failure_states_demand_manual_retry(self, lifecycle: CaseLifecycle) -> None:
        projection = project_case_execution(_at(lifecycle))
        assert projection.status is ExecutionStatus.FAILED_TAKEOVER
        assert projection.retry_state is RetryState.MANUAL_REQUIRED

    def test_terminal_state_outranks_receipt_evidence(self) -> None:
        """해결된 케이스는 영수증이 있어도 '완료'로 말한다(상태가 증거보다 앞선다)."""
        projection = project_case_execution(
            _at(CaseLifecycle.RESOLVED, receipt_refs=("receipt:provider-1",))
        )
        assert projection.status is ExecutionStatus.BUSINESS_COMPLETED


class TestManualAttestationRef:
    """생성과 인식이 같은 정본을 쓰는지 — 갈라졌던 지점이다."""

    def test_a_built_ref_is_recognized(self) -> None:
        ref = manual_attestation_ref("state:manual_order_attestations:abc")
        assert is_manual_attestation_ref(ref)

    def test_the_row_pointer_survives_inside_the_ref(self) -> None:
        """의미를 실으면서 출처를 버리지 않는다 — 어느 행인지 추적 가능해야 한다."""
        assert manual_attestation_ref("state:t:1").endswith("state:t:1")

    def test_a_bare_state_ref_is_not_an_attestation(self) -> None:
        """회귀 고정: 생산자가 출처만 싣던 시절 케이스가 '실행 안 됨'으로 표시됐다."""
        assert not is_manual_attestation_ref("state:manual_order_attestations:abc")

    def test_building_twice_does_not_stack_prefixes(self) -> None:
        once = manual_attestation_ref("state:t:1")
        assert manual_attestation_ref(once) == once

    def test_an_empty_pointer_is_rejected(self) -> None:
        with pytest.raises(InvalidValue):
            manual_attestation_ref("   ")

    def test_a_built_ref_drives_the_execution_projection(self) -> None:
        """계약의 끝단 확인 — 이 ref가 실제로 MANUAL_ATTESTED를 켜는가."""
        case = _at(
            CaseLifecycle.EXECUTING,
            evidence_refs=(manual_attestation_ref("state:manual_order_attestations:abc"),),
        )
        projection = project_case_execution(case)
        assert projection.status is ExecutionStatus.MANUAL_ATTESTED
        assert projection.status_basis is StatusBasis.MANUAL_ATTESTATION


class TestAvailableActions:
    def test_detected_case_can_be_acknowledged_assigned_and_stopped(self) -> None:
        actions = available_case_actions(_at(CaseLifecycle.DETECTED))
        assert actions == (ACTION_ACKNOWLEDGE, ACTION_ASSIGN, ACTION_STOP)

    def test_dispatched_case_offers_takeover_instead_of_stop(self) -> None:
        actions = available_case_actions(_at(CaseLifecycle.EXECUTING))
        assert ACTION_TAKEOVER in actions
        assert ACTION_STOP not in actions

    def test_stop_is_withheld_once_a_provider_receipt_exists(self) -> None:
        """이미 나간 일은 되돌릴 수 없으므로 중단을 제안하지 않는다."""
        actions = available_case_actions(
            _at(CaseLifecycle.PLANNED, receipt_refs=("receipt:provider-1",))
        )
        assert ACTION_STOP not in actions

    def test_manual_result_only_for_effectful_capabilities(self) -> None:
        assert ACTION_MANUAL_RESULT in available_case_actions(
            _at(CaseLifecycle.PLANNED, effect_capability=EffectCapability.PROPOSAL_ONLY)
        )
        assert ACTION_MANUAL_RESULT not in available_case_actions(
            _at(CaseLifecycle.PLANNED, effect_capability=EffectCapability.INTERNAL_WRITE)
        )

    def test_needs_takeover_can_be_reassigned_revised_and_resumed(self) -> None:
        actions = available_case_actions(_at(CaseLifecycle.NEEDS_TAKEOVER))
        assert ACTION_ASSIGN in actions
        assert ACTION_REVISE_PLAN in actions
        assert ACTION_RESUME_MONITORING in actions

    def test_resolved_case_can_only_be_reopened(self) -> None:
        assert available_case_actions(_at(CaseLifecycle.RESOLVED)) == (ACTION_REOPEN,)

    def test_cancelled_case_offers_nothing(self) -> None:
        assert available_case_actions(_at(CaseLifecycle.CANCELLED)) == ()


class TestActionsAgreeWithTheStateMachine:
    def test_stop_is_never_offered_where_cancelling_would_be_rejected(self) -> None:
        """안전 방향의 불변식: 제시하는 중단은 **항상** 합법 전이여야 한다.

        (강제는 전이표가, 제시는 이 판정이 한다. 제시가 전이표를 넘어서면
        '눌러도 거부되는 버튼'이 된다. 반대로 덜 제시하는 것은 제품 선택이라 허용한다.)
        """
        from src.domain.entities.manager_case import _ALLOWED_TRANSITIONS

        cancellable = {
            lifecycle
            for lifecycle, targets in _ALLOWED_TRANSITIONS.items()
            if CaseLifecycle.CANCELLED in targets
        }
        assert STOPPABLE_LIFECYCLES <= cancellable

    def test_needs_takeover_is_cancellable_but_stop_is_deliberately_withheld(self) -> None:
        """현행 제품 선택을 명시한다 — 사람 인계가 필요한 케이스는 조용히 취소시키지 않고
        assign/revise-plan/resume-monitoring으로 유도한다. (전이표상 취소는 합법이다.)
        """
        from src.domain.entities.manager_case import _ALLOWED_TRANSITIONS

        assert CaseLifecycle.CANCELLED in _ALLOWED_TRANSITIONS[CaseLifecycle.NEEDS_TAKEOVER]
        assert ACTION_STOP not in available_case_actions(_at(CaseLifecycle.NEEDS_TAKEOVER))

    def test_every_offered_action_is_a_known_command(self) -> None:
        known = {
            ACTION_ACKNOWLEDGE,
            ACTION_ASSIGN,
            ACTION_STOP,
            ACTION_TAKEOVER,
            ACTION_MANUAL_RESULT,
            ACTION_REVISE_PLAN,
            ACTION_RESUME_MONITORING,
            ACTION_REOPEN,
        }
        for lifecycle in CaseLifecycle:
            assert set(available_case_actions(_at(lifecycle))) <= known


@pytest.mark.parametrize(
    ("lifecycle", "kind", "expected"),
    [
        (CaseLifecycle.NEEDS_TAKEOVER, NextActionKind.PROVIDE_FACTS, "waiting_for_facts"),
        (CaseLifecycle.NEEDS_TAKEOVER, NextActionKind.TAKEOVER, "failed_takeover"),
        (CaseLifecycle.FAILED, NextActionKind.PROVIDE_FACTS, "failed_takeover"),
        (CaseLifecycle.CANCELLED, NextActionKind.PROVIDE_FACTS, "cancel_confirmed"),
        (CaseLifecycle.RESOLVED, NextActionKind.PROVIDE_FACTS, "business_completed"),
    ],
)
def test_pending_fact_question_is_distinct_from_failure_without_hiding_terminal_states(
    lifecycle, kind, expected
):
    question = NextUserAction(
        kind=kind,
        label="같은 표시 문구는 판정 근거가 아닙니다",
        choices=(),
        required_role="owner",
        risk_tier=ActionRiskTier.R1,
        approval_contract=ApprovalContract.A0,
        preview_hash=None,
        expires_at=None,
        inaction_behavior="remain_open_for_human_review",
    )
    projection = project_case_execution(_at(lifecycle, next_user_action=question))
    assert projection.status.value == expected
    if expected == "waiting_for_facts":
        assert projection.retry_state is RetryState.NONE
        assert projection.status_basis is StatusBasis.INTERNAL_STATE
