"""Native repeating responsibilities: shared metadata, acceptor-only review, one-way stop."""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_native_responsibilities import (
    ManagerNativeResponsibilities,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.persistence.manager_case_repository import ManagerCaseConflict

_log = logging.getLogger("storeos.api.manager_responsibilities")


class ManagerResponsibilityRoundDTO(BaseModel):
    round_id: str
    ordinal: int
    slot_at: datetime
    business_date: date
    child_case_id: str
    child_lifecycle: str


class ManagerResponsibilityReviewDTO(BaseModel):
    work_summary: str
    completion_conditions: list[str]


class ManagerResponsibilityDTO(BaseModel):
    responsibility_id: str
    store_id: str
    feature_id: str
    state: Literal["active", "stopped"]
    phase: Literal["running", "ended", "stopped"]
    version: int
    stop_epoch: int
    starts_at: datetime
    ends_at: datetime
    recurrence_seconds: int
    created_at: datetime
    next_round_at: datetime | None
    last_round_at: datetime | None
    stopped_at: datetime | None
    rounds: list[ManagerResponsibilityRoundDTO]
    can_view_review: bool
    review: ManagerResponsibilityReviewDTO | None


class ManagerResponsibilityPageDTO(BaseModel):
    items: list[ManagerResponsibilityDTO]


class ManagerResponsibilityStopBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    expected_version: int = Field(strict=True, ge=1)
    expected_stop_epoch: int = Field(strict=True, ge=0)


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"


def create_manager_responsibilities_router(
    *,
    service: ManagerNativeResponsibilities | None,
    identity_resolver: IdentityResolver | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager/responsibilities", dependencies=[Depends(_private)])

    def authorized(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(503, detail="identity_not_configured")
        identity = resolve_http_product_identity(
            request, identity_resolver, _log, "responsibility identity unavailable"
        )
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise HTTPException(403, detail="forbidden")
        if service is None:
            raise HTTPException(503, detail="responsibilities_not_configured")
        return identity

    def only_store(request: Request) -> None:
        if set(request.query_params) - {"store_id"}:
            raise HTTPException(422, detail="invalid_responsibility")

    @router.get("", response_model=ManagerResponsibilityPageDTO)
    def listing(
        request: Request, store_id: Annotated[UUID, Query()]
    ) -> ManagerResponsibilityPageDTO:
        identity = authorized(request)
        only_store(request)
        try:
            assert service is not None
            return ManagerResponsibilityPageDTO(
                items=[
                    ManagerResponsibilityDTO.model_validate(asdict(item))
                    for item in service.list(identity, store_id=str(store_id))
                ]
            )
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_responsibility") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="responsibilities_unavailable") from exc

    @router.get("/{responsibility_id}", response_model=ManagerResponsibilityDTO)
    def detail(
        request: Request, responsibility_id: UUID, store_id: Annotated[UUID, Query()]
    ) -> ManagerResponsibilityDTO:
        identity = authorized(request)
        only_store(request)
        try:
            assert service is not None
            value = service.get(identity, str(responsibility_id), store_id=str(store_id))
            return ManagerResponsibilityDTO.model_validate(asdict(value))
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_responsibility") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="responsibilities_unavailable") from exc

    @router.post("/{responsibility_id}/stop", response_model=ManagerResponsibilityDTO)
    def stop(
        request: Request,
        responsibility_id: UUID,
        body: ManagerResponsibilityStopBody,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=8, max_length=200)
        ],
    ) -> ManagerResponsibilityDTO:
        identity = authorized(request)
        if request.query_params:
            raise HTTPException(422, detail="invalid_responsibility")
        try:
            assert service is not None
            value = service.stop(
                identity,
                str(responsibility_id),
                store_id=str(body.store_id),
                expected_version=body.expected_version,
                expected_stop_epoch=body.expected_stop_epoch,
                idempotency_key=idempotency_key,
            )
            return ManagerResponsibilityDTO.model_validate(asdict(value))
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except (ManagerContractConflict, ManagerCaseConflict, IllegalTransition) as exc:
            raise HTTPException(409, detail="responsibility_conflict") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_responsibility") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="responsibilities_unavailable") from exc

    @router.post("/{responsibility_id}/resume", response_model=ManagerResponsibilityDTO)
    def resume(
        request: Request, responsibility_id: UUID, store_id: Annotated[UUID, Query()]
    ) -> ManagerResponsibilityDTO:
        identity = authorized(request)
        only_store(request)
        try:
            assert service is not None
            service.resume(identity, str(responsibility_id), store_id=str(store_id))
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except IllegalTransition as exc:
            raise HTTPException(409, detail="responsibility_cannot_resume") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="responsibilities_unavailable") from exc
        raise HTTPException(409, detail="responsibility_cannot_resume")

    return router
