"""HQ distribution inbox and actor-attributed receipt HTTP contract (PLAN_66 HQ-02).

A receipt means the actor acknowledged this pinned distribution. It never marks
work complete, confirms a standard, or grants M2 blocking authority.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Literal, TypeVar
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import DeclarationInboxPort
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.declaration_contracts import (
    DeclarationSnapshotView as DeclarationSnapshotView,
)
from src.infrastructure.persistence.declaration_inbox import DeclarationInboxConflict

_log = logging.getLogger(__name__)
_Result = TypeVar("_Result")
_SHA256 = r"^[0-9a-f]{64}$"


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class DistributionHeaderView(_Model):
    distribution_id: str = Field(alias="distributionId")
    template_id: str = Field(alias="templateId")
    template_version: int = Field(alias="templateVersion", ge=1)
    content_sha256: str = Field(alias="contentSha256", pattern=_SHA256)
    operation_kind: str = Field(alias="operationKind")
    application_scope: Literal["all_tenant_stores", "store"] = Field(alias="applicationScope")
    declaration_store_id: str | None = Field(default=None, alias="declarationStoreId")
    effective_from: datetime = Field(alias="effectiveFrom")
    distributed_at: datetime = Field(alias="distributedAt")
    distributed_by: str = Field(alias="distributedBy")
    effectivity: Literal["scheduled", "effective"]
    acknowledgement_scope: Literal["distribution_receipt"] = Field(alias="acknowledgementScope")


class DistributionSummaryView(DistributionHeaderView):
    recipient_store_count: int = Field(alias="recipientStoreCount", ge=0)
    confirmed_store_count: int = Field(alias="confirmedStoreCount", ge=0)
    unconfirmed_store_count: int = Field(alias="unconfirmedStoreCount", ge=0)
    legacy_unattributed_count: int = Field(alias="legacyUnattributedCount", ge=0)


class DistributionPageView(_Model):
    items: tuple[DistributionSummaryView, ...]
    next_cursor: str | None = Field(default=None, alias="nextCursor")
    observed_at: datetime = Field(alias="observedAt")


class DistributionAcknowledgementView(_Model):
    receipt_id: str = Field(alias="receiptId")
    distribution_id: str = Field(alias="distributionId")
    store_id: str = Field(alias="storeId")
    actor_id: str = Field(alias="actorId")
    actor_role: Literal["owner", "hq_admin", "store_manager", "staff"] = Field(alias="actorRole")
    membership_id: str = Field(alias="membershipId")
    membership_store_id: str | None = Field(default=None, alias="membershipStoreId")
    confirmed_at: datetime = Field(alias="confirmedAt")
    content_sha256: str = Field(alias="contentSha256", pattern=_SHA256)
    scope: Literal["distribution_receipt"]


class DistributionTargetView(_Model):
    store_id: str = Field(alias="storeId")
    receipt_state: Literal["unconfirmed", "confirmed", "legacy_unattributed"] = Field(
        alias="receiptState"
    )
    first_confirmation: DistributionAcknowledgementView | None = Field(
        default=None, alias="firstConfirmation"
    )
    my_confirmation: DistributionAcknowledgementView | None = Field(
        default=None, alias="myConfirmation"
    )
    confirmation_count: int = Field(alias="confirmationCount", ge=0)
    legacy_reached_at: datetime | None = Field(default=None, alias="legacyReachedAt")
    can_acknowledge: bool = Field(alias="canAcknowledge")


class DistributionInboxItemView(_Model):
    distribution: DistributionHeaderView
    receipt: DistributionTargetView


class DistributionInboxPageView(_Model):
    store_id: str = Field(alias="storeId")
    items: tuple[DistributionInboxItemView, ...]
    next_cursor: str | None = Field(default=None, alias="nextCursor")
    observed_at: datetime = Field(alias="observedAt")


class DistributionDetailView(_Model):
    distribution: DistributionHeaderView
    targets: tuple[DistributionTargetView, ...]
    observed_at: datetime = Field(alias="observedAt")
    declaration: DeclarationSnapshotView


class DistributionAcknowledgementsPageView(_Model):
    distribution_id: str = Field(alias="distributionId")
    store_id: str = Field(alias="storeId")
    items: tuple[DistributionAcknowledgementView, ...]
    next_cursor: str | None = Field(default=None, alias="nextCursor")


class DistributionAcknowledgeBody(_Model):
    store_id: UUID = Field(alias="storeId")
    expected_content_sha256: str = Field(alias="expectedContentSha256", pattern=_SHA256)


def create_declaration_inbox_router(
    *, identity_resolver: IdentityResolver | None, service: DeclarationInboxPort | None
) -> APIRouter:
    router = APIRouter(prefix="/v1/operations", tags=["declaration-inbox"])

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(503, "identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "HQ inbox identity unavailable"
        )

    def call(action: Callable[[DeclarationInboxPort], _Result]) -> _Result:
        if service is None:
            raise HTTPException(503, "declaration_inbox_not_configured")
        try:
            return action(service)
        except (PermissionDenied, CrossTenantAccess) as exc:
            raise HTTPException(403, "forbidden") from exc
        except KeyError as exc:
            raise HTTPException(404, "distribution_not_found") from exc
        except (DeclarationInboxConflict, UniqueViolation) as exc:
            raise HTTPException(409, "distribution_receipt_conflict") from exc
        except InvalidValue as exc:
            raise HTTPException(422, "invalid_distribution_request") from exc

    @router.get("/distributions", response_model=DistributionPageView)
    def list_distributions(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
    ) -> DistributionPageView:
        actor = identity(request)
        return DistributionPageView.model_validate(
            call(lambda inbox: inbox.list_distributions(actor, limit=limit, cursor=cursor))
        )

    @router.get("/distribution-inbox", response_model=DistributionInboxPageView)
    def store_inbox(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
    ) -> DistributionInboxPageView:
        actor = identity(request)
        return DistributionInboxPageView.model_validate(
            call(
                lambda inbox: inbox.store_inbox(
                    actor, store_id=str(store_id), limit=limit, cursor=cursor
                )
            )
        )

    @router.get("/distributions/{distribution_id}", response_model=DistributionDetailView)
    def detail(
        request: Request,
        distribution_id: UUID,
        store_id: Annotated[UUID | None, Query(alias="storeId")] = None,
    ) -> DistributionDetailView:
        actor = identity(request)
        return DistributionDetailView.model_validate(
            call(
                lambda inbox: inbox.detail(
                    actor,
                    distribution_id=str(distribution_id),
                    store_id=str(store_id) if store_id is not None else None,
                )
            )
        )

    @router.get(
        "/distributions/{distribution_id}/acknowledgements",
        response_model=DistributionAcknowledgementsPageView,
    )
    def acknowledgements(
        request: Request,
        distribution_id: UUID,
        store_id: Annotated[UUID, Query(alias="storeId")],
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
    ) -> DistributionAcknowledgementsPageView:
        actor = identity(request)
        return DistributionAcknowledgementsPageView.model_validate(
            call(
                lambda inbox: inbox.acknowledgements(
                    actor,
                    distribution_id=str(distribution_id),
                    store_id=str(store_id),
                    limit=limit,
                    cursor=cursor,
                )
            )
        )

    @router.post(
        "/distributions/{distribution_id}/acknowledgements",
        response_model=DistributionAcknowledgementView,
    )
    def acknowledge(
        request: Request, distribution_id: UUID, body: DistributionAcknowledgeBody
    ) -> DistributionAcknowledgementView:
        actor = identity(request)
        return DistributionAcknowledgementView.model_validate(
            call(
                lambda inbox: inbox.acknowledge(
                    actor,
                    distribution_id=str(distribution_id),
                    store_id=str(body.store_id),
                    expected_content_sha256=body.expected_content_sha256,
                )
            )
        )

    return router
