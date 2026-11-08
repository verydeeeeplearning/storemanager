"""Private Task interaction settings; effect permissions remain unchanged."""

import logging
from dataclasses import asdict
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_interaction import ManagerInteraction
from src.domain.entities.manager_interaction import InteractionDefault, TaskInteraction
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import AgentRuntimeUnavailable, InvalidValue, PermissionDenied
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.manager_interaction")


class InteractionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    mode: Literal["autonomous", "collaborative"]
    expected_version: int = Field(ge=0, le=2147483647, strict=True)


class TaskInteractionDTO(BaseModel):
    interaction: TaskInteraction | None


class InteractionDefaultDTO(BaseModel):
    interaction: InteractionDefault | None


def create_manager_interaction_router(
    *,
    service: ManagerInteraction | None,
    identity_resolver: IdentityResolver | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager")

    def invoke(
        request: Request,
        response: Response,
        case_id: UUID | None,
        store_id: UUID,
        body: InteractionBody | None = None,
        key: str = "",
    ) -> dict:
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Vary"] = "Authorization"
        if service is None or identity_resolver is None:
            raise HTTPException(503, detail="interaction_not_configured")
        try:
            identity = resolve_http_product_identity(
                request, identity_resolver, _log, "interaction identity unavailable"
            )
            result: InteractionDefault | TaskInteraction | None
            if case_id is None:
                if body is None:
                    result = service.get_default(identity, store_id=str(store_id))
                else:
                    result = service.change_default(
                        identity,
                        store_id=str(store_id),
                        mode=body.mode,
                        expected_version=body.expected_version,
                        idempotency_key=key,
                    )
            elif body is None:
                result = service.get(identity, store_id=str(store_id), case_id=str(case_id))
            else:
                result = service.change(
                    identity,
                    store_id=str(store_id),
                    case_id=str(case_id),
                    mode=body.mode,
                    expected_version=body.expected_version,
                    idempotency_key=key,
                )
            return {"interaction": asdict(result) if result is not None else None}
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except ManagerContractConflict as exc:
            raise HTTPException(409, detail="interaction_changed") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_interaction") from exc
        except (AgentRuntimeUnavailable, DatabaseError) as exc:
            raise HTTPException(503, detail="interaction_unavailable") from exc

    @router.get("/cases/{case_id}/interaction", response_model=TaskInteractionDTO)
    def get(
        case_id: UUID, store_id: Annotated[UUID, Query()], request: Request, response: Response
    ) -> dict:
        return invoke(request, response, case_id, store_id)

    @router.patch("/cases/{case_id}/interaction", response_model=TaskInteractionDTO)
    def change(
        case_id: UUID,
        body: InteractionBody,
        request: Request,
        response: Response,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
    ) -> dict:
        return invoke(request, response, case_id, body.store_id, body, idempotency_key)

    @router.get("/interaction-default", response_model=InteractionDefaultDTO)
    def get_default(
        store_id: Annotated[UUID, Query()], request: Request, response: Response
    ) -> dict:
        return invoke(request, response, None, store_id)

    @router.patch("/interaction-default", response_model=InteractionDefaultDTO)
    def change_default(
        body: InteractionBody,
        request: Request,
        response: Response,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
        ],
    ) -> dict:
        return invoke(request, response, None, body.store_id, body, idempotency_key)

    return router
