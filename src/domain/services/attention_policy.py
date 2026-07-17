"""Deterministic ManagerCase attention ranking and reminder suppression."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import CaseSeverity, UserAttention


class ImpactScope(StrEnum):
    PEOPLE = "people"
    MONEY = "money"
    PRIVACY = "privacy"
    SAFETY = "safety"
    OPERATION = "operation"


@dataclass(frozen=True)
class AttentionCandidate:
    case_id: str
    user_attention: UserAttention
    severity: CaseSeverity
    impact_scopes: tuple[ImpactScope, ...]
    blocked_downstream_count: int
    due_at: datetime | None
    next_check_at: datetime | None
    source_stale: bool
    root_cause_ref: str
    required_action_ref: str
    approval_contract: ApprovalContract | None = None
    action_risk_tier: ActionRiskTier | None = None
    action_expires_at: datetime | None = None
    previous_reminder_count: int = 0
    remind_after: datetime | None = None

    def __post_init__(self) -> None:
        if not self.case_id or not self.root_cause_ref or not self.required_action_ref:
            raise InvalidValue("attention identity and grouping refs are required")
        if not self.impact_scopes or len(set(self.impact_scopes)) != len(self.impact_scopes):
            raise InvalidValue("attention impact scopes must be non-empty and unique")
        if self.blocked_downstream_count < 0 or self.previous_reminder_count < 0:
            raise InvalidValue("attention counts cannot be negative")
        for value, label in (
            (self.due_at, "due_at"),
            (self.next_check_at, "next_check_at"),
            (self.action_expires_at, "action_expires_at"),
            (self.remind_after, "remind_after"),
        ):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise InvalidValue(f"{label} must be timezone-aware")


@dataclass(frozen=True)
class AttentionDecision:
    candidate: AttentionCandidate
    effective_attention: UserAttention
    executable_action_allowed: bool
    data_refresh_required: bool
    reminder_suppressed: bool
    rank_key: tuple[object, ...]


_ATTENTION_RANK = {
    UserAttention.IMMEDIATE: 0,
    UserAttention.DECISION: 1,
    UserAttention.DIGEST: 2,
    UserAttention.NONE: 3,
}
_SEVERITY_RANK = {
    CaseSeverity.CRITICAL: 0,
    CaseSeverity.URGENT: 1,
    CaseSeverity.ATTENTION: 2,
    CaseSeverity.INFO: 3,
    CaseSeverity.NORMAL: 4,
}
_IMPACT_RANK = {
    ImpactScope.SAFETY: 0,
    ImpactScope.PRIVACY: 1,
    ImpactScope.PEOPLE: 2,
    ImpactScope.MONEY: 3,
    ImpactScope.OPERATION: 4,
}
_NO_DEADLINE = datetime.max.replace(tzinfo=UTC)


def evaluate_attention(candidate: AttentionCandidate, *, now: datetime) -> AttentionDecision:
    if now.tzinfo is None or now.utcoffset() is None:
        raise InvalidValue("attention policy clock must be timezone-aware")
    action_present = candidate.approval_contract is not None
    protected_action = candidate.approval_contract in {
        ApprovalContract.A1,
        ApprovalContract.A2,
    }
    action_expired = (
        candidate.action_expires_at is not None and candidate.action_expires_at <= now
    )
    refresh_required = protected_action and (candidate.source_stale or action_expired)
    protected_attention = (
        candidate.severity in {CaseSeverity.URGENT, CaseSeverity.CRITICAL}
        or bool(
            {ImpactScope.SAFETY, ImpactScope.PRIVACY}.intersection(candidate.impact_scopes)
        )
        or candidate.action_risk_tier is ActionRiskTier.R4
    )
    effective_attention = candidate.user_attention
    if refresh_required and not protected_attention:
        effective_attention = UserAttention.DIGEST
    reminder_suppressed = (
        candidate.previous_reminder_count > 0
        and candidate.remind_after is not None
        and now < candidate.remind_after
    )
    due = candidate.due_at or candidate.next_check_at or _NO_DEADLINE
    rank_key: tuple[object, ...] = (
        _ATTENTION_RANK[effective_attention],
        _SEVERITY_RANK[candidate.severity],
        0 if action_present else 1,
        min(_IMPACT_RANK[scope] for scope in candidate.impact_scopes),
        -candidate.blocked_downstream_count,
        due,
        0 if candidate.source_stale else 1,
        candidate.case_id,
    )
    return AttentionDecision(
        candidate=candidate,
        effective_attention=effective_attention,
        executable_action_allowed=action_present and not refresh_required,
        data_refresh_required=refresh_required,
        reminder_suppressed=reminder_suppressed,
        rank_key=rank_key,
    )


def rank_attention(
    candidates: tuple[AttentionCandidate, ...], *, now: datetime
) -> tuple[AttentionDecision, ...]:
    """Rank once, suppress cadence duplicates, then group one root/action reminder."""

    ranked = sorted(
        (evaluate_attention(candidate, now=now) for candidate in candidates),
        key=lambda decision: decision.rank_key,
    )
    grouped: list[AttentionDecision] = []
    seen: set[tuple[str, str]] = set()
    for decision in ranked:
        if decision.reminder_suppressed:
            continue
        key = (
            decision.candidate.root_cause_ref,
            decision.candidate.required_action_ref,
        )
        if key in seen:
            continue
        seen.add(key)
        grouped.append(decision)
    return tuple(grouped)


__all__ = [
    "AttentionCandidate",
    "AttentionDecision",
    "ImpactScope",
    "evaluate_attention",
    "rank_attention",
]
