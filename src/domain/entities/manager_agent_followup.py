"""Autonomous followup admission reuses canonical Case lifecycle and completion rules."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal

from src.domain.entities.manager_case import (
    CaseChange,
    CompletionContract,
    CompletionEvidence,
    ManagerCase,
    NextUserAction,
    _event,
    await_manager_case_source_data,
    reschedule_manager_case_recheck,
    transition_manager_case,
)
from src.domain.entities.manager_conversation import _aware, _uuid
from src.domain.entities.manager_intent_acceptance import ManagerAgentAcceptedIntentSnapshot
from src.domain.entities.source_event_receipt import SourceEventReceipt, is_supported_receipt_source
from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP as CASE_AGENT_FOLLOWUP
from src.domain.entities.wakeup_commitment import (
    MAX_WAKEUP_HORIZON,
    MIN_RECURRENCE_SECONDS,
)
from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseOwnerKind,
    EffectCapability,
    NextActionKind,
    UserAttention,
)


@dataclass(frozen=True)
class ManagerAgentCaseToolReceipt:
    receipt_id: str
    run_id: str
    case_id: str
    tool_call_id: str
    action: str
    before_version: int
    after_version: int
    result_ref: str
    terminal: bool
    producer_run_version: int
    producer_lease_owner: str
    created_at: datetime
    expires_at: datetime
    own_run_stop: bool = False
    arguments_sha256: str | None = None
    result_lifecycle: str | None = None


@dataclass(frozen=True, slots=True)
class ManagerAgentCaseNote:
    """Private product output; runtime identities and checkpoints stay server-side."""

    note_id: str
    case_id: str
    store_id: str
    kind: Literal["result", "question"]
    result_ref: str
    body: str
    created_at: datetime
    conflicting_instructions: bool = False

    def __post_init__(self) -> None:
        for name in ("note_id", "case_id", "store_id"):
            _uuid(getattr(self, name), name)
        if type(self.conflicting_instructions) is not bool or (
            self.conflicting_instructions and self.kind != "question"
        ):
            raise InvalidValue("only a private question can flag conflicting instructions")
        if self.kind not in {"result", "question"} or self.result_ref != (
            f"manager-agent-case-{self.kind}:{self.note_id}"
        ):
            raise InvalidValue("private note requires its exact typed result reference")
        if not isinstance(self.body, str) or not 0 < len(self.body.encode()) <= 8000:
            raise InvalidValue("private note body must be retained and bounded")
        _aware(self.created_at, "private note time")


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
    internal_inventory_result_recorded: bool = False,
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
    if (
        case.lifecycle is CaseLifecycle.EXECUTING
        and case.effect_capability is EffectCapability.INTERNAL_WRITE
        and case.feature_id == "F07"
        and case.source_type in {"manager_derived_task", "manager_intent"}
        and internal_inventory_result_recorded is True
    ):
        change = transition_manager_case(
            case=case,
            expected_tenant_id=tenant_id,
            expected_store_id=store_id,
            target=CaseLifecycle.MONITORING,
            event_id=event_id,
            idempotency_key=idempotency_key,
            actor_type="platform_service_account",
            actor_ref="manager",
            occurred_at=now,
            evidence_refs=(evidence_ref,),
        )
        updated = replace(
            change.case,
            next_check_at=due_at,
            run_refs=tuple(dict.fromkeys((*change.case.run_refs, run_ref))),
        )
        return CaseChange(
            updated,
            _event(
                updated,
                event_id=event_id,
                event_type="case.inventory_supply_awaited",
                idempotency_key=idempotency_key,
                actor_type="platform_service_account",
                actor_ref="manager",
                occurred_at=now,
                payload={
                    "from": case.lifecycle.value,
                    "to": updated.lifecycle.value,
                    "next_check_at": due_at.isoformat(),
                },
                evidence_refs=(evidence_ref,),
                source_type="manager_agent",
                source_ref=run_ref,
            ),
        )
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


CONTACT_WAIT_REASON = "contact_approval_wait"
"""연락 준비 도구가 대체 약속에 남기는 사유 코드.

