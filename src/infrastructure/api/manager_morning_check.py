"""아침 점검 설정: 매장 관리자는 읽고, owner와 hq_admin만 정합니다 (사용자 결정 D2-10)."""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_morning_check import (
    ManagerMorningCheck,
    MorningCheckFeatureUnavailable,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_morning_check import (
    MORNING_BUDGET_SYSTEM_CEILING_KRW,
    MORNING_CHECK_FIRST_MINUTE,
    MORNING_CHECK_LAST_MINUTE,
    MORNING_CHECK_STEP_MINUTES,
    MORNING_ROLES,
    MorningCheckInvalid,
    MorningCheckNotSetUp,
    format_check_time,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.interfaces.ports.manager_morning_check import MorningCheckView
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.persistence.manager_case_repository import ManagerCaseConflict

_log = logging.getLogger("storeos.api.manager_morning_check")
_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager"})


class ManagerMorningLastCheckDTO(BaseModel):
    business_date: date
    outcome: Literal["opened", "budget_exhausted"]


class ManagerMorningLimitsDTO(BaseModel):
    """화면이 고를 수 있는 값의 범위. 서버가 같은 범위로 다시 검증합니다."""

    earliest_time: str
    latest_time: str
    step_minutes: int
    max_monthly_budget_krw: int


class ManagerMorningCheckDTO(BaseModel):
    store_id: str
    configured: bool
    state: Literal["on", "off"]
    version: int
    epoch: int
    check_time: str | None
    next_check_time: str | None
    next_check_from: date | None
    starts_on: date | None
    monthly_budget_krw: int | None
    spent_krw: int
    last_check: ManagerMorningLastCheckDTO | None
    changed_at: datetime | None
    changed_by_role: Literal["owner", "hq_admin"] | None
    changed_by_self: bool
    basis_confirmed_at: datetime | None
    basis_confirmed_role: Literal["owner", "hq_admin"] | None
    basis_confirmed_by_self: bool
    can_change: bool
    feature_available: bool
    limits: ManagerMorningLimitsDTO


class ManagerMorningCheckBody(BaseModel):
    """점주의 저장 요청. 켤 때는 시각, 월 비용 한도, 근거·동의 확인이 모두 있어야 합니다."""

    model_config = ConfigDict(extra="forbid")
    store_id: UUID
    enabled: bool = Field(strict=True)
    check_time: str | None = Field(default=None, max_length=5)
    monthly_budget_krw: int | None = Field(default=None, strict=True)
    basis_confirmed: bool = Field(default=False, strict=True)
    expected_version: int = Field(strict=True, ge=0)
    expected_epoch: int = Field(strict=True, ge=0)


_LIMITS = ManagerMorningLimitsDTO(
    earliest_time=format_check_time(MORNING_CHECK_FIRST_MINUTE),
    latest_time=format_check_time(MORNING_CHECK_LAST_MINUTE),
    step_minutes=MORNING_CHECK_STEP_MINUTES,
    max_monthly_budget_krw=MORNING_BUDGET_SYSTEM_CEILING_KRW,
)


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"


def create_manager_morning_check_router(
    *,
    service: ManagerMorningCheck | None,
    identity_resolver: IdentityResolver | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager/morning-check", dependencies=[Depends(_private)])

    def authorized(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(503, detail="identity_not_configured")
        identity = resolve_http_product_identity(
            request, identity_resolver, _log, "morning check identity unavailable"
        )
        if identity.role not in _READ_ROLES:
            raise HTTPException(403, detail="forbidden")
        if service is None:
            raise HTTPException(503, detail="morning_check_not_configured")
        return identity

    def render(identity: ProductIdentity, view: MorningCheckView) -> ManagerMorningCheckDTO:
        assert service is not None
        return ManagerMorningCheckDTO.model_validate(
            {
                **asdict(view),
                "can_change": identity.role in MORNING_ROLES,
                "feature_available": service.feature_available,
                "limits": _LIMITS,
            }
        )

    @router.get("", response_model=ManagerMorningCheckDTO)
    def read(request: Request, store_id: Annotated[UUID, Query()]) -> ManagerMorningCheckDTO:
        identity = authorized(request)
        if set(request.query_params) - {"store_id"}:
            raise HTTPException(422, detail="invalid_morning_check")
        try:
            assert service is not None
            return render(identity, service.read(identity, store_id=str(store_id)))
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except MorningCheckNotSetUp as exc:
            raise HTTPException(404, detail="morning_check_not_set_up") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_morning_check") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="morning_check_unavailable") from exc

    @router.post("", response_model=ManagerMorningCheckDTO)
    def change(
        request: Request,
        body: ManagerMorningCheckBody,
        idempotency_key: Annotated[
            str, Header(alias="Idempotency-Key", min_length=8, max_length=200)
        ],
    ) -> ManagerMorningCheckDTO:
        identity = authorized(request)
        if request.query_params:
            raise HTTPException(422, detail="invalid_morning_check")
        try:
            assert service is not None
            view = service.change(
                identity,
                store_id=str(body.store_id),
                enabled=body.enabled,
                check_time=body.check_time,
                monthly_budget_krw=body.monthly_budget_krw,
                basis_confirmed=body.basis_confirmed,
                expected_version=body.expected_version,
                expected_epoch=body.expected_epoch,
                idempotency_key=idempotency_key,
            )
            return render(identity, view)
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except MorningCheckFeatureUnavailable as exc:
            raise HTTPException(409, detail="morning_check_feature_unavailable") from exc
        except (ManagerContractConflict, ManagerCaseConflict, IllegalTransition) as exc:
            raise HTTPException(409, detail="morning_check_conflict") from exc
        except MorningCheckNotSetUp as exc:
            raise HTTPException(404, detail="morning_check_not_set_up") from exc
        except MorningCheckInvalid as exc:
            raise HTTPException(422, detail=exc.code) from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_morning_check") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="morning_check_unavailable") from exc

    return router
