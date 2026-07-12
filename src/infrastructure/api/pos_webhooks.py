"""PLAN_10 local POS connection status and signed webhook ingestion API."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, time
from typing import Annotated, Any, NoReturn
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from src.application.use_cases.phase2_foundations import ingest_pos_webhook
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.phase2_foundations import (
    NormalizedSale,
    PosConnection,
    PosWebhookEvent,
    SaleBatch,
    WebhookIngestResult,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    InvalidValue,
    PermissionDenied,
)
from src.infrastructure.drivers.pos_sales import (
    map_codef_card_sales,
    map_tossplace_sales,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.pos_webhooks")

ConnFactory = Callable[[], Connection]
SecretResolver = Callable[[str], str | bytes | None]
IdentityResolver = Callable[[str], object]
Clock = Callable[[], datetime]
_STATUS_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_MAX_WEBHOOK_BYTES = 1_000_000


class PosConnectionNotFound(Exception):
    """No connection exists inside the signed tenant route scope."""


class PosConfigurationError(Exception):
    """The connection references a merchant credential or secret that is unavailable."""


class PosWebhookConflict(Exception):
    """A normalized sale idempotency key was reused by another event."""


class PostgresPosWebhookService:
    """Atomic signed webhook ingest over app-role PostgreSQL connections."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        secret_resolver: SecretResolver | None,
        now: Clock | None = None,
    ) -> None:
        self._connect = conn_factory
        self._resolve_secret = secret_resolver
        self._now = now or (lambda: datetime.now(UTC))

    @staticmethod
    def _require_status_role(identity: ProductIdentity) -> None:
        if identity.role not in _STATUS_ROLES:
            raise PermissionDenied("POS connection status is restricted to operations roles")

    @staticmethod
    def _require_store_access(cur: Any, identity: ProductIdentity, store_id: str) -> None:
        cur.execute(
            "SELECT store_id FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        memberships = cur.fetchall()
        if not memberships:
            raise PermissionDenied("active tenant membership is required")
        allowed = {
            str(row["store_id"])
            for row in memberships
            if row["store_id"] is not None
        }
        if identity.role != "hq_admin" and store_id not in allowed:
            raise PermissionDenied("store is outside the active membership scope")
        cur.execute(
            "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
            (identity.tenant_id, store_id),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("store is outside the tenant scope")

    def _resolved(self, credential_ref: str | None) -> bool:
        return bool(
            credential_ref
            and self._resolve_secret is not None
            and self._resolve_secret(credential_ref)
        )

    def list_connections(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        self._require_status_role(identity)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM pos_connections WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY provider, id",
                    (identity.tenant_id, store_id),
                )
                rows = cur.fetchall()
        return [
            {
                "id": str(row["id"]),
                "store_id": str(row["store_id"]),
                "provider": row["provider"],
                "merchant_ref": row["merchant_ref"],
                "status": row["status"],
                "consent_version": row["consent_version"],
                "credential_configured": self._resolved(row["credential_ref"]),
                "webhook_secret_configured": self._resolved(row["webhook_secret_ref"]),
                "connected_at": row["connected_at"],
            }
            for row in rows
        ]

    def list_event_markers(
        self, identity: ProductIdentity, *, store_id: str, limit: int
    ) -> list[dict[str, Any]]:
        self._require_status_role(identity)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT id, store_id, provider, provider_event_id, signature_verified, "
                    "payload_ref, quality_score, row_count, downstream_status, received_at "
                    "FROM pos_webhook_events WHERE tenant_id=%s AND store_id=%s "
                    "ORDER BY received_at DESC, id DESC LIMIT %s",
                    (identity.tenant_id, store_id, limit),
                )
                return [dict(row) for row in cur.fetchall()]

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
        quality_threshold: float = 0.8,
    ) -> WebhookIngestResult:
        scope = GucTenantScope(tenant_id)
        received_at = self._now()
        if received_at.tzinfo is None or received_at.utcoffset() is None:
            raise PosConfigurationError("POS webhook clock must be timezone-aware")
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT * FROM pos_connections WHERE tenant_id=%s AND id=%s FOR SHARE",
                        (tenant_id, connection_id),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise PosConnectionNotFound("POS connection not found")
                    credential_ref = str(row["credential_ref"] or "")
                    webhook_secret_ref = str(row["webhook_secret_ref"] or "")
                    if self._resolve_secret is None:
                        raise PosConfigurationError("POS secret resolver is not configured")
                    merchant_credential = self._resolve_secret(credential_ref)
                    webhook_secret = self._resolve_secret(webhook_secret_ref)
                    if not merchant_credential or not webhook_secret:
                        raise PosConfigurationError(
                            "POS merchant credential and webhook secret must both resolve"
                        )
                    connection = PosConnection(
                        tenant_id=tenant_id,
                        store_id=str(row["store_id"]),
                        provider=row["provider"],
                        credential_ref=credential_ref,
                        webhook_secret_ref=webhook_secret_ref,
                        consent_granted=(
                            row["status"] == "active"
                            and bool(str(row["consent_version"] or "").strip())
                        ),
                    )
                    raw_payload_ref = (
                        f"payload://pos/{connection.provider}/"
                        f"{hashlib.sha256(raw_body).hexdigest()}"
                    )
                    event = PosWebhookEvent(
                        tenant_id=tenant_id,
                        store_id=connection.store_id,
                        provider=connection.provider,
                        event_id=event_id,
                        occurred_at=occurred_at,
                        signature=signature,
                        raw_payload_ref=raw_payload_ref,
                    )

                    def persist(batch: SaleBatch) -> bool:
                        return self._persist_batch(
                            cur,
                            connection_id=connection_id,
                            batch=batch,
                            received_at=received_at,
                        )

                    def mark(batch: SaleBatch, marker: str) -> None:
                        cur.execute(
                            "UPDATE pos_webhook_events SET downstream_status=%s "
                            "WHERE tenant_id=%s AND provider=%s AND provider_event_id=%s",
                            (marker, batch.tenant_id, batch.provider, batch.event_id),
                        )

                    return ingest_pos_webhook(
                        tenant_id=tenant_id,
                        connection=connection,
                        event=event,
                        received_at=received_at,
                        raw_body=raw_body,
                        payload=payload,
                        verify_signature=lambda secret_ref, body, supplied: (
                            secret_ref == webhook_secret_ref
                            and _verify_hmac(webhook_secret, body, supplied)
                        ),
                        normalize=_normalize_sales,
                        persist_if_absent=persist,
                        emit_downstream=lambda batch: mark(batch, "ready"),
                        request_user_input=lambda batch: mark(
                            batch, "user_input_required"
                        ),
                        quality_threshold=quality_threshold,
                    )
        except UniqueViolation as exc:
            raise PosWebhookConflict(
                "normalized sale idempotency key already belongs to another event"
            ) from exc

    @staticmethod
    def _persist_batch(
        cur: Any,
        *,
        connection_id: str,
        batch: SaleBatch,
        received_at: datetime,
    ) -> bool:
        cur.execute(
            "INSERT INTO pos_webhook_events("
            "id, tenant_id, store_id, connection_id, provider, provider_event_id, "
            "signature_verified, payload_ref, quality_score, row_count, downstream_status, "
            "received_at) VALUES (%s,%s,%s,%s,%s,%s,true,%s,%s,%s,'pending',%s) "
            "ON CONFLICT (tenant_id, provider, provider_event_id) DO NOTHING RETURNING id",
            (
                str(uuid4()),
                batch.tenant_id,
                batch.store_id,
                connection_id,
                batch.provider,
                batch.event_id,
                batch.raw_payload_ref,
                batch.quality.score,
                batch.quality.row_count,
                received_at,
            ),
        )
        if cur.fetchone() is None:
            cur.execute(
                "SELECT store_id, connection_id, payload_ref FROM pos_webhook_events "
                "WHERE tenant_id=%s AND provider=%s AND provider_event_id=%s FOR SHARE",
                (batch.tenant_id, batch.provider, batch.event_id),
            )
            existing = cur.fetchone()
            if existing is None or (
                str(existing["store_id"]) != batch.store_id
                or str(existing["connection_id"]) != connection_id
                or existing["payload_ref"] != batch.raw_payload_ref
            ):
                raise PosWebhookConflict(
                    "provider event id was reused with a different webhook envelope"
                )
            return False
        for sale in batch.sales:
            business_date = _business_date(sale.business_date)
            cur.execute(
                "INSERT INTO sales("
                "id, tenant_id, store_id, sold_at, menu_id, qty, units_sold, amount, "
                "source, source_row_id, business_date, raw_payload_ref, idempotency_key) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    str(uuid4()),
                    sale.tenant_id,
                    sale.store_id,
                    (
                        datetime.combine(business_date, time.min, tzinfo=UTC)
                        if business_date
                        else None
                    ),
                    sale.menu_id,
                    sale.quantity,
                    sale.quantity,
                    sale.amount_krw,
                    sale.provider,
                    sale.source_row_id or None,
                    business_date,
                    sale.raw_payload_ref,
                    sale.idempotency_key,
                ),
            )
        return True


