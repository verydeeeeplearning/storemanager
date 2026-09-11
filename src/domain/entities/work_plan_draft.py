"""HQ-01 manual draft/review values and immutable publication seals.

Drafts may be incomplete. Only review materializes the existing WorkPlan DTO.
Publishing does not create CONFIRMED groundings or promote rule maturity.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
from json import dumps
from typing import Any, Literal, cast
from uuid import UUID, uuid5

from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import WorkPlan
from src.domain.errors import InvalidValue

_REVIEW_NAMESPACE = UUID("7c15c5f7-b176-4d72-8314-1a769a5280ec")


class WorkPlanReviewConflict(InvalidValue):
    """HTTP 409: a valid input no longer names the reviewed state."""


def _digest(payload: Mapping[str, Any]) -> str:
    return sha256(
        dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()


def utc_instant(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue("effective_from must include a timezone")
    return value.astimezone(UTC)


def _has_nul(value: Any) -> bool:
    if isinstance(value, str):
        return "\x00" in value
    if isinstance(value, dict):
        return any(_has_nul(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_nul(item) for item in value)
    return False


@dataclass(frozen=True)
class ManualItemDraft:
    item_id: str
    label: str | None = None
    required_role: str | None = None
    due_offset_minutes: int | None = None
    severity_on_miss: str | None = None
    evidence_rule: OperationEvidenceRule | None = None
    privacy_class: str | None = None
    standard_text: str | None = None
    depends_on: tuple[str, ...] = ()

    def missing_fields(self) -> tuple[str, ...]:
        required = (
            "label",
            "required_role",
            "due_offset_minutes",
            "severity_on_miss",
            "evidence_rule",
            "privacy_class",
        )
        return tuple(name for name in required if getattr(self, name) is None)

    def definition(self) -> OperationItemDefinition:
        if self.missing_fields():
            raise InvalidValue(f"incomplete item {self.item_id}: {self.missing_fields()}")
        if self.severity_on_miss not in {"info", "warning", "critical"}:
            raise InvalidValue("invalid severity_on_miss")
        if self.privacy_class not in {"public", "internal", "personal", "restricted"}:
            raise InvalidValue("invalid privacy_class")
        if type(self.due_offset_minutes) is not int:
            raise InvalidValue("due_offset_minutes must be an integer")
        assert self.label is not None and self.required_role is not None
        assert self.evidence_rule is not None
        # Reuse the existing domain validation, including evidence invariants,
        # item text bounds and dependency checks in WorkPlan.
        return OperationItemDefinition(
            item_id=self.item_id,
            label=self.label,
            required_role=self.required_role,
            due_offset_minutes=self.due_offset_minutes,
            severity_on_miss=cast(Literal["info", "warning", "critical"], self.severity_on_miss),
            evidence_rule=OperationEvidenceRule(
                allowed_kinds=tuple(
                    sorted(self.evidence_rule.allowed_kinds, key=lambda kind: kind.value)
                ),
                minimum_count=self.evidence_rule.minimum_count,
                acknowledgment_required=self.evidence_rule.acknowledgment_required,
            ),
            privacy_class=cast(
                Literal["public", "internal", "personal", "restricted"], self.privacy_class
            ),
            depends_on=self.depends_on,
            standard_text=self.standard_text,
        )


@dataclass(frozen=True)
class ManualWorkPlanBody:
    operation_kind: str
    timezone: str | None
    calendar_rule: str | None
    items: tuple[ManualItemDraft, ...]

    def __post_init__(self) -> None:
        if not self.operation_kind.strip() or len(self.operation_kind) > 100:
            raise InvalidValue("operation_kind must be bounded and non-empty")
        if len(self.items) > 100:
            raise InvalidValue("a draft permits at most 100 items")
        ids = tuple(item.item_id for item in self.items)
        if len(set(ids)) != len(ids) or any(not item_id or len(item_id) > 100 for item_id in ids):
            raise InvalidValue("draft item IDs must be unique and bounded")
        payload = self.payload()
        if _has_nul(payload):
            raise InvalidValue("draft text cannot contain a NUL character")
        try:
            # Match jsonb text's UTF-8/spaced representation, rather than the
            # larger ASCII-escaped hash representation, before reaching PostgreSQL.
            stored_size = len(
                dumps(payload, ensure_ascii=False, separators=(", ", ": ")).encode("utf-8")
            )
        except UnicodeEncodeError as exc:
            raise InvalidValue("draft text must be valid Unicode") from exc
        if stored_size > 262144:
            raise InvalidValue("draft body exceeds the 256 KiB storage limit")

    def payload(self) -> dict[str, Any]:
        # StrEnum evidence kinds serialize to their stable string values.
        return asdict(self)

    @property
    def body_digest(self) -> str:
        return _digest(self.payload())

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> ManualWorkPlanBody:
        items = []
        for row in payload["items"]:
            fields = dict(row)
            rule = fields.get("evidence_rule")
            if rule is not None:
                fields["evidence_rule"] = OperationEvidenceRule(
                    allowed_kinds=tuple(EvidenceKind(kind) for kind in rule["allowed_kinds"]),
                    minimum_count=rule["minimum_count"],
                    acknowledgment_required=rule["acknowledgment_required"],
                )
            fields["depends_on"] = tuple(fields.get("depends_on") or ())
            items.append(ManualItemDraft(**fields))
        return cls(
            operation_kind=payload["operation_kind"],
            timezone=payload["timezone"],
            calendar_rule=payload["calendar_rule"],
            items=tuple(items),
        )

    def missing_fields(self) -> tuple[str, ...]:
        missing = []
        if self.timezone is None:
            missing.append("timezone")
        if self.calendar_rule is None:
            missing.append("calendar_rule")
        if not self.items:
            missing.append("items")
        for item in self.items:
            missing.extend(f"items.{item.item_id}.{name}" for name in item.missing_fields())
        return tuple(missing)


@dataclass(frozen=True)
class WorkPlanDraft:
    tenant_id: str
    draft_id: str
    template_id: str
    store_id: str | None
    base_version: int
    revision: int
    body: ManualWorkPlanBody
    created_by: str

    def __post_init__(self) -> None:
        for name in ("tenant_id", "draft_id", "template_id"):
            object.__setattr__(self, name, str(UUID(getattr(self, name))))
        if self.store_id is not None:
            object.__setattr__(self, "store_id", str(UUID(self.store_id)))
        if type(self.base_version) is not int or self.base_version < 0:
            raise InvalidValue("base_version must be a non-negative integer")
        if type(self.revision) is not int or self.revision < 1:
            raise InvalidValue("draft revision must be positive")

    def candidate(
        self, *, effective_from: datetime, item_order: Literal["authored", "item_id"] = "authored"
    ) -> WorkPlan:
        """Preserve draft order; item_id is only for restoring historical review seals."""
        if item_order not in ("authored", "item_id"):
            raise InvalidValue("unknown review item order")
        if self.body.missing_fields():
            raise InvalidValue(f"draft is incomplete: {self.body.missing_fields()}")
        assert self.body.timezone is not None and self.body.calendar_rule is not None
        return WorkPlan(
            tenant_id=self.tenant_id,
            template_id=self.template_id,
            store_id=self.store_id,
            operation_kind=self.body.operation_kind,
            version=self.base_version + 1,
            effective_from=utc_instant(effective_from),
            timezone=self.body.timezone,
            calendar_rule=self.body.calendar_rule,
            # The writer persists declaration_position. UUID/text ordering is
            # unrelated to the sequence the author entered and reviewed.
            items=tuple(
                item.definition()
                for item in (
                    self.body.items
                    if item_order == "authored"
                    else sorted(self.body.items, key=lambda item: item.item_id)
                )
            ),
            created_by=self.created_by,
        )


@dataclass(frozen=True)
class WorkPlanStorePreview:
    store_id: str
    layer: Literal["brand", "store", "none"]
    overridden: bool
    declaration_ref: str | None
    content_sha256: str | None


@dataclass(frozen=True)
class WorkPlanSessionImpact:
    session_id: str
    store_id: str
    session_version: int
    lifecycle: str
    business_date: str
    due_at: str
    declaration_ref: str
    content_sha256: str
    state_digest: str
    replacement_eligible: bool


@dataclass(frozen=True)
class WorkPlanReplacement:
    session_id: str
    due_at: datetime
    assignments: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "session_id", str(UUID(self.session_id)))
        object.__setattr__(self, "due_at", utc_instant(self.due_at))
        object.__setattr__(self, "assignments", tuple(sorted(self.assignments)))

    def payload(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "due_at": self.due_at.isoformat(),
            "assignments": self.assignments,
        }


@dataclass(frozen=True)
class WorkPlanReview:
    draft: WorkPlanDraft
    plan: WorkPlan
    notification_store_ids: tuple[str, ...]
    reviewed_by: str
    store_previews: tuple[WorkPlanStorePreview, ...] = ()
    # First HQ-01 slice preserves in-flight sessions. HQ-03 must supply an
    # explicit impact/replacement contract before switch is accepted.
    in_flight_policy: str = "keep"
    item_order: Literal["authored", "item_id"] = "authored"
    # None identifies pre-impact immutable review envelopes; their digest stays valid.
    session_impacts: tuple[WorkPlanSessionImpact, ...] | None = None
    replacements: tuple[WorkPlanReplacement, ...] = ()
    switch_reason: str | None = None

    def __post_init__(self) -> None:
        if self.in_flight_policy not in {"keep", "switch"}:
            raise InvalidValue("unknown in-flight policy")
        if self.in_flight_policy == "switch":
            eligible = {
                item.session_id for item in self.session_impacts or () if item.replacement_eligible
            }
            chosen = {item.session_id for item in self.replacements}
            if (
                not eligible
                or chosen != eligible
                or len(chosen) != len(self.replacements)
                or not self.switch_reason
                or not self.switch_reason.strip()
                or len(self.switch_reason) > 1000
            ):
                raise InvalidValue("switch requires every eligible session, assignments and reason")
        elif self.replacements or self.switch_reason:
            raise InvalidValue("keep cannot carry replacement commands")
        object.__setattr__(
            self, "replacements", tuple(sorted(self.replacements, key=lambda item: item.session_id))
        )
        targets = tuple(sorted({str(UUID(value)) for value in self.notification_store_ids}))
        if not targets or len(targets) > 1000:
            raise InvalidValue("review requires 1..1000 notification recipients")
        if self.draft.store_id is not None and targets != (self.draft.store_id,):
            raise InvalidValue("store declaration notification recipient must be that store")
        object.__setattr__(self, "notification_store_ids", targets)
        ordered = tuple(sorted(self.store_previews, key=lambda item: item.store_id))
        if len({item.store_id for item in ordered}) != len(ordered):
            raise InvalidValue("store preview identities must be unique")
        object.__setattr__(self, "store_previews", ordered)
        expected = self.draft.candidate(
            effective_from=self.plan.effective_from, item_order=self.item_order
        )
        if expected != self.plan:
            raise InvalidValue("review candidate differs from the saved draft")

    def payload(self) -> dict[str, Any]:
        return {
            # Legacy envelopes omitted this key and hashed item-ID order. Do
            # not rewrite their digest or silently reinterpret an existing review.
            **({"item_order": "authored"} if self.item_order == "authored" else {}),
            "tenant_id": self.draft.tenant_id,
            "draft_id": self.draft.draft_id,
            "draft_revision": self.draft.revision,
            "body_digest": self.draft.body.body_digest,
            "base_version": self.draft.base_version,
            "template_id": self.plan.template_id,
            "template_version": self.plan.version,
            "content_sha256": self.plan.content_sha256,
            # WorkPlan.content_sha256 intentionally excludes effective_from.
            # The review seal must include it to prevent rescheduling a reviewed body.
            "effective_from": utc_instant(self.plan.effective_from).isoformat(),
            "notification_store_ids": self.notification_store_ids,
            "application_scope": "all_tenant_stores" if self.plan.store_id is None else "store",
            "store_id": self.plan.store_id,
            "in_flight_policy": self.in_flight_policy,
            "reviewed_by": self.reviewed_by,
            "store_previews": [asdict(item) for item in self.store_previews],
            **(
                {
                    "session_impacts": [asdict(item) for item in self.session_impacts],
                    "replacements": [item.payload() for item in self.replacements],
                    "switch_reason": self.switch_reason,
                }
                if self.session_impacts is not None
                else {}
            ),
        }

    @property
    def session_impact_digest(self) -> str:
        return _digest({"sessions": [asdict(item) for item in self.session_impacts or ()]})

    @property
    def review_digest(self) -> str:
        return _digest(self.payload())

    @property
    def review_id(self) -> str:
        return str(uuid5(_REVIEW_NAMESPACE, self.review_digest))


def require_current_review(
    *,
    draft: WorkPlanDraft,
    review: WorkPlanReview,
    expected_draft_revision: int,
    expected_review_digest: str,
    expected_base_version: int,
    current_head_version: int,
) -> WorkPlan:
    """Publish CAS after exact prior-publication replay has been checked by the store."""
    if (
        draft != review.draft
        or draft.revision != expected_draft_revision
        or review.review_digest != expected_review_digest
        or draft.base_version != expected_base_version
        or current_head_version != expected_base_version
    ):
        raise WorkPlanReviewConflict("draft, review or published head changed; review again")
    return review.plan
