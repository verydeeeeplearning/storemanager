"""공급자 연결 설정 API: 추가, 수정, 해제 (P71-F049 L2).

경로는 읽기(`GET /v1/manager/connections`, `manager.py`)와 같은 접두사입니다. 그래서 같은 제품
플래그(`MANAGER_CASES_READ`)가 이미 이 경로들을 잠급니다. 쓰기 역할은 owner, hq_admin 뿐이며
읽기 역할(매장 관리자 포함)은 읽기 경로가 따로 정합니다.

요청 본문은 `extra="forbid"` 입니다. 자격 증명 값, 토큰, 비밀 참조를 받을 칸이 없고, 보내면
422 입니다. 응답은 외부 번호 원문이나 자격 참조를 돌려주지 않습니다.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Literal, NoReturn
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.connection_settings import ConnectionSettings
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.provider_connection import (
    ConnectionAlreadyExists,
    ConnectionNextAction,
    ConnectionNotFound,
    ConnectionStatus,
    ExternalRefInUse,
)
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.interfaces.ports.connection_settings import ConnectionChange, ConnectionOutcome
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.connection_settings")


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConnectionAddBody(_Body):
    store_id: UUID
    connector: Literal["pos", "review"]
    provider: str = Field(min_length=1, max_length=40)
    external_ref: str | None = Field(default=None, max_length=200)
    # 점주가 연결 안내 문구를 읽고 동의했는지. 거짓이거나 빠지면 거절한다.
    consent_acknowledged: bool = Field(strict=True)


class ConnectionEditBody(_Body):
    # 기본값이 없다: 빈 본문 `{}` 이 '번호를 지운다'로 읽히지 않게 한다. 지우려면 null 을 보낸다.
    external_ref: str | None = Field(max_length=200)


class ConnectionRevokeBody(_Body):
    confirmed: bool = Field(strict=True)


class ConnectionSettingDTO(_Body):
    outcome: ConnectionOutcome
    connection_id: str
    connector: Literal["pos", "review"]
    store_id: str
    provider: str
    status: ConnectionStatus
    external_ref_set: bool
    configured_at: datetime
    status_changed_at: datetime
    revoked_at: datetime | None
    status_reason: str | None
    next_action: ConnectionNextAction


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"


def _render(change: ConnectionChange) -> ConnectionSettingDTO:
    record = change.record
    return ConnectionSettingDTO(
        outcome=change.outcome,
        connection_id=record.connection_id,
        connector=record.connector,
        store_id=record.store_id,
        provider=record.provider,
        status=record.status,
        external_ref_set=record.external_ref_set,
        configured_at=record.configured_at,
        status_changed_at=record.status_changed_at,
        revoked_at=record.revoked_at,
        status_reason=record.status_reason,
        next_action=record.next_action,
    )


def _translate(exc: Exception) -> NoReturn:
    if isinstance(exc, PermissionDenied):
        raise HTTPException(403, detail="forbidden") from exc
    if isinstance(exc, ConnectionNotFound):
        raise HTTPException(404, detail="connection_not_found") from exc
    if isinstance(exc, ConnectionAlreadyExists):
        raise HTTPException(409, detail="connection_already_exists") from exc
    if isinstance(exc, ExternalRefInUse):
        raise HTTPException(409, detail="external_ref_in_use") from exc
    if isinstance(exc, IllegalTransition):
        raise HTTPException(409, detail="connection_state_conflict") from exc
    if isinstance(exc, InvalidValue):
        raise HTTPException(422, detail="invalid_connection") from exc
    if isinstance(exc, DatabaseError):
        _log.exception("connection settings storage failed")
        raise HTTPException(503, detail="connection_settings_unavailable") from exc
    raise exc


def create_connection_settings_router(
    *,
    service: ConnectionSettings | None,
    identity_resolver: IdentityResolver | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager/connections", dependencies=[Depends(_private)])

    def authorized(request: Request) -> tuple[ProductIdentity, ConnectionSettings]:
        if identity_resolver is None:
            raise HTTPException(503, detail="identity_not_configured")
        identity = resolve_http_product_identity(
            request, identity_resolver, _log, "connection settings identity unavailable"
        )
        if service is None:
            raise HTTPException(503, detail="connection_settings_not_configured")
        return identity, service

    @router.post("", response_model=ConnectionSettingDTO, status_code=201)
    def add(request: Request, body: ConnectionAddBody) -> ConnectionSettingDTO:
        identity, use_case = authorized(request)
        try:
            return _render(
                use_case.add(
                    identity,
                    store_id=str(body.store_id),
                    connector=body.connector,
                    provider=body.provider,
                    external_ref=body.external_ref,
                    consent_acknowledged=body.consent_acknowledged,
                )
            )
        except Exception as exc:
            _translate(exc)

    @router.patch("/{connector}/{connection_id}", response_model=ConnectionSettingDTO)
    def edit(
        request: Request,
        connector: Literal["pos", "review"],
        connection_id: UUID,
        body: ConnectionEditBody,
    ) -> ConnectionSettingDTO:
        identity, use_case = authorized(request)
        try:
            return _render(
                use_case.update(
                    identity,
                    connector=connector,
                    connection_id=str(connection_id),
                    external_ref=body.external_ref,
                )
            )
        except Exception as exc:
            _translate(exc)

    @router.post("/{connector}/{connection_id}/revoke", response_model=ConnectionSettingDTO)
    def revoke(
        request: Request,
        connector: Literal["pos", "review"],
        connection_id: UUID,
        body: ConnectionRevokeBody,
    ) -> ConnectionSettingDTO:
        identity, use_case = authorized(request)
        try:
            return _render(
                use_case.revoke(
                    identity,
                    connector=connector,
                    connection_id=str(connection_id),
                    confirmed=body.confirmed,
                )
            )
        except Exception as exc:
            _translate(exc)

    return router
