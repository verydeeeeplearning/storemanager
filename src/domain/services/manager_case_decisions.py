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
from src.domain.errors import InvalidValue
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
    NextActionKind,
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

ATTESTATION_REF_PREFIX = "attestation:"


def manual_attestation_ref(state_ref: str) -> str:
    """수기 이행확인서 증거 ref를 만든다 — 생성과 인식이 같은 정본을 쓴다.

    `ManagerCase`에는 수기확인서 전용 필드가 없고 `evidence_refs` 문자열뿐이라
    (`CompletionEvidence.human_attestation_ref`는 RESOLVED 전이 게이트 전용이다),
    도메인이 읽을 수 있는 유일한 자리가 ref 문자열이다. 그래서 **의미**(수기확인서)를
    접두로 싣고 뒤에 **출처**(`state:<table>:<id>`)를 그대로 보존한다.

    이 함수가 있는 이유: 과거 생산자는 출처만 싣고(`state:manual_order_attestations:…`)
    도메인은 의미를 찾아(`attestation:`) 서로 만나지 못했다. 점주가 전화로 발주를 마치고
    확인서를 등록해도 매니저 케이스가 "실행 안 됨"으로 표시됐다(진단 #21 발산 조사).
    """
    if not state_ref.strip():
        raise InvalidValue("attestation ref는 원 행 포인터를 보존해야 함")
    if is_manual_attestation_ref(state_ref):
        return state_ref
    return f"{ATTESTATION_REF_PREFIX}{state_ref}"


def is_manual_attestation_ref(ref: str) -> bool:
    """이 증거 ref가 사람이 남긴 수기 이행확인서인가."""
    return ref.startswith(ATTESTATION_REF_PREFIX)


def project_case_execution(
    case: ManagerCase, *, internal_effect_recorded: bool = False
) -> ExecutionProjection:
    """durable한 케이스/링크 증거만으로 실행 상태를 주장한다 — 배달은 추론하지 않는다."""
    if internal_effect_recorded and case.effect_capability is not EffectCapability.INTERNAL_WRITE:
        raise InvalidValue("internal effect evidence requires an internal-write Case")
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
    if (
        case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
        and case.next_user_action is not None
        and case.next_user_action.kind is NextActionKind.PROVIDE_FEEDBACK
    ):
        return ExecutionProjection(ExecutionStatus.WAITING_FOR_FEEDBACK, StatusBasis.INTERNAL_STATE)
    if (
        case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
        and case.next_user_action is not None
        and case.next_user_action.kind is NextActionKind.PROVIDE_FACTS
    ):
        return ExecutionProjection(ExecutionStatus.WAITING_FOR_FACTS, StatusBasis.INTERNAL_STATE)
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
    if any(is_manual_attestation_ref(ref) for ref in case.evidence_refs):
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
    if internal_effect_recorded:
        return ExecutionProjection(ExecutionStatus.INTERNAL_APPLIED, StatusBasis.INTERNAL_STATE)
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
