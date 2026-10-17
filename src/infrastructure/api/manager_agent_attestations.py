"""Human review/confirmation of retained native work; no completion side effect."""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_agent_attestations import (
    ManagerCompletionConfirmationService,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_agent_attestation import ManagerAgentHumanAttestation
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.persistence.manager_case_repository import ManagerCaseConflict

_log = logging.getLogger("storeos.api.manager_attestations")


class ManagerCompletionConfirmationDTO(BaseModel):
    attestation_id: str
    confirmed: bool
    recorded_at: datetime


class ManagerCompletionReviewDTO(BaseModel):
    case_id: str
    store_id: str
    accepted_snapshot_id: str
    contract_hash: str
    case_version: int
    completion_conditions: list[str]
    human_confirmation_required: bool
    latest_confirmation: ManagerCompletionConfirmationDTO | None


class ManagerCompletionConfirmationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    accepted_snapshot_id: UUID
    contract_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_case_version: int = Field(strict=True, gt=0)
    confirmed: bool = Field(strict=True)


def _dto(value: ManagerAgentHumanAttestation) -> ManagerCompletionConfirmationDTO:
    return ManagerCompletionConfirmationDTO(
        attestation_id=value.attestation_id,
        confirmed=value.confirmed,
        recorded_at=value.recorded_at,
    )


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"


def create_manager_attestations_router(
    *,
    service: ManagerCompletionConfirmationService | None,
    identity_resolver: IdentityResolver | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager/cases", dependencies=[Depends(_private)])

    def authorized(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(503, detail="identity_not_configured")
        identity = resolve_http_product_identity(
            request, identity_resolver, _log, "completion identity unavailable"
        )
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise HTTPException(403, detail="forbidden")
        if service is None:
            raise HTTPException(503, detail="completion_confirmation_not_configured")
        return identity

    @router.get("/{case_id}/completion-attestation", response_model=ManagerCompletionReviewDTO)
    def review(
        request: Request, case_id: UUID, store_id: Annotated[UUID, Query()]
    ) -> ManagerCompletionReviewDTO:
        identity = authorized(request)
        if set(request.query_params) - {"store_id"}:
            raise HTTPException(422, detail="invalid_completion_confirmation")
        try:
            assert service is not None
            value = service.review(identity, store_id=str(store_id), case_id=str(case_id))
            payload = asdict(value)
            payload["latest_confirmation"] = (
                _dto(value.latest_confirmation) if value.latest_confirmation else None
            )
            return ManagerCompletionReviewDTO.model_validate(payload)
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except KeyError as exc:
            raise HTTPException(404, detail="case_not_found") from exc
        except (DatabaseError, ManagerCaseConflict) as exc:
            raise HTTPException(503, detail="completion_confirmation_unavailable") from exc

    @router.post(
        "/{case_id}/completion-attestation", response_model=ManagerCompletionConfirmationDTO
    )
    def confirm(
        request: Request,
        case_id: UUID,
        body: ManagerCompletionConfirmationBody,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=8, max_length=200)
        ],
    ) -> ManagerCompletionConfirmationDTO:
        identity = authorized(request)
        if request.query_params:
            raise HTTPException(422, detail="invalid_completion_confirmation")
        try:
            assert service is not None
            return _dto(
                service.confirm(
                    identity,
                    case_id=str(case_id),
                    store_id=str(body.store_id),
                    accepted_snapshot_id=str(body.accepted_snapshot_id),
                    contract_hash=body.contract_hash,
                    expected_case_version=body.expected_case_version,
                    confirmed=body.confirmed,
                    idempotency_key=idempotency_key,
                )
            )
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except (ManagerContractConflict, ManagerCaseConflict) as exc:
            raise HTTPException(409, detail="completion_confirmation_conflict") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_completion_confirmation") from exc
        except KeyError as exc:
            raise HTTPException(404, detail="case_not_found") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="completion_confirmation_unavailable") from exc

    return router
