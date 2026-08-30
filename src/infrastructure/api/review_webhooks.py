"""외부 리뷰 플랫폼 서명 웹훅 인입 (PLAN_60 P6.3 · A13).

## 왜 별도 라우터인가

기존 `POST /v1/growth/reviews` 는 **인증된 점주**가 부르는 길이고 `_require_role` 이
지킨다. 외부 플랫폼은 그 문을 통과할 수 없다 — 사람도 세션도 없다. 그래서 신원을
**연결별 HMAC 서명**으로 세우는 별도 표면이 필요하다.

🔒 **모양은 `pos_webhooks.py` 를 그대로 따른다.** 이 레포에는 서명된 인입 계약이 이미
   하나 있고, 그것이 정한 규칙(시크릿=`cred://` 참조 · 스코프=연결 행 · 이벤트=멱등 ·
   원문 본문은 State Plane 밖)은 리뷰에도 그대로 옳다.

## ✅ 어댑터가 붙었다 (2026-08-29, 진단 A13)

`PostgresReviewWebhookService`(이 파일 아래) + 마이그레이션 `0095` + 실 PG 통합테스트 10건.
공백을 등재하던 센서가 **실제로 빨개져** 조립·테스트·계획서를 함께 고치게 했다
([[register-gaps-as-sensors]]).

🔒 **`service=None` 경로는 남는다** — DB 미설정이면 빌더가 `None` 을 주고 라우트는 여전히
   503 이다. 그때 404 로 답하면 *"연결이 없다"* 와 구별되지 않아, 상대 플랫폼이 재시도할지
   포기할지 정할 수 없다.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Protocol, cast, runtime_checkable
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row

from src.application.use_cases.phase2_growth import (
    ReviewWebhookResult,
    ingest_review_webhook,
)
from src.domain.entities.phase2_growth import (
    Review,
    ReviewConnection,
    ReviewWebhookEvent,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    InvalidValue,
    PermissionDenied,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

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


class PostgresReviewWebhookService:
    """연결 조회 · 서명검증 · 정규화 · 멱등 영속을 한 트랜잭션으로 (진단 A13).

    🔒 **use case 를 우회하지 않는다.** 재생 창·스코프 대조·동의·중복 판정은 전부
    `ingest_review_webhook` 이 소유하고, 이 어댑터는 그것이 요구하는 셋(`verify_signature`
    · `normalize` · `persist_if_absent`)을 채운다. 여기서 규칙을 다시 쓰면 순수 계약을
    시험해 얻은 보장이 통째로 무의미해진다.

    🔒 **한 트랜잭션이다.** 이벤트 행과 리뷰 행이 갈라지면 *"멱등은 찍혔는데 리뷰가
    없다"* 가 생기고, 그 상태는 재전송으로 복구되지 않는다 — 두 번째 요청은 200
    `duplicate` 로 조용히 성공한다.
    """

    def __init__(
        self,
        conn_factory: Any,
        *,
        secret_resolver: Any,
        now: Any = None,
    ) -> None:
        self._connect = conn_factory
        self._resolve_secret = secret_resolver
        self._now = now or (lambda: datetime.now(UTC))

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
    ) -> ReviewWebhookResult:
        scope = GucTenantScope(tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT store_id::text AS store_id, platform, webhook_secret_ref, "
                    "consent_granted, status FROM review_connections "
                    "WHERE tenant_id=%s AND id=%s",
                    (tenant_id, connection_id),
                )
                row = cur.fetchone()
                # 🔒 비활성 연결을 **없는 것과 같이** 다룬다. 두 상태를 가르면 그 차이가
                #    곧 존재 오라클이 된다 — 외부에 대고 *"그 연결은 있는데 껐다"* 를
                #    말할 이유가 없다.
                if row is None or str(row["status"]) != "active":
                    raise UnknownReviewConnection(connection_id)

                connection = ReviewConnection(
                    tenant_id,
                    str(row["store_id"]),
                    cast(Any, str(row["platform"])),
                    str(row["webhook_secret_ref"]),
                    bool(row["consent_granted"]),
                )
                event = ReviewWebhookEvent(
                    tenant_id,
                    connection.store_id,
                    connection.platform,
                    event_id,
                    occurred_at,
                    signature,
                    _payload_ref(tenant_id, connection.platform, event_id),
                )
                return ingest_review_webhook(
                    tenant_id=tenant_id,
                    connection=connection,
                    event=event,
                    received_at=self._now(),
                    raw_body=raw_body,
                    payload=payload,
                    verify_signature=self._verify,
                    normalize=_normalize_reviews,
                    persist_if_absent=lambda batch: self._persist(cur, connection_id, batch),
                )

    def _verify(self, secret_ref: str, raw_body: bytes, supplied: str) -> bool:
        # ⚠️ 시크릿을 못 푸는 것은 **검증 실패**로 접는다. 참으로 접으면 미구성 환경이
        #    서명 없는 인입을 그대로 받는다 — fail-open 이다.
        secret = self._resolve_secret(secret_ref) if self._resolve_secret else None
        return bool(secret) and _verify_hmac(cast(Any, secret), raw_body, supplied)

    def _persist(self, cur: Any, connection_id: str, batch: Any) -> bool:
        """이벤트가 새것이면 리뷰까지 넣고 `True`. 이미 본 이벤트면 `False`."""
        cur.execute(
            "INSERT INTO review_webhook_events("
            "id, tenant_id, connection_id, store_id, platform, event_id, payload_ref, "
            "review_count) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (tenant_id, platform, event_id) DO NOTHING RETURNING id",
            (
                str(
                    uuid5(
                        NAMESPACE_URL,
                        f"storeos:review-webhook:{batch.tenant_id}:{batch.platform}:{batch.event_id}",
                    )
                ),
                batch.tenant_id,
                connection_id,
                batch.store_id,
                batch.platform,
                batch.event_id,
                batch.raw_payload_ref,
                len(batch.reviews),
            ),
        )
        if cur.fetchone() is None:
            return False

        captured_at = self._now()
        for review in batch.reviews:
            # 🔒 **인증 경로와 같은 표·같은 제약**으로 넣는다(`growth.py` 의 upsert).
            #    웹훅만 다른 모양으로 넣으면 아래 읽는 쪽이 두 벌을 알아야 한다.
            cur.execute(
                "INSERT INTO reviews("
                "id, tenant_id, store_id, platform, body, rating, source_row_id, "
                "captured_at, metadata) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'{}'::jsonb) "
                "ON CONFLICT ON CONSTRAINT reviews_platform_source_row_id_key "
                "DO UPDATE SET body=EXCLUDED.body, rating=EXCLUDED.rating, "
                "captured_at=EXCLUDED.captured_at",
                (
                    str(
                        uuid5(
                            NAMESPACE_URL,
                            f"storeos:review:{review.tenant_id}:{review.platform}:{review.review_id}",
                        )
                    ),
                    review.tenant_id,
                    review.store_id,
                    review.platform,
                    review.text,
                    review.rating,
                    review.review_id,
                    captured_at,
                ),
            )
        return True


def _payload_ref(tenant_id: str, platform: str, event_id: str) -> str:
    """원문이 아니라 **참조**. State Plane 에 본문을 남기지 않는다."""
    digest = hashlib.sha256(f"{tenant_id}\0{platform}\0{event_id}".encode()).hexdigest()
    return f"review-webhook:sha256:{digest}"


def _verify_hmac(secret: str | bytes, raw_body: bytes, supplied: str) -> bool:
    key = secret if isinstance(secret, bytes) else secret.encode()
    expected = hmac.new(key, raw_body, hashlib.sha256).hexdigest()
    candidate = supplied.removeprefix("sha256=").lower()
    return len(candidate) == 64 and hmac.compare_digest(expected, candidate)


def _normalize_reviews(event: ReviewWebhookEvent, payload: Mapping[str, Any]) -> list[Review]:
    """플랫폼 본문 → 도메인 리뷰.

    🔒 **매장·플랫폼을 본문에서 읽지 않는다.** 연결이 정한 값을 그대로 쓴다 — use case 가
    그 대조를 한 번 더 하지만, 애초에 본문 값을 넣지 않는 것이 옳다.

    ⚠️ 형태가 어긋나면 **빈 목록이 아니라 예외**다. 빈 목록은 use case 가
    `InvalidValue` 로 접어 422 를 주지만, 여기서 조용히 건너뛰면 *"리뷰 3건 중 1건만
    들어왔다"* 가 성공으로 보인다.
    """
    items = payload.get("reviews")
    if not isinstance(items, list):
        raise InvalidValue("review webhook payload must carry a reviews array")
    reviews: list[Review] = []
    for item in items:
        if not isinstance(item, Mapping):
            raise InvalidValue("each review must be an object")
        rating = item.get("rating")
        if not isinstance(rating, int) or isinstance(rating, bool):
            raise InvalidValue("review rating must be an integer")
        reviews.append(
            Review(
                event.tenant_id,
                event.store_id,
                str(item.get("id") or ""),
                event.platform,
                rating,
                str(item.get("text") or ""),
            )
        )
    return reviews
