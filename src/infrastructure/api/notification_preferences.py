"""`E5e` 알림 수신 설정 — 조회·변경 (PLAN_49 M3 잔여).

## 🔴 왜 필요한가

`InAppNotifyDriver.opt_out` 은 메커니즘이 **이미 있는데**(`notify.py:106,119`) 조립이 그
집합을 채워 주지 않아 **항상 비어 있다.** 그래서 수신거부는 코드로는 가능하고 제품으로는
불가능한 상태였다.

🔒 **그리고 그건 약속 위반이다.** 동의 화면이 알림에 대해 *"언제든 철회 가능"* 이라고
적는다. 철회 경로가 없으면 그 동의문이 거짓이 된다.

## 🔒 없는 행 = 수신

기본값을 행으로 만들지 않는다. 전원에게 기본 행을 심으면 신규 사용자마다 그 writer 가
필요하고, 그것을 빠뜨리면 알림이 **조용히 전부 꺼진다** — 이 레포가 최근에 두 번 겪은
실패 모양이다(`readers-without-a-writer`). **알림이 안 가는 쪽으로 틀리는 것이 더 나쁘다.**
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, NoReturn
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.notification_channel_policy import (
    NOTIFICATION_CHANNELS as _NOTIFICATION_CHANNELS,
)
from src.domain.services.notification_channel_policy import (
    NOTIFICATION_TOPICS as _NOTIFICATION_TOPICS,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.notification_preferences")
ConnFactory = Callable[[], Connection]

# 🔒 **정본은 도메인이다** — 여기서 다시 적지 않고 재수출한다(2026-08-18).
#    목록이 두 벌이 되면 한쪽만 늘어난 것을 아무도 못 본다. 발신 게이트
#    (`notification_channel_policy`)와 이 설정 화면은 **같은 주제 어휘**를 써야 한다.
#
# ⚠️ 채널 목록은 주제와 무관하게 `('inapp','kakao')` 다 — 화면은 사고 알림에 대해서도
#    카카오 토글을 보여 준다. 지금은 무해하다(수신거부 기록일 뿐이고 발신 게이트가
#    `incident_opened` 를 카카오로 내보내지 않는다). 파일럿 범위를 화면에도 반영할지는
#    UI 판단이라 여기서 정하지 않는다.
NOTIFICATION_CHANNELS = _NOTIFICATION_CHANNELS
NOTIFICATION_TOPICS = _NOTIFICATION_TOPICS


class PreferenceBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    topic: str
    channel: str
    opted_out: bool = Field(alias="optedOut")


class PreferenceDTO(BaseModel):
    topic: str
    channel: str
    optedOut: bool


class PreferenceListDTO(BaseModel):
    items: list[PreferenceDTO]
    topics: list[str] = Field(default_factory=lambda: list(NOTIFICATION_TOPICS))
    channels: list[str] = Field(default_factory=lambda: list(NOTIFICATION_CHANNELS))


class PostgresNotificationPreferenceService:
    """🔒 **본인 것만** 읽고 쓴다. 남의 수신 설정을 보는 것은 그 사람이 무엇을 껐는지
    아는 것이고, 껐다는 사실 자체가 알 필요 없는 정보다. 점주도 예외가 아니다.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def list_for_me(self, identity: ProductIdentity) -> PreferenceListDTO:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT topic, channel, opted_out FROM notification_preferences "
                    "WHERE tenant_id=%s AND user_id=%s ORDER BY topic, channel",
                    (identity.tenant_id, identity.actor_id),
                )
                rows = cur.fetchall()
        # 🔒 **행이 없는 조합은 응답에 넣지 않는다.** 화면이 "없음 = 수신" 을 알고 그리도록
        #    두는 편이, 서버가 전 조합을 채워 보내는 것보다 낫다 — 후자는 목록이 늘 때마다
        #    응답이 커지고 "왜 내가 끄지도 않은 항목이 있지" 로 읽힌다.
        return PreferenceListDTO(
            items=[
                PreferenceDTO(
                    topic=str(row["topic"]),
                    channel=str(row["channel"]),
                    optedOut=bool(row["opted_out"]),
                )
                for row in rows
            ]
        )

    def set_for_me(self, identity: ProductIdentity, body: PreferenceBody) -> PreferenceDTO:
        if body.topic not in NOTIFICATION_TOPICS:
            raise InvalidValue(f"unknown notification topic: {body.topic}")
        if body.channel not in NOTIFICATION_CHANNELS:
            raise InvalidValue(f"unknown notification channel: {body.channel}")

        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if not body.opted_out:
                    # 🔒 **다시 받겠다 = 행 삭제.** `opted_out=false` 행을 남기면 "명시적으로
                    #    받기로 함" 과 "아무 말 없음" 이 다른 상태가 되고, 둘의 차이가 아무
                    #    의미도 없는데 판정 코드만 두 갈래가 된다.
                    cur.execute(
                        "DELETE FROM notification_preferences WHERE tenant_id=%s "
                        "AND user_id=%s AND topic=%s AND channel=%s",
                        (identity.tenant_id, identity.actor_id, body.topic, body.channel),
                    )
                else:
                    cur.execute(
                        "INSERT INTO notification_preferences"
                        "(id,tenant_id,user_id,topic,channel,opted_out) "
                        "VALUES (%s,%s,%s,%s,%s,true) "
                        "ON CONFLICT (tenant_id,user_id,topic,channel) DO UPDATE SET "
                        "opted_out=true, updated_at=now()",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            identity.actor_id,
                            body.topic,
                            body.channel,
                        ),
                    )
        return PreferenceDTO(topic=body.topic, channel=body.channel, optedOut=body.opted_out)


def opted_out_user_ids(cur: Any, *, tenant_id: str, topic: str, channel: str) -> set[str]:
    """발신 경로가 쓰는 조회 — `InAppNotifyDriver.opt_out` 에 넣을 집합.

    🔒 **주제·채널별로 묻는다.** 사용자 단위로 뭉치면 근무표 알림을 끈 사람이 사고
    알림까지 못 받는다 — 그건 안전 문제다.
    """
    cur.execute(
        "SELECT user_id FROM notification_preferences WHERE tenant_id=%s "
        "AND topic=%s AND channel=%s AND opted_out",
        (tenant_id, topic, channel),
    )
    return {str(row["user_id"]) for row in cur.fetchall()}


def create_notification_preference_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresNotificationPreferenceService | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/me/notification-preferences")

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "notification preference identity verification unavailable",
        )

    def configured() -> PostgresNotificationPreferenceService:
        if service is None:
            raise HTTPException(status_code=503, detail="notification_preferences_not_configured")
        return service

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_notification_preference") from exc
        raise exc

    @router.get("", response_model=PreferenceListDTO)
    def list_preferences(request: Request) -> PreferenceListDTO:
        """🔒 **본인 것만.** 경로에 `me` 가 있는 이유이고, `actor_id` 를 서버가 정한다."""
        try:
            return configured().list_for_me(identity(request))
        except Exception as exc:
            translate(exc)

    @router.put("", response_model=PreferenceDTO)
    def set_preference(body: PreferenceBody, request: Request) -> PreferenceDTO:
        try:
            return configured().set_for_me(identity(request), body)
        except Exception as exc:
            translate(exc)

    return router
