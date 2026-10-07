"""Pure governance rules for PLAN_66 GOV-01~03.

The domain layer keeps the decision vocabulary small and provider-neutral.  It
does not contain legal wording, retention durations, storage SDKs, or SQL.  A
caller must supply an approved reference/digest and an explicit legal-hold
decision before infrastructure can persist or execute a request.

2026-10-07 PLAN_70: the GOV-01 consent-event fold (`ConsentEvent`, `ConsentProjection`,
`fold_consent_events`, `validate_consent_transition`) was removed because nothing called it.
The current consent decision is computed by the SQL view `current_consent_records` (0125).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from src.domain.errors import IllegalTransition, InvalidValue


class GovernanceConflict(IllegalTransition):
    """A governance request or its source evidence no longer matches."""


ConsentEventType = Literal["granted", "revoked", "objected"]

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


__all__ = [
    "ALLOWED_MANIFEST_KINDS",
    "ALLOWED_PURGE_KINDS",
    "ConsentEventType",
    "PurgeCounts",
    "counts_for_statuses",
    "normalize_kinds",
    "require_transition",
    "validate_digest",
    "validate_reference",
]
