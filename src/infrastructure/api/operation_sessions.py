"""F02 local operation-session API over the existing EXE-01 authority boundary.

Evidence is metadata/ref-only.  Notification rows are immutable R3/A1 previews;
this module has no connector, provider, delivery, or external execution seam.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal, NoReturn
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Request, status
from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.application.use_cases.judge_manual_check import effective_manual_check_status
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.resolve_work_plan import resolve_work_plan
from src.domain.entities.operation_session import (
    EXCEPTION_ITEM_STATUSES,
    EvidenceKind,
    OperationDependenciesUnresolved,
    OperationEvidence,
    OperationEvidenceRule,
    OperationItemDefinition,
    OperationItemResult,
    OperationItemStatus,
    OperationKind,
    OperationSession,
    OperationSessionState,
    OperationTemplate,
)
from src.domain.entities.work_plan import WorkPlan
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.services.manager_case_projection import FeatureCaseProjection
from src.domain.services.operation_session_case_projection import (
    project_operation_session_case,
)
from src.domain.value_objects.manager import (
    CaseLifecycle,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
)
from src.domain.value_objects.manual_check import judge_manual_check
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import TENANT_WIDE_ROLES_DEFAULT, require_store_in_scope
from src.infrastructure.api.declaration_contracts import DeclarationSnapshotView
from src.infrastructure.api.declaration_contracts import EvidenceRuleBody as EvidenceRuleBody
from src.infrastructure.api.manager_contracts import (
    FeatureEnvelopeDTO,
    FreshnessDTO,
    SourceEvidenceDTO,
)
from src.infrastructure.governance.consent import lock_consent_reference
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector
from src.infrastructure.persistence.operation_session_creation import insert_scheduled_session
from src.infrastructure.persistence.operation_session_snapshot import (
    frozen_plan,
    plan_view,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.work_plan_repository import (
    CursorWorkPlanRepository,
)

_log = logging.getLogger("storeos.api.operation_sessions")
#: 🔒 항목 개수는 **SQL 에서 접는다.** 세션마다 엔티티를 세우면 목록 한 번이 N번의
#: 상세 조회가 되고, 목록을 만든 이유가 사라진다.
_SESSION_LIST_SQL = (
    "SELECT session.session_id::text AS session_id, "
    "session.store_id::text AS store_id, session.operation_kind, "
    "session.business_date, session.lifecycle, session.opened_at, "
    "session.due_at, session.closed_at, "
    "count(item.item_id) AS item_total, "
    "count(item.item_id) FILTER (WHERE item.status = ANY(%s)) AS exception_count, "
    "jsonb_object_agg(item.status, item.status_count) "
    "FILTER (WHERE item.status IS NOT NULL) AS status_counts "
    "FROM operation_sessions session LEFT JOIN ("
    "SELECT tenant_id, store_id, session_id, item_id, status, "
    "count(*) OVER (PARTITION BY session_id, status) AS status_count "
    "FROM operation_session_items"
    ") item ON item.tenant_id=session.tenant_id "
    "AND item.store_id=session.store_id AND item.session_id=session.session_id "
    "WHERE session.tenant_id=%s AND session.store_id=%s "
    "AND (%s::date IS NULL OR session.business_date >= %s::date) "
    "AND (%s::date IS NULL OR session.business_date <= %s::date) "
    "GROUP BY session.session_id, session.store_id, session.operation_kind, "
    "session.business_date, session.lifecycle, session.opened_at, "
    "session.due_at, session.closed_at "
    "ORDER BY session.business_date DESC, session.due_at DESC, session.session_id"
)
#: 점검 증빙 보존 기간 — **1년** (태환 결정 2026-08-23).
#:
#: 🔴 그 전에는 정책이 **없었고** 클라이언트가 `retentionUntil` 을 적어 보냈다. 그러면
#:    화면이 개인정보 보존 정책의 출처가 되고, 누구든 10년치 보관을 선언할 수 있다.
#:    근거: 노무·위생 분쟁은 대개 1년 안에 제기된다. 더 길면 사진 저장 비용과 개인정보
#:    보관 기간이 함께 늘고, 더 짧으면 정작 필요한 때 증빙이 없다.
#: ⚠️ **아직 이 값으로 파기하는 코드는 없다** — 지금은 약속이고 집행자가 없다.
#:    그 공백은 `test_operation_evidence_retention_pg` 가 단언으로 등재한다.
OPERATION_EVIDENCE_RETENTION_DAYS = 365
_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "staff", "auditor"})
_MANAGE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_EVIDENCE_ROLES = frozenset({"owner", "hq_admin", "store_manager", "staff"})
_OPAQUE_REF = r"^[A-Za-z][A-Za-z0-9._-]*:[A-Za-z0-9._:/-]+$"

ConnFactory = Callable[[], Connection]
Clock = Callable[[], datetime]


class OperationSessionConflict(RuntimeError):
    """A stable identity, idempotency key, or CAS version changed."""


class OperationGateEvaluationUnavailable(RuntimeError):
    """F02 has no reviewed gate evaluator; unevaluated is never compliant."""


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    return value


class TemplateItemBody(_Model):
    item_id: str = Field(alias="itemId", min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=300)
    required_role: str = Field(alias="requiredRole", min_length=1, max_length=100)
    due_offset_minutes: int = Field(alias="dueOffsetMinutes", ge=-1440, le=1440)
    severity_on_miss: Literal["info", "warning", "critical"] = Field(alias="severityOnMiss")
    evidence_rule: EvidenceRuleBody = Field(alias="evidenceRule")
    privacy_class: Literal["public", "internal", "personal", "restricted"] = Field(
        alias="privacyClass"
    )


class TemplateCreateBody(_Model):
    store_id: UUID = Field(alias="storeId")
    operation_kind: OperationKind = Field(alias="operationKind")
    effective_from: datetime = Field(alias="effectiveFrom")
    timezone: str = Field(min_length=1, max_length=100)
    calendar_rule: str = Field(alias="calendarRule", min_length=1, max_length=1000)
    items: tuple[TemplateItemBody, ...] = Field(min_length=1, max_length=100)

    @field_validator("effective_from")
    @classmethod
    def effective_from_is_aware(cls, value: datetime) -> datetime:
        return _aware(value)


class EvidenceSubmitBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    evidence_ref: str = Field(
        alias="evidenceRef", min_length=3, max_length=500, pattern=_OPAQUE_REF
    )
    kind: EvidenceKind
    observed_at: datetime | None = Field(default=None, alias="observedAt")
    """사진은 서버가 보관한 촬영 시각을 쓴다. 보내더라도 그 값과 같아야 한다."""
    content_sha256: str | None = Field(
        default=None, alias="contentSha256", pattern=r"^[0-9a-f]{64}$"
    )
    """사진은 서버가 보관한 해시를 쓴다. 보내더라도 그 값과 같아야 한다."""
    target_status: Literal["done", "missing", "uncertain", "rejected"] = Field(alias="targetStatus")
    deterministic_check_refs: tuple[str, ...] = Field(
        default=(), alias="deterministicCheckRefs", max_length=50
    )
    purpose: Literal["operation_evidence"] = "operation_evidence"
    consent_ref: str | None = Field(
        default=None,
        alias="consentRef",
        min_length=3,
        max_length=500,
        pattern=_OPAQUE_REF,
    )
    retention_until: datetime | None = Field(default=None, alias="retentionUntil")
    """보존 기한 — **생략하면 서버가 정책으로 채운다.**

    🔒 클라이언트가 준 값은 정책 상한으로 **깎인다**. 더 짧은 값은 그대로 받는다 —
    최소보관 원칙에 맞는 방향이라 막을 이유가 없다.
    """

    @field_validator("observed_at", "retention_until")
    @classmethod
    def times_are_aware(cls, value: datetime | None) -> datetime | None:
        # 🔒 `None` 은 "서버가 정책으로 채운다" 는 뜻이다 — 검사 대상이 아니다.
        return value if value is None else _aware(value)


class OperationAssignableMemberDTO(_Model):
    """F02 candidate only; the shared staff-task roster keeps its separate scope."""

    assignee_id: str
    name: str | None
    role: Literal["owner", "hq_admin", "store_manager", "staff"]
    is_self: bool


class OperationAssignableMembersDTO(_Model):
    items: tuple[OperationAssignableMemberDTO, ...]


class SessionAssignmentBody(_Model):
    item_id: str = Field(alias="itemId", min_length=1, max_length=100)
    assignee_id: str = Field(alias="assigneeId", min_length=1, max_length=200)


class SessionScheduleBody(_Model):
    """점검 세션을 만든다 (PLAN_54 C5 Phase 1).

    🔒 **`businessDate` 와 `templateVersion` 이 멱등 키의 일부다.** 서비스가
    (매장·종류·영업일·템플릿버전)으로 중복을 접으므로, 새로고침이나 중복 클릭이 같은 날
    점검을 둘로 만들지 않는다 — 둘이 되면 어느 쪽에 증빙을 냈는지가 갈린다.
    """

    store_id: UUID = Field(alias="storeId")
    operation_kind: OperationKind = Field(alias="operationKind")
    business_date: date = Field(alias="businessDate")
    template_version: int = Field(alias="templateVersion", ge=1)
    due_at: datetime = Field(alias="dueAt")
    assignments: tuple[SessionAssignmentBody, ...] = Field(min_length=1, max_length=100)

    declaration_ref: str | None = Field(
        default=None,
        alias="declarationRef",
        max_length=100,
        pattern=r"^template:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}@[1-9][0-9]*$",
    )
    expected_content_sha256: str | None = Field(
        default=None,
        alias="expectedContentSha256",
        pattern=r"^[0-9a-f]{64}$",
    )

    @model_validator(mode="after")
    def reference_and_digest_are_paired(self) -> SessionScheduleBody:
        if (self.declaration_ref is None) != (self.expected_content_sha256 is None):
            raise ValueError("declarationRef and expectedContentSha256 must be supplied together")
        if self.declaration_ref is not None:
            identifier, version = self.declaration_ref.removeprefix("template:").split("@")
            self.declaration_ref = f"template:{UUID(identifier)}@{int(version)}"
        return self

    @field_validator("due_at")
    @classmethod
    def due_at_is_aware(cls, value: datetime) -> datetime:
        return _aware(value)


class EvidenceDecisionBody(_Model):
    """점주가 항목에 붙은 사진 하나를 판정한다 (F015/F016).

    🔒 판정은 서버가 발급한다. 클라이언트는 신뢰도나 판정 참조를 만들어 보낼 수 없고,
    사진 필수 항목은 이 판정으로만 완료된다.
    """

    expected_version: int = Field(alias="expectedVersion", ge=1)
    evidence_ref: str = Field(
        alias="evidenceRef", min_length=3, max_length=500, pattern=_OPAQUE_REF
    )
    decision: Literal["pass", "fail"]
    note: str | None = Field(default=None, max_length=500)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=8, max_length=200)


class WaiveBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    reason_ref: str = Field(alias="reasonRef", min_length=3, max_length=500, pattern=_OPAQUE_REF)


class ReassignBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    item_id: str = Field(alias="itemId", min_length=1, max_length=100)
    assignee_id: str = Field(alias="assigneeId", min_length=1, max_length=200)
    reason_ref: str = Field(alias="reasonRef", min_length=3, max_length=500, pattern=_OPAQUE_REF)


class NotificationPreviewBody(_Model):
    expected_version: int = Field(alias="expectedVersion", ge=1)
    item_id: str = Field(alias="itemId", min_length=1, max_length=100)
    internal_task_id: UUID = Field(alias="internalTaskId")
    recipient_ref: str = Field(alias="recipientRef", min_length=1, max_length=200)
    channel: Literal["push", "kakao", "sms", "email"]
    message_ref: str = Field(alias="messageRef", min_length=3, max_length=500, pattern=_OPAQUE_REF)
    deadline: datetime
    idempotency_key: str = Field(alias="idempotencyKey", min_length=8, max_length=200)

    @field_validator("deadline")
    @classmethod
    def deadline_is_aware(cls, value: datetime) -> datetime:
        return _aware(value)


class EvidenceRuleDTO(_Model):
    allowed_kinds: tuple[str, ...] = Field(alias="allowedKinds")
    minimum_count: int = Field(alias="minimumCount")
    acknowledgment_required: bool = Field(alias="acknowledgmentRequired")


class TemplateItemDTO(_Model):
    item_id: str = Field(alias="itemId")
    label: str
    required_role: str = Field(alias="requiredRole")
    due_offset_minutes: int = Field(alias="dueOffsetMinutes")
    severity_on_miss: str = Field(alias="severityOnMiss")
    evidence_rule: EvidenceRuleDTO = Field(alias="evidenceRule")
    privacy_class: str = Field(alias="privacyClass")


class OperationTemplateDTO(_Model):
    template_id: str = Field(alias="templateId")
    store_id: str = Field(alias="storeId")
    operation_kind: str = Field(alias="operationKind")
    version: int
    content_sha256: str = Field(alias="contentSha256")
    effective_from: datetime = Field(alias="effectiveFrom")
    timezone: str
    calendar_rule: str = Field(alias="calendarRule")
    items: tuple[TemplateItemDTO, ...]
    created_by: str = Field(alias="createdBy")
    created_at: datetime = Field(alias="createdAt")
    external_effect_count: Literal[0] = Field(default=0, alias="externalEffectCount")


class TemplateVersionsDTO(_Model):
    store_id: str = Field(alias="storeId")
    operation_kind: str = Field(alias="operationKind")
    versions: tuple[OperationTemplateDTO, ...]


class OperationEvidenceDTO(_Model):
    evidence_ref: str = Field(alias="evidenceRef")
    kind: str
    submitted_by: str = Field(alias="submittedBy")
    observed_at: datetime = Field(alias="observedAt")
    received_at: datetime = Field(alias="receivedAt")
    content_sha256: str = Field(alias="contentSha256")
    purpose: Literal["operation_evidence"]
    consent_ref: str | None = Field(alias="consentRef")
    retention_until: datetime = Field(alias="retentionUntil")
    privacy_class: str = Field(alias="privacyClass")
    assignment_generation: int = Field(alias="assignmentGeneration")
    active_assignment: bool = Field(alias="activeAssignment")


class OperationItemDTO(_Model):
    item_id: str = Field(alias="itemId")
    label: str
    required_role: str | None = Field(default=None, alias="requiredRole")
    due_offset_minutes: int | None = Field(default=None, alias="dueOffsetMinutes")
    severity_on_miss: str | None = Field(default=None, alias="severityOnMiss")
    depends_on: tuple[str, ...] = Field(default=(), alias="dependsOn")
    dependencies_satisfied: bool | None = Field(default=None, alias="dependenciesSatisfied")
    standard_text: str | None = Field(default=None, alias="standardText")
    provisional: bool = False
    default_source: str | None = Field(default=None, alias="defaultSource")
    assignee_id: str = Field(alias="assigneeId")
    assignment_generation: int = Field(alias="assignmentGeneration")
    status: str
    evidence_rule: EvidenceRuleDTO = Field(alias="evidenceRule")
    privacy_class: str = Field(alias="privacyClass")
    evidence: tuple[OperationEvidenceDTO, ...]
    deterministic_check_refs: tuple[str, ...] = Field(alias="deterministicCheckRefs")
    vision_judgment_ref: str | None = Field(alias="visionJudgmentRef")
    vision_confidence: float | None = Field(alias="visionConfidence")
    override_ref: str | None = Field(alias="overrideRef")
    submitted_at: datetime | None = Field(alias="submittedAt")


class OperationAuditDTO(_Model):
    event_id: str = Field(alias="eventId")
    item_id: str = Field(alias="itemId")
    event_type: str = Field(alias="eventType")
    actor_ref: str = Field(alias="actorRef")
    reason_ref: str = Field(alias="reasonRef")
    previous_assignee_id: str = Field(alias="previousAssigneeId")
    new_assignee_id: str | None = Field(alias="newAssigneeId")
    from_session_version: int = Field(alias="fromSessionVersion")
    to_session_version: int = Field(alias="toSessionVersion")
    occurred_at: datetime = Field(alias="occurredAt")


class NotificationPreviewDTO(_Model):
    preview_id: str = Field(alias="previewId")
    session_id: str = Field(alias="sessionId")
    item_id: str = Field(alias="itemId")
    session_version: int = Field(alias="sessionVersion")
    internal_task_ref: str = Field(alias="internalTaskRef")
    recipient_ref: str = Field(alias="recipientRef")
    channel: str
    message_ref: str = Field(alias="messageRef")
    deadline: datetime
    payload_sha256: str = Field(alias="payloadSha256")
    risk_tier: Literal["R3"] = Field(default="R3", alias="riskTier")
    approval_contract: Literal["A1"] = Field(default="A1", alias="approvalContract")
    execution_status: Literal["approval_required"] = Field(
        default="approval_required", alias="executionStatus"
    )
    external_effect_performed: Literal[False] = Field(
        default=False, alias="externalEffectPerformed"
    )


class OperationSessionReplacementDTO(_Model):
    store_id: str = Field(alias="storeId")
    old_session_id: str = Field(alias="oldSessionId")
    new_session_id: str = Field(alias="newSessionId")
    old_declaration_ref: str = Field(alias="oldDeclarationRef")
    new_declaration_ref: str = Field(alias="newDeclarationRef")
    reason: str


class OperationSessionDTO(_Model):
    session_id: str = Field(alias="sessionId")
    store_id: str = Field(alias="storeId")
    operation_kind: str = Field(alias="operationKind")
    business_date: date = Field(alias="businessDate")
    template_id: str = Field(alias="templateId")
    template_version: int = Field(alias="templateVersion")
    template_sha256: str = Field(alias="templateSha256")
    declaration: DeclarationSnapshotView | None = None
    lifecycle: str
    opened_at: datetime | None = Field(alias="openedAt")
    due_at: datetime = Field(alias="dueAt")
    closed_at: datetime | None = Field(alias="closedAt")
    items: tuple[OperationItemDTO, ...]
    audit_timeline: tuple[OperationAuditDTO, ...] = Field(alias="auditTimeline")
    notification_previews: tuple[NotificationPreviewDTO, ...] = Field(alias="notificationPreviews")
    attention_required: bool = Field(alias="attentionRequired")
    briefing_projection: Literal["exception", "normal_summary", "suppressed_in_progress"] = Field(
        alias="briefingProjection"
    )
    version: int
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
    external_effect_count: Literal[0] = Field(default=0, alias="externalEffectCount")
    transitions: tuple[OperationSessionReplacementDTO, ...] = ()


class OperationEffectiveDeclarationDTO(_Model):
    """Current inheritance result for execution selection, separate from notifications.

    `overridden` means an effective store declaration wins over an existing
    effective brand declaration. A store declaration alone is not an override.
    """

    store_id: str = Field(alias="storeId")
    operation_kind: OperationKind = Field(alias="operationKind")
    observed_at: datetime = Field(alias="observedAt")
    layer: Literal["brand", "store", "none"]
    overridden: bool
    declaration: DeclarationSnapshotView | None
    effective_from: datetime | None = Field(alias="effectiveFrom")
    scheduling_availability: Literal[
        "available", "no_effective_declaration", "gate_evaluation_unavailable"
    ] = Field(alias="schedulingAvailability")


class OperationEffectiveDeclarationFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: OperationEffectiveDeclarationDTO  # type: ignore[assignment]


class OperationDeclarationConflictDTO(_Model):
    detail: Literal["operation_session_conflict"]


class OperationTemplateFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: OperationTemplateDTO  # type: ignore[assignment]


class OperationTemplateVersionsFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: TemplateVersionsDTO  # type: ignore[assignment]


class OperationSessionSummaryDTO(_Model):
    """목록 한 줄 (PLAN_54 C5 Phase 2).

    🔒 **항목 배열·감사 타임라인·알림 미리보기를 싣지 않는다.** 상세 DTO 를 그대로 N개
    주면 30일치 화면이 수 MB 다. 대신 **개수**는 준다 — 없으면 화면이 "무엇이 남았나" 를
    알려고 세션마다 상세를 부르고, 무게가 요청 수로 옮겨갈 뿐이다.

    🔒 `attentionRequired`·`briefingProjection` 은 **상세와 같은 규칙**으로 만든다
    (`EXCEPTION_ITEM_STATUSES` 단일 출처). 목록과 상세가 한 사실에 다른 말을 하면 그것은
    오류가 아니라 조용한 불일치다.
    """

    session_id: str = Field(alias="sessionId")
    store_id: str = Field(alias="storeId")
    operation_kind: str = Field(alias="operationKind")
    business_date: date = Field(alias="businessDate")
    lifecycle: str
    opened_at: datetime | None = Field(alias="openedAt")
    due_at: datetime = Field(alias="dueAt")
    closed_at: datetime | None = Field(alias="closedAt")
    #: 0인 상태는 담지 않는다 — "미완료 0건" 은 정보가 아니라 소음이다.
    item_counts: dict[str, int] = Field(alias="itemCounts")
    attention_required: bool = Field(alias="attentionRequired")
    briefing_projection: Literal["exception", "normal_summary", "suppressed_in_progress"] = Field(
        alias="briefingProjection"
    )


class OperationSessionListDTO(_Model):
    sessions: tuple[OperationSessionSummaryDTO, ...]


class OperationSessionListFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: OperationSessionListDTO  # type: ignore[assignment]


class OperationSessionFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: OperationSessionDTO  # type: ignore[assignment]


class OperationNotificationPreviewFeatureEnvelopeDTO(FeatureEnvelopeDTO):
    data: NotificationPreviewDTO  # type: ignore[assignment]


def _rule_dto(item: OperationItemDefinition) -> EvidenceRuleDTO:
    return EvidenceRuleDTO(
        allowedKinds=tuple(kind.value for kind in item.evidence_rule.allowed_kinds),
        minimumCount=item.evidence_rule.minimum_count,
        acknowledgmentRequired=item.evidence_rule.acknowledgment_required,
    )


def _item_dto(item: OperationItemDefinition) -> TemplateItemDTO:
    return TemplateItemDTO(
        itemId=item.item_id,
        label=item.label,
        requiredRole=item.required_role,
        dueOffsetMinutes=item.due_offset_minutes,
        severityOnMiss=item.severity_on_miss,
        evidenceRule=_rule_dto(item),
        privacyClass=item.privacy_class,
    )


def _source(
    source_ref: str,
    *,
    mode: DataSourceMode,
    observed_at: datetime,
    stale_after: datetime,
    now: datetime,
) -> SourceEvidenceDTO:
    return SourceEvidenceDTO(
        source_ref=source_ref,
        source_mode=mode,
        observed_at=observed_at,
        watermark=source_ref,
        freshness=FreshnessDTO(
            source_mode=mode,
            observed_at=observed_at,
            watermark=source_ref,
            stale_after=stale_after,
            is_stale=now > stale_after,
            completeness_ratio=1,
        ),
    )


def _operation_session_case_projection(session: OperationSession) -> FeatureCaseProjection:
    # 운영 세션→케이스 투영 판정은 도메인 정본이 소유한다(진단 #21).
    return project_operation_session_case(session)


class PostgresOperationSessionService:
    """Store-scoped F02 state; the only effects here are local durable writes."""

    def __init__(self, conn_factory: ConnFactory, *, clock: Clock | None = None) -> None:
        self._connect = conn_factory
        self._clock = clock or (lambda: datetime.now(UTC))
        self._case_projector = PostgresFeatureCaseProjector(conn_factory)

    @staticmethod
    def _scope(identity: ProductIdentity) -> GucTenantScope:
        return GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )

    @staticmethod
    def _now(clock: Clock) -> datetime:
        now = clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise InvalidValue("operation-session clock must be timezone-aware")
        return now

    @staticmethod
    def _require_store(
        cur: Any,
        identity: ProductIdentity,
        store_id: str,
        *,
        roles: frozenset[str],
        lock: bool = False,
    ) -> None:
        if identity.role not in roles:
            raise PermissionDenied("operation-session action is outside the role boundary")
        if identity.store_id is not None and identity.store_id != store_id:
            raise PermissionDenied("store is outside the verified identity scope")
        # 이 표면은 owner도 tenant-wide다(기존 의미 보존). lock=True는 store 행을 FOR UPDATE.
        require_store_in_scope(
            cur,
            identity,
            store_id,
            tenant_wide_roles=frozenset({"owner", "hq_admin"}),
            store_lock="update" if lock else "share",
        )

    @staticmethod
    def _definition(row: dict[str, Any]) -> OperationItemDefinition:
        return OperationItemDefinition(
            item_id=row["item_id"],
            label=row["label"],
            required_role=row["required_role"],
            due_offset_minutes=row["due_offset_minutes"],
            severity_on_miss=row["severity_on_miss"],
            evidence_rule=OperationEvidenceRule(
                allowed_kinds=tuple(EvidenceKind(value) for value in row["allowed_evidence_kinds"]),
                minimum_count=row["minimum_evidence_count"],
                acknowledgment_required=row["acknowledgment_required"],
            ),
            privacy_class=row["privacy_class"],
        )

    @classmethod
    def _template_from_rows(
        cls, parent: dict[str, Any], items: list[dict[str, Any]]
    ) -> OperationTemplate:
        return OperationTemplate(
            template_id=str(parent["template_id"]),
            tenant_id=str(parent["tenant_id"]),
            store_id=str(parent["store_id"]),
            operation_kind=OperationKind(parent["operation_kind"]),
            version=parent["version"],
            effective_from=parent["effective_from"],
            timezone=parent["timezone"],
            calendar_rule=parent["calendar_rule"],
            items=tuple(cls._definition(item) for item in items),
            created_by=parent["created_by"],
        )

    @classmethod
    def _load_template(
        cls,
        cur: Any,
        *,
        tenant_id: str,
        store_id: str,
        operation_kind: OperationKind,
        version: int | None = None,
    ) -> tuple[OperationTemplate, dict[str, Any]]:
        cur.execute(
            "SELECT * FROM operation_templates WHERE tenant_id=%s AND store_id=%s "
            "AND operation_kind=%s AND (%s::integer IS NULL OR version=%s) "
            "ORDER BY version DESC LIMIT 1",
            (tenant_id, store_id, operation_kind.value, version, version),
        )
        parent = cur.fetchone()
        if parent is None:
            raise KeyError(f"template:{operation_kind.value}:{version}")
        cur.execute(
            "SELECT * FROM operation_template_items WHERE tenant_id=%s AND store_id=%s "
            "AND template_id=%s AND template_version=%s "
            "ORDER BY declaration_position NULLS LAST,item_id",
            (tenant_id, store_id, parent["template_id"], parent["version"]),
        )
        items = cur.fetchall()
        return cls._template_from_rows(parent, items), parent

    @staticmethod
    def _template_snapshot(template: OperationTemplate | WorkPlan) -> list[dict[str, Any]]:
        return [
            {
                "item_id": item.item_id,
                "label": item.label,
                "required_role": item.required_role,
                "due_offset_minutes": item.due_offset_minutes,
                "severity_on_miss": item.severity_on_miss,
                "allowed_evidence_kinds": [kind.value for kind in item.evidence_rule.allowed_kinds],
                "minimum_evidence_count": item.evidence_rule.minimum_count,
                "acknowledgment_required": item.evidence_rule.acknowledgment_required,
                "privacy_class": item.privacy_class,
            }
            for item in template.items
        ]

    @staticmethod
    def _template_dto(template: OperationTemplate, *, created_at: datetime) -> OperationTemplateDTO:
        return OperationTemplateDTO(
            templateId=template.template_id,
            storeId=template.store_id,
            operationKind=template.operation_kind.value,
            version=template.version,
            contentSha256=template.content_sha256,
            effectiveFrom=template.effective_from,
            timezone=template.timezone,
            calendarRule=template.calendar_rule,
            items=tuple(_item_dto(item) for item in template.items),
            createdBy=template.created_by,
            createdAt=created_at,
        )

    @staticmethod
    def _template_envelope(
        data: OperationTemplateDTO, *, now: datetime
    ) -> OperationTemplateFeatureEnvelopeDTO:
        evidence = _source(
            f"operation_template:{data.template_id}:v{data.version}",
            mode=DataSourceMode.USER_INPUT,
            observed_at=data.created_at,
            stale_after=data.effective_from + timedelta(days=3650),
            now=now,
        )
        return OperationTemplateFeatureEnvelopeDTO(
            data=data,
            primary_capability_id="exe01",
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=(evidence,),
            effect_capability=EffectCapability.INTERNAL_WRITE,
            available_actions=("create_next_version",),
            projection_as_of=now,
        )

    def create_template(
        self, identity: ProductIdentity, body: TemplateCreateBody
    ) -> OperationTemplateFeatureEnvelopeDTO:
        now = self._now(self._clock)
        store_id = str(body.store_id)
        definitions = tuple(
            OperationItemDefinition(
                item_id=item.item_id,
                label=item.label,
                required_role=item.required_role,
                due_offset_minutes=item.due_offset_minutes,
                severity_on_miss=item.severity_on_miss,
                evidence_rule=OperationEvidenceRule(
                    allowed_kinds=item.evidence_rule.allowed_kinds,
                    minimum_count=item.evidence_rule.minimum_count,
                    acknowledgment_required=item.evidence_rule.acknowledgment_required,
                ),
                privacy_class=item.privacy_class,
            )
            for item in body.items
        )
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_MANAGE_ROLES, lock=True)
                cur.execute(
                    "SELECT template_id::text,version FROM operation_templates "
                    "WHERE tenant_id=%s AND store_id=%s AND operation_kind=%s "
                    "ORDER BY version DESC LIMIT 1",
                    (identity.tenant_id, store_id, body.operation_kind.value),
                )
                latest = cur.fetchone()
                template = OperationTemplate(
                    template_id=(str(uuid4()) if latest is None else latest["template_id"]),
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    operation_kind=body.operation_kind,
                    version=(1 if latest is None else int(latest["version"]) + 1),
                    effective_from=body.effective_from,
                    timezone=body.timezone,
                    calendar_rule=body.calendar_rule,
                    items=definitions,
                    created_by=identity.actor_id,
                )
                cur.execute(
                    "INSERT INTO operation_templates(tenant_id,store_id,template_id,version,"
                    "operation_kind,effective_from,timezone,calendar_rule,content_sha256,"
                    "created_by,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        identity.tenant_id,
                        store_id,
                        template.template_id,
                        template.version,
                        template.operation_kind.value,
                        template.effective_from,
                        template.timezone,
                        template.calendar_rule,
                        template.content_sha256,
                        identity.actor_id,
                        now,
                    ),
                )
                for position, item in enumerate(template.items):
                    cur.execute(
                        "INSERT INTO operation_template_items(tenant_id,store_id,template_id,"
                        "template_version,item_id,label,required_role,due_offset_minutes,"
                        "severity_on_miss,allowed_evidence_kinds,minimum_evidence_count,"
                        "acknowledgment_required,privacy_class,declaration_position) VALUES "
                        "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            identity.tenant_id,
                            store_id,
                            template.template_id,
                            template.version,
                            item.item_id,
                            item.label,
                            item.required_role,
                            item.due_offset_minutes,
                            item.severity_on_miss,
                            [kind.value for kind in item.evidence_rule.allowed_kinds],
                            item.evidence_rule.minimum_count,
                            item.evidence_rule.acknowledgment_required,
                            item.privacy_class,
                            position,
                        ),
                    )
        return self._template_envelope(self._template_dto(template, created_at=now), now=now)

    def template_versions(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        operation_kind: OperationKind,
    ) -> OperationTemplateVersionsFeatureEnvelopeDTO:
        now = self._now(self._clock)
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_READ_ROLES)
                if identity.role == "staff":
                    raise PermissionDenied("staff cannot inspect template history")
                cur.execute(
                    "SELECT * FROM operation_templates WHERE tenant_id=%s AND store_id=%s "
                    "AND operation_kind=%s ORDER BY version DESC",
                    (identity.tenant_id, store_id, operation_kind.value),
                )
                parents = cur.fetchall()
                versions: list[OperationTemplateDTO] = []
                for parent in parents:
                    cur.execute(
                        "SELECT * FROM operation_template_items WHERE tenant_id=%s "
                        "AND store_id=%s AND template_id=%s AND template_version=%s "
                        "ORDER BY declaration_position NULLS LAST,item_id",
                        (
                            identity.tenant_id,
                            store_id,
                            parent["template_id"],
                            parent["version"],
                        ),
                    )
                    template = self._template_from_rows(parent, cur.fetchall())
                    versions.append(self._template_dto(template, created_at=parent["created_at"]))
        data = TemplateVersionsDTO(
            storeId=store_id,
            operationKind=operation_kind.value,
            versions=tuple(versions),
        )
        observed = versions[0].created_at if versions else now
        evidence = _source(
            f"operation_templates:{store_id}:{operation_kind.value}",
            mode=DataSourceMode.USER_INPUT,
            observed_at=observed,
            stale_after=observed + timedelta(days=3650),
            now=now,
        )
        return OperationTemplateVersionsFeatureEnvelopeDTO(
            data=data,
            primary_capability_id="exe01",
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=(evidence,),
            effect_capability=EffectCapability.READ_ONLY,
            available_actions=("create_next_version",),
            projection_as_of=now,
        )

    @classmethod
    def _load_session_entity(
        cls,
        cur: Any,
        *,
        tenant_id: str,
        store_id: str,
        session_id: str,
        for_update: bool = False,
    ) -> tuple[
        OperationSession,
        dict[str, Any],
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        cur.execute(
            "SELECT * FROM operation_sessions WHERE tenant_id=%s AND store_id=%s "
            "AND session_id=%s" + (" FOR UPDATE" if for_update else ""),
            (tenant_id, store_id, session_id),
        )
        parent = cur.fetchone()
        if parent is None:
            raise KeyError(session_id)
        cur.execute(
            "SELECT *,app.f02_operation_dependencies_satisfied(tenant_id,store_id,"
            "session_id,item_id) AS dependencies_satisfied "
            "FROM operation_session_items WHERE tenant_id=%s AND store_id=%s "
            "AND session_id=%s ORDER BY item_id",
            (tenant_id, store_id, session_id),
        )
        items = cur.fetchall()
        if not items:
            raise OperationSessionConflict("session has no visible frozen items")
        cur.execute(
            "SELECT * FROM operation_item_evidence WHERE tenant_id=%s AND store_id=%s "
            "AND session_id=%s ORDER BY received_at,evidence_id",
            (tenant_id, store_id, session_id),
        )
        evidence_rows = cur.fetchall()
        evidence_by_item: dict[tuple[str, int], list[OperationEvidence]] = {}
        for row in evidence_rows:
            evidence_by_item.setdefault((row["item_id"], row["assignment_generation"]), []).append(
                OperationEvidence(
                    evidence_ref=row["evidence_ref"],
                    kind=EvidenceKind(row["kind"]),
                    submitted_by=row["submitted_by"],
                    observed_at=row["observed_at"],
                    received_at=row["received_at"],
                    content_sha256=row["content_sha256"],
                )
            )
        pinned = frozen_plan(parent)
        visible_item_ids = {row["item_id"] for row in items}
        if pinned is None:
            definitions = tuple(cls._definition(item) for item in items)
        else:
            # Existing staff RLS returns only this actor's assigned result rows.
            # Preserve that projection while retaining the complete immutable
            # declaration as instruction metadata, without another actor's results.
            definitions = tuple(item for item in pinned.items if item.item_id in visible_item_ids)
            if {item.item_id for item in definitions} != visible_item_ids:
                raise OperationSessionConflict("session item is outside the immutable declaration")
        results = tuple(
            OperationItemResult(
                item_id=item["item_id"],
                assignee_id=item["assignee_id"],
                status=OperationItemStatus(item["status"]),
                evidence=tuple(
                    evidence_by_item.get((item["item_id"], item["assignment_generation"]), [])
                ),
                deterministic_check_refs=tuple(item["deterministic_check_refs"]),
                vision_judgment_ref=item["vision_judgment_ref"],
                vision_confidence=item["vision_confidence"],
                override_ref=item["override_ref"],
                submitted_at=item["submitted_at"],
            )
            for item in items
        )
        entity = OperationSession(
            session_id=str(parent["session_id"]),
            tenant_id=str(parent["tenant_id"]),
            store_id=str(parent["store_id"]),
            operation_kind=OperationKind(parent["operation_kind"]),
            business_date=parent["business_date"],
            template_id=str(parent["template_id"]),
            template_version=parent["template_version"],
            template_sha256=parent["template_sha256"],
            template_items=definitions,
            lifecycle=OperationSessionState(parent["lifecycle"]),
            opened_at=parent["opened_at"],
            due_at=parent["due_at"],
            closed_at=parent["closed_at"],
            item_results=results,
            version=parent["version"],
            created_at=parent["created_at"],
            updated_at=parent["updated_at"],
            predecessor_session_id=str(parent["predecessor_session_id"])
            if parent.get("predecessor_session_id")
            else None,
        )
        return entity, parent, items, evidence_rows

    @staticmethod
    def _update_item(
        cur: Any,
        *,
        desired: OperationItemResult,
        current_row: dict[str, Any],
        assignment_generation: int,
    ) -> None:
        cur.execute(
            "UPDATE operation_session_items SET assignee_id=%s,assignment_generation=%s,"
            "status=%s,deterministic_check_refs=%s,vision_judgment_ref=%s,"
            "vision_confidence=%s,override_ref=%s,submitted_at=%s WHERE tenant_id=%s "
            "AND store_id=%s AND session_id=%s AND item_id=%s",
            (
                desired.assignee_id,
                assignment_generation,
                desired.status.value,
                list(desired.deterministic_check_refs),
                desired.vision_judgment_ref,
                desired.vision_confidence,
                desired.override_ref,
                desired.submitted_at,
                current_row["tenant_id"],
                current_row["store_id"],
                current_row["session_id"],
                current_row["item_id"],
            ),
        )
        if cur.rowcount != 1:
            raise OperationSessionConflict("operation item CAS target disappeared")

    @staticmethod
    def _update_session(cur: Any, desired: OperationSession, expected_version: int) -> None:
        cur.execute(
            "UPDATE operation_sessions SET lifecycle=%s,opened_at=%s,closed_at=%s,"
            "version=%s,updated_at=%s WHERE tenant_id=%s AND store_id=%s AND session_id=%s "
            "AND version=%s",
            (
                desired.lifecycle.value,
                desired.opened_at,
                desired.closed_at,
                desired.version,
                desired.updated_at,
                desired.tenant_id,
                desired.store_id,
                desired.session_id,
                expected_version,
            ),
        )
        if cur.rowcount != 1:
            raise OperationSessionConflict("operation session version conflict")

    @staticmethod
    def _preview_dto(row: dict[str, Any]) -> NotificationPreviewDTO:
        return NotificationPreviewDTO(
            previewId=str(row["preview_id"]),
            sessionId=str(row["session_id"]),
            itemId=row["item_id"],
            sessionVersion=row["session_version"],
            internalTaskRef=f"state:staff_tasks:{row['internal_task_id']}",
            recipientRef=row["recipient_ref"],
            channel=row["channel"],
            messageRef=row["message_ref"],
            deadline=row["deadline"],
            payloadSha256=row["payload_sha256"],
        )

    @classmethod
    def _session_dto(
        cls,
        cur: Any,
        entity: OperationSession,
        item_rows: list[dict[str, Any]],
        evidence_rows: list[dict[str, Any]],
    ) -> OperationSessionDTO:
        evidence_by_item: dict[str, list[OperationEvidenceDTO]] = {}
        generations = {row["item_id"]: row["assignment_generation"] for row in item_rows}
        for row in evidence_rows:
            evidence_by_item.setdefault(row["item_id"], []).append(
                OperationEvidenceDTO(
                    evidenceRef=row["evidence_ref"],
                    kind=row["kind"],
                    submittedBy=row["submitted_by"],
                    observedAt=row["observed_at"],
                    receivedAt=row["received_at"],
                    contentSha256=row["content_sha256"],
                    purpose=row["purpose"],
                    consentRef=row["consent_ref"],
                    retentionUntil=row["retention_until"],
                    privacyClass=row["privacy_class"],
                    assignmentGeneration=row["assignment_generation"],
                    activeAssignment=(row["assignment_generation"] == generations[row["item_id"]]),
                )
            )
        definitions = {item.item_id: item for item in entity.template_items}
        rows = {row["item_id"]: row for row in item_rows}
        item_dtos = tuple(
            OperationItemDTO(
                itemId=result.item_id,
                label=definitions[result.item_id].label,
                requiredRole=definitions[result.item_id].required_role,
                dueOffsetMinutes=definitions[result.item_id].due_offset_minutes,
                severityOnMiss=definitions[result.item_id].severity_on_miss,
                dependsOn=definitions[result.item_id].depends_on,
                dependenciesSatisfied=rows[result.item_id]["dependencies_satisfied"],
                standardText=definitions[result.item_id].standard_text,
                provisional=definitions[result.item_id].provisional,
                defaultSource=definitions[result.item_id].default_source,
                assigneeId=result.assignee_id,
                assignmentGeneration=rows[result.item_id]["assignment_generation"],
                status=result.status.value,
                evidence=tuple(evidence_by_item.get(result.item_id, [])),
                evidenceRule=_rule_dto(definitions[result.item_id]),
                privacyClass=definitions[result.item_id].privacy_class,
                deterministicCheckRefs=result.deterministic_check_refs,
                visionJudgmentRef=result.vision_judgment_ref,
                visionConfidence=result.vision_confidence,
                overrideRef=result.override_ref,
                submittedAt=result.submitted_at,
            )
            for result in entity.item_results
        )
        cur.execute(
            "SELECT * FROM operation_session_audit_events WHERE tenant_id=%s AND store_id=%s "
            "AND session_id=%s ORDER BY occurred_at,from_session_version,event_id",
            (entity.tenant_id, entity.store_id, entity.session_id),
        )
        audit = tuple(
            OperationAuditDTO(
                eventId=str(row["event_id"]),
                itemId=row["item_id"],
                eventType=row["event_type"],
                actorRef=row["actor_ref"],
                reasonRef=row["reason_ref"],
                previousAssigneeId=row["previous_assignee_id"],
                newAssigneeId=row["new_assignee_id"],
                fromSessionVersion=row["from_session_version"],
                toSessionVersion=row["to_session_version"],
                occurredAt=row["occurred_at"],
            )
            for row in cur.fetchall()
        )
        cur.execute(
            "SELECT * FROM operation_notification_previews WHERE tenant_id=%s AND store_id=%s "
            "AND session_id=%s ORDER BY created_at,preview_id",
            (entity.tenant_id, entity.store_id, entity.session_id),
        )
        previews = tuple(cls._preview_dto(row) for row in cur.fetchall())
        attention = entity.lifecycle is OperationSessionState.EXCEPTION and bool(
            entity.exception_item_ids
        )
        projection: Literal["exception", "normal_summary", "suppressed_in_progress"] = (
            "exception"
            if attention
            else "normal_summary"
            if entity.lifecycle is OperationSessionState.CLOSED
            else "suppressed_in_progress"
        )
        cur.execute(
            "SELECT * FROM operation_sessions WHERE tenant_id=%s AND store_id=%s AND session_id=%s",
            (entity.tenant_id, entity.store_id, entity.session_id),
        )
        parent = cur.fetchone()
        pinned = frozen_plan(parent) if parent is not None else None
        cur.execute(
            "SELECT store_id::text,old_session_id::text,new_session_id::text,"
            "old_declaration_ref,new_declaration_ref,reason FROM operation_session_replacements r "
            "WHERE tenant_id=%s AND store_id=%s AND (old_session_id=%s OR new_session_id=%s) "
            "AND (app.current_actor_role()<>'staff' OR ("
            "EXISTS (SELECT 1 FROM operation_session_items i WHERE i.tenant_id=r.tenant_id "
            "AND i.store_id=r.store_id AND i.session_id=r.old_session_id "
            "AND i.assignee_id=app.current_actor_id()) AND "
            "EXISTS (SELECT 1 FROM operation_session_items i WHERE i.tenant_id=r.tenant_id "
            "AND i.store_id=r.store_id AND i.session_id=r.new_session_id "
            "AND i.assignee_id=app.current_actor_id()))) "
            "ORDER BY created_at,old_session_id",
            (entity.tenant_id, entity.store_id, entity.session_id, entity.session_id),
        )
        transitions = tuple(
            OperationSessionReplacementDTO.model_validate(row) for row in cur.fetchall()
        )
        return OperationSessionDTO(
            transitions=transitions,
            declaration=DeclarationSnapshotView.model_validate(plan_view(pinned))
            if pinned is not None
            else None,
            sessionId=entity.session_id,
            storeId=entity.store_id,
            operationKind=entity.operation_kind.value,
            businessDate=entity.business_date,
            templateId=entity.template_id,
            templateVersion=entity.template_version,
            templateSha256=entity.template_sha256,
            lifecycle=entity.lifecycle.value,
            openedAt=entity.opened_at,
            dueAt=entity.due_at,
            closedAt=entity.closed_at,
            items=item_dtos,
            auditTimeline=audit,
            notificationPreviews=previews,
            attentionRequired=attention,
            briefingProjection=projection,
            version=entity.version,
            createdAt=entity.created_at,
            updatedAt=entity.updated_at,
        )

    @classmethod
    def _session_envelope(
        cls,
        cur: Any,
        entity: OperationSession,
        item_rows: list[dict[str, Any]],
        evidence_rows: list[dict[str, Any]],
        *,
        now: datetime,
    ) -> OperationSessionFeatureEnvelopeDTO:
        data = cls._session_dto(cur, entity, item_rows, evidence_rows)
        sources = [
            _source(
                f"operation_session:{entity.session_id}:v{entity.version}",
                mode=DataSourceMode.USER_INPUT,
                observed_at=entity.updated_at,
                stale_after=max(entity.updated_at, entity.due_at) + timedelta(days=1),
                now=now,
            )
        ]
        if evidence_rows:
            observed_at = max(row["received_at"] for row in evidence_rows)
            sources.append(
                _source(
                    f"operation_evidence:{entity.session_id}",
                    mode=DataSourceMode.MANUAL_ATTESTATION,
                    observed_at=observed_at,
                    stale_after=max(row["retention_until"] for row in evidence_rows),
                    now=now,
                )
            )
        mode = DataSourceMode.MIXED if len(sources) > 1 else DataSourceMode.USER_INPUT
        return OperationSessionFeatureEnvelopeDTO(
            data=data,
            primary_capability_id="exe01",
            contributing_capability_refs=("peo02",),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=mode,
            source_evidence=tuple(sources),
            effect_capability=EffectCapability.INTERNAL_WRITE,
            available_actions=("submit_evidence", "waive", "reassign", "prepare_notification"),
            projection_as_of=now,
        )

    @staticmethod
    def _assignment_memberships(
        cur: Any,
        *,
        tenant_id: str,
        store_id: str,
        user_ids: tuple[str, ...] | None = None,
        lock: bool = False,
    ) -> list[dict[str, Any]]:
        """One F02 eligibility predicate for listing and locked admission.

        Owner/HQ grants cover the tenant even when a legacy membership carries
        another store. All other supported roles require this exact store.
        Name rows are read-only; admission locks membership status/role/scope.
        """
        selected = list(user_ids) if user_ids is not None else None
        cur.execute(
            "SELECT membership.user_id,membership.role,person.name "
            "FROM tenant_memberships membership "
            "LEFT JOIN staff person ON person.tenant_id=membership.tenant_id "
            "AND person.staff_id=membership.user_id "
            "WHERE membership.tenant_id=%s AND membership.status='active' "
            "AND (membership.store_id=%s OR membership.role=ANY(%s)) "
            "AND membership.role=ANY(%s) "
            "AND (%s::text[] IS NULL OR membership.user_id=ANY(%s::text[])) "
            "ORDER BY membership.user_id,membership.role,membership.id"
            + (" FOR SHARE OF membership" if lock else ""),
            (
                tenant_id,
                store_id,
                sorted(TENANT_WIDE_ROLES_DEFAULT),
                sorted(_EVIDENCE_ROLES),
                selected,
                selected,
            ),
        )
        return [dict(row) for row in cur.fetchall()]

    def list_assignable_members(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
    ) -> OperationAssignableMembersDTO:
        """F02 execution candidates; never widens the shared staff-task endpoint."""
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_MANAGE_ROLES)
                rows = self._assignment_memberships(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                )
                # Same actor/role may have duplicate historical grants. Keep
                # distinct roles rather than inventing a role priority order.
                distinct = {(row["user_id"], row["role"]): row for row in rows}
                return OperationAssignableMembersDTO(
                    items=tuple(
                        OperationAssignableMemberDTO(
                            assignee_id=row["user_id"],
                            name=row["name"],
                            role=row["role"],
                            is_self=row["user_id"] == identity.actor_id,
                        )
                        for row in distinct.values()
                    )
                )

    def effective_declaration(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        operation_kind: OperationKind,
    ) -> OperationEffectiveDeclarationFeatureEnvelopeDTO:
        """Read the current effective body for an authorized session manager.

        Authoring/distribution recipients never substitute for store resolution.
        The same publication/content locks give one internally consistent body;
        a later POST must independently verify its displayed reference and SHA.
        """
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if identity.role not in _MANAGE_ROLES or (
                    identity.store_id is not None and identity.store_id != store_id
                ):
                    raise PermissionDenied(
                        "effective declaration is outside verified manager scope"
                    )
                require_store_in_scope(cur, identity, store_id, store_lock=None)
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,6601))",
                    (f"{identity.tenant_id}:brand:{operation_kind.value}",),
                )
                self._require_store(cur, identity, store_id, roles=_MANAGE_ROLES, lock=True)
                now = self._now(self._clock)
                repo = CursorWorkPlanRepository(cur)
                resolved = resolve_work_plan(
                    repo=repo,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    operation_kind=operation_kind.value,
                    at=now,
                )
                plan: WorkPlan | None = None
                if resolved is not None:
                    selected = resolved.plan
                    cur.execute(
                        "SELECT app.lock_declaration_content(%s,%s,%s)",
                        (selected.tenant_id, selected.template_id, selected.version),
                    )
                    plan = repo.find_pinned(
                        tenant_id=identity.tenant_id,
                        declaration_ref=f"template:{selected.template_id}@{selected.version}",
                    )
                    cur.execute(
                        "SELECT content_sha256 FROM operation_templates "
                        "WHERE tenant_id=%s AND template_id=%s AND version=%s",
                        (selected.tenant_id, selected.template_id, selected.version),
                    )
                    stored = cur.fetchone()
                    if (
                        plan is None
                        or stored is None
                        or stored["content_sha256"] != plan.content_sha256
                    ):
                        raise OperationSessionConflict(
                            "current declaration body differs from its stored digest"
                        )
                availability: Literal[
                    "available", "no_effective_declaration", "gate_evaluation_unavailable"
                ] = (
                    "no_effective_declaration"
                    if plan is None
                    else "gate_evaluation_unavailable"
                    if plan.gates
                    else "available"
                )
                layer: Literal["brand", "store", "none"] = (
                    "none"
                    if resolved is None
                    else "brand"
                    if resolved.layer.value == "brand"
                    else "store"
                )
                data = OperationEffectiveDeclarationDTO(
                    storeId=store_id,
                    operationKind=operation_kind,
                    observedAt=now,
                    layer=layer,
                    overridden=resolved.overridden if resolved is not None else False,
                    declaration=DeclarationSnapshotView.model_validate(plan_view(plan))
                    if plan
                    else None,
                    effectiveFrom=plan.effective_from if plan else None,
                    schedulingAvailability=availability,
                )
        return OperationEffectiveDeclarationFeatureEnvelopeDTO(
            data=data,
            primary_capability_id="exe01",
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=(
                _source(
                    f"effective_declaration:{store_id}:{operation_kind.value}",
                    mode=DataSourceMode.USER_INPUT,
                    observed_at=now,
                    stale_after=now,
                    now=now,
                ),
            ),
            effect_capability=EffectCapability.READ_ONLY,
            available_actions=("schedule_session",) if availability == "available" else (),
            projection_as_of=now,
        )

    @staticmethod
    def _scheduling_plan(
        cur: Any,
        *,
        tenant_id: str,
        store_id: str,
        operation_kind: OperationKind,
        version: int,
        at: datetime,
        declaration_ref: str | None,
        expected_sha256: str | None,
    ) -> WorkPlan:
        repo = CursorWorkPlanRepository(cur)
        if declaration_ref is None:
            # Legacy requests keep explicit store-version selection, including replay.
            cur.execute(
                "SELECT template_id::text FROM operation_templates WHERE tenant_id=%s "
                "AND store_id=%s AND operation_kind=%s AND version=%s",
                (tenant_id, store_id, operation_kind.value, version),
            )
            row = cur.fetchone()
            if row is None:
                raise KeyError("store template version")
            selected_ref = f"template:{row['template_id']}@{version}"
        else:
            resolved = resolve_work_plan(
                repo=repo,
                tenant_id=tenant_id,
                store_id=store_id,
                operation_kind=operation_kind.value,
                at=at,
            )
            if resolved is None:
                raise OperationSessionConflict("no currently effective declaration")
            selected_ref = f"template:{resolved.plan.template_id}@{resolved.plan.version}"
            if selected_ref != declaration_ref or resolved.plan.version != version:
                raise OperationSessionConflict(
                    "the declaration is no longer effective for this store"
                )
        identifier, selected_version = selected_ref.removeprefix("template:").split("@")
        cur.execute(
            "SELECT app.lock_declaration_content(%s,%s,%s)",
            (tenant_id, identifier, int(selected_version)),
        )
        # Re-read every child after acquiring the shared publication/execution content lock.
        plan = repo.find_pinned(tenant_id=tenant_id, declaration_ref=selected_ref)
        if plan is None:
            raise OperationSessionConflict("declaration disappeared")
        cur.execute(
            "SELECT content_sha256 FROM operation_templates WHERE tenant_id=%s AND "
            "template_id=%s AND version=%s",
            (tenant_id, plan.template_id, plan.version),
        )
        stored = cur.fetchone()
        if plan.gates:
            raise OperationGateEvaluationUnavailable("declaration gates have not been evaluated")
        if (
            stored is None
            or stored["content_sha256"] != plan.content_sha256
            or (expected_sha256 is not None and expected_sha256 != plan.content_sha256)
        ):
            raise OperationSessionConflict("declaration contents differ from the pinned digest")
        return plan

    @staticmethod
    def _require_assignees(
        cur: Any,
        plan: WorkPlan,
        *,
        store_id: str,
        assignments: tuple[tuple[str, str], ...],
    ) -> None:
        requested = dict(assignments)
        if len(requested) != len(assignments) or set(requested) != {
            item.item_id for item in plan.items
        }:
            raise InvalidValue("assignments must cover each declaration item exactly once")
        memberships = PostgresOperationSessionService._assignment_memberships(
            cur,
            tenant_id=plan.tenant_id,
            store_id=store_id,
            user_ids=tuple(sorted(set(requested.values()))),
            lock=True,
        )
        roles: dict[str, set[str]] = {}
        for row in memberships:
            roles.setdefault(row["user_id"], set()).add(row["role"])
        if any(
            item.required_role not in roles.get(requested[item.item_id], set())
            for item in plan.items
        ):
            raise InvalidValue(
                "assignee must hold the exact declared role for this execution store"
            )

    def schedule_session(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        operation_kind: OperationKind,
        business_date: date,
        template_version: int,
        due_at: datetime,
        assignments: tuple[tuple[str, str], ...],
        declaration_ref: str | None = None,
        expected_content_sha256: str | None = None,
    ) -> OperationSessionFeatureEnvelopeDTO:
        """세션을 만든다. `POST /v1/operations/sessions` 가 이것을 부른다.

        🔴 이 docstring 은 원래 *"intentionally not exposed as a public HTTP route"*
        였다(2026-07-17 대규모 WIP 스냅샷). 그때는 제품 표면이 없었고, 그래서 그 문장은
        **결정이 아니라 당시 상태**였다 — 결과적으로 점검을 시작할 문이 없었다.
        PLAN_54 C5 Phase 1 이 그것을 연다.
        """
        now = self._now(self._clock)
        _aware(due_at)
        if (declaration_ref is None) != (expected_content_sha256 is None):
            raise InvalidValue("declaration reference and digest must be paired")
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # Match publication's lock order: live authority, brand head, then store.
                # Store row locks serialize legacy store-template INSERT FK checks.
                if identity.role not in _MANAGE_ROLES or (
                    identity.store_id is not None and identity.store_id != store_id
                ):
                    raise PermissionDenied("operation-session action is outside verified scope")
                require_store_in_scope(cur, identity, store_id, store_lock=None)
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,6601))",
                    (f"{identity.tenant_id}:brand:{operation_kind.value}",),
                )
                self._require_store(cur, identity, store_id, roles=_MANAGE_ROLES, lock=True)
                template = self._scheduling_plan(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    operation_kind=operation_kind,
                    version=template_version,
                    at=now,
                    declaration_ref=declaration_ref,
                    expected_sha256=expected_content_sha256,
                )
                self._require_assignees(cur, template, store_id=store_id, assignments=assignments)
                cur.execute(
                    "SELECT session_id::text FROM operation_sessions WHERE tenant_id=%s "
                    "AND store_id=%s AND operation_kind=%s AND business_date=%s "
                    "AND template_id=%s AND template_version=%s ORDER BY session_id",
                    (
                        identity.tenant_id,
                        store_id,
                        operation_kind.value,
                        business_date,
                        template.template_id,
                        template_version,
                    ),
                )
                existing_rows = cur.fetchall()
                if len(existing_rows) > 1:
                    raise OperationSessionConflict(
                        "multiple reviewed executions exist; select an existing session"
                    )
                existing = existing_rows[0] if existing_rows else None
                if existing is not None:
                    entity, _, item_rows, evidence_rows = self._load_session_entity(
                        cur,
                        tenant_id=identity.tenant_id,
                        store_id=store_id,
                        session_id=existing["session_id"],
                    )
                    if (
                        entity.template_id != template.template_id
                        or entity.template_sha256 != template.content_sha256
                    ):
                        raise OperationSessionConflict(
                            "session dedupe key belongs to another declaration"
                        )
                    if entity.due_at != due_at or tuple(
                        (item.item_id, item.assignee_id) for item in entity.item_results
                    ) != tuple(sorted(assignments)):
                        raise OperationSessionConflict("session dedupe key changed its binding")
                    return self._session_envelope(cur, entity, item_rows, evidence_rows, now=now)
                entity = insert_scheduled_session(
                    cur,
                    session_id=str(uuid4()),
                    plan=template,
                    store_id=store_id,
                    business_date=business_date,
                    due_at=due_at,
                    now=now,
                    assignments=assignments,
                )
                entity, _, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=entity.session_id,
                )
                return self._session_envelope(cur, entity, item_rows, evidence_rows, now=now)

    def open_session(
        self, identity: ProductIdentity, *, store_id: str, session_id: str
    ) -> OperationSessionFeatureEnvelopeDTO:
        """세션을 개시한다. `POST /v1/operations/sessions/{session_id}/open` 이 부른다."""
        now = self._now(self._clock)
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_MANAGE_ROLES)
                entity, _, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                    for_update=True,
                )
                desired = entity.open(now=now)
                self._update_session(cur, desired, entity.version)
                return self._session_envelope(cur, desired, item_rows, evidence_rows, now=now)

    def close_session(
        self, identity: ProductIdentity, *, store_id: str, session_id: str
    ) -> OperationSessionFeatureEnvelopeDTO:
        """Close only after the frozen completion contract is satisfied."""
        now = self._now(self._clock)
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_MANAGE_ROLES)
                entity, parent, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                    for_update=True,
                )
                pinned = self._completion_plan(cur, entity, parent)
                # Staff readers legitimately receive partial results. Closing is
                # manager-only and must compare actual rows with every item in
                # the exact sealed declaration, including legacy array sessions.
                entity = replace(entity, template_items=pinned.items)
                cur.execute(
                    "SELECT item.item_id FROM operation_session_items item "
                    "WHERE item.tenant_id=%s AND item.store_id=%s AND item.session_id=%s "
                    "AND item.status='waived' AND NOT EXISTS ("
                    "SELECT 1 FROM operation_session_audit_events audit "
                    "WHERE audit.tenant_id=item.tenant_id AND audit.store_id=item.store_id "
                    "AND audit.session_id=item.session_id AND audit.item_id=item.item_id "
                    "AND audit.event_type='manager_waived' AND audit.reason_ref=item.override_ref "
                    "AND audit.previous_assignee_id=item.assignee_id "
                    "AND audit.to_session_version<=%s)",
                    (entity.tenant_id, entity.store_id, entity.session_id, entity.version),
                )
                if cur.fetchone() is not None:
                    raise IllegalTransition("session waiver requires its manager audit")
                if entity.lifecycle is OperationSessionState.COLLECTING:
                    assessed = entity.assess_completion(now=now)
                    self._update_session(cur, assessed, entity.version)
                    entity = assessed
                desired = entity.close(now=now)
                self._update_session(cur, desired, entity.version)
                result = self._session_envelope(cur, desired, item_rows, evidence_rows, now=now)
                cur.execute(
                    "SELECT 1 FROM manager_cases WHERE tenant_id=%s AND store_id=%s "
                    "AND source_type='operation_session' AND source_ref=%s "
                    "AND lifecycle NOT IN ('resolved','cancelled')",
                    (
                        identity.tenant_id,
                        store_id,
                        f"operation-session:{session_id}",
                    ),
                )
                projected_exception_exists = cur.fetchone() is not None
        if projected_exception_exists:
            self._case_projector.transition(
                _operation_session_case_projection(desired),
                scope,
                target=CaseLifecycle.RESOLVED,
                actor_type="product_user",
                actor_ref=identity.actor_id,
                occurred_at=now,
                evidence_refs=tuple(
                    dict.fromkeys(
                        evidence.evidence_ref
                        for item in desired.item_results
                        for evidence in item.evidence
                    )
                ),
                completion_attestation_ref=(
                    f"state:operation_sessions:{desired.session_id}:v{desired.version}"
                ),
            )
        return result

    @classmethod
    def _completion_plan(
        cls, cur: Any, entity: OperationSession, parent: dict[str, Any]
    ) -> WorkPlan:
        pinned = CursorWorkPlanRepository(cur).find_pinned(
            tenant_id=entity.tenant_id,
            declaration_ref=f"template:{entity.template_id}@{entity.template_version}",
        )
        if pinned is not None and pinned.content_sha256 == entity.template_sha256:
            return pinned
        # Pre-position legacy rows may retain author order only in the immutable
        # array snapshot. Recover that order only after every legacy field and
        # the complete item ID set agree with the exact sealed source version.
        snapshot = parent["template_snapshot"]
        if (
            pinned is None
            or not isinstance(snapshot, list)
            or not all(
                isinstance(item, dict) and isinstance(item.get("item_id"), str) for item in snapshot
            )
        ):
            raise OperationSessionConflict("the complete pinned declaration is unavailable")
        expected = {item["item_id"]: item for item in cls._template_snapshot(pinned)}
        ordered_ids = [item["item_id"] for item in snapshot]
        if (
            len(ordered_ids) != len(expected)
            or set(ordered_ids) != set(expected)
            or any(item != expected[item["item_id"]] for item in snapshot)
        ):
            raise OperationSessionConflict("legacy snapshot differs from its pinned declaration")
        items = {item.item_id: item for item in pinned.items}
        restored = replace(pinned, items=tuple(items[item_id] for item_id in ordered_ids))
        if restored.content_sha256 != entity.template_sha256:
            raise OperationSessionConflict("legacy declaration order does not match its pin")
        return restored

    def list_sessions(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        business_date_from: date | None = None,
        business_date_to: date | None = None,
    ) -> OperationSessionListFeatureEnvelopeDTO:
        """매장의 점검 세션 목록 (PLAN_54 C5 Phase 2).

        🔴 이것이 없어서 화면은 세션 id 를 **이미 알고 있어야** 했다 — 오늘의 점검이
        무엇인지 물을 방법이 없었다. Phase 1 이 만드는 문을 열었지만 다시 찾아갈 길이
        없으면 만든 세션은 화면에서 사라진다.

        🔒 항목 개수는 **SQL 에서 접는다.** 세션마다 엔티티를 세우면 목록 한 번이 N번의
        상세 조회가 된다 — 목록을 만든 이유가 사라진다.
        """

        now = self._now(self._clock)
        scope = self._scope(identity)
        exceptions = [status.value for status in EXCEPTION_ITEM_STATUSES]
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_READ_ROLES)
                cur.execute(
                    _SESSION_LIST_SQL,
                    (
                        exceptions,
                        identity.tenant_id,
                        store_id,
                        business_date_from,
                        business_date_from,
                        business_date_to,
                        business_date_to,
                    ),
                )
                sessions = tuple(self._summary_dto(row) for row in cur.fetchall())
        return OperationSessionListFeatureEnvelopeDTO(
            data=OperationSessionListDTO(sessions=sessions),
            primary_capability_id="exe01",
            contributing_capability_refs=("peo02",),
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=(),
            # 🔒 목록은 **읽기만** 한다. 여기에 쓰기 능력을 적으면 화면이 목록에서 바로
            #    조작할 수 있다고 읽는다 — 실제 조작은 전부 세션 단위 라우트다.
            effect_capability=EffectCapability.READ_ONLY,
            available_actions=("open_session",),
            projection_as_of=now,
        )

    @staticmethod
    def _summary_dto(row: dict[str, Any]) -> OperationSessionSummaryDTO:
        """🔒 예외 판정은 상세(`_session_dto`)와 **같은 규칙**이다.

        상세: `lifecycle is EXCEPTION and bool(exception_item_ids)`
        여기: `lifecycle == 'exception' and exception_count > 0`
        — `exception_item_ids` 가 세는 상태 집합이 곧 `EXCEPTION_ITEM_STATUSES` 이므로 둘은
        같은 것을 센다. 그 일치는 목록·상세를 나란히 부르는 통합 테스트가 고정한다.
        """

        counts: dict[str, int] = {"total": int(row["item_total"])}
        # ⚠️ 루프 변수를 `status` 라 부르지 않는다 — 이 모듈은 fastapi 의 `status` 를
        #    import 하고 있어(`status.HTTP_201_CREATED`) 같은 이름이 겹친다.
        for item_status, count in (row["status_counts"] or {}).items():
            counts[str(item_status)] = int(count)
        attention = row["lifecycle"] == OperationSessionState.EXCEPTION.value and (
            int(row["exception_count"]) > 0
        )
        projection: Literal["exception", "normal_summary", "suppressed_in_progress"] = (
            "exception"
            if attention
            else "normal_summary"
            if row["lifecycle"] == OperationSessionState.CLOSED.value
            else "suppressed_in_progress"
        )
        return OperationSessionSummaryDTO(
            sessionId=row["session_id"],
            storeId=row["store_id"],
            operationKind=row["operation_kind"],
            businessDate=row["business_date"],
            lifecycle=row["lifecycle"],
            openedAt=row["opened_at"],
            dueAt=row["due_at"],
            closedAt=row["closed_at"],
            itemCounts=counts,
            attentionRequired=attention,
            briefingProjection=projection,
        )

    def get_session(
        self, identity: ProductIdentity, *, store_id: str, session_id: str
    ) -> OperationSessionFeatureEnvelopeDTO:
        now = self._now(self._clock)
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_READ_ROLES)
                entity, _, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                )
                return self._session_envelope(cur, entity, item_rows, evidence_rows, now=now)

    @staticmethod
    def _item(
        entity: OperationSession,
        item_rows: list[dict[str, Any]],
        item_id: str,
    ) -> tuple[OperationItemResult, dict[str, Any]]:
        result = next((item for item in entity.item_results if item.item_id == item_id), None)
        row = next((item for item in item_rows if item["item_id"] == item_id), None)
        if result is None or row is None:
            raise KeyError(item_id)
        return result, row

    @staticmethod
    def _validate_consent(
        cur: Any,
        *,
        identity: ProductIdentity,
        assignee_id: str,
        privacy_class: str,
        consent_ref: str | None,
    ) -> None:
        if privacy_class not in {"personal", "restricted"}:
            return
        if consent_ref is None or not consent_ref.startswith("consent:"):
            raise InvalidValue("personal operation evidence requires a consent record ref")
        try:
            consent_id = str(UUID(consent_ref.removeprefix("consent:")))
        except ValueError as exc:
            raise InvalidValue("consent ref must contain a canonical UUID") from exc
        lock_consent_reference(cur, identity.tenant_id, consent_id)
        cur.execute(
            "SELECT 1 FROM current_consent_records WHERE tenant_id=%s AND id=%s "
            "AND subject_id=%s AND purpose='operation_evidence' AND status='granted'",
            (identity.tenant_id, consent_id, assignee_id),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("active operation-evidence consent is required")

    @staticmethod
    def _retention_until(requested: datetime | None, *, now: datetime) -> datetime:
        """보존 기한을 **정책이** 정한다 (PLAN_54 C5 Phase 4).

        🔒 상한은 서버가 쥔다. 클라이언트가 더 긴 기간을 요구해도 정책까지만 보관한다 —
        믿으면 누구든 우리가 10년치 사진을 들고 있게 만들 수 있다.

        ⚠️ 더 **짧은** 요청은 그대로 받는다. 최소보관 원칙에 맞는 방향이다.
        """

        policy = now + timedelta(days=OPERATION_EVIDENCE_RETENTION_DAYS)
        if requested is None:
            return policy
        if requested <= now:
            # 이미 지난 기한은 "내자마자 파기 대상" 이다 — 받아 두고 지우지 않으면 거짓이 된다.
            raise InvalidValue("operation evidence retention must be in the future")
        return min(requested, policy)

    def _project_current_exception(
        self, entity: OperationSession, scope: GucTenantScope, *, actor_id: str
    ) -> None:
        projection = _operation_session_case_projection(entity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # Match publication's store -> session -> case order. Case INSERT
                # also checks the store FK, so locking the session first can deadlock.
                cur.execute(
                    "SELECT id FROM stores WHERE tenant_id=%s AND id=%s FOR KEY SHARE",
                    (entity.tenant_id, entity.store_id),
                )
                if cur.fetchone() is None:
                    return
                cur.execute(
                    "SELECT lifecycle,version FROM operation_sessions "
                    "WHERE tenant_id=%s AND store_id=%s AND session_id=%s FOR UPDATE",
                    (entity.tenant_id, entity.store_id, entity.session_id),
                )
                latest = cur.fetchone()
                if (
                    latest is None
                    or latest["lifecycle"] != "exception"
                    or latest["version"] != entity.version
                ):
                    return
                self._case_projector.project_in_transaction(
                    cur, projection, scope, actor_type="product_user", actor_ref=actor_id
                )

    @staticmethod
    def _business_day_start(cur: Any, entity: OperationSession, parent: dict[str, Any]) -> datetime:
        """영업일 0시(템플릿 또는 고정된 선언의 시간대 기준)를 돌려준다.

        시간대를 알 수 없으면 기본값으로 메우지 않고 거절한다. 틀린 시간대는 어제 사진을
        오늘 증빙으로 받거나 오늘 사진을 막는 쪽으로 조용히 틀린다.
        """
        plan = frozen_plan(parent)
        if plan is not None:
            zone = plan.timezone
        else:
            cur.execute(
                "SELECT timezone FROM operation_templates WHERE tenant_id=%s AND store_id=%s "
                "AND template_id=%s AND version=%s",
                (entity.tenant_id, entity.store_id, entity.template_id, entity.template_version),
            )
            found = cur.fetchone()
            if found is None:
                raise InvalidValue("operation business day timezone is unknown")
            zone = found["timezone"]
        return datetime.combine(entity.business_date, time.min, tzinfo=ZoneInfo(zone))

    def _evidence_facts(
        self,
        cur: Any,
        identity: ProductIdentity,
        body: EvidenceSubmitBody,
        *,
        store_id: str,
        entity: OperationSession,
        parent: dict[str, Any],
        now: datetime,
    ) -> tuple[datetime, str]:
        """증빙의 촬영 시각과 해시를 정한다.

        사진은 서버가 보관한 점검 사진(`manual_checks`)에 결속한다. 해시와 시각은 그 행의
        값이며, 클라이언트가 보낸 값은 같을 때만 받는다. 다른 증빙은 보낸 값을 쓰되 미래
        시각은 받지 않는다.
        """
        if body.kind is not EvidenceKind.PHOTO:
            if body.observed_at is None or body.content_sha256 is None:
                raise InvalidValue("evidence requires observedAt and contentSha256")
            if body.observed_at > now:
                raise InvalidValue("operation evidence cannot be observed in the future")
            return body.observed_at, body.content_sha256
        prefix = "manual-check:"
        if not body.evidence_ref.startswith(prefix):
            raise InvalidValue("photo evidence must be a stored manual check")
        try:
            check_id = str(UUID(body.evidence_ref[len(prefix) :]))
        except ValueError as exc:
            raise InvalidValue("photo evidence must name a stored manual check") from exc
        cur.execute(
            "SELECT store_id,submitted_by,captured_at,content_sha256 FROM manual_checks "
            "WHERE tenant_id=%s AND id=%s",
            (identity.tenant_id, check_id),
        )
        check = cur.fetchone()
        if check is None or str(check["store_id"]) != store_id:
            raise InvalidValue("stored photo is not available for this store")
        if check["submitted_by"] != identity.actor_id:
            raise PermissionDenied("a photo can be attached only by the person who submitted it")
        stored_sha = check["content_sha256"]
        if not stored_sha:
            raise InvalidValue("stored photo has no content hash")
        captured_at = check["captured_at"]
        if captured_at > now or captured_at < self._business_day_start(cur, entity, parent):
            raise InvalidValue("stored photo was not taken during this business day")
        if body.content_sha256 is not None and body.content_sha256 != stored_sha:
            raise InvalidValue("photo hash differs from the stored photo")
        if body.observed_at is not None and body.observed_at != captured_at:
            raise InvalidValue("photo time differs from the stored photo")
        cur.execute(
            "SELECT 1 FROM operation_item_evidence WHERE tenant_id=%s AND evidence_ref=%s",
            (identity.tenant_id, body.evidence_ref),
        )
        if cur.fetchone() is not None:
            raise OperationSessionConflict("stored photo already satisfies another evidence")
        return captured_at, stored_sha

    def submit_evidence(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        session_id: str,
        item_id: str,
        body: EvidenceSubmitBody,
    ) -> OperationSessionFeatureEnvelopeDTO:
        now = self._now(self._clock)
        retention_until = self._retention_until(body.retention_until, now=now)
        for reference in body.deterministic_check_refs:
            if len(reference) > 500 or not reference or ":" not in reference:
                raise InvalidValue("deterministic checks must be opaque refs")
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_EVIDENCE_ROLES)
                entity, parent, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                    for_update=True,
                )
                if entity.version != body.expected_version:
                    raise OperationSessionConflict("operation session version conflict")
                current, row = self._item(entity, item_rows, item_id)
                if identity.role == "staff" and current.assignee_id != identity.actor_id:
                    raise PermissionDenied("staff evidence is restricted to the assigned item")
                observed_at, content_sha256 = self._evidence_facts(
                    cur, identity, body, store_id=store_id, entity=entity, parent=parent, now=now
                )
                self._validate_consent(
                    cur,
                    identity=identity,
                    assignee_id=current.assignee_id,
                    privacy_class=row["privacy_class"],
                    consent_ref=body.consent_ref,
                )
                evidence = OperationEvidence(
                    evidence_ref=body.evidence_ref,
                    kind=body.kind,
                    submitted_by=identity.actor_id,
                    observed_at=observed_at,
                    received_at=now,
                    content_sha256=content_sha256,
                )
                checks = tuple(
                    dict.fromkeys(current.deterministic_check_refs + body.deterministic_check_refs)
                )
                result = OperationItemResult(
                    item_id=item_id,
                    assignee_id=current.assignee_id,
                    status=OperationItemStatus(body.target_status),
                    evidence=current.evidence + (evidence,),
                    deterministic_check_refs=checks,
                    # 🔒 판정과 신뢰도는 서버가 발급한 판정으로만 붙는다(evidence-decisions).
                    vision_judgment_ref=None,
                    vision_confidence=None,
                    override_ref=None,
                    submitted_at=now,
                )
                desired = entity.record_result(
                    result=result,
                    now=now,
                    dependencies_satisfied=row["dependencies_satisfied"],
                )
                if identity.role == "staff" and result.status is OperationItemStatus.DONE:
                    desired = replace(
                        desired,
                        lifecycle=(
                            OperationSessionState.EXCEPTION
                            if entity.lifecycle is OperationSessionState.EXCEPTION
                            else OperationSessionState.COLLECTING
                        ),
                    )
                cur.execute(
                    "INSERT INTO operation_item_evidence(evidence_id,tenant_id,store_id,"
                    "session_id,item_id,assignment_generation,evidence_ref,kind,submitted_by,"
                    "observed_at,received_at,content_sha256,purpose,consent_ref,retention_until,"
                    "privacy_class,created_at) VALUES "
                    "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'operation_evidence',%s,%s,%s,%s)",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        session_id,
                        item_id,
                        row["assignment_generation"],
                        evidence.evidence_ref,
                        evidence.kind.value,
                        identity.actor_id,
                        evidence.observed_at,
                        evidence.received_at,
                        evidence.content_sha256,
                        body.consent_ref,
                        retention_until,
                        row["privacy_class"],
                        now,
                    ),
                )
                desired_item = next(
                    item for item in desired.item_results if item.item_id == item_id
                )
                self._update_item(
                    cur,
                    desired=desired_item,
                    current_row=row,
                    assignment_generation=row["assignment_generation"],
                )
                self._update_session(cur, desired, entity.version)
                entity, _, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                )
                response = self._session_envelope(cur, entity, item_rows, evidence_rows, now=now)
        if entity.lifecycle is OperationSessionState.EXCEPTION:
            self._project_current_exception(entity, scope, actor_id=identity.actor_id)
        return response

    def waive_item(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        session_id: str,
        item_id: str,
        body: WaiveBody,
    ) -> OperationSessionFeatureEnvelopeDTO:
        now = self._now(self._clock)
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_MANAGE_ROLES)
                entity, _, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                    for_update=True,
                )
                if entity.version != body.expected_version:
                    raise OperationSessionConflict("operation session version conflict")
                current, row = self._item(entity, item_rows, item_id)
                result = OperationItemResult(
                    **{
                        **current.__dict__,
                        "status": OperationItemStatus.WAIVED,
                        "override_ref": body.reason_ref,
                        "submitted_at": now,
                    }
                )
                desired = entity.record_result(result=result, now=now)
                cur.execute(
                    "INSERT INTO operation_session_audit_events(event_id,tenant_id,store_id,"
                    "session_id,item_id,event_type,actor_ref,reason_ref,previous_assignee_id,"
                    "new_assignee_id,from_session_version,to_session_version,occurred_at) "
                    "VALUES (%s,%s,%s,%s,%s,'manager_waived',%s,%s,%s,NULL,%s,%s,%s)",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        session_id,
                        item_id,
                        identity.actor_id,
                        body.reason_ref,
                        current.assignee_id,
                        entity.version,
                        desired.version,
                        now,
                    ),
                )
                self._update_item(
                    cur,
                    desired=next(item for item in desired.item_results if item.item_id == item_id),
                    current_row=row,
                    assignment_generation=row["assignment_generation"],
                )
                self._update_session(cur, desired, entity.version)
                entity, _, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                )
                return self._session_envelope(cur, entity, item_rows, evidence_rows, now=now)

    def decide_evidence(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        session_id: str,
        item_id: str,
        body: EvidenceDecisionBody,
    ) -> OperationSessionFeatureEnvelopeDTO:
        """점주가 항목에 붙은 사진을 판정한다. 통과하면 항목이 완료된다 (F015/F016).

        판정 행은 서버가 발급해 `manual_check_judgments` 에 남기고, 항목은 그 판정을
        참조한다. 판정이 거절되면 같은 트랜잭션에서 아무것도 남지 않는다.
        """
        now = self._now(self._clock)
        scope = self._scope(identity)
        prefix = "manual-check:"
        if not body.evidence_ref.startswith(prefix):
            raise InvalidValue("a decision must name a stored manual check")
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_MANAGE_ROLES)
                entity, _, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                    for_update=True,
                )
                target = "PASS" if body.decision == "pass" else "FAIL"
                cur.execute(
                    "SELECT manual_check_id,judgment FROM manual_check_judgments "
                    "WHERE tenant_id=%s AND idempotency_key=%s",
                    (identity.tenant_id, body.idempotency_key),
                )
                replay = cur.fetchone()
                if replay is not None:
                    if (
                        f"{prefix}{replay['manual_check_id']}" != body.evidence_ref
                        or replay["judgment"] != target
                    ):
                        raise OperationSessionConflict("decision key was used for another decision")
                    return self._session_envelope(cur, entity, item_rows, evidence_rows, now=now)
                if entity.version != body.expected_version:
                    raise OperationSessionConflict("operation session version conflict")
                current, row = self._item(entity, item_rows, item_id)
                if not any(
                    attached.evidence_ref == body.evidence_ref
                    and attached.kind is EvidenceKind.PHOTO
                    for attached in current.evidence
                ):
                    raise InvalidValue("a decision must name a photo attached to this item")
                check_id = body.evidence_ref[len(prefix) :]
                cur.execute(
                    "SELECT id,status FROM manual_checks WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, check_id),
                )
                check = cur.fetchone()
                if check is None:
                    raise InvalidValue("stored photo is not available")
                cur.execute(
                    "SELECT judgment,judged_at,id,judged_by FROM manual_check_judgments "
                    "WHERE tenant_id=%s AND manual_check_id=%s",
                    (identity.tenant_id, check_id),
                )
                history = [dict(r) for r in cur.fetchall()]
                previous = effective_manual_check_status(dict(check), history)
                # 점검 사진 판정 화면에서 점주가 먼저 판정한 사진은 같은 판정 행에 결속한다.
                # 최신 판정이 요청과 같고 판정자가 활성 관리자일 때만 결속한다.
                latest = max(history, key=lambda h: (h["judged_at"], h["id"]), default=None)
                bound_id = None
                if latest is not None and latest["judgment"] == target:
                    cur.execute(
                        "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
                        "AND status='active' AND role = ANY(%s)",
                        (identity.tenant_id, latest["judged_by"], sorted(_MANAGE_ROLES)),
                    )
                    if cur.fetchone() is not None:
                        bound_id = latest["id"]
                if bound_id is None:
                    judge_manual_check(previous, target)
                    judgment_id = str(uuid4())
                    cur.execute(
                        "INSERT INTO manual_check_judgments(id,tenant_id,store_id,manual_check_id,"
                        "judgment,previous_status,judged_by,judged_at,note,idempotency_key) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            judgment_id,
                            identity.tenant_id,
                            store_id,
                            check_id,
                            target,
                            previous,
                            identity.actor_id,
                            now,
                            body.note,
                            body.idempotency_key,
                        ),
                    )
                else:
                    judgment_id = str(bound_id)
                passed = target == "PASS"
                judgment_ref = f"manual-judgment:{judgment_id}" if passed else None
                wanted = OperationItemStatus.DONE if passed else OperationItemStatus.REJECTED
                if (
                    bound_id is not None
                    and current.status is wanted
                    and current.vision_judgment_ref == judgment_ref
                ):
                    return self._session_envelope(cur, entity, item_rows, evidence_rows, now=now)
                result = OperationItemResult(
                    **{
                        **current.__dict__,
                        "status": wanted,
                        "vision_judgment_ref": judgment_ref,
                        "vision_confidence": 1.0 if passed else None,
                        "submitted_at": now,
                    }
                )
                desired = entity.record_result(
                    result=result,
                    now=now,
                    dependencies_satisfied=row["dependencies_satisfied"],
                )
                self._update_item(
                    cur,
                    desired=next(item for item in desired.item_results if item.item_id == item_id),
                    current_row=row,
                    assignment_generation=row["assignment_generation"],
                )
                self._update_session(cur, desired, entity.version)
                entity, _, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                )
                response = self._session_envelope(cur, entity, item_rows, evidence_rows, now=now)
        if entity.lifecycle is OperationSessionState.EXCEPTION:
            self._project_current_exception(entity, scope, actor_id=identity.actor_id)
        return response

    def reassign(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        session_id: str,
        body: ReassignBody,
    ) -> OperationSessionFeatureEnvelopeDTO:
        now = self._now(self._clock)
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_MANAGE_ROLES)
                entity, parent, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                    for_update=True,
                )
                if entity.version != body.expected_version:
                    raise OperationSessionConflict("operation session version conflict")
                current, row = self._item(entity, item_rows, body.item_id)
                # Read role authority from the exact sealed declaration and its
                # pin, never from a legacy JSON snapshot or copied result row.
                pinned = self._completion_plan(cur, entity, parent)
                required_role = next(
                    (item.required_role for item in pinned.items if item.item_id == body.item_id),
                    None,
                )
                if required_role is None:
                    raise OperationSessionConflict("reassignment item is outside its declaration")
                memberships = self._assignment_memberships(
                    cur,
                    tenant_id=entity.tenant_id,
                    store_id=store_id,
                    user_ids=(body.assignee_id,),
                    lock=True,
                )
                if not any(member["role"] == required_role for member in memberships):
                    raise InvalidValue(
                        "assignee must hold the exact declared role for this execution store"
                    )
                audit_ref = f"audit:operation-reassignment:{uuid4()}"
                desired = entity.reassign(
                    item_id=body.item_id,
                    assignee_id=body.assignee_id,
                    manager_audit_ref=audit_ref,
                    now=now,
                )
                cur.execute(
                    "INSERT INTO operation_session_audit_events(event_id,tenant_id,store_id,"
                    "session_id,item_id,event_type,actor_ref,reason_ref,previous_assignee_id,"
                    "new_assignee_id,from_session_version,to_session_version,occurred_at) "
                    "VALUES (%s,%s,%s,%s,%s,'manager_reassigned',%s,%s,%s,%s,%s,%s,%s)",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        store_id,
                        session_id,
                        body.item_id,
                        identity.actor_id,
                        body.reason_ref,
                        current.assignee_id,
                        body.assignee_id,
                        entity.version,
                        desired.version,
                        now,
                    ),
                )
                self._update_item(
                    cur,
                    desired=next(
                        item for item in desired.item_results if item.item_id == body.item_id
                    ),
                    current_row=row,
                    assignment_generation=row["assignment_generation"] + 1,
                )
                self._update_session(cur, desired, entity.version)
                entity, _, item_rows, evidence_rows = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                )
                return self._session_envelope(cur, entity, item_rows, evidence_rows, now=now)

    def create_notification_preview(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        session_id: str,
        body: NotificationPreviewBody,
    ) -> OperationNotificationPreviewFeatureEnvelopeDTO:
        now = self._now(self._clock)
        if body.deadline <= now:
            raise InvalidValue("notification preview deadline must be in the future")
        scope = self._scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store(cur, identity, store_id, roles=_MANAGE_ROLES)
                entity, _, item_rows, _ = self._load_session_entity(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    session_id=session_id,
                    for_update=True,
                )
                if entity.version != body.expected_version:
                    raise OperationSessionConflict("operation session version conflict")
                if entity.lifecycle in {
                    OperationSessionState.CLOSED,
                    OperationSessionState.CANCELLED,
                }:
                    raise IllegalTransition(
                        "terminal operation session cannot prepare a notification"
                    )
                current, _ = self._item(entity, item_rows, body.item_id)
                if current.assignee_id != body.recipient_ref:
                    raise InvalidValue("preview recipient must equal the frozen item assignee")
                cur.execute(
                    "SELECT id::text,assignee_id FROM staff_tasks WHERE tenant_id=%s "
                    "AND store_id=%s AND id=%s",
                    (identity.tenant_id, store_id, str(body.internal_task_id)),
                )
                task = cur.fetchone()
                if task is None or task["assignee_id"] != body.recipient_ref:
                    raise InvalidValue("preview must bind an exact internal staff task")
                canonical = json.dumps(
                    {
                        "channel": body.channel,
                        "deadline": body.deadline.isoformat(),
                        "internal_task_id": str(body.internal_task_id),
                        "item_id": body.item_id,
                        "message_ref": body.message_ref,
                        "recipient_ref": body.recipient_ref,
                        "session_id": session_id,
                        "session_version": body.expected_version,
                    },
                    ensure_ascii=True,
                    separators=(",", ":"),
                    sort_keys=True,
                )
                payload_sha256 = hashlib.sha256(canonical.encode()).hexdigest()
                cur.execute(
                    "SELECT * FROM operation_notification_previews WHERE tenant_id=%s "
                    "AND idempotency_key=%s",
                    (identity.tenant_id, body.idempotency_key),
                )
                existing = cur.fetchone()
                if existing is not None:
                    if existing["payload_sha256"] != payload_sha256:
                        raise OperationSessionConflict(
                            "notification preview idempotency key changed its binding"
                        )
                    preview = self._preview_dto(existing)
                else:
                    preview_id = str(uuid4())
                    cur.execute(
                        "INSERT INTO operation_notification_previews(preview_id,tenant_id,"
                        "store_id,session_id,item_id,session_version,internal_task_id,"
                        "recipient_ref,channel,message_ref,deadline,payload_sha256,"
                        "idempotency_key,created_by,created_at) VALUES "
                        "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                        "ON CONFLICT (tenant_id,idempotency_key) DO NOTHING RETURNING *",
                        (
                            preview_id,
                            identity.tenant_id,
                            store_id,
                            session_id,
                            body.item_id,
                            body.expected_version,
                            str(body.internal_task_id),
                            body.recipient_ref,
                            body.channel,
                            body.message_ref,
                            body.deadline,
                            payload_sha256,
                            body.idempotency_key,
                            identity.actor_id,
                            now,
                        ),
                    )
                    inserted = cur.fetchone()
                    if inserted is None:
                        cur.execute(
                            "SELECT * FROM operation_notification_previews "
                            "WHERE tenant_id=%s AND idempotency_key=%s",
                            (identity.tenant_id, body.idempotency_key),
                        )
                        inserted = cur.fetchone()
                    if inserted is None or inserted["payload_sha256"] != payload_sha256:
                        raise OperationSessionConflict(
                            "notification preview idempotency key changed its binding"
                        )
                    preview = self._preview_dto(inserted)
        source = _source(
            f"notification_preview:{preview.preview_id}",
            mode=DataSourceMode.USER_INPUT,
            observed_at=now,
            stale_after=preview.deadline,
            now=now,
        )
        return OperationNotificationPreviewFeatureEnvelopeDTO(
            data=preview,
            primary_capability_id="exe01",
            delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
            data_source_mode=DataSourceMode.USER_INPUT,
            source_evidence=(source,),
            effect_capability=EffectCapability.PROPOSAL_ONLY,
            available_actions=("request_exact_a1_approval",),
            projection_as_of=now,
        )


def create_operation_session_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresOperationSessionService | None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "operation-session identity verification unavailable",
        )

    def configured() -> PostgresOperationSessionService:
        if service is None:
            raise HTTPException(status_code=503, detail="operation_sessions_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, OperationDependenciesUnresolved):
            raise HTTPException(
                status_code=409, detail={"code": "operation_dependencies_unresolved"}
            ) from exc
        if isinstance(exc, OperationGateEvaluationUnavailable):
            raise HTTPException(
                status_code=409, detail={"code": "gate_evaluation_unavailable"}
            ) from exc
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, KeyError):
            raise HTTPException(status_code=404, detail="operation_resource_not_found") from exc
        if isinstance(exc, (OperationSessionConflict, IllegalTransition, UniqueViolation)):
            raise HTTPException(status_code=409, detail="operation_session_conflict") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_operation_session_data") from exc
        raise exc

    @router.get(
        "/v1/operations/assignable-members",
        response_model=OperationAssignableMembersDTO,
    )
    def list_assignable_members(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> OperationAssignableMembersDTO:
        try:
            return configured().list_assignable_members(identity(request), store_id=str(store_id))
        except Exception as exc:
            translate(exc)

    @router.get(
        "/v1/operations/declarations/effective",
        response_model=OperationEffectiveDeclarationFeatureEnvelopeDTO,
        responses={409: {"model": OperationDeclarationConflictDTO}},
    )
    def effective_declaration(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        operation_kind: Annotated[OperationKind, Query(alias="operationKind")],
    ) -> OperationEffectiveDeclarationFeatureEnvelopeDTO:
        try:
            return configured().effective_declaration(
                identity(request),
                store_id=str(store_id),
                operation_kind=operation_kind,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/operations/templates",
        response_model=OperationTemplateFeatureEnvelopeDTO,
        status_code=status.HTTP_201_CREATED,
    )
    def create_template(
        request: Request, body: TemplateCreateBody
    ) -> OperationTemplateFeatureEnvelopeDTO:
        try:
            return configured().create_template(identity(request), body)
        except Exception as exc:
            translate(exc)

    @router.get(
        "/v1/operations/templates/{operation_kind}/versions",
        response_model=OperationTemplateVersionsFeatureEnvelopeDTO,
    )
    def template_versions(
        request: Request,
        operation_kind: OperationKind,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> OperationTemplateVersionsFeatureEnvelopeDTO:
        try:
            return configured().template_versions(
                identity(request),
                store_id=str(store_id),
                operation_kind=operation_kind,
            )
        except Exception as exc:
            translate(exc)

    @router.get(
        "/v1/operations/sessions",
        response_model=OperationSessionListFeatureEnvelopeDTO,
    )
    def list_sessions(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        business_date_from: Annotated[date | None, Query(alias="from")] = None,
        business_date_to: Annotated[date | None, Query(alias="to")] = None,
    ) -> OperationSessionListFeatureEnvelopeDTO:
        try:
            return configured().list_sessions(
                identity(request),
                store_id=str(store_id),
                business_date_from=business_date_from,
                business_date_to=business_date_to,
            )
        except Exception as exc:
            translate(exc)

    @router.get(
        "/v1/operations/sessions/{session_id}",
        response_model=OperationSessionFeatureEnvelopeDTO,
    )
    def session_detail(
        request: Request,
        session_id: UUID,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> OperationSessionFeatureEnvelopeDTO:
        try:
            return configured().get_session(
                identity(request), store_id=str(store_id), session_id=str(session_id)
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/operations/sessions/{session_id}/items/{item_id}/evidence",
        response_model=OperationSessionFeatureEnvelopeDTO,
    )
    def submit_evidence(
        request: Request,
        session_id: UUID,
        item_id: Annotated[str, Field(min_length=1, max_length=100)],
        body: EvidenceSubmitBody,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> OperationSessionFeatureEnvelopeDTO:
        try:
            return configured().submit_evidence(
                identity(request),
                store_id=str(store_id),
                session_id=str(session_id),
                item_id=item_id,
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/operations/sessions/{session_id}/items/{item_id}/evidence-decisions",
        response_model=OperationSessionFeatureEnvelopeDTO,
    )
    def decide_evidence(
        request: Request,
        session_id: UUID,
        item_id: Annotated[str, Field(min_length=1, max_length=100)],
        body: EvidenceDecisionBody,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> OperationSessionFeatureEnvelopeDTO:
        try:
            return configured().decide_evidence(
                identity(request),
                store_id=str(store_id),
                session_id=str(session_id),
                item_id=item_id,
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/operations/sessions/{session_id}/items/{item_id}/waive",
        response_model=OperationSessionFeatureEnvelopeDTO,
    )
    def waive_item(
        request: Request,
        session_id: UUID,
        item_id: Annotated[str, Field(min_length=1, max_length=100)],
        body: WaiveBody,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> OperationSessionFeatureEnvelopeDTO:
        try:
            return configured().waive_item(
                identity(request),
                store_id=str(store_id),
                session_id=str(session_id),
                item_id=item_id,
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/operations/sessions/{session_id}/reassign",
        response_model=OperationSessionFeatureEnvelopeDTO,
    )
    def reassign(
        request: Request,
        session_id: UUID,
        body: ReassignBody,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> OperationSessionFeatureEnvelopeDTO:
        try:
            return configured().reassign(
                identity(request),
                store_id=str(store_id),
                session_id=str(session_id),
                body=body,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/operations/sessions/{session_id}/notification-previews",
        response_model=OperationNotificationPreviewFeatureEnvelopeDTO,
        status_code=status.HTTP_201_CREATED,
    )
    def notification_preview(
        request: Request,
        session_id: UUID,
        body: NotificationPreviewBody,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> OperationNotificationPreviewFeatureEnvelopeDTO:
        try:
            return configured().create_notification_preview(
                identity(request),
                store_id=str(store_id),
                session_id=str(session_id),
                body=body,
            )
        except Exception as exc:
            translate(exc)

    # 🔴 **여기가 없어서 점검은 제품에서 시작될 수 없었다** (PLAN_54 C5 Phase 1).
    #    서비스에는 `schedule_session`·`open_session`·`close_session` 이 다 있는데 라우터가
    #    읽기와 항목 조작만 노출해, `schedule_session` 의 production 호출자가 **0건**이었다.
    #    테스트는 서비스를 직접 조립해 초록이었으므로 이음매만 무검증이었다.
    @router.post(
        "/v1/operations/sessions",
        response_model=OperationSessionFeatureEnvelopeDTO,
        status_code=status.HTTP_201_CREATED,
    )
    def schedule_session(
        request: Request, body: SessionScheduleBody
    ) -> OperationSessionFeatureEnvelopeDTO:
        try:
            return configured().schedule_session(
                identity(request),
                store_id=str(body.store_id),
                operation_kind=body.operation_kind,
                business_date=body.business_date,
                template_version=body.template_version,
                due_at=body.due_at,
                assignments=tuple((item.item_id, item.assignee_id) for item in body.assignments),
                declaration_ref=body.declaration_ref,
                expected_content_sha256=body.expected_content_sha256,
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/operations/sessions/{session_id}/open",
        response_model=OperationSessionFeatureEnvelopeDTO,
    )
    def open_session(
        request: Request,
        session_id: UUID,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> OperationSessionFeatureEnvelopeDTO:
        try:
            return configured().open_session(
                identity(request), store_id=str(store_id), session_id=str(session_id)
            )
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/operations/sessions/{session_id}/close",
        response_model=OperationSessionFeatureEnvelopeDTO,
    )
    def close_session(
        request: Request,
        session_id: UUID,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> OperationSessionFeatureEnvelopeDTO:
        try:
            return configured().close_session(
                identity(request), store_id=str(store_id), session_id=str(session_id)
            )
        except Exception as exc:
            translate(exc)

    return router


__all__ = [
    "EvidenceSubmitBody",
    "NotificationPreviewBody",
    "SessionScheduleBody",
    "OperationNotificationPreviewFeatureEnvelopeDTO",
    "OperationSessionConflict",
    "OperationSessionFeatureEnvelopeDTO",
    "OperationTemplateFeatureEnvelopeDTO",
    "OperationTemplateVersionsFeatureEnvelopeDTO",
    "PostgresOperationSessionService",
    "ReassignBody",
    "TemplateCreateBody",
    "EvidenceDecisionBody",
    "WaiveBody",
    "create_operation_session_router",
]
