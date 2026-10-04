"""Source-bound normalized event envelopes for the manager (PLAN_68 K01)."""

from __future__ import annotations

import json
from dataclasses import dataclass, fields
from datetime import date, datetime
from enum import StrEnum
from hashlib import sha256

from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    _aware,
    _digest,
    _integer,
    _references,
    _text,
    _uuid,
)
from src.domain.errors import CrossTenantAccess, InvalidValue


class ManagerEventType(StrEnum):
    RESPONSIBILITY_ACCEPTED = "responsibility.accepted"
    RESPONSIBILITY_REVISED = "responsibility.revised"
    RESPONSIBILITY_STOP_REQUESTED = "responsibility.stop_requested"
    RESPONSIBILITY_STOPPED = "responsibility.stopped"
    RESPONSIBILITY_RESUMED = "responsibility.resumed"
    WAKEUP_SCHEDULED = "wakeup.scheduled"
    WAKEUP_CLAIMED = "wakeup.claimed"
    WAKEUP_RUN_LINKED = "wakeup.run_linked"
    WAKEUP_ATTENTION_REQUIRED = "wakeup.attention_required"
    SOURCE_FACT_CHANGED = "source.fact_changed"
    SOURCE_REPLY_RECEIVED = "source.reply_received"
    DECISION_ACCEPTED = "decision.accepted"
    DECISION_EXPIRED = "decision.expired"
    DECISION_SUPERSEDED = "decision.superseded"
    EFFECT_OUTCOME_UNKNOWN = "effect.outcome_unknown"
    EFFECT_RECONCILED = "effect.reconciled"
    CASE_REASSESSMENT_REQUESTED = "case.reassessment_requested"
    REPORT_PREPARED = "report.prepared"
    REPORT_PUBLISHED = "report.published"
    REPORT_DELIVERY_CHANGED = "report.delivery_changed"
    IMPROVEMENT_APPLIED = "improvement.applied"
    IMPROVEMENT_REVOKED = "improvement.revoked"
    VOICE_TRANSCRIPT_READY = "voice.transcript_ready"


def manager_source_event_id(
    *,
    scope: ManagerWorkScope,
    source: str,
    business_date: date,
    source_row_ref: str,
    source_version: int | str,
    event_type: ManagerEventType,
    subject_ref: str | None = None,
) -> str:
    """Canonical K07 source identity; publishers never hand-concatenate this key.

    The business date comes from the source row, not the delivery's UTC clock.
    A row ID reused in another store/day/version/kind produces a different key;
    transport retries produce the same key. This grants no source authority.

    `subject_ref` names the one subject a fanned-out event belongs to (PLAN68 K07: one
    event per manager case). It is bound only when given, so earlier keys stay unchanged.
    """
    if not isinstance(scope, ManagerWorkScope):
        raise InvalidValue("source identity requires a ManagerWorkScope")
    if type(business_date) is not date:
        raise InvalidValue("source identity requires an explicit business date")
    _text(source, "source")
    _text(source_row_ref, "source_row_ref")
    if type(source_version) is int:
        _integer(source_version, "source_version")
    elif isinstance(source_version, str):
        _text(source_version, "source_version")
    else:
        raise InvalidValue("source_version must be a positive integer or bounded opaque version")
    if not isinstance(event_type, ManagerEventType):
        raise InvalidValue("source identity requires a ManagerEventType")
    if subject_ref is not None:
        _text(subject_ref, "subject_ref")
    payload = {
        "schema_version": 1,
        "tenant_id": scope.tenant_id,
        "store_id": scope.store_id,
        "source": source,
        "business_date": business_date.isoformat(),
        "source_row_ref": source_row_ref,
        "source_version": str(source_version),
        "event_type": event_type.value,
    }
    if subject_ref is not None:
        payload["subject_ref"] = subject_ref
    digest = sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return f"source-v1:{digest}"


@dataclass(frozen=True, slots=True)
class ManagerEvent:
    """Internal audit envelope. actor_ref is not an observability export field."""

    event_id: str
    scope: ManagerWorkScope
    source: str
    source_event_id: str
    event_type: ManagerEventType
    schema_version: int
    aggregate_ref: str
    aggregate_version: int
    causation_id: str
    correlation_ref: str
    actor_kind: str
    actor_ref: str
    payload_ref: str
    payload_hash: str
    evidence_refs: tuple[str, ...]
    occurred_at: datetime
    observed_at: datetime
    policy_ref: str | None = None

    def __post_init__(self) -> None:
        _uuid(self.event_id, "event_id")
        if not isinstance(self.scope, ManagerWorkScope):
            raise InvalidValue("event needs a ManagerWorkScope")
        if not isinstance(self.event_type, ManagerEventType):
            raise InvalidValue("event_type must use ManagerEventType")
        _integer(self.schema_version, "schema_version")
        _integer(self.aggregate_version, "aggregate_version")
        for label in (
            "source",
            "source_event_id",
            "aggregate_ref",
            "causation_id",
            "correlation_ref",
            "actor_ref",
            "payload_ref",
        ):
            _text(getattr(self, label), label)
        if self.actor_kind not in {"product_user", "platform_service", "agent", "provider"}:
            raise InvalidValue("actor_kind is not a supported event actor")
        _digest(self.payload_hash, "payload_hash")
        _references(self.evidence_refs, "evidence_refs")
        _aware(self.occurred_at, "occurred_at")
        _aware(self.observed_at, "observed_at")
        if self.observed_at < self.occurred_at:
            raise InvalidValue("observed_at cannot precede occurred_at")
        if self.policy_ref is not None:
            _text(self.policy_ref, "policy_ref")

    @property
    def source_key(self) -> tuple[str, str, str]:
        return self.scope.tenant_id, self.source, self.source_event_id


def validate_manager_event_replay(existing: ManagerEvent, received: ManagerEvent) -> None:
    """Allow transport redelivery, reject a different immutable source payload."""
    if existing.scope != received.scope:
        raise CrossTenantAccess("manager event replay scope mismatch")
    # A retry can have a new transport ID and receive time, not different authority.
    for field in fields(ManagerEvent):
        if field.name not in {"event_id", "observed_at"}:
            if getattr(existing, field.name) != getattr(received, field.name):
                raise ManagerContractConflict(f"manager event replay changed {field.name}")