모델이 직접 예약한 확인(`agent_next_check`)과 구분한다."""


def plan_contact_wait_due(
    *, wait_until: datetime, now: datetime, retained_until: datetime
) -> datetime | None:
    """직원 연락의 승인을 기다리는 후속 약속의 시각을 정한다.

    연락 기간이 끝나는 때(`wait_until`)를 원칙으로 한다. 승인 검토도 그때 만료되므로
    그 뒤에 에이전트가 결과를 다시 확인한다. 다음 확인 규칙(300초 이상, 366일 이내)과
    접수 보존 기한 전이라는 조건은 `plan_manager_agent_next_check`, `schedule_check` 와 같다.
    조건을 지킬 수 없으면 None 을 돌려주고, 호출자는 약속을 건드리지 않는다.
    """

    _aware(wait_until, "wait_until")
    _aware(now, "now")
    _aware(retained_until, "retained_until")
    earliest = now + timedelta(seconds=MIN_RECURRENCE_SECONDS)
    latest = min(now + MAX_WAKEUP_HORIZON, retained_until - timedelta(seconds=1))
    if latest < earliest:
        return None
    return min(max(wait_until, earliest), latest)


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


def record_manager_agent_result(
    *,
    case: ManagerCase,
    tenant_id: str,
    store_id: str,
    event_id: str,
    idempotency_key: str,
    actor_ref: str,
    result_ref: str,
    run_ref: str,
    now: datetime,
) -> CaseChange:
    require_manager_case_for_agent(case, tenant_id=tenant_id, store_id=store_id)
    if now.tzinfo is None or now.utcoffset() is None or now < case.updated_at:
        raise InvalidValue("agent result clock must be current and timezone-aware")
    updated = replace(
        case,
        version=case.version + 1,
        updated_at=now,
        run_refs=tuple(dict.fromkeys((*case.run_refs, run_ref))),
        evidence_refs=tuple(dict.fromkeys((*case.evidence_refs, result_ref))),
    )
    return CaseChange(
        updated,
        _event(
            updated,
            event_id=event_id,
            event_type="case.agent_result_recorded",
            idempotency_key=idempotency_key,
            actor_type="platform_service_account",
            actor_ref=actor_ref,
            occurred_at=now,
            payload={"result_ref": result_ref, "version": updated.version},
            evidence_refs=(result_ref,),
            source_type="manager_agent",
            source_ref=run_ref,
        ),
    )


def hold_manager_agent_case(
    *,
    case: ManagerCase,
    tenant_id: str,
    store_id: str,
    event_id: str,
    idempotency_key: str,
    actor_ref: str,
    evidence_ref: str,
    run_ref: str,
    now: datetime,
    question: bool,
    feedback_artifact_ref: str | None = None,
    feedback_interaction_version: int | None = None,
) -> CaseChange:
    require_manager_case_for_agent(case, tenant_id=tenant_id, store_id=store_id)
    feedback = feedback_artifact_ref is not None
    artifact_ref = feedback_artifact_ref or ""
    if feedback != (feedback_interaction_version is not None) or feedback and not question:
        raise InvalidValue("feedback needs a question, artifact and interaction revision")
    if feedback:
        if not isinstance(artifact_ref, str) or not artifact_ref.startswith(
            "manager-agent-case-result:"
        ):
            raise InvalidValue("feedback requires a recorded artifact")
        _uuid(artifact_ref.split(":", 1)[1], "feedback artifact")
        if artifact_ref not in case.evidence_refs:
            raise InvalidValue("feedback artifact is outside this Case")
        if type(feedback_interaction_version) is not int or feedback_interaction_version < 1:
            raise InvalidValue("feedback requires a current interaction revision")
    change = transition_manager_case(
        case=case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        target=CaseLifecycle.NEEDS_TAKEOVER,
        event_id=event_id,
        idempotency_key=idempotency_key,
        actor_type="platform_service_account",
        actor_ref=actor_ref,
        occurred_at=now,
        run_refs=(run_ref,),
        evidence_refs=(evidence_ref,),
    )
    if not question:
        return change
    waiting = replace(
        change.case,
        user_attention=UserAttention.DECISION,
        next_user_action=NextUserAction(
            kind=NextActionKind.PROVIDE_FEEDBACK if feedback else NextActionKind.PROVIDE_FACTS,
            label="산출물 의견 남기기" if feedback else "매니저 질문 확인",
            choices=(),
            required_role="store_mgr",
            risk_tier=ActionRiskTier.R1,
            approval_contract=ApprovalContract.A0,
            preview_hash=None,
            expires_at=None,
            inaction_behavior="wait_for_feedback_or_mode_change"
            if feedback
            else "remain_open_for_human_review",
        ),
    )
    event = change.event
    if feedback:
        event = _event(
            waiting,
            event_id=event_id,
            event_type="case.feedback_requested",
            idempotency_key=idempotency_key,
            actor_type="platform_service_account",
            actor_ref=actor_ref,
            occurred_at=now,
            payload={
                "question_ref": evidence_ref,
                "artifact_ref": feedback_artifact_ref,
                "interaction_version": feedback_interaction_version,
                "version": waiting.version,
            },
            evidence_refs=(
                evidence_ref,
                artifact_ref,
                f"manager-feedback-wait:{waiting.version}",
                f"manager-interaction-version:{feedback_interaction_version}",
            ),
            source_type="manager_agent",
            source_ref=run_ref,
        )
    return CaseChange(waiting, event)


def activate_manager_agent_check(
    *,
    case: ManagerCase,
    tenant_id: str,
    store_id: str,
    due_at: datetime,
    now: datetime,
    accepted_at: datetime,
    evidence_ref: str,
    event_id: str,
    idempotency_key: str,
    immediate_task: bool = False,
) -> CaseChange:
    require_manager_case_for_agent(case, tenant_id=tenant_id, store_id=store_id)
    _aware(now, "accepted check activation time")
    if now < case.updated_at:
        raise IllegalTransition("check activation cannot move the Case audit clock backwards")
    if (
        due_at.tzinfo is None
        or due_at.utcoffset() is None
        or accepted_at.tzinfo is None
        or accepted_at.utcoffset() is None
        or due_at <= accepted_at
    ):
        raise InvalidValue("accepted check must preserve its exact originally future date")
    if case.lifecycle is not CaseLifecycle.DETECTED or case.version != 1:
        raise IllegalTransition("check activation cannot replace later Case instructions")
    if immediate_task and (
        case.feature_id not in {"F05", "F07"}
        or (
            case.feature_id == "F05"
            and case.effect_capability
            not in {EffectCapability.READ_ONLY, EffectCapability.PROPOSAL_ONLY}
        )
        or case.source_type != "manager_intent"
        or due_at != accepted_at + timedelta(microseconds=1)
        or due_at > now
    ):
        raise InvalidValue("supported task starts at its exact accepted server time")
    # The signed date may be overdue after a worker outage. Preserve that date and
    # audit activation at the actual current time; the due worker catches up once.
    if due_at <= now:
        timestamp_key = "start_at" if immediate_task else "reviewed_due_at"
        updated = replace(
            case,
            lifecycle=CaseLifecycle.MONITORING,
            next_check_at=due_at,
            version=case.version + 1,
            updated_at=now,
            evidence_refs=tuple(dict.fromkeys((*case.evidence_refs, evidence_ref))),
        )
        return CaseChange(
            updated,
            _event(
                updated,
                event_id=event_id,
                event_type="case.accepted_task_activated"
                if immediate_task
                else "case.accepted_check_activated",
                idempotency_key=idempotency_key,
                actor_type="platform_service_account",
                actor_ref="manager",
                occurred_at=now,
                payload={
                    timestamp_key: due_at.isoformat(),
                    "catch_up": True,
                },
                evidence_refs=(evidence_ref,),
                source_type="manager_intent",
                source_ref=evidence_ref,
            ),
        )
    return await_manager_case_source_data(
        case=case,
        expected_tenant_id=tenant_id,
        expected_store_id=store_id,
        next_check_at=due_at,
        evidence_ref=evidence_ref,
        event_id=event_id,
        idempotency_key=idempotency_key,
        occurred_at=now,
    )


def prepare_manager_agent_assessment(
    *,
    case: ManagerCase,
    tenant_id: str,
    store_id: str,
    receipt_id: str,
    actor_ref: str,
    now: datetime,
    accepted_assessment_only: bool = False,
    internal_inventory_write_recorded: bool = False,
) -> tuple[CaseChange, ...]:
    """Assessment or a witnessed internal inventory effect may enter result recording."""
    from uuid import UUID, uuid5

    require_manager_case_for_agent(case, tenant_id=tenant_id, store_id=store_id)
    if not (
        case.effect_capability is EffectCapability.READ_ONLY
        or (
            case.effect_capability is EffectCapability.INTERNAL_WRITE
            and case.feature_id == "F07"
            and case.source_type in {"manager_derived_task", "manager_intent"}
            and internal_inventory_write_recorded is True
        )
        or (
            case.effect_capability is EffectCapability.PROPOSAL_ONLY
            and accepted_assessment_only is True
        )
    ):
        return ()
    changes = []
    next_states = {
        CaseLifecycle.DETECTED: CaseLifecycle.ASSESSING,
        CaseLifecycle.ASSESSING: CaseLifecycle.PLANNED,
        CaseLifecycle.PLANNED: CaseLifecycle.EXECUTING,
    }
    while case.lifecycle in next_states:
        target = next_states[case.lifecycle]
        change = transition_manager_case(
            case=case,
            expected_tenant_id=tenant_id,
            expected_store_id=store_id,
            target=target,
            event_id=str(uuid5(UUID(receipt_id), target.value)),
            idempotency_key=f"manager-agent-tool:{receipt_id}:{target.value}",
            actor_type="platform_service_account",
            actor_ref=actor_ref,
            occurred_at=now,
        )
        changes.append(change)
        case = change.case
    return tuple(changes)


def manager_agent_accepted_assessment_only(
    case: ManagerCase, snapshot: ManagerAgentAcceptedIntentSnapshot | None
) -> bool:
    """A current typed native review may grant assessment, without effect authority."""
    if (
        not isinstance(snapshot, ManagerAgentAcceptedIntentSnapshot)
        or snapshot.case_id != case.case_id
        or snapshot.scope.tenant_id != case.tenant_id
        or snapshot.scope.store_id != case.store_id
        or case.source_ref != f"accepted-intent:{snapshot.snapshot_id}"
        or case.feature_id not in {"F03", "F05", "F06", "F07"}
        or snapshot.reviewed_payload.feature_id != case.feature_id
    ):
        return False
    declaration = (snapshot.reviewed_payload.tool_arguments or {}).get("autonomous_declaration")
    if not isinstance(declaration, Mapping) or declaration.get("kind") not in {"task", "check"}:
        return False
    contract = snapshot.reviewed_payload.completion_contract
    return not (
        contract.required_internal_writes
        or contract.required_external_receipts
        or contract.required_approvals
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
