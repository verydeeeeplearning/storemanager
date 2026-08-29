"""외부 리뷰 플랫폼 서명 웹훅 인입 (PLAN_60 P6.3 · A13).

## 왜 별도 라우터인가

기존 `POST /v1/growth/reviews` 는 **인증된 점주**가 부르는 길이고 `_require_role` 이
지킨다. 외부 플랫폼은 그 문을 통과할 수 없다 — 사람도 세션도 없다. 그래서 신원을
**연결별 HMAC 서명**으로 세우는 별도 표면이 필요하다.

🔒 **모양은 `pos_webhooks.py` 를 그대로 따른다.** 이 레포에는 서명된 인입 계약이 이미
   하나 있고, 그것이 정한 규칙(시크릿=`cred://` 참조 · 스코프=연결 행 · 이벤트=멱등 ·
   원문 본문은 State Plane 밖)은 리뷰에도 그대로 옳다.

## ⚠️ 지금 무엇이 없는가 (등재된 공백)

**Postgres 어댑터와 마이그레이션이 아직 없다.** 그래서 `service` 는 항상 `None` 이고 이
라우트는 **503 으로 fail-close** 한다. 조립은 성립하지만 인입은 되지 않는다.

🔒 그 상태를 문서가 아니라 **센서**로 등재했다 —
   `test/harness/test_review_webhook_gap.py` 가 어댑터가 생기는 날 빨개지며 다음 할 일을
   지목한다([[register-gaps-as-sensors]]). 지금 열어 두면 *"연결이 없다"* 와 *"기능이
   없다"* 가 같은 404 로 보인다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from src.application.use_cases.phase2_growth import ReviewWebhookResult
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    InvalidValue,
    PermissionDenied,
)

_MAX_WEBHOOK_BYTES = 1_000_000
"""POS 인입과 같은 상한. 서명 검증 **전에** 자른다 — 큰 본문은 검증 자체가 비용이다."""


class UnknownReviewConnection(LookupError):
    """URL 이 가리킨 연결이 없다.

    🔴 **전용 예외를 쓴다.** 처음엔 `KeyError` 를 잡아 404 로 옮겼는데, 그러면 어댑터
    **내부의 사전 접근 버그**까지 깔끔한 404 가 된다 — *"연결이 없다"* 와 *"우리가
    깨졌다"* 가 같은 응답이 되고, 그 순간 이 라우트는 자기 결함을 스스로 숨긴다
    ([[permanent-block-vs-transient-failure]] 와 같은 부류: 두 상태를 한 문장으로 접는 것).

    🔒 그래서 이것만 404 로 옮기고, 다른 `KeyError` 는 **그대로 터지게 둔다**(500).
    """


@runtime_checkable
class ReviewWebhookService(Protocol):
    """연결 조회·서명검증·영속을 소유하는 경계.

    🔒 라우터가 이 좁은 표면만 알면 실제 어댑터 없이도 라우트 계약을 시험할 수 있다 —
    이 기계에는 테스트 Postgres 가 없으므로 그것이 곧 검증 가능성이다.
    """

    def receive(
        self,
        *,
        tenant_id: str,
        connection_id: str,
        event_id: str,
        occurred_at: datetime,
        signature: str,
        raw_body: bytes,
        payload: Mapping[str, Any],
    ) -> ReviewWebhookResult: ...


def create_review_webhook_router(*, service: ReviewWebhookService | None) -> APIRouter:
    router = APIRouter()

    def configured() -> ReviewWebhookService:
        # 🔒 미구성은 **503** 이다. 404 로 두면 *"연결이 없다"* 와 구별되지 않고, 상대
        #    플랫폼은 재시도할지 포기할지 정할 수 없다.
        if service is None:
            raise HTTPException(status_code=503, detail="review_webhook_not_configured")
        return service

    @router.post("/v1/growth/reviews/webhooks/{tenant_id}/{connection_id}")
    async def receive_review_webhook(
        tenant_id: UUID, connection_id: UUID, request: Request
    ) -> JSONResponse:
        configured_service = configured()
        raw_body = await request.body()
        if len(raw_body) > _MAX_WEBHOOK_BYTES:
            raise HTTPException(status_code=413, detail="webhook_body_too_large")

        event_id = request.headers.get("X-Review-Event-Id", "")
        occurred_value = request.headers.get("X-Review-Occurred-At", "")
        signature = request.headers.get("X-Review-Signature", "")
        if not event_id or not occurred_value or not signature:
            raise HTTPException(status_code=422, detail="missing_webhook_headers")

        try:
            occurred_at = datetime.fromisoformat(occurred_value.replace("Z", "+00:00"))
            parsed = json.loads(raw_body)
            if not isinstance(parsed, Mapping):
                raise ValueError("webhook JSON must be an object")
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="invalid_webhook_json") from exc

        try:
            result = configured_service.receive(
                tenant_id=str(tenant_id),
                connection_id=str(connection_id),
                event_id=event_id,
                occurred_at=occurred_at,
                signature=signature,
                raw_body=raw_body,
                payload=parsed,
            )
        # 🔒 **도메인 거부를 그대로 흘리지 않는다.** 어느 매장인지·왜 막혔는지가 외부에
        #    새면 그 자체가 정보다(존재 오라클). 상태코드만 구별해서 준다.
        except PermissionDenied as exc:
            raise HTTPException(status_code=401, detail="invalid_signature") from exc
        except CrossTenantAccess as exc:
            raise HTTPException(status_code=403, detail="connection_scope_mismatch") from exc
        except ConsentRequired as exc:
            raise HTTPException(status_code=403, detail="connection_consent_required") from exc
        except UnknownReviewConnection as exc:
            raise HTTPException(status_code=404, detail="unknown_connection") from exc
        except InvalidValue as exc:
            raise HTTPException(status_code=422, detail="rejected_webhook") from exc

        if result.status == "duplicate":
            # 🔒 200 이다. 플랫폼은 재시도로 같은 이벤트를 보내며, 그것은 **정상**이다 —
            #    4xx 로 답하면 상대가 영원히 재시도하거나 연결을 끊는다.
            return JSONResponse(status_code=200, content={"status": "duplicate"})

        assert result.batch is not None
        return JSONResponse(
            status_code=202,
            content={
                "status": "accepted",
                "review_count": len(result.batch.reviews),
                # 🔒 인입은 **밖으로 나가는 일을 하지 않는다.** 답글 게시는 사람이 하고
                #    (구글 외에는 공식 API 자체가 없다), 그 사실을 응답이 말한다.
                "external_effect": False,
            },
        )

    return router
