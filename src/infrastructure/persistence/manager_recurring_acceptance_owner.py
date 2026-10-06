"""Actual finite parent acceptance, using the current private review and signed writer."""

from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid5

from src.domain.entities.manager_events import ManagerEvent, ManagerEventType
from src.domain.entities.manager_intent_acceptance import (
    IntentAcceptanceStatus,
    ManagerIntentItemOutcome,
)
from src.domain.entities.manager_next_action import (
    ManagerActionBasis,
    ManagerNextAction,
    NextActionKind,
)
from src.domain.entities.manager_recurring_acceptance import (
    ManagerAcceptedResponsibilitySnapshot,
    ManagerRecurringItemOutcome,
)
from src.domain.entities.manager_recurring_intent import ManagerRecurringIntentPayload
from src.domain.entities.manager_responsibility import ManagerResponsibility, ResponsibilityState
from src.domain.entities.manager_responsibility_decision import (
    ManagerResponsibilityAcceptedDecision,
)
from src.domain.entities.wakeup_commitment import (
    RESPONSIBILITY_ROUND,
    WakeupSubjectKind,
    schedule_wakeup,
)
from src.domain.errors import InvalidValue
from src.infrastructure.persistence.manager_decision_repository import _decode as decode_decision
from src.infrastructure.persistence.manager_decision_repository import _payload as decision_payload
from src.infrastructure.persistence.manager_decision_repository import decision_digest
from src.infrastructure.persistence.manager_intent_repository import (
    decode_intent_payload,
    work_evidence_business_dates,
)
from src.infrastructure.persistence.manager_responsibility_repository import responsibility_digest


def decode_parent_snapshot(raw: dict[str, Any]) -> ManagerAcceptedResponsibilitySnapshot:
    from src.domain.entities.manager_responsibility import ManagerWorkScope

    p = dict(raw)
    p["scope"] = ManagerWorkScope(**p["scope"])
    p["reviewed_payload"] = decode_intent_payload(p["reviewed_payload"])
    for name in ("accepted_at", "expires_at"):
        p[name] = datetime.fromisoformat(p[name])
    # 0173 이전 접수에는 두 키가 없다. 디코더는 그 형태를 그대로 None 으로 읽는다.
    if p.get("round_plan") is not None:
        p["round_plan"] = decode_decision(p["round_plan"])
    if p.get("business_date") is not None:
        p["business_date"] = date.fromisoformat(p["business_date"])
    return ManagerAcceptedResponsibilitySnapshot(**p)


def encode_parent_snapshot(snapshot: ManagerAcceptedResponsibilitySnapshot) -> dict[str, Any]:
    """The signed acceptance payload. The frozen plan is the stored decision row's JSON."""
    from src.infrastructure.persistence.manager_intent_acceptance_repository import _json

    body = _json(snapshot)
    if snapshot.round_plan is not None:
        # 🔒 접수 함수(0173)가 원본 결정 행의 payload 와 jsonb 로 비교한다. 결정 저장소는 비어 있는
        #    선택 키를 빼고 쓰므로, 같은 직렬화를 써야 같은 값이 된다.
        body["round_plan"] = decision_payload(snapshot.round_plan)
    return body


