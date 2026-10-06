"""PLAN68 finite responsibility rounds: which reviewed slot is due and which child it opens.

A round never writes the parent. Its durable key binds the accepted review, the parent's
stop epoch and the slot ordinal (``latest_reviewed_slot``), so a replay of the same claim
converges on the same child and a later stop epoch never reuses an old key. Every round
re-checks the same reviewed scope (fixed scope, user decision 2026-10-07); this module
computes values only and confers no activation, scheduling or effect authority.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid5

from src.domain.entities.manager_case import (
    CaseChange,
    CaseFreshness,
    ManagerCaseKind,
    open_manager_case,
)
from src.domain.entities.manager_recurring_acceptance import (
    ManagerAcceptedResponsibilitySnapshot,
    accepted_responsibility_ref,
)
from src.domain.entities.manager_recurring_intent import latest_reviewed_slot
from src.domain.entities.manager_responsibility import (
    ManagerResponsibility,
    ResponsibilityState,
    _aware,
    _integer,
    _uuid,
)
from src.domain.errors import CrossTenantAccess, InvalidValue
from src.domain.value_objects.manager import (
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    UserAttention,
)

ROUND_SOURCE_TYPE = "manager_responsibility"
_OPEN_STATES = frozenset({ResponsibilityState.ACTIVE, ResponsibilityState.SCHEDULED})


@dataclass(frozen=True, slots=True)
class ResponsibilityRound:
    tenant_id: str
    responsibility_id: str
    snapshot_id: str
    stop_epoch: int
    ordinal: int
    slot_at: datetime
    next_due_at: datetime | None

    def __post_init__(self) -> None:
        # A round may be rebuilt from a stored row, so it checks its own values.
        for label in ("tenant_id", "responsibility_id", "snapshot_id"):
            _uuid(getattr(self, label), label)
        _integer(self.stop_epoch, "round stop epoch", 0)
        _integer(self.ordinal, "round ordinal", 0)
        _aware(self.slot_at, "round slot")
        if self.next_due_at is not None:
            _aware(self.next_due_at, "next round due")
            if self.next_due_at <= self.slot_at:
                raise InvalidValue("the next round must follow its slot")

    @property
    def goal_ref(self) -> str:
        return accepted_responsibility_ref(self.snapshot_id)

    @property
    def key(self) -> str:
        return f"responsibility-round:{self.snapshot_id}:e{self.stop_epoch}:r{self.ordinal}"

    @property
    def round_id(self) -> str:
        return str(uuid5(UUID(self.tenant_id), self.key))

    @property
    def case_id(self) -> str:
        return str(uuid5(UUID(self.round_id), "case"))

    @property
    def next_source_ref(self) -> str | None:
        if self.next_due_at is None:
            return None
        return f"{self.goal_ref}:e{self.stop_epoch}:r{self.ordinal + 1}"

    @property
    def next_commitment_id(self) -> str | None:
        """The parent's next wakeup, fixed by the round so a replay names the same row."""
        if self.next_due_at is None:
            return None
        return str(uuid5(UUID(self.round_id), "next-wakeup"))


def plan_responsibility_round(
    *,
    snapshot: ManagerAcceptedResponsibilitySnapshot,
    responsibility: ManagerResponsibility,
    now: datetime,
) -> ResponsibilityRound | None:
    """The latest due reviewed slot of an open parent, or None when no round may open."""
    if responsibility.scope != snapshot.scope:
        raise CrossTenantAccess("a round requires the parent in the reviewed scope")
    if (
        responsibility.responsibility_id != snapshot.responsibility_id
        or responsibility.acceptance_ref != accepted_responsibility_ref(snapshot.snapshot_id)
    ):
        raise InvalidValue("a round requires the parent accepted with this exact review")
    schedule = snapshot.reviewed_payload.schedule
    slot = latest_reviewed_slot(schedule, now=now)
    if responsibility.state not in _OPEN_STATES or slot is None:
        return None
    ordinal, slot_at = slot
    following = slot_at + timedelta(seconds=schedule.recurrence_seconds)
    return ResponsibilityRound(
        tenant_id=snapshot.scope.tenant_id,
        responsibility_id=snapshot.responsibility_id,
        snapshot_id=snapshot.snapshot_id,
        stop_epoch=responsibility.stop_epoch,
        ordinal=ordinal,
        slot_at=slot_at,
        next_due_at=following if following < schedule.ends_at else None,
    )


def open_round_case(
    responsibility_round: ResponsibilityRound,
    snapshot: ManagerAcceptedResponsibilitySnapshot,
    *,
    opened_at: datetime,
    actor_ref: str,
) -> CaseChange:
    """The child Case of one round: the same reviewed scope, opened but not yet monitored."""
    if (
        responsibility_round.snapshot_id != snapshot.snapshot_id
        or responsibility_round.responsibility_id != snapshot.responsibility_id
        or responsibility_round.tenant_id != snapshot.scope.tenant_id
    ):
        raise InvalidValue("a round child requires the review that opened the round")
    _aware(opened_at, "round child opened_at")
    if opened_at < responsibility_round.slot_at:
        raise InvalidValue("a round child cannot open before its reviewed slot")
    payload = snapshot.reviewed_payload
    goal, key = responsibility_round.goal_ref, responsibility_round.key
    return open_manager_case(
        case_id=responsibility_round.case_id,
        tenant_id=snapshot.scope.tenant_id,
        store_id=snapshot.scope.store_id,
        kind=ManagerCaseKind.TASK,
        feature_id=payload.feature_id,
        primary_capability_id=payload.capability_ref,
        contributing_capability_refs=(),
        source_type=ROUND_SOURCE_TYPE,
        source_ref=key,
        source_fingerprint=sha256(key.encode()).hexdigest(),
        goal_ref=goal,
        title="맡긴 반복 업무",
        severity=CaseSeverity.NORMAL,
        user_attention=UserAttention.NONE,
        next_user_action=None,
        owner_kind=CaseOwnerKind.AGENT,
        owner_ref="manager",
        due_at=None,
        next_check_at=None,
        confidence=1.0,
        confidence_basis="human_reviewed_goal",
        freshness=CaseFreshness(opened_at, goal, snapshot.expires_at),
        delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        data_source_mode=DataSourceMode.USER_INPUT,
        effect_capability=EffectCapability.PROPOSAL_ONLY,
        canonical_refs=(goal,),
        run_refs=(),
        approval_refs=(),
        outbox_refs=(),
        receipt_refs=(),
        evidence_refs=(goal, key),
        opened_at=opened_at,
        event_id=str(uuid5(UUID(responsibility_round.case_id), "opened")),
        idempotency_key=key,
        actor_type="manager_agent",
        actor_ref=actor_ref,
    )
