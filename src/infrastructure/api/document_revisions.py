"""Authenticated source linking, explicit document revisions and human decisions."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Annotated, Any, Literal, TypeVar
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.document_revision import DocumentRevisionConflict
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import DocumentRevisionPort
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger(__name__)
_Result = TypeVar("_Result")
PageIndex = Annotated[StrictInt, Field(ge=0, lt=10000)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class _Body(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class SourceLink(_Body):
    template_id: UUID = Field(alias="templateId")
    template_version: int = Field(alias="templateVersion", ge=1, strict=True)
    item_id: str = Field(alias="itemId", min_length=1, max_length=100)
    track_id: UUID = Field(alias="trackId")
    page_idx: PageIndex = Field(alias="pageIndex")
    manifest_digest: Digest = Field(alias="manifestDigest")


class RevisionSubmission(_Body):
    revision_id: UUID = Field(alias="revisionId")
    old_track_id: UUID = Field(alias="oldTrackId")
    new_track_id: UUID = Field(alias="newTrackId")
    old_digest: Digest = Field(alias="oldDigest")
    new_digest: Digest = Field(alias="newDigest")
    page_mapping: tuple[tuple[PageIndex, PageIndex], ...] = Field(
        alias="pageMapping",
        min_length=1,
        max_length=10000,
    )


class ReviewDecision(_Body):
    decision_id: UUID = Field(alias="decisionId")
    decision: Literal["keep", "replace"]
    reason: str = Field(min_length=1, max_length=2000)
    publication_draft_id: UUID | None = Field(default=None, alias="publicationDraftId")


class DocumentSummary(_Body):
    title: str
    uploaded_at: str = Field(alias="uploadedAt")
    track_id: str = Field(alias="trackId")
    doc_id: str = Field(alias="docId")
    store_id: str | None = Field(alias="storeId")
    content_type: str = Field(alias="contentType")
    manifest_digest: Digest = Field(alias="manifestDigest")
    page_count: int = Field(alias="pageCount", ge=1)


class RevisionRequestView(_Body):
    revision_id: str = Field(alias="revisionId")
    state: Literal["pending", "processed", "failed"]
    opened_review_ids: list[str] = Field(alias="openedReviewIds")
    error: str | None


def create_document_revision_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: DocumentRevisionPort | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/operations/standard-revisions", tags=["standard-revisions"])

    def identity(request: Request, response: Response) -> ProductIdentity:
        response.headers["Cache-Control"] = "no-store"
        if identity_resolver is None:
            raise HTTPException(503, "identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "document review identity unavailable"
        )

    def call(action: Callable[[DocumentRevisionPort], _Result]) -> _Result:
        if service is None:
            raise HTTPException(503, "document_revision_not_configured")
        try:
            return action(service)
        except (PermissionDenied, CrossTenantAccess) as exc:
            raise HTTPException(403, "forbidden") from exc
        except KeyError as exc:
            raise HTTPException(404, "document_or_review_not_found") from exc
        except (DocumentRevisionConflict, UniqueViolation) as exc:
            raise HTTPException(409, "document_or_review_changed") from exc
        except InvalidValue as exc:
            raise HTTPException(422, "invalid_document_revision") from exc

    @router.get("/documents", response_model=list[DocumentSummary])
    def documents(request: Request, response: Response):
        actor = identity(request, response)
        return call(lambda service: service.documents(actor))

    @router.get("/documents/{track_id}")
    def document(request: Request, response: Response, track_id: UUID) -> dict[str, Any]:
        actor = identity(request, response)
        return call(lambda service: service.document(actor, track_id=str(track_id)))

    @router.post("/sources", status_code=201)
    def link_source(request: Request, response: Response, body: SourceLink) -> dict[str, Any]:
        actor = identity(request, response)
        return call(
            lambda service: service.link_source(
                actor,
                template_id=str(body.template_id),
                template_version=body.template_version,
                item_id=body.item_id,
                track_id=str(body.track_id),
                page_idx=body.page_idx,
                manifest_digest=body.manifest_digest,
            )
        )

    @router.get("/requests", response_model=list[RevisionRequestView])
    def requests(request: Request, response: Response):
        actor = identity(request, response)
        return call(lambda service: service.requests(actor))

    @router.post("/requests", status_code=202, response_model=RevisionRequestView)
    def submit(request: Request, response: Response, body: RevisionSubmission):
        actor = identity(request, response)
        return call(
            lambda service: service.submit(
                actor,
                revision_id=str(body.revision_id),
                old_track_id=str(body.old_track_id),
                new_track_id=str(body.new_track_id),
                old_digest=body.old_digest,
                new_digest=body.new_digest,
                page_mapping=body.page_mapping,
            )
        )

    @router.get("/reviews")
    def reviews(request: Request, response: Response) -> tuple[dict[str, Any], ...]:
        actor = identity(request, response)
        return call(lambda service: service.reviews(actor))

    @router.get("/withdrawn-sources")
    def withdrawn_sources(request: Request, response: Response) -> tuple[dict[str, Any], ...]:
        """삭제된 문서를 근거로 삼았던 기준 항목('출처 삭제됨')."""
        actor = identity(request, response)
        return call(lambda service: service.withdrawn_sources(actor))

    @router.post("/reviews/{review_id}/decisions")
    def decide(
        request: Request, response: Response, review_id: UUID, body: ReviewDecision
    ) -> dict[str, Any]:
        actor = identity(request, response)
        return call(
            lambda service: service.decide(
                actor,
                review_id=str(review_id),
                decision_id=str(body.decision_id),
                decision=body.decision,
                reason=body.reason,
                publication_draft_id=(
                    str(body.publication_draft_id) if body.publication_draft_id else None
                ),
            )
        )

    @router.get("/reviews/{review_id}/successor")
    def successor(request: Request, response: Response, review_id: UUID) -> dict[str, Any] | None:
        actor = identity(request, response)
        return call(lambda service: service.successor(actor, review_id=str(review_id)))

    return router
