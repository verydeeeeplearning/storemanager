"""Human review receipts and operational snapshots are independent of private draft TTL."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from src.domain.entities.manager_intent import ManagerIntentDraft, ManagerIntentPayload
from src.domain.entities.manager_next_action import _authorization_digest
from src.domain.entities.manager_responsibility import (
    ManagerWorkScope,
    _aware,
    _digest,
    _integer,
    _references,
    _text,
    _uuid,
)
from src.domain.errors import InvalidValue


@dataclass(frozen=True, slots=True)
class ManagerIntentReview:
    intent_id: str
    draft_version: int
    expected_version: int
    preview_hash: str
    resolved_target_refs: tuple[str, ...]
    interaction_mode: str | None = None

    def __post_init__(self) -> None:
        _uuid(self.intent_id, "intent_id")
        _integer(self.draft_version, "draft_version")
        _integer(self.expected_version, "expected_version")
        _digest(self.preview_hash, "preview_hash")
        _references(self.resolved_target_refs, "resolved target refs")
        if self.interaction_mode is not None:
            from src.domain.entities.manager_interaction import validate_interaction_mode

            validate_interaction_mode(self.interaction_mode)


@dataclass(frozen=True, slots=True)
class ManagerIntentDismissRequest:
    """Explicit human non-acceptance of one exact private review; it grants nothing."""

    intent_id: str
    draft_version: int
    expected_version: int
    preview_hash: str

    def __post_init__(self) -> None:
        _uuid(self.intent_id, "intent_id")
        _integer(self.draft_version, "draft_version")
        _integer(self.expected_version, "expected_version")
        _digest(self.preview_hash, "preview_hash")


@dataclass(frozen=True, slots=True)
class ManagerIntentDismissal:
    """Private dismissal record; it lives and expires with the draft, not as accepted work."""

    dismissal_id: str
    tenant_id: str
    actor_id: str
    intent_id: str
    draft_version: int
    idempotency_key: str
    request_hash: str
    dismissed_at: datetime

    def __post_init__(self) -> None:
        for field in ("dismissal_id", "tenant_id", "actor_id", "intent_id"):
            _uuid(getattr(self, field), field)
        _integer(self.draft_version, "draft_version")
        _text(self.idempotency_key, "idempotency_key")
        _digest(self.request_hash, "request_hash")
        _aware(self.dismissed_at, "dismissed_at")


class IntentReviewState(StrEnum):
    OPEN = "open"
    DISMISSED = "dismissed"


@dataclass(frozen=True, slots=True)
class ManagerIntentReviewItem:
    draft: ManagerIntentDraft
    state: IntentReviewState
    dismissed_at: datetime | None
    # The business date the owner's proposal declared; None when it declared none.
    business_date: date | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.draft, ManagerIntentDraft) or not isinstance(
            self.state, IntentReviewState
        ):
            raise InvalidValue("review item requires a typed draft and state")
        if (self.state is IntentReviewState.DISMISSED) != (self.dismissed_at is not None):
            raise InvalidValue("dismissed state and dismissal time must agree")
        if self.dismissed_at is not None:
            _aware(self.dismissed_at, "dismissed_at")
        if self.business_date is not None and type(self.business_date) is not date:
            raise InvalidValue("review business date must be a plain date")


class IntentAcceptanceStatus(StrEnum):
    ACCEPTED = "accepted"
    NEEDS_REVIEW = "needs_review"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class ManagerIntentItemOutcome:
    """Immutable acceptance provenance; decision_id is not a live selected-head projection."""

    intent_id: str
    draft_version: int
    status: IntentAcceptanceStatus
    reason_code: str | None
    snapshot_id: str | None = None
    case_id: str | None = None
    decision_id: str | None = None
    accepted_at: datetime | None = None
    producer_run_id: str | None = None
    goal_id: str | None = None

    def __post_init__(self) -> None:
        _uuid(self.intent_id, "intent_id")
        _integer(self.draft_version, "draft_version")
        if not isinstance(self.status, IntentAcceptanceStatus):
            raise InvalidValue("acceptance outcome requires typed status")
        refs = (self.snapshot_id, self.case_id)
        provenance = (self.decision_id, self.producer_run_id, self.goal_id)
        if self.status is IntentAcceptanceStatus.ACCEPTED:
            if (
                any(ref is None for ref in refs)
                or (self.decision_id is None and self.producer_run_id is None)
                or self.accepted_at is None
                or self.reason_code is not None
            ):
                raise InvalidValue("accepted work requires snapshot/case/time and bound provenance")
            for ref in refs:
                assert ref is not None
                _uuid(ref, "accepted work ref")
            for ref in provenance:
                if ref is not None:
                    _uuid(ref, "accepted provenance ref")
            if self.goal_id is not None and self.producer_run_id is None:
                raise InvalidValue("an accepted goal requires its bound producer")
            _aware(self.accepted_at, "accepted_at")
        else:
            if any(ref is not None for ref in (*refs, *provenance)) or self.accepted_at is not None:
                raise InvalidValue("review/unsupported outcome cannot claim accepted work")
            if self.reason_code is None:
                raise InvalidValue("nonaccepted outcome requires a reason")
            _text(self.reason_code, "acceptance reason")


@dataclass(frozen=True, slots=True)
class ManagerIntentCommandReceipt:
    command_receipt_id: str
    tenant_id: str
    actor_id: str
    idempotency_key: str
    request_hash: str
    created_at: datetime
    outcomes: tuple[ManagerIntentItemOutcome, ...]

    def __post_init__(self) -> None:
        for field in ("command_receipt_id", "tenant_id", "actor_id"):
            _uuid(getattr(self, field), field)
        _digest(self.request_hash, "request_hash")
        _text(self.idempotency_key, "idempotency_key")
        _aware(self.created_at, "receipt created_at")
        if not isinstance(self.outcomes, tuple) or not 1 <= len(self.outcomes) <= 20:
            raise InvalidValue("confirm receipt requires bounded independent item outcomes")
        if any(not isinstance(o, ManagerIntentItemOutcome) for o in self.outcomes):
            raise InvalidValue("confirm outcomes must be typed")
        if len({o.intent_id for o in self.outcomes}) != len(self.outcomes):
            raise InvalidValue("confirm intent items must be unique")


@dataclass(frozen=True, slots=True)
class ManagerAcceptedIntentSnapshot:
    snapshot_id: str
    scope: ManagerWorkScope
    accepted_by: str
    command_receipt_id: str
    intent_id: str
    draft_version: int
    item_index: int
    source_message_tombstone_id: str
    review_hash: str
    initial_decision_id: str | None
    producer_run_id: str
    producer_run_version: int
    case_id: str
    accepted_at: datetime
    expires_at: datetime
    retention_policy_ref: str
    reviewed_payload: ManagerIntentPayload

    def __post_init__(self) -> None:
        for field in (
            "snapshot_id",
            "accepted_by",
            "command_receipt_id",
            "intent_id",
            "source_message_tombstone_id",
            "producer_run_id",
            "case_id",
        ):
            _uuid(getattr(self, field), field)
        _integer(self.draft_version, "draft_version")
        _integer(self.item_index, "item_index", 0)
        _integer(self.producer_run_version, "producer_run_version", 0)
        _digest(self.review_hash, "review_hash")
        _text(self.retention_policy_ref, "acceptance retention policy")
        _aware(self.accepted_at, "accepted_at")
        _aware(self.expires_at, "acceptance expires_at")
        if self.expires_at <= self.accepted_at:
            raise InvalidValue("operational acceptance snapshot must have explicit lifetime")
        if not isinstance(self.scope, ManagerWorkScope) or self.scope.store_id is None:
            raise InvalidValue("accepted work needs a resolved store scope")
        if (
            not isinstance(self.reviewed_payload, ManagerIntentPayload)
            or self.reviewed_payload.scope != self.scope
        ):
            raise InvalidValue("accepted operational goal must match reviewed scope")
        self._validate_initial_decision()

    def _validate_initial_decision(self) -> None:
        if self.initial_decision_id is None:
            raise InvalidValue("legacy acceptance requires its initial decision")
        _uuid(self.initial_decision_id, "initial_decision_id")


@dataclass(frozen=True, slots=True, kw_only=True)
class ManagerAgentAcceptedIntentSnapshot(ManagerAcceptedIntentSnapshot):
    """Run-backed acceptance without the superseded manager decision pipeline.

    `acceptance_basis` says what accepted the work. A human review leaves the delegation fields
    empty. A standing delegation names the action and the policy versions it relied on, so work
    accepted by delegation is never read as work a person reviewed (PLAN71 RM-01).
    """

    goal_id: str | None = None
    acceptance_basis: str = "human_review"
    delegation_action: str | None = None
    delegation_policy_refs: tuple[str, ...] | None = None
    delegation_compiled_digest: str | None = None

    def _validate_initial_decision(self) -> None:
        if (
            self.initial_decision_id is not None
            or self.reviewed_payload.policy.policy_ref != "manager-internal-v1"
        ):
            raise InvalidValue("autonomous acceptance requires its internal run-bound policy")
        if self.goal_id is not None:
            _uuid(self.goal_id, "goal_id")
        self._validate_acceptance_basis()

    def _validate_acceptance_basis(self) -> None:
        if self.acceptance_basis == "human_review":
            if (
                self.delegation_action is not None
                or self.delegation_policy_refs is not None
                or self.delegation_compiled_digest is not None
            ):
                raise InvalidValue("a human-reviewed acceptance carries no delegation basis")
            return
        if self.acceptance_basis != "standing_delegation":
            raise InvalidValue("acceptance basis must be human_review or standing_delegation")
        refs = self.delegation_policy_refs
        if refs is not None and isinstance(refs, list):
            refs = tuple(refs)
            object.__setattr__(self, "delegation_policy_refs", refs)
        if (
            self.delegation_action is None
            or not isinstance(refs, tuple)
            or not 1 <= len(refs) <= 4
            or self.delegation_compiled_digest is None
        ):
            raise InvalidValue("a standing-delegation acceptance names its action and policies")
        _text(self.delegation_action, "delegation action")
        _references(refs, "delegation policy refs")
        _authorization_digest(self.delegation_compiled_digest)


@dataclass(frozen=True, slots=True)
class ManagerIntentAcceptedReview:
    """Read-only original acceptance provenance, independent of the selected head."""

    command_receipt_id: str
    outcome: ManagerIntentItemOutcome

    def __post_init__(self) -> None:
        _uuid(self.command_receipt_id, "command_receipt_id")
        if not isinstance(self.outcome, ManagerIntentItemOutcome) or (
            self.outcome.status is not IntentAcceptanceStatus.ACCEPTED
        ):
            raise InvalidValue("restored review requires an actual accepted outcome")