def accept_parent(
    owner: Any,
    cur: Any,
    draft: Any,
    review: Any,
    access: Any,
    actor: Any,
    receipt_id: str,
    initial: ManagerNextAction,
    now: datetime,
) -> ManagerIntentItemOutcome:
    """Called only after all existing source, family, producer and policy fences."""
    payload = draft.payload
    if not isinstance(payload, ManagerRecurringIntentPayload):
        raise InvalidValue("recurring acceptance requires explicit finite reviewed terms")
    expires = now + timedelta(seconds=owner._retention_seconds)
    if expires < payload.schedule.ends_at or now >= payload.schedule.ends_at:
        return ManagerIntentItemOutcome(
            draft.intent_id,
            draft.version,
            IntentAcceptanceStatus.NEEDS_REVIEW,
            "responsibility_retention_window"
            if expires < payload.schedule.ends_at
            else "responsibility_window_ended",
        )
    scope = payload.scope
    snapshot_id = str(
        uuid5(UUID(scope.tenant_id), f"accepted-responsibility:{draft.intent_id}:v{draft.version}")
    )
    parent_id = str(uuid5(UUID(snapshot_id), "responsibility"))
    wakeup_id = str(uuid5(UUID(snapshot_id), "first-wakeup"))
    # Registration must be strictly after creation. A current window becomes due
    # immediately after this transaction; no cadence or future round is invented.
    due = max(payload.schedule.starts_at, now + timedelta(microseconds=1))
    if due >= payload.schedule.ends_at:
        return ManagerIntentItemOutcome(
            draft.intent_id,
            draft.version,
            IntentAcceptanceStatus.NEEDS_REVIEW,
            "responsibility_window_ended",
        )
    ref = f"accepted-responsibility:{snapshot_id}"
    # PLAN68 D1: 회차는 비공개 대화 보존 기간보다 오래 가므로, 원본 plan 결정과 작업 증거가 정한
    # 업무 날짜를 지금 고정한다. 접수 함수(0173)가 두 값을 원본 행으로 다시 확인한다.
    business_date = work_evidence_business_dates(
        cur, scope.tenant_id, {snapshot_id: payload.basis}
    ).get(snapshot_id)
    snapshot = ManagerAcceptedResponsibilitySnapshot(
        snapshot_id,
        scope,
        access.actor_id,
        receipt_id,
        draft.intent_id,
        draft.version,
        draft.item_index,
        draft.source_message_id,
        review.preview_hash,
        initial.decision_id,
        initial.producer_run_id,
        initial.producer_run_version,
        parent_id,
        now,
        expires,
        owner._retention_policy,
        payload,
        round_plan=initial,
        business_date=business_date,
    )
    parent = ManagerResponsibility(
        parent_id,
        scope,
        ref,
        ref + ":success",
        ref + ":observation",
        payload.policy,
        True,
        ResponsibilityState.SCHEDULED
        if now < payload.schedule.starts_at
        else ResponsibilityState.ACTIVE,
        1,
        0,
        payload.schedule.starts_at,
        payload.schedule.ends_at,
        now,
        now,
        ref,
        f"wakeup:{wakeup_id}",
    )
    wakeup = schedule_wakeup(
        current=None,
        tenant_id=scope.tenant_id,
        commitment_id=wakeup_id,
        subject_kind=WakeupSubjectKind.RESPONSIBILITY,
        subject_id=parent_id,
        store_id=scope.store_id,
        purpose=RESPONSIBILITY_ROUND,
        due_at=due,
        recurrence_seconds=payload.schedule.recurrence_seconds,
        source_ref=ref + ":first-round",
        reason_code="reviewed_responsibility",
        created_by=access.actor_id,
        now=now,
    ).commitment
    event = ManagerEvent(
        str(uuid5(UUID(parent_id), "accepted")),
        scope,
        "manager.intents",
        f"{snapshot_id}:responsibility-accepted",
        ManagerEventType.RESPONSIBILITY_ACCEPTED,
        1,
        f"responsibility:{parent_id}",
        1,
        f"intent-command:{receipt_id}",
        f"responsibility:{parent_id}",
        "product_user",
        access.actor_id,
        f"responsibility:{parent_id}:v1",
        responsibility_digest(parent),
        (ref,),
        now,
        now,
        payload.policy.policy_ref,
    )
    stored_event = owner._decisions._events.append_in_transaction(cur, event)
    from src.infrastructure.persistence.manager_intent_acceptance_repository import _json

    owner._decisions._commit(
        cur,
        "accept_responsibility",
        {
            "payload": encode_parent_snapshot(snapshot),
            "responsibility": _json(parent),
            "wakeup": _json(wakeup),
            "event_id": stored_event.event_id,
        },
    )
    values = {name: getattr(initial, name) for name in initial.__dataclass_fields__}
    decision_id = str(uuid5(UUID(snapshot_id), "responsibility-decision"))
    from src.domain.entities.manager_next_action import NextActionSubjectKind

    values.update(
        decision_id=decision_id,
        subject_kind=NextActionSubjectKind.RESPONSIBILITY,
        subject_id=parent_id,
        subject_version=1,
        decision_version=1,
        stop_epoch=0,
        action_kind=NextActionKind.RECHECK,
        created_at=now,
        expected_result_ref=ref + ":round-result",
        reason_code="reviewed_responsibility",
        confidence_basis="reviewed_recurring_plan",
        tool_name=None,
        arguments_ref=None,
        arguments_hash=None,
        missing_inputs=(),
        wait_condition_ref=None,
        next_check_at=due,
        producer_handoff_ref=None,
        supersedes_decision_id=initial.decision_id,
        basis=(
            ManagerActionBasis(f"manager-responsibility:{parent_id}", 1, now, expires),
            ManagerActionBasis(f"manager-accepted-responsibility:{snapshot_id}", 1, now, expires),
        ),
        responsibility_handoff_ref=snapshot_id,
    )
    action = ManagerResponsibilityAcceptedDecision(**values)
    decision_event = ManagerEvent(
        str(uuid5(UUID(decision_id), "append")),
        scope,
        "manager.intents",
        f"{snapshot_id}:responsibility-decision",
        ManagerEventType.DECISION_ACCEPTED,
        1,
        f"decision:{decision_id}",
        1,
        f"intent-command:{receipt_id}",
        f"responsibility:{parent_id}",
        "product_user",
        access.actor_id,
        f"decision:{decision_id}",
        decision_digest(action),
        (ref,),
        now,
        now,
        action.policy.policy_ref,
    )
    owner._decisions.append_in_transaction(cur, action, actor=actor, event=decision_event)
    return ManagerRecurringItemOutcome(
        intent_id=draft.intent_id,
        draft_version=draft.version,
        status=IntentAcceptanceStatus.ACCEPTED,
        reason_code=None,
        snapshot_id=snapshot_id,
        case_id=None,
        decision_id=decision_id,
        accepted_at=now,
        responsibility_id=parent_id,
    )
