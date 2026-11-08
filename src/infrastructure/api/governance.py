"""HTTP control surface for PLAN_66 GOV-01~03 governance ledgers."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import Annotated, Literal, NoReturn
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.api.auth import (
    IdentityResolver,
    resolve_http_product_identity,
)
from src.infrastructure.governance.store import (
    GovernanceConflict,
    GovernanceExecutionUnavailable,
    GovernanceNotFound,
    GovernanceReturnReplacementUnavailable,
    PostgresGovernanceService,
)

_log = logging.getLogger("storeos.api.governance")


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class ConsentTermBody(_Model):
    purpose: str = Field(min_length=1, max_length=200)
    channel: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=100)
    content_digest: str = Field(alias="contentDigest", min_length=64, max_length=64)
    source_ref: str = Field(alias="sourceRef", min_length=1, max_length=500)
    approval_ref: str = Field(alias="approvalRef", min_length=1, max_length=500)
    approved_at: datetime = Field(alias="approvedAt")
    approval_state: Literal["approved", "retired"] = Field(
        default="approved", alias="approvalState"
    )


class ConsentEventBody(_Model):
    subject_id: str = Field(alias="subjectId", min_length=1, max_length=200)
    purpose: str = Field(min_length=1, max_length=200)
    channel: str = Field(min_length=1, max_length=100)
    terms_version: str = Field(alias="termsVersion", min_length=1, max_length=100)
    event_type: Literal["granted", "revoked", "objected"] = Field(alias="eventType")
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)
    content_digest: str | None = Field(
        default=None, alias="contentDigest", min_length=64, max_length=64
    )
    expected_event_id: UUID | None = Field(default=None, alias="expectedEventId")


class StoreOffboardingBody(_Model):
    store_id: UUID = Field(alias="storeId")
    effective_at: datetime = Field(alias="effectiveAt")
    return_cutoff_at: datetime = Field(alias="returnCutoffAt")
    return_kinds: list[str] = Field(alias="returnKinds", min_length=1, max_length=50)
    authority_ref: str = Field(alias="authorityRef", min_length=1, max_length=500)


class PurgePlanBody(_Model):
    scope_kind: Literal["store", "tenant"] = Field(alias="scopeKind")
    store_id: UUID | None = Field(default=None, alias="storeId")
    legal_hold_state: Literal["clear", "held", "unknown"] = Field(alias="legalHoldState")
    legal_hold_ref: str | None = Field(default=None, alias="legalHoldRef", max_length=500)
    resource_kinds: list[str] = Field(alias="resourceKinds", min_length=1, max_length=50)
    authority_ref: str = Field(alias="authorityRef", min_length=1, max_length=500)


class PurgeOutcomeBody(_Model):
    status: Literal["held", "failed"]
    error: str | None = Field(default=None, max_length=500)


class PurgeApprovalBody(_Model):
    manifest_digest: str = Field(alias="manifestDigest", min_length=64, max_length=64)
    approval_ref: str = Field(alias="approvalRef", min_length=1, max_length=500)


class PurgeExecuteBody(_Model):
    batch_size: int = Field(default=50, alias="batchSize", ge=1, le=100, strict=True)


class ReturnArtifactBody(_Model):
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)


def create_governance_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresGovernanceService | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/governance")

    def _identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "governance identity verification unavailable",
        )

    def _configured() -> PostgresGovernanceService:
        if service is None:
            raise HTTPException(status_code=503, detail="governance_not_configured")
        return service

    def _translate(exc: Exception) -> NoReturn:
        if isinstance(exc, GovernanceReturnReplacementUnavailable):
            raise HTTPException(
                status_code=503, detail="return_replacement_not_configured"
            ) from exc
        if isinstance(exc, GovernanceExecutionUnavailable):
            raise HTTPException(status_code=503, detail="purge_execution_not_configured") from exc
        if isinstance(exc, GovernanceNotFound):
            raise HTTPException(status_code=404, detail="governance_record_not_found") from exc
        if isinstance(exc, (GovernanceConflict, IllegalTransition)):
            raise HTTPException(status_code=409, detail="governance_transition_conflict") from exc
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue | ValueError):
            raise HTTPException(status_code=422, detail="invalid_governance_input") from exc
        raise exc

    @router.post("/consent-terms", status_code=status.HTTP_201_CREATED)
    def create_consent_term(body: ConsentTermBody, request: Request) -> dict[str, object]:
        try:
            item = _configured().create_consent_term(
                _identity(request),
                purpose=body.purpose,
                channel=body.channel,
                version=body.version,
                content_digest=body.content_digest,
                source_ref=body.source_ref,
                approval_ref=body.approval_ref,
                approved_at=body.approved_at,
                approval_state=body.approval_state,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/consent-terms")
    def list_consent_terms(
        request: Request,
        purpose: Annotated[str | None, Query(max_length=200)] = None,
        channel: Annotated[str | None, Query(max_length=100)] = None,
    ) -> dict[str, object]:
        try:
            items = _configured().list_consent_terms(
                _identity(request), purpose=purpose, channel=channel
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/consent-events", status_code=status.HTTP_201_CREATED)
    def append_consent_event(body: ConsentEventBody, request: Request) -> dict[str, object]:
        try:
            item = _configured().append_consent_event(
                _identity(request),
                subject_id=body.subject_id,
                purpose=body.purpose,
                channel=body.channel,
                terms_version=body.terms_version,
                event_type=body.event_type,
                idempotency_key=body.idempotency_key,
                content_digest=body.content_digest,
                expected_event_id=str(body.expected_event_id) if body.expected_event_id else None,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/consent-events")
    def list_consent_events(
        request: Request,
        subject_id: Annotated[str | None, Query(alias="subjectId", max_length=200)] = None,
    ) -> dict[str, object]:
        try:
            items = _configured().list_consent_events(_identity(request), subject_id=subject_id)
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/consent-current")
    def current_consent(
        request: Request,
        subject_id: Annotated[str, Query(alias="subjectId", min_length=1, max_length=200)],
        purpose: Annotated[str, Query(min_length=1, max_length=200)],
        channel: Annotated[str, Query(min_length=1, max_length=100)],
    ) -> dict[str, object]:
        try:
            item = _configured().current_consent(
                _identity(request), subject_id=subject_id, purpose=purpose, channel=channel
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/offboarding", status_code=status.HTTP_201_CREATED)
    def request_offboarding(body: StoreOffboardingBody, request: Request) -> dict[str, object]:
        try:
            item = _configured().request_store_offboarding(
                _identity(request),
                store_id=str(body.store_id),
                effective_at=body.effective_at,
                return_cutoff_at=body.return_cutoff_at,
                return_kinds=body.return_kinds,
                authority_ref=body.authority_ref,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.post("/offboarding/{request_id}/approve")
    def approve_offboarding(request_id: UUID, request: Request) -> dict[str, object]:
        try:
            item = _configured().approve_store_offboarding(_identity(request), str(request_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/offboarding/{request_id}/effective")
    def activate_offboarding(request_id: UUID, request: Request) -> dict[str, object]:
        try:
            item = _configured().activate_store_offboarding(_identity(request), str(request_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.get("/offboarding/{request_id}")
    def get_offboarding(request_id: UUID, request: Request) -> dict[str, object]:
        try:
            item = _configured().get_store_offboarding(_identity(request), str(request_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/offboarding/{request_id}/replacement", status_code=201)
    def replace_return_scope(request: Request, request_id: UUID):
        try:
            item = _configured().replace_store_return_scope(_identity(request), str(request_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "requested", "item": item}

    @router.get("/offboarding")
    def list_offboarding(request: Request, store_id: Annotated[UUID, Query(alias="storeId")]):
        try:
            items = _configured().list_store_offboardings(
                _identity(request), store_id=str(store_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/offboarding/{request_id}/artifacts", status_code=201)
    def prepare_return_artifact(request: Request, request_id: UUID, body: ReturnArtifactBody):
        try:
            item = _configured().prepare_return_artifact(
                _identity(request),
                str(request_id),
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "prepared", "item": item}

    @router.get("/offboarding/{request_id}/artifacts/{artifact_id}")
    def download_return_artifact(request: Request, request_id: UUID, artifact_id: UUID):
        try:
            data = _configured().download_return_artifact(
                _identity(request), str(request_id), str(artifact_id)
            )
        except Exception as exc:
            _translate(exc)
        return Response(
            data,
            media_type="application/json",
            headers={
                "Cache-Control": "no-store",
                "X-Content-SHA256": hashlib.sha256(data).hexdigest(),
                "Content-Disposition": f'attachment; filename="store-return-{artifact_id}.json"',
            },
        )

    @router.post("/offboarding/{request_id}/exported")
    def mark_offboarding_exported(
        request_id: UUID, request: Request, artifact_ref: str = Query(alias="artifactRef")
    ) -> dict[str, object]:
        try:
            item = _configured().mark_offboarding_exported(
                _identity(request), str(request_id), artifact_ref=artifact_ref
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/purge", status_code=status.HTTP_201_CREATED)
    def plan_purge(body: PurgePlanBody, request: Request) -> dict[str, object]:
        try:
            item = _configured().plan_purge(
                _identity(request),
                scope_kind=body.scope_kind,
                store_id=str(body.store_id) if body.store_id else None,
                legal_hold_state=body.legal_hold_state,
                legal_hold_ref=body.legal_hold_ref,
                resource_kinds=body.resource_kinds,
                authority_ref=body.authority_ref,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/purge/{request_id}")
    def get_purge(request_id: UUID, request: Request) -> dict[str, object]:
        try:
            item = _configured().get_purge(_identity(request), str(request_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/purge/{request_id}/approve")
    def approve_purge(
        request_id: UUID, body: PurgeApprovalBody, request: Request
    ) -> dict[str, object]:
        try:
            item = _configured().approve_purge(
                _identity(request),
                str(request_id),
                manifest_digest=body.manifest_digest,
                approval_ref=body.approval_ref,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/purge/{request_id}/execute")
    def execute_purge(
        request_id: UUID, body: PurgeExecuteBody, request: Request
    ) -> dict[str, object]:
        try:
            item = _configured().execute_purge(
                _identity(request), str(request_id), batch_size=body.batch_size
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/purge/{request_id}/items/{item_id}")
    def record_purge_outcome(
        request_id: UUID, item_id: UUID, body: PurgeOutcomeBody, request: Request
    ) -> dict[str, object]:
        try:
            item = _configured().record_purge_outcome(
                _identity(request),
                str(request_id),
                str(item_id),
                status=body.status,
                error=body.error,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/purge/{request_id}/reconcile")
    def reconcile_purge(request_id: UUID, request: Request) -> dict[str, object]:
        try:
            item = _configured().reconcile_purge(_identity(request), str(request_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.post("/purge/{request_id}/retry")
    def retry_purge(request_id: UUID, request: Request) -> dict[str, object]:
        try:
            item = _configured().retry_purge(_identity(request), str(request_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    return router


__all__ = ["create_governance_router"]
