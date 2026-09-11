"""HQ manual draft, review and publication HTTP boundary (PLAN_66 HQ-01).

Only the reviewed content is published. This surface admits keep semantics and
never claims that publication confirms a standard or grants blocking authority.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Literal, TypeVar
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, Request
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.operation_session import OperationEvidenceRule
from src.domain.entities.work_plan_draft import (
    ManualItemDraft,
    ManualWorkPlanBody,
    WorkPlanDraft,
    WorkPlanReplacement,
    WorkPlanReviewConflict,
    utc_instant,
)
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import WorkPlanAuthoringPort
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.declaration_contracts import DeclarationSnapshotView
from src.infrastructure.api.operation_sessions import (
    EvidenceRuleBody,
    OperationSessionReplacementDTO,
    SessionAssignmentBody,
)
from src.infrastructure.persistence.work_plan_drafts import WorkPlanDraftConflict

_log = logging.getLogger(__name__)
_Result = TypeVar("_Result")


class _Body(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class ManualItemBody(_Body):
    item_id: str = Field(alias="itemId", min_length=1, max_length=100)
    label: str | None = Field(default=None, min_length=1, max_length=300)
    required_role: str | None = Field(
        default=None, alias="requiredRole", min_length=1, max_length=100
    )
    due_offset_minutes: int | None = Field(
        default=None, alias="dueOffsetMinutes", ge=-207360, le=207360
    )
    severity_on_miss: Literal["info", "warning", "critical"] | None = Field(
        default=None, alias="severityOnMiss"
    )
    evidence_rule: EvidenceRuleBody | None = Field(default=None, alias="evidenceRule")
    privacy_class: Literal["public", "internal", "personal", "restricted"] | None = Field(
        default=None, alias="privacyClass"
    )
    standard_text: str | None = Field(
        default=None, alias="standardText", min_length=1, max_length=4000
    )
    depends_on: tuple[str, ...] = Field(default=(), alias="dependsOn", max_length=100)

    def domain(self) -> ManualItemDraft:
        rule = self.evidence_rule
        return ManualItemDraft(
            item_id=self.item_id,
            label=self.label,
            required_role=self.required_role,
            due_offset_minutes=self.due_offset_minutes,
            severity_on_miss=self.severity_on_miss,
            evidence_rule=OperationEvidenceRule(**rule.model_dump()) if rule else None,
            privacy_class=self.privacy_class,
            standard_text=self.standard_text,
            depends_on=self.depends_on,
        )


class ManualPlanBody(_Body):
    operation_kind: str = Field(alias="operationKind", min_length=1, max_length=100)
    timezone: str | None = Field(default=None, min_length=1, max_length=100)
    calendar_rule: str | None = Field(
        default=None, alias="calendarRule", min_length=1, max_length=1000
    )
    items: tuple[ManualItemBody, ...] = Field(default=(), max_length=100)

    def domain(self) -> ManualWorkPlanBody:
        return ManualWorkPlanBody(
            self.operation_kind,
            self.timezone,
            self.calendar_rule,
            tuple(item.domain() for item in self.items),
        )


class WorkPlanAuthoringSourceView(_Body):
    template_id: str = Field(alias="templateId")
    template_version: int = Field(alias="templateVersion", ge=1)
    store_id: str | None = Field(alias="storeId")
    effective_from: datetime = Field(alias="effectiveFrom")
    declaration: DeclarationSnapshotView
    manual_body: ManualPlanBody | None = Field(alias="manualBody")
    unsupported_fields: tuple[str, ...] = Field(alias="unsupportedFields")


class WorkPlanAuthoringHeadView(_Body):
    """head is selected-scope revision CAS, including future versions; effective inherits."""

    store_id: str | None = Field(alias="storeId")
    operation_kind: str = Field(alias="operationKind")
    observed_at: datetime = Field(alias="observedAt")
    layer: Literal["brand", "store", "none"]
    overridden: bool
    effective: WorkPlanAuthoringSourceView | None
    head: WorkPlanAuthoringSourceView | None


class DraftCreate(_Body):
    draft_id: UUID = Field(alias="draftId")  # caller's stable retry identity
    store_id: UUID | None = Field(default=None, alias="storeId")
    expected_base_version: int = Field(alias="expectedBaseVersion", ge=0)
    body: ManualPlanBody


class DraftEdit(_Body):
    expected_revision: int = Field(alias="expectedRevision", ge=1)
    body: ManualPlanBody


class SessionReplacementBody(_Body):
    session_id: UUID = Field(alias="sessionId")
    due_at: datetime = Field(alias="dueAt")
    assignments: tuple[SessionAssignmentBody, ...] = Field(min_length=1, max_length=100)

    @field_validator("due_at")
    @classmethod
    def aware_due(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("dueAt must include a timezone")
        return utc_instant(value)

    def domain(self) -> WorkPlanReplacement:
        return WorkPlanReplacement(
            str(self.session_id),
            self.due_at,
            tuple((item.item_id, item.assignee_id) for item in self.assignments),
        )


class DraftReview(_Body):
    expected_revision: int = Field(alias="expectedRevision", ge=1)
    expected_body_digest: str = Field(alias="expectedBodyDigest", pattern=r"^[0-9a-f]{64}$")
    effective_from: datetime = Field(alias="effectiveFrom")
    notification_store_ids: tuple[UUID, ...] = Field(
        alias="notificationStoreIds", min_length=1, max_length=1000
    )
    in_flight_policy: Literal["keep", "switch"] = Field(default="keep", alias="inFlightPolicy")
    expected_impact_digest: str | None = Field(
        default=None, alias="expectedImpactDigest", pattern=r"^[0-9a-f]{64}$"
    )
    replacements: tuple[SessionReplacementBody, ...] = Field(default=(), max_length=1000)
    switch_reason: str | None = Field(
        default=None, alias="switchReason", min_length=1, max_length=1000
    )

    @field_validator("effective_from")
    @classmethod
    def aware_time(cls, value: datetime) -> datetime:
        try:
            return utc_instant(value)
        except InvalidValue as exc:
            raise ValueError("effectiveFrom must include a timezone") from exc

    @model_validator(mode="after")
    def bound_switch(self) -> DraftReview:
        if self.in_flight_policy == "switch":
            if (
                not self.expected_impact_digest
                or not self.replacements
                or not self.switch_reason
                or not self.switch_reason.strip()
                or "\x00" in self.switch_reason
            ):
                raise ValueError("switch requires a reviewed impact, replacements and reason")
        elif self.expected_impact_digest or self.replacements or self.switch_reason is not None:
            raise ValueError("keep cannot carry switch commands")
        return self


class DraftPublish(_Body):
    review_id: UUID = Field(alias="reviewId")
    expected_draft_revision: int = Field(alias="expectedDraftRevision", ge=1)
    expected_review_digest: str = Field(alias="expectedReviewDigest", pattern=r"^[0-9a-f]{64}$")
    expected_base_version: int = Field(alias="expectedBaseVersion", ge=0)


class DraftView(_Body):
    draft_id: str = Field(alias="draftId")
    template_id: str = Field(alias="templateId")
    store_id: str | None = Field(alias="storeId")
    revision: int = Field(ge=1)
    base_version: int = Field(alias="baseVersion", ge=0)
    body: ManualPlanBody
    body_digest: str = Field(alias="bodyDigest", pattern=r"^[0-9a-f]{64}$")
    missing_fields: tuple[str, ...] = Field(alias="missingFields")
    is_effective_declaration: Literal[False] = Field(alias="isEffectiveDeclaration")


class StorePreviewView(_Body):
    store_id: str = Field(alias="storeId")
    layer: Literal["brand", "store", "none"]
    overridden: bool
    declaration_ref: str | None = Field(alias="declarationRef")
    content_sha256: str | None = Field(alias="contentSha256", pattern=r"^[0-9a-f]{64}$")


class ReviewItemView(_Body):
    item_id: str = Field(alias="itemId")
    maturity: Literal["M0"]
    can_block: Literal[False] = Field(alias="canBlock")


class _PublicationPreviewView(_Body):
    draft_id: str = Field(alias="draftId")
    review_id: str = Field(alias="reviewId")
    content_sha256: str = Field(alias="contentSha256", pattern=r"^[0-9a-f]{64}$")
    effective_from: datetime = Field(alias="effectiveFrom")
    application_scope: Literal["all_tenant_stores", "store"] = Field(alias="applicationScope")
    notification_store_ids: tuple[str, ...] = Field(alias="notificationStoreIds")
    in_flight_policy: Literal["keep", "switch"] = Field(alias="inFlightPolicy")
    stores: tuple[StorePreviewView, ...]


class SessionImpactView(_Body):
    session_id: str = Field(alias="sessionId")
    store_id: str = Field(alias="storeId")
    session_version: int = Field(alias="sessionVersion", ge=1)
    lifecycle: str
    business_date: str = Field(alias="businessDate")
    due_at: datetime = Field(alias="dueAt")
    declaration_ref: str = Field(alias="declarationRef")
    content_sha256: str = Field(alias="contentSha256", pattern=r"^[0-9a-f]{64}$")
    replacement_eligible: bool = Field(alias="replacementEligible")


class DraftReviewView(_PublicationPreviewView):
    draft_revision: int = Field(alias="draftRevision", ge=1)
    review_digest: str = Field(alias="reviewDigest", pattern=r"^[0-9a-f]{64}$")
    publication_version: int = Field(alias="publicationVersion", ge=1)
    store_id: str | None = Field(alias="storeId")
    items: tuple[ReviewItemView, ...]
    session_impact_digest: str | None = Field(
        default=None, alias="sessionImpactDigest", pattern=r"^[0-9a-f]{64}$"
    )
    session_impacts: tuple[SessionImpactView, ...] = Field(default=(), alias="sessionImpacts")
    replacements: tuple[SessionReplacementBody, ...] = ()
    switch_reason: str | None = Field(default=None, alias="switchReason")


class DraftPublicationView(_PublicationPreviewView):
    distribution_id: str = Field(alias="distributionId")
    template_id: str = Field(alias="templateId")
    template_version: int = Field(alias="templateVersion", ge=1)
    cancelled_session_ids: tuple[str, ...] = Field(alias="cancelledSessionIds")
    replacement_sessions: tuple[OperationSessionReplacementDTO, ...] = Field(
        default=(), alias="replacementSessions"
    )


def _draft_view(draft: WorkPlanDraft) -> DraftView:
    return DraftView.model_validate(
        {
            "draftId": draft.draft_id,
            "templateId": draft.template_id,
            "storeId": draft.store_id,
            "revision": draft.revision,
            "baseVersion": draft.base_version,
            "body": draft.body.payload(),
            "bodyDigest": draft.body.body_digest,
            "missingFields": draft.body.missing_fields(),
            "isEffectiveDeclaration": False,
        }
    )


def create_operation_standards_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: WorkPlanAuthoringPort | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/operations/standards", tags=["operation-standards"])

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(503, "identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "HQ identity unavailable"
        )

    def call(
        action: Callable[[WorkPlanAuthoringPort], _Result],
        *,
        missing_detail: str = "draft_not_found",
    ) -> _Result:
        if service is None:
            raise HTTPException(503, "headquarters_authoring_not_configured")
        try:
            return action(service)
        except (PermissionDenied, CrossTenantAccess) as exc:
            raise HTTPException(403, "forbidden") from exc
        except KeyError as exc:
            raise HTTPException(404, missing_detail) from exc
        except (WorkPlanDraftConflict, WorkPlanReviewConflict, UniqueViolation) as exc:
            raise HTTPException(409, "draft_or_review_changed") from exc
        except InvalidValue as exc:
            raise HTTPException(422, "invalid_or_incomplete_work_plan") from exc

    @router.get("/head", response_model=WorkPlanAuthoringHeadView)
    def head(
        request: Request,
        operation_kind: Annotated[str, Query(alias="operationKind", min_length=1, max_length=100)],
        store_id: Annotated[UUID | None, Query(alias="storeId")] = None,
    ) -> WorkPlanAuthoringHeadView:
        actor = identity(request)
        result = call(
            lambda authoring: authoring.head(
                actor,
                store_id=str(store_id) if store_id is not None else None,
                operation_kind=operation_kind,
            )
        )
        return WorkPlanAuthoringHeadView.model_validate(result)

    @router.get("/sources/{template_id}/{version}", response_model=WorkPlanAuthoringSourceView)
    def source(
        request: Request, template_id: UUID, version: Annotated[int, Path(ge=1)]
    ) -> WorkPlanAuthoringSourceView:
        actor = identity(request)
        result = call(
            lambda authoring: authoring.source(
                actor, template_id=str(template_id), version=version
            ),
            missing_detail="declaration_not_found",
        )
        return WorkPlanAuthoringSourceView.model_validate(result)

    @router.post("/drafts", status_code=201, response_model=DraftView)
    def create(request: Request, body: DraftCreate) -> DraftView:
        actor = identity(request)
        return _draft_view(
            call(
                lambda authoring: authoring.create(
                    actor,
                    draft_id=str(body.draft_id),
                    store_id=str(body.store_id) if body.store_id is not None else None,
                    expected_base_version=body.expected_base_version,
                    body=body.body.domain(),
                )
            )
        )

    @router.get("/drafts/{draft_id}", response_model=DraftView)
    def get(request: Request, draft_id: UUID) -> DraftView:
        actor = identity(request)
        return _draft_view(call(lambda authoring: authoring.get(actor, draft_id=str(draft_id))))

    @router.get(
        "/drafts/{draft_id}/publication",
        response_model=DraftPublicationView | None,
        response_model_exclude_unset=True,
    )
    def publication(request: Request, draft_id: UUID) -> DraftPublicationView | None:
        actor = identity(request)
        result = call(lambda authoring: authoring.publication(actor, draft_id=str(draft_id)))
        return None if result is None else DraftPublicationView.model_validate(result)

    @router.put("/drafts/{draft_id}", response_model=DraftView)
    def edit(request: Request, draft_id: UUID, body: DraftEdit) -> DraftView:
        actor = identity(request)
        return _draft_view(
            call(
                lambda authoring: authoring.edit(
                    actor,
                    draft_id=str(draft_id),
                    expected_revision=body.expected_revision,
                    body=body.body.domain(),
                )
            )
        )

    @router.post("/drafts/{draft_id}/reviews", status_code=201, response_model=DraftReviewView)
    def review(request: Request, draft_id: UUID, body: DraftReview) -> DraftReviewView:
        actor = identity(request)
        result = call(
            lambda authoring: authoring.review(
                actor,
                draft_id=str(draft_id),
                expected_revision=body.expected_revision,
                expected_body_digest=body.expected_body_digest,
                effective_from=body.effective_from,
                notification_store_ids=tuple(str(value) for value in body.notification_store_ids),
                in_flight_policy=body.in_flight_policy,
                expected_impact_digest=body.expected_impact_digest,
                replacements=tuple(item.domain() for item in body.replacements),
                switch_reason=body.switch_reason,
            )
        )
        return DraftReviewView.model_validate(result)

    @router.post(
        "/drafts/{draft_id}/publish",
        response_model=DraftPublicationView,
        response_model_exclude_unset=True,
    )
    def publish(request: Request, draft_id: UUID, body: DraftPublish) -> DraftPublicationView:
        actor = identity(request)
        result = call(
            lambda authoring: authoring.publish(
                actor,
                draft_id=str(draft_id),
                review_id=str(body.review_id),
                expected_draft_revision=body.expected_draft_revision,
                expected_review_digest=body.expected_review_digest,
                expected_base_version=body.expected_base_version,
            )
        )
        return DraftPublicationView.model_validate(result)

    return router
