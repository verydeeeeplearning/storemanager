"""Shared typed declaration contents used by distribution and execution receipts."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.domain.entities.operation_session import EvidenceKind
from src.domain.entities.work_plan import Anchor, Recurrence, TriggerKind

_SHA256 = r"^[0-9a-f]{64}$"


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class EvidenceRuleBody(_Model):
    allowed_kinds: tuple[EvidenceKind, ...] = Field(
        alias="allowedKinds", min_length=1, max_length=4
    )
    minimum_count: int = Field(alias="minimumCount", ge=0, le=20)
    acknowledgment_required: bool = Field(default=False, alias="acknowledgmentRequired")


class DeclarationItemView(_Model):
    item_id: str = Field(alias="itemId")
    label: str
    required_role: str = Field(alias="requiredRole")
    due_offset_minutes: int = Field(alias="dueOffsetMinutes")
    severity_on_miss: Literal["info", "warning", "critical"] = Field(alias="severityOnMiss")
    evidence_rule: EvidenceRuleBody = Field(alias="evidenceRule")
    privacy_class: Literal["public", "internal", "personal", "restricted"] = Field(
        alias="privacyClass"
    )
    depends_on: tuple[str, ...] = Field(alias="dependsOn")
    standard_text: str | None = Field(default=None, alias="standardText")
    provisional: bool
    default_source: str | None = Field(default=None, alias="defaultSource")


class DeclarationGateView(_Model):
    gate_id: str = Field(alias="gateId")
    condition: str
    on_violation: Literal["warn", "block"] = Field(alias="onViolation")


class DeclarationSnapshotView(_Model):
    declaration_ref: str = Field(alias="declarationRef")
    content_sha256: str = Field(alias="contentSha256", pattern=_SHA256)
    operation_kind: str = Field(alias="operationKind")
    timezone: str
    calendar_rule: str = Field(alias="calendarRule")
    items: tuple[DeclarationItemView, ...]
    recurrence: Recurrence | None = None
    recurrence_expr: str | None = Field(default=None, alias="recurrenceExpr")
    trigger_kind: TriggerKind = Field(alias="triggerKind")
    anchor: Anchor
    lead_days: tuple[int, ...] = Field(alias="leadDays")
    gates: tuple[DeclarationGateView, ...]
