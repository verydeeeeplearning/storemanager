"""매니저 케이스의 실행 상태 주장과 제시 액션 판정 (진단 #21: api 레이어에서 추출).

두 규칙 모두 제품 정직성에 직결된다:

1. **증거 위계** — 무엇을 근거로 "실행됐다"고 말할 수 있는가. 공급자 영수증 > 사람의
   수기 확인 > outbox 적재 > 내부 상태 순이며, 배달을 **추론하지 않는다**(outbox에
   실렸다는 사실은 "발송 요청됨"이지 "전달됨"이 아니다).
2. **제시 액션** — 이 상태에서 사람이 무엇을 할 수 있는가. 상태머신이 허용하는 전이와
   어긋나면 "눌러도 거부되는 버튼"이 되므로, 판정을 전이표 옆(도메인)에 둔다.
"""

from __future__ import annotations

from src.domain.entities.manager_case import ManagerCase
from src.domain.services.execution_projection import (
    ApprovalProjectionState,
    ExecutionEvidence,
    ExecutionProjection,
    project_execution,
)
from src.domain.value_objects.manager import (
    CancelOutcome,
    CaseLifecycle,
    EffectCapability,
    ExecutionStatus,
    RetryState,
    StatusBasis,
)

ACTION_ACKNOWLEDGE = "acknowledge"
ACTION_ASSIGN = "assign"
ACTION_STOP = "stop"
ACTION_TAKEOVER = "takeover"
ACTION_MANUAL_RESULT = "manual-result"
ACTION_REVISE_PLAN = "revise-plan"
ACTION_RESUME_MONITORING = "resume-monitoring"
ACTION_REOPEN = "reopen"

# 중단(→CANCELLED) 제안이 가능한 상태 — 상태머신의 CANCELLED 도달 가능 집합과 일치해야 한다.
STOPPABLE_LIFECYCLES = frozenset(
    {
        CaseLifecycle.DETECTED,
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.AWAITING_APPROVAL,
    }
)
_ASSIGNABLE = frozenset(
    {CaseLifecycle.DETECTED, CaseLifecycle.ASSESSING, CaseLifecycle.NEEDS_TAKEOVER}
)
_TAKEOVERABLE = frozenset({CaseLifecycle.EXECUTING, CaseLifecycle.MONITORING, CaseLifecycle.FAILED})
_MANUAL_RESULT_LIFECYCLES = frozenset({CaseLifecycle.PLANNED, CaseLifecycle.EXECUTING})
_MANUAL_RESULT_CAPABILITIES = frozenset(
    {EffectCapability.PROPOSAL_ONLY, EffectCapability.EXTERNAL_EFFECT}
)
_REVISABLE = frozenset(
    {CaseLifecycle.ASSESSING, CaseLifecycle.PLANNED, CaseLifecycle.NEEDS_TAKEOVER}
)

_ATTESTATION_PREFIX = "attestation:"


def project_case_execution(case: ManagerCase) -> ExecutionProjection:
    """durable한 케이스/링크 증거만으로 실행 상태를 주장한다 — 배달은 추론하지 않는다."""
    if case.lifecycle is CaseLifecycle.RESOLVED:
        return ExecutionProjection(
            ExecutionStatus.BUSINESS_COMPLETED,
            StatusBasis.COMPLETION_PREDICATE,
        )
    if case.lifecycle is CaseLifecycle.CANCELLED:
        return ExecutionProjection(
            ExecutionStatus.CANCEL_CONFIRMED,
            StatusBasis.INTERNAL_STATE,
            cancel_outcome=CancelOutcome.CONFIRMED,
        )
    if case.lifecycle in {CaseLifecycle.FAILED, CaseLifecycle.NEEDS_TAKEOVER}:
        return ExecutionProjection(
            ExecutionStatus.FAILED_TAKEOVER,
            StatusBasis.INTERNAL_STATE,
            retry_state=RetryState.MANUAL_REQUIRED,
        )
    if case.receipt_refs:
        return ExecutionProjection(
            ExecutionStatus.PROVIDER_ACCEPTED,
            StatusBasis.PROVIDER_RECEIPT,
        )
    if any(ref.startswith(_ATTESTATION_PREFIX) for ref in case.evidence_refs):
        return ExecutionProjection(
            ExecutionStatus.MANUAL_ATTESTED,
            StatusBasis.MANUAL_ATTESTATION,
        )
    if case.outbox_refs:
        return ExecutionProjection(
            ExecutionStatus.DISPATCHED_UNCONFIRMED,
            StatusBasis.OUTBOX,
        )
    if case.lifecycle is CaseLifecycle.AWAITING_APPROVAL:
        return project_execution(
            ExecutionEvidence(approval_state=ApprovalProjectionState.AWAITING_APPROVAL)
        )
    return ExecutionProjection(ExecutionStatus.NOT_EXECUTED, StatusBasis.INTERNAL_STATE)


def available_case_actions(case: ManagerCase) -> tuple[str, ...]:
    """이 케이스에 제시할 사람 액션 — 상태머신이 허용하는 것만 제시한다."""
    actions: list[str] = []
    if case.lifecycle is CaseLifecycle.DETECTED:
        actions.append(ACTION_ACKNOWLEDGE)
    if case.lifecycle in _ASSIGNABLE:
        actions.append(ACTION_ASSIGN)
    # 공급자 영수증이 있으면 이미 나간 일이라 중단을 제안하지 않는다(되돌릴 수 없다).
    if case.lifecycle in STOPPABLE_LIFECYCLES and not case.receipt_refs:
        actions.append(ACTION_STOP)
    elif case.lifecycle in _TAKEOVERABLE:
        actions.append(ACTION_TAKEOVER)
    if case.lifecycle in _MANUAL_RESULT_LIFECYCLES and (
        case.effect_capability in _MANUAL_RESULT_CAPABILITIES
    ):
        actions.append(ACTION_MANUAL_RESULT)
    if case.lifecycle in _REVISABLE:
        actions.append(ACTION_REVISE_PLAN)
    if case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER:
        actions.append(ACTION_RESUME_MONITORING)
    if case.lifecycle is CaseLifecycle.RESOLVED:
        actions.append(ACTION_REOPEN)
    return tuple(actions)
