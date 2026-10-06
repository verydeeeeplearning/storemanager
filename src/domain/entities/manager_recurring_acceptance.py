"""Typed parent acceptance provenance. Persistence owns every referenced authority."""

from dataclasses import dataclass
from datetime import datetime

from src.domain.entities.manager_intent_acceptance import (
    IntentAcceptanceStatus,
    ManagerIntentItemOutcome,
)
from src.domain.entities.manager_recurring_intent import ManagerRecurringIntentPayload
from src.domain.entities.manager_responsibility import (
    ManagerWorkScope,
    _aware,
    _digest,
    _integer,
    _text,
    _uuid,
)
from src.domain.errors import InvalidValue


def accepted_responsibility_ref(snapshot_id: str) -> str:
    """The parent's acceptance_ref and every round child's goal_ref for one review."""
    return f"accepted-responsibility:{snapshot_id}"


@dataclass(frozen=True, slots=True, kw_only=True)
class ManagerRecurringItemOutcome(ManagerIntentItemOutcome):
    """A parent has its own receipt; it never needs an invented umbrella Case."""

    responsibility_id: str

    def __post_init__(self) -> None:
        _uuid(self.intent_id, "intent_id")
        _integer(self.draft_version, "draft version")
        if (
            self.status is not IntentAcceptanceStatus.ACCEPTED
            or self.reason_code is not None
            or self.case_id is not None
            or self.accepted_at is None
        ):
            raise InvalidValue("parent outcome requires actual accepted provenance without a Case")
        for label in ("snapshot_id", "decision_id", "responsibility_id"):
            value = getattr(self, label)
            if value is None:
                raise InvalidValue("accepted parent provenance cannot be missing")
            _uuid(value, label)
        _aware(self.accepted_at, "accepted_at")


@dataclass(frozen=True, slots=True)
class ManagerAcceptedResponsibilitySnapshot:
    """Immutable bounded operational review, independent from the private source TTL."""

    snapshot_id: str
    scope: ManagerWorkScope
    accepted_by: str
    command_receipt_id: str
    intent_id: str
    draft_version: int
    item_index: int
    source_message_tombstone_id: str
    review_hash: str
    initial_decision_id: str
    producer_run_id: str
    producer_run_version: int
    responsibility_id: str
    accepted_at: datetime
    expires_at: datetime
    retention_policy_ref: str
    reviewed_payload: ManagerRecurringIntentPayload

    def __post_init__(self) -> None:
        for label in (
            "snapshot_id",
            "accepted_by",
            "command_receipt_id",
            "intent_id",
            "source_message_tombstone_id",
            "initial_decision_id",
            "producer_run_id",
            "responsibility_id",
        ):
            _uuid(getattr(self, label), label)
        _integer(self.draft_version, "draft version")
        _integer(self.producer_run_version, "producer run version")
        _integer(self.item_index, "item index", 0)
        _digest(self.review_hash, "review hash")
        _text(self.retention_policy_ref, "operational retention policy")
        _aware(self.accepted_at, "accepted_at")
        _aware(self.expires_at, "expires_at")
        if (
            self.item_index >= 20
            or not isinstance(self.scope, ManagerWorkScope)
            or not isinstance(self.reviewed_payload, ManagerRecurringIntentPayload)
            or self.scope != self.reviewed_payload.scope
            or self.scope.store_id is None
            or self.expires_at <= self.accepted_at
            or self.accepted_at >= self.reviewed_payload.schedule.ends_at
            or self.expires_at < self.reviewed_payload.schedule.ends_at
        ):
            raise InvalidValue("parent review requires scoped finite terms covered by retention")
