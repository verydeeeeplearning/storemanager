"""Read-only activity HTTP surface with fixed labels and verified existing links."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel

from src.application.use_cases.manager_activity import ManagerActivityService
from src.domain.entities.manager_activity import ActivityKind
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.manager_activity")


class ManagerActivityEntryDTO(BaseModel):
    entry_id: str
    kind: ActivityKind
    store_id: str
    occurred_at: datetime
    label: str
    status: str
    scheduled_for: datetime | None
    case_id: str | None
    approval_id: str | None


class ManagerActivityPageDTO(BaseModel):
    items: list[ManagerActivityEntryDTO]
    next_cursor: str | None
    as_of: datetime


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"


def create_manager_activity_router(
    *, service: ManagerActivityService | None, identity_resolver: IdentityResolver | None
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager/activity", dependencies=[Depends(_private)])

    @router.get("", response_model=ManagerActivityPageDTO)
    def activity(
        request: Request,
        store_id: Annotated[UUID, Query()],
        cursor: Annotated[str | None, Query(min_length=1, max_length=2048)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> ManagerActivityPageDTO:
        if identity_resolver is None:
            raise HTTPException(503, detail="identity_not_configured")
        identity = resolve_http_product_identity(
            request, identity_resolver, _log, "activity identity unavailable"
        )
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise HTTPException(403, detail="forbidden")
        if service is None:
            raise HTTPException(503, detail="activity_not_configured")
        if set(request.query_params) - {"store_id", "cursor", "limit"}:
            raise HTTPException(422, detail="invalid_activity")
        try:
            page = service.list(identity, store_id=str(store_id), cursor=cursor, limit=limit)
            return ManagerActivityPageDTO(
                items=[
                    ManagerActivityEntryDTO(
                        entry_id=item.entry_id,
                        kind=item.kind,
                        store_id=item.store_id,
                        occurred_at=item.occurred_at,
                        label=item.label,
                        status=item.status,
                        scheduled_for=item.scheduled_for,
                        case_id=item.case_id,
                        approval_id=item.approval_id,
                    )
                    for item in page.items
                ],
                next_cursor=page.next_cursor,
                as_of=page.as_of,
            )
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_activity") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="activity_unavailable") from exc

    return router