def _verify_hmac(secret: str | bytes, raw_body: bytes, supplied: str) -> bool:
    # ponytail: HMAC-SHA256 is the bounded local contract; swap this verifier only after
    # the provider's live webhook signature contract is approved, without changing ingest.
    key = secret if isinstance(secret, bytes) else secret.encode()
    expected = hmac.new(key, raw_body, hashlib.sha256).hexdigest()
    candidate = supplied.removeprefix("sha256=").lower()
    return len(candidate) == 64 and hmac.compare_digest(expected, candidate)


def _normalization_payload(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    nested = payload.get("data")
    return nested if isinstance(nested, Mapping) else payload


def _normalize_sales(
    event: PosWebhookEvent, payload: Mapping[str, Any]
) -> Sequence[NormalizedSale]:
    normalized_payload = _normalization_payload(payload)
    if event.provider == "codef":
        snapshot = map_codef_card_sales(normalized_payload, tenant_id=event.tenant_id)
        business_date = str(
            normalized_payload.get("resSalesEndDate")
            or normalized_payload.get("endDate")
            or event.occurred_at.date().isoformat()
        )
        return (
            NormalizedSale(
                tenant_id=event.tenant_id,
                store_id=event.store_id,
                provider=event.provider,
                source_row_id=event.event_id,
                business_date=business_date,
                menu_id=None,
                quantity=None,
                amount_krw=snapshot.total_sales_krw,
                raw_payload_ref=event.raw_payload_ref,
                idempotency_key=(
                    f"pos:{event.provider}:{event.store_id}:{event.event_id}:aggregate"
                ),
            ),
        )
    snapshot = map_tossplace_sales(normalized_payload, tenant_id=event.tenant_id)
    return tuple(
        NormalizedSale(
            tenant_id=event.tenant_id,
            store_id=event.store_id,
            provider=event.provider,
            source_row_id=line.source_row_id or "",
            business_date=line.business_date or "",
            menu_id=line.menu_id or None,
            quantity=line.units_sold,
            amount_krw=line.amount_krw,
            raw_payload_ref=event.raw_payload_ref,
            idempotency_key=(
                f"pos:{event.provider}:{event.store_id}:"
                f"{line.source_row_id or f'{event.event_id}:{index}'}"
            ),
        )
        for index, line in enumerate(snapshot.lines)
    )


def _business_date(value: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def create_pos_webhook_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresPosWebhookService | None,
) -> APIRouter:
    router = APIRouter()

    def configured() -> PostgresPosWebhookService:
        if service is None:
            raise HTTPException(status_code=503, detail="pos_webhook_not_configured")
        return service

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        authorization = request.headers.get("Authorization", "")
        token = authorization[7:] if authorization.startswith("Bearer ") else ""
        if not token:
            raise HTTPException(status_code=401, detail="unauthorized")
        try:
            result = identity_resolver(token)
        except jwt.InvalidTokenError as exc:
            raise HTTPException(status_code=401, detail="unauthorized") from exc
        except Exception as exc:
            _log.exception("POS identity verification unavailable")
            raise HTTPException(
                status_code=503, detail="identity_verification_unavailable"
            ) from exc
        if not isinstance(result, ProductIdentity):
            raise HTTPException(status_code=401, detail="unauthorized")
        return result

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PosConnectionNotFound):
            raise HTTPException(status_code=404, detail="connection_not_found") from exc
        if isinstance(exc, PosConfigurationError):
            raise HTTPException(status_code=503, detail="pos_configuration_unavailable") from exc
        if isinstance(exc, PosWebhookConflict):
            raise HTTPException(status_code=409, detail="webhook_conflict") from exc
        if isinstance(exc, ConsentRequired | PermissionDenied | CrossTenantAccess):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_webhook") from exc
        raise exc

    @router.get("/v1/pos/connections")
    def connections(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, Any]:
        try:
            items = configured().list_connections(
                identity(request), store_id=str(store_id)
            )
        except Exception as exc:
            translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/v1/pos/events")
    def events(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        try:
            items = configured().list_event_markers(
                identity(request), store_id=str(store_id), limit=limit
            )
        except Exception as exc:
            translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/v1/pos/webhooks/{tenant_id}/{connection_id}")
    async def receive_webhook(
        tenant_id: UUID, connection_id: UUID, request: Request
    ) -> JSONResponse:
        raw_body = await request.body()
        if len(raw_body) > _MAX_WEBHOOK_BYTES:
            raise HTTPException(status_code=413, detail="webhook_body_too_large")
        event_id = request.headers.get("X-POS-Event-Id", "")
        occurred_value = request.headers.get("X-POS-Occurred-At", "")
        signature = request.headers.get("X-POS-Signature", "")
        if not event_id or not occurred_value or not signature:
            raise HTTPException(status_code=422, detail="missing_webhook_headers")
        try:
            occurred_at = datetime.fromisoformat(occurred_value.replace("Z", "+00:00"))
            parsed = json.loads(raw_body)
            if not isinstance(parsed, Mapping):
                raise ValueError("webhook JSON must be an object")
            result = configured().receive(
                tenant_id=str(tenant_id),
                connection_id=str(connection_id),
                event_id=event_id,
                occurred_at=occurred_at,
                signature=signature,
                raw_body=raw_body,
                payload=parsed,
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="invalid_webhook_json") from exc
        except Exception as exc:
            translate(exc)
        if result.status == "duplicate":
            return JSONResponse(status_code=200, content={"status": "duplicate"})
        assert result.batch is not None
        marker = (
            "ready" if result.batch.quality.downstream_enabled else "user_input_required"
        )
        return JSONResponse(
            status_code=202,
            content={
                "status": "accepted",
                "row_count": result.batch.quality.row_count,
                "quality_score": result.batch.quality.score,
                "downstream_status": marker,
                "external_effect": False,
            },
        )

    return router
