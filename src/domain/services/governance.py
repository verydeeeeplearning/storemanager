"""Pure governance rules for PLAN_66 GOV-01~03.

The domain layer keeps the decision vocabulary small and provider-neutral.  It
does not contain legal wording, retention durations, storage SDKs, or SQL.  A
caller must supply an approved reference/digest and an explicit legal-hold
decision before infrastructure can persist or execute a request.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Literal

from src.domain.errors import IllegalTransition, InvalidValue


class GovernanceConflict(IllegalTransition):
    """A governance request or its source evidence no longer matches."""


ConsentEventType = Literal["granted", "revoked", "objected"]
ConsentStatus = ConsentEventType
PurgeItemStatus = Literal["pending", "completed", "held", "failed", "skipped"]
PurgeSourceLayer = Literal["original", "derived", "index", "checkpoint", "trace", "backup"]

ALLOWED_MANIFEST_KINDS: frozenset[str] = frozenset(
    {
        "store_profile",
        "staff",
        "attendance",
        "sales",
        "inventory",
        "orders",
        "forecasts",
        "campaigns",
        "reviews",
        "operations",
        "operation_evidence",
        "knowledge_original",
        "knowledge_derived",
        "pos_connection",
        "runtime_runs",
        "runtime_checkpoints",
        "telemetry",
        "redacted_summaries",
    }
)

ALLOWED_PURGE_KINDS: frozenset[str] = frozenset(
    {
        "knowledge_original",
        "knowledge_derived",
        "knowledge_index",
        "runtime_checkpoint",
        "trace",
        "backup",
        "store_profile",
        "staff",
        "attendance",
        "sales",
        "inventory",
        "orders",
        "forecasts",
        "campaigns",
        "reviews",
        "operations",
        "operation_evidence",
        "pos_connection",
        "runtime_run",
        "telemetry",
        "redacted_summary",
    }
)


@dataclass(frozen=True)
class ConsentEvent:
    """One immutable user action, ordered by server-recorded time."""

    event_id: str
    subject_id: str
    purpose: str
    channel: str
    terms_version: str
    event_type: ConsentEventType
    actor_id: str
    occurred_at: datetime


@dataclass(frozen=True)
class ConsentProjection:
    """Current decision derived from the event history."""

    subject_id: str
    purpose: str
    channel: str
    status: ConsentStatus
    terms_version: str
    event_id: str
    recorded_at: datetime


@dataclass(frozen=True)
class PurgeCounts:
    """Reconciliation counts; every item must land in exactly one bucket."""

    completed: int
    held: int
    failed: int
    pending: int
    total: int

    def __post_init__(self) -> None:
        values = (self.completed, self.held, self.failed, self.pending, self.total)
        if any(type(value) is not int or value < 0 for value in values):
            raise InvalidValue("purge reconciliation counts must be non-negative integers")
        if self.completed + self.held + self.failed + self.pending != self.total:
            raise InvalidValue("purge reconciliation buckets must sum to total")

    @property
    def status(self) -> Literal["completed", "partial", "failed"]:
        if self.failed > 0 and self.completed == 0 and self.held == 0:
            return "failed"
        if self.failed > 0 or self.pending > 0 or self.held > 0:
            return "partial"
        return "completed"


def validate_digest(value: str, *, field: str = "digest") -> str:
    """Accept only a lowercase SHA-256 digest supplied by an approver."""

    normalized = value.strip()
    if len(normalized) != 64 or any(char not in "0123456789abcdef" for char in normalized):
        raise InvalidValue(f"{field} must be a lowercase SHA-256 digest")
    return normalized


def validate_reference(value: str, *, field: str) -> str:
    normalized = value.strip()
    if not normalized or len(normalized) > 500:
        raise InvalidValue(f"{field} must be a bounded non-empty reference")
    return normalized


def normalize_kinds(values: Sequence[str], *, allowed: frozenset[str]) -> tuple[str, ...]:
    normalized = tuple(dict.fromkeys(value.strip() for value in values))
    if not normalized or any(not value for value in normalized):
        raise InvalidValue("at least one non-empty resource kind is required")
    unknown = sorted(set(normalized) - allowed)
    if unknown:
        raise InvalidValue(f"unsupported governance resource kind: {unknown[0]}")
    return normalized


def fold_consent_events(events: Iterable[ConsentEvent]) -> ConsentProjection | None:
    """Replay events deterministically without fabricating missing history."""

    ordered = sorted(events, key=lambda event: (event.occurred_at, event.event_id))
    if not ordered:
        return None
    first = ordered[0]
    if any(
        (event.subject_id, event.purpose, event.channel)
        != (first.subject_id, first.purpose, first.channel)
        for event in ordered
    ):
        raise InvalidValue(
            "consent events for a projection must share their subject/purpose/channel"
        )
    latest = ordered[-1]
    return ConsentProjection(
        subject_id=latest.subject_id,
        purpose=latest.purpose,
        channel=latest.channel,
        status=latest.event_type,
        terms_version=latest.terms_version,
        event_id=latest.event_id,
        recorded_at=latest.occurred_at,
    )


def validate_consent_transition(
    previous: ConsentProjection | None, next_status: ConsentStatus
) -> None:
    """Keep a current revoke/object decision effective until a new event arrives."""

    if next_status not in {"granted", "revoked", "objected"}:
        raise InvalidValue("unknown consent event type")
    if previous is not None and previous.status in {"revoked", "objected"}:
        # Re-grant is a deliberate new event and is permitted; callers must not
        # mutate the old projection or silently reactivate it.
        return


def counts_for_statuses(statuses: Iterable[str]) -> PurgeCounts:
    values = tuple(statuses)
    allowed = {"pending", "completed", "held", "failed", "skipped"}
    if any(status not in allowed for status in values):
        raise InvalidValue("unknown purge item status")
    completed = sum(status in {"completed", "skipped"} for status in values)
    held = sum(status == "held" for status in values)
    failed = sum(status == "failed" for status in values)
    pending = sum(status == "pending" for status in values)
    return PurgeCounts(
        completed=completed,
        held=held,
        failed=failed,
        pending=pending,
        total=len(values),
    )


def require_transition(current: str, expected: set[str], target: str) -> None:
    if current not in expected:
        raise IllegalTransition(f"governance transition {current!r} -> {target!r} is not allowed")


def sha256_text(value: str) -> str:
    """Deterministic manifest hash helper; callers hash canonical JSON separately."""

    return sha256(value.encode("utf-8")).hexdigest()


__all__ = [
    "ALLOWED_MANIFEST_KINDS",
    "ALLOWED_PURGE_KINDS",
    "ConsentEvent",
    "ConsentEventType",
    "ConsentProjection",
    "PurgeCounts",
    "PurgeItemStatus",
    "PurgeSourceLayer",
    "counts_for_statuses",
    "fold_consent_events",
    "normalize_kinds",
    "require_transition",
    "sha256_text",
    "validate_consent_transition",
    "validate_digest",
    "validate_reference",
]
