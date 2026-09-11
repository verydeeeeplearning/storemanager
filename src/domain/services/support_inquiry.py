"""Deterministic internal support inquiry lifecycle (PLAN_66 SUP-01~03).

The support line is a tenant-scoped operational record.  This module owns the
vocabulary and transition rules only; persistence, RBAC and transport remain
in the infrastructure boundary.  In particular, a role or a provider ticket
identifier must never be inferred from untrusted client input.
"""

from __future__ import annotations

from enum import StrEnum

from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied


class InquiryState(StrEnum):
    """Durable states for one support incident."""

    RECEIVED = "received"
    ASSIGNED = "assigned"
    ANSWERED = "answered"
    CUSTOMER_CONFIRMED = "customer_confirmed"
    CLOSED = "closed"
    REOPENED = "reopened"


class InquiryEventKind(StrEnum):
    """Append-only events emitted by a lifecycle command."""

    RECEIVED = "received"
    ASSIGNED = "assigned"
    REPLIED = "replied"
    CUSTOMER_CONFIRMED = "customer_confirmed"
    CLOSED = "closed"
    REOPENED = "reopened"


_ALLOWED_TRANSITIONS: dict[InquiryState, frozenset[InquiryState]] = {
    InquiryState.RECEIVED: frozenset({InquiryState.ASSIGNED}),
    InquiryState.ASSIGNED: frozenset({InquiryState.ANSWERED}),
    InquiryState.ANSWERED: frozenset({InquiryState.CUSTOMER_CONFIRMED}),
    InquiryState.CUSTOMER_CONFIRMED: frozenset({InquiryState.CLOSED}),
    InquiryState.CLOSED: frozenset({InquiryState.REOPENED}),
    InquiryState.REOPENED: frozenset({InquiryState.ASSIGNED}),
}

_ROLE_ALIASES = {
    "manager": "store_manager",
    "store_mgr": "store_manager",
    "hq": "hq_admin",
}

_TARGETS = {
    "staff": "store_manager",
    "store_manager": "hq_admin",
    "owner": "hq_admin",
    "hq_admin": "platform",
}


def canonical_inquiry_role(role: str) -> str:
    """Return the canonical support role name or reject an unknown alias."""

    if not isinstance(role, str) or not role.strip():
        raise InvalidValue("inquiry role is required")
    value = role.strip()
    return _ROLE_ALIASES.get(value, value)


def inquiry_target_for(role: str) -> str:
    """Resolve the recipient on the server from the verified sender role."""

    canonical = canonical_inquiry_role(role)
    try:
        return _TARGETS[canonical]
    except KeyError as exc:
        raise PermissionDenied(f"role={role!r} cannot create inquiries") from exc


def require_inquiry_transition(
    current: str | InquiryState, target: str | InquiryState
) -> InquiryState:
    """Validate one forward lifecycle transition and return its canonical target."""

    try:
        current_state = current if isinstance(current, InquiryState) else InquiryState(current)
        target_state = target if isinstance(target, InquiryState) else InquiryState(target)
    except ValueError as exc:
        raise InvalidValue("unknown inquiry state") from exc
    if target_state not in _ALLOWED_TRANSITIONS[current_state]:
        raise IllegalTransition(
            f"inquiry transition {current_state.value}->{target_state.value} is not allowed"
        )
    return target_state


def require_idempotency_key(value: str | None, *, required: bool = True) -> str:
    """Validate a bounded command key used for durable exactly-once replay."""

    if value is None:
        if required:
            raise InvalidValue("idempotency_key is required")
        return ""
    key = value.strip()
    if not key or len(key) > 200:
        raise InvalidValue("idempotency_key must be 1..200 characters")
    return key


def event_for_transition(target: InquiryState) -> InquiryEventKind:
    """Map a new state to its append-only event kind."""

    return {
        InquiryState.ASSIGNED: InquiryEventKind.ASSIGNED,
        InquiryState.ANSWERED: InquiryEventKind.REPLIED,
        InquiryState.CUSTOMER_CONFIRMED: InquiryEventKind.CUSTOMER_CONFIRMED,
        InquiryState.CLOSED: InquiryEventKind.CLOSED,
        InquiryState.REOPENED: InquiryEventKind.REOPENED,
    }[target]


__all__ = [
    "InquiryEventKind",
    "InquiryState",
    "canonical_inquiry_role",
    "event_for_transition",
    "inquiry_target_for",
    "require_idempotency_key",
    "require_inquiry_transition",
]
