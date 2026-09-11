"""PLAN_10 local POS connection status and signed webhook ingestion API."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, NoReturn
from uuid import UUID, uuid4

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
    assert_no_raw_secrets,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    InvalidValue,
    PermissionDenied,
)
from src.domain.services.korea_time import kst_date
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.drivers.pos_sales import (
    PosSalesNormalizationError,
    map_codef_card_sales,
    map_tossplace_sales,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.pos_webhooks")

ConnFactory = Callable[[], Connection]
SecretResolver = Callable[[str], str | bytes | None]
Clock = Callable[[], datetime]
_STATUS_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_MAX_WEBHOOK_BYTES = 1_000_000
POS_WEBHOOK_CONTRACT_VERSION = "v2"
POS_WEBHOOK_VERSION_HEADER = "X-POS-Envelope-Version"
POS_WEBHOOK_SIGNATURE_HEADER = "X-POS-Signature"
_MISSING = object()


class PosConnectionNotFound(Exception):
    """No connection exists inside the signed tenant route scope."""


class PosConfigurationError(Exception):
    """The connection references a merchant credential or secret that is unavailable."""


class PosWebhookConflict(Exception):
    """A normalized sale idempotency key was reused by another event."""


class PosWebhookEnvelopeError(InvalidValue):
    """The signed POS v2 envelope is absent, malformed, or not bound to its route."""

    def __init__(self, field: str, reason: str) -> None:
        self.field = field
        self.reason = reason
        # Do not include metadata values or payload text in a client/log-facing message.
        super().__init__(f"invalid POS webhook envelope: {field} ({reason})")


@dataclass(frozen=True)
class PosSignedEnvelope:
    """Validated POS v2 metadata and the canonical bytes authenticated by HMAC.

    ``payload`` remains the provider response shape consumed by the existing mapper.
    The canonical material is a Store OS local boundary; the provider's live signature
    algorithm remains an explicit D66-02 integration decision.
    """

    contract_version: str
    tenant_id: str
    connection_id: str
    store_id: str
    provider: str
    event_id: str
    occurred_at: datetime
    source_row_ids: tuple[str, ...]
    payload: Mapping[str, Any]
    canonical_bytes: bytes
    alternate_canonical_bytes: tuple[bytes, ...] = ()


def _header(headers: Mapping[str, str], *names: str) -> str | None:
    """Read a request header without depending on Starlette's Headers implementation."""
    wanted = {name.casefold() for name in names}
    for key, value in headers.items():
        if key.casefold() in wanted:
            return str(value)
    return None


def _first_mapping_value(raw: Mapping[str, Any], *keys: str) -> Any:
    return next((raw[key] for key in keys if key in raw), _MISSING)


def _contract_version(value: Any, *, field: str = "contract_version") -> str:
    if isinstance(value, bool):
        raise PosWebhookEnvelopeError(field, "unsupported")
    if isinstance(value, int) and value == 2:
        return POS_WEBHOOK_CONTRACT_VERSION
    if isinstance(value, str) and value.strip().casefold() in {
        "2",
        "v2",
        "pos-webhook-v2",
        "webhook-v2",
    }:
        return POS_WEBHOOK_CONTRACT_VERSION
    raise PosWebhookEnvelopeError(field, "unsupported")


def _metadata_text(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise PosWebhookEnvelopeError(field, "invalid_type")
    result = value.strip()
    if not result or len(result) > 512 or any(ord(char) < 0x20 for char in result):
        raise PosWebhookEnvelopeError(field, "invalid_value")
    return result


def _metadata_datetime(value: Any, field: str = "occurred_at") -> datetime:
    if not isinstance(value, str):
        raise PosWebhookEnvelopeError(field, "invalid_type")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise PosWebhookEnvelopeError(field, "invalid_format") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PosWebhookEnvelopeError(field, "timezone_required")
    return parsed.astimezone(UTC)


def _canonical_datetime(value: datetime | str) -> str:
    parsed = value if isinstance(value, datetime) else _metadata_datetime(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PosWebhookEnvelopeError("occurred_at", "timezone_required")
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _canonical_json_bytes(value: Any) -> bytes:
    """Serialize JSON values deterministically while retaining Decimal as a number."""

    def encode(item: Any) -> str:
        if item is None:
            return "null"
        if item is True:
            return "true"
        if item is False:
            return "false"
        if isinstance(item, str):
            return json.dumps(item, ensure_ascii=False, separators=(",", ":"))
        if isinstance(item, int) and not isinstance(item, bool):
            return str(item)
        if isinstance(item, Decimal):
            if not item.is_finite():
                raise ValueError("nonfinite decimal")
            # ``str`` retains exact significant digits and does not expand a hostile
            # exponent into an unbounded temporary string.
            return str(item).replace("E", "e")
        if isinstance(item, float):
            return json.dumps(item, allow_nan=False, separators=(",", ":"))
        if isinstance(item, Mapping):
            pairs: list[tuple[str, Any]] = []
            for key, child in item.items():
                if not isinstance(key, str):
                    raise TypeError("JSON object keys must be strings")
                pairs.append((key, child))
            pairs.sort(key=lambda pair: pair[0])
            return (
                "{"
                + ",".join(
                    f"{json.dumps(key, ensure_ascii=False)}:{encode(child)}" for key, child in pairs
                )
                + "}"
            )
        if isinstance(item, (list, tuple)):
            return "[" + ",".join(encode(child) for child in item) + "]"
        raise TypeError(f"unsupported JSON value: {type(item).__name__}")

    try:
        return encode(value).encode("utf-8")
    except (TypeError, ValueError, OverflowError):
        raise PosWebhookEnvelopeError("payload", "uncanonicalizable") from None


def canonical_pos_webhook_bytes(
    *,
    contract_version: str,
    tenant_id: str,
    connection_id: str,
    store_id: str,
    provider: str,
    event_id: str,
    occurred_at: datetime | str,
    source_row_ids: Sequence[str],
    payload: Mapping[str, Any],
) -> bytes:
    """Return the exact local v2 HMAC material.

    Metadata is deliberately included beside the provider payload so an event cannot
    be replayed under another event id, time, tenant, connection, store, or row set.
    """
    version = _contract_version(contract_version)
    if isinstance(source_row_ids, (str, bytes)):
        raise PosWebhookEnvelopeError("source_row_ids", "invalid_type")
    normalized_row_ids = _declared_source_row_ids(list(source_row_ids), "source_row_ids")
    if normalized_row_ids is None:
        raise PosWebhookEnvelopeError("source_row_ids", "required")
    values = {
        "connection_id": _metadata_text(connection_id, "connection_id"),
        "contract_version": version,
        "event_id": _metadata_text(event_id, "event_id"),
        "occurred_at": _canonical_datetime(occurred_at),
        "payload": payload,
        "provider": _metadata_text(provider, "provider"),
        "source_row_ids": list(normalized_row_ids),
        "store_id": _metadata_text(store_id, "store_id"),
        "tenant_id": _metadata_text(tenant_id, "tenant_id"),
    }
    return _canonical_json_bytes(values)


def sign_pos_webhook_envelope(secret: str | bytes, canonical_bytes: bytes) -> str:
    """Sign canonical v2 bytes using the existing local HMAC-SHA256 boundary."""
    key = secret if isinstance(secret, bytes) else secret.encode()
    return f"sha256={hmac.new(key, canonical_bytes, hashlib.sha256).hexdigest()}"


def _source_row_ids(provider: str, payload: Mapping[str, Any], event_id: str) -> tuple[str, ...]:
    """Extract stable source ids before the mapper can persist any normalized row."""
    if provider == "codef":
        # CODEF is an aggregate source. The authenticated event id is its stable row key.
        return (event_id,)
    if "data" in payload:
        nested = payload["data"]
        if not isinstance(nested, Mapping):
            raise PosWebhookEnvelopeError("payload.data", "invalid_type")
        payload = nested
    items = _first_mapping_value(payload, "items", "salesList")
    if items is _MISSING:
        raise PosWebhookEnvelopeError("source_row_ids", "items_required")
    if not isinstance(items, (list, tuple)):
        raise PosWebhookEnvelopeError("source_row_ids", "items_invalid_type")
    result: list[str] = []
    for item in items:
        if not isinstance(item, Mapping):
            raise PosWebhookEnvelopeError("source_row_id", "row_invalid_type")
        raw = _first_mapping_value(item, "source_row_id", "sourceRowId", "saleId", "id")
        if raw is _MISSING or raw is None or isinstance(raw, bool):
            raise PosWebhookEnvelopeError("source_row_id", "required")
        value = str(raw).strip()
        if not value or len(value) > 512 or any(ord(char) < 0x20 for char in value):
            raise PosWebhookEnvelopeError("source_row_id", "invalid_value")
        if value in result:
            raise PosWebhookEnvelopeError("source_row_id", "duplicate")
        result.append(value)
    return tuple(result)


def _declared_source_row_ids(value: Any, field: str = "source_row_ids") -> tuple[str, ...] | None:
    if value is _MISSING:
        return None
    if not isinstance(value, (list, tuple)):
        raise PosWebhookEnvelopeError(field, "invalid_type")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item.strip()) > 512:
            raise PosWebhookEnvelopeError(field, "invalid_value")
        normalized = item.strip()
        if normalized in result:
            raise PosWebhookEnvelopeError(field, "duplicate")
        result.append(normalized)
    return tuple(result)


def _header_source_row_ids(headers: Mapping[str, str]) -> tuple[str, ...] | None:
    raw = _header(headers, "X-POS-Source-Row-Ids", "X-POS-Source-Row-IDs")
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise PosWebhookEnvelopeError("source_row_ids", "invalid_json") from None
    return _declared_source_row_ids(value, "source_row_ids")


def parse_pos_signed_envelope(
    *,
    payload: Mapping[str, Any],
    headers: Mapping[str, str],
    tenant_id: str,
    connection_id: str,
    store_id: str,
    provider: str,
) -> PosSignedEnvelope:
    """Parse v2 body/header forms and bind every authenticated field to the route."""
    if not isinstance(payload, Mapping):
        raise PosWebhookEnvelopeError("payload", "invalid_type")
    header_version = _header(
        headers,
        POS_WEBHOOK_VERSION_HEADER,
        "X-POS-Contract-Version",
        "X-POS-Version",
    )
    body_version = _first_mapping_value(
        payload,
        "contract_version",
        "contractVersion",
        "envelope_version",
        "envelopeVersion",
        "schema_version",
        "version",
    )
    envelope_raw: Mapping[str, Any] = (
        payload["envelope"] if isinstance(payload.get("envelope"), Mapping) else {}
    )
    if body_version is _MISSING:
        body_version = _first_mapping_value(
            envelope_raw,
            "contract_version",
            "contractVersion",
            "envelope_version",
            "envelopeVersion",
            "schema_version",
            "version",
        )
    full_envelope = (
        body_version is not _MISSING
        or "payload" in payload
        or "metadata" in payload
        or "event" in payload
        or "scope" in payload
        or "envelope" in payload
    )
    if header_version is None and body_version is _MISSING:
        raise PosWebhookEnvelopeError("contract_version", "required")
    version = _contract_version(body_version if body_version is not _MISSING else header_version)
    if header_version is not None and _contract_version(header_version) != version:
        raise PosWebhookEnvelopeError("contract_version", "header_mismatch")

    metadata_raw: Mapping[str, Any] = (
        payload["metadata"] if isinstance(payload.get("metadata"), Mapping) else {}
    )
    event_raw: Mapping[str, Any] = (
        payload["event"] if isinstance(payload.get("event"), Mapping) else {}
    )
    scope_raw: Mapping[str, Any] = (
        payload["scope"] if isinstance(payload.get("scope"), Mapping) else {}
    )

    def value_from_metadata(*keys: str, header_names: tuple[str, ...] = ()) -> Any:
        value = _first_mapping_value(metadata_raw, *keys)
        if value is not _MISSING:
            return value
        value = _first_mapping_value(event_raw, *keys)
        if value is not _MISSING:
            return value
        value = _first_mapping_value(scope_raw, *keys)
        if value is not _MISSING:
            return value
        value = _first_mapping_value(envelope_raw, *keys)
        if value is not _MISSING:
            return value
        value = _first_mapping_value(payload, *keys)
        if value is not _MISSING:
            return value
        header_value = _header(headers, *header_names)
        return _MISSING if header_value is None else header_value

    declared_tenant = value_from_metadata(
        "tenant_id", "tenantId", header_names=("X-POS-Tenant-Id", "X-POS-Tenant-ID")
    )
    declared_connection = value_from_metadata(
        "connection_id", "connectionId", header_names=("X-POS-Connection-Id", "X-POS-Connection-ID")
    )
    declared_store = value_from_metadata(
        "store_id", "storeId", header_names=("X-POS-Store-Id", "X-POS-Store-ID")
    )
    declared_provider = value_from_metadata("provider", "source", header_names=("X-POS-Provider",))
    declared_event = value_from_metadata(
        "event_id", "eventId", header_names=("X-POS-Event-Id", "X-POS-Event-ID")
    )
    declared_occurred = value_from_metadata(
        "occurred_at", "occurredAt", header_names=("X-POS-Occurred-At",)
    )

    tenant = _metadata_text(tenant_id, "tenant_id")
    connection = _metadata_text(connection_id, "connection_id")
    store = _metadata_text(store_id, "store_id")
    source = _metadata_text(provider, "provider")
    for field, declared, trusted in (
        ("tenant_id", declared_tenant, tenant),
        ("connection_id", declared_connection, connection),
        ("store_id", declared_store, store),
        ("provider", declared_provider, source),
    ):
        if declared is not _MISSING and _metadata_text(declared, field) != trusted:
            raise CrossTenantAccess(f"POS envelope {field} escaped the connection scope")
    if declared_event is _MISSING:
        raise PosWebhookEnvelopeError("event_id", "required")
    event = _metadata_text(declared_event, "event_id")
    if declared_occurred is _MISSING:
        raise PosWebhookEnvelopeError("occurred_at", "required")
    occurred = _metadata_datetime(declared_occurred)

    if full_envelope:
        if "payload" in payload:
            provider_payload = payload["payload"]
        elif "body" in payload:
            provider_payload = payload["body"]
        elif "data" in payload and full_envelope:
            provider_payload = payload["data"]
        else:
            envelope_keys = {
                "contract_version",
                "contractVersion",
                "envelope_version",
                "envelopeVersion",
                "schema_version",
                "version",
                "metadata",
                "event",
                "scope",
                "envelope",
                "tenant_id",
                "tenantId",
                "connection_id",
                "connectionId",
                "store_id",
                "storeId",
                "provider",
                "source",
                "event_id",
                "eventId",
                "occurred_at",
                "occurredAt",
                "source_row_ids",
                "sourceRowIds",
            }
            provider_payload = {
                key: value for key, value in payload.items() if key not in envelope_keys
            }
    else:
        provider_payload = payload
    if not isinstance(provider_payload, Mapping):
        raise PosWebhookEnvelopeError("payload", "invalid_type")

    extracted_ids = _source_row_ids(source, provider_payload, event)
    declared_ids = None
    for metadata in (metadata_raw, event_raw, scope_raw, envelope_raw):
        declared_ids = _declared_source_row_ids(
            _first_mapping_value(metadata, "source_row_ids", "sourceRowIds"), "source_row_ids"
        )
        if declared_ids is not None:
            break
    if declared_ids is None:
        declared_ids = _declared_source_row_ids(
            _first_mapping_value(payload, "source_row_ids", "sourceRowIds"), "source_row_ids"
        )
    header_ids = _header_source_row_ids(headers)
    for candidate in (declared_ids, header_ids):
        if candidate is not None and candidate != extracted_ids:
            raise PosWebhookEnvelopeError("source_row_ids", "mismatch")
    canonical = canonical_pos_webhook_bytes(
        contract_version=version,
        tenant_id=tenant,
        connection_id=connection,
        store_id=store,
        provider=source,
        event_id=event,
        occurred_at=occurred,
        source_row_ids=extracted_ids,
        payload=provider_payload,
    )
    alternates: tuple[bytes, ...] = ()
    if full_envelope:
        raw_canonical = _canonical_json_bytes(payload)
        if raw_canonical != canonical:
            alternates = (raw_canonical,)
    return PosSignedEnvelope(
        contract_version=version,
        tenant_id=tenant,
        connection_id=connection,
        store_id=store,
        provider=source,
        event_id=event,
        occurred_at=occurred,
        source_row_ids=extracted_ids,
        payload=provider_payload,
        canonical_bytes=canonical,
        alternate_canonical_bytes=alternates,
    )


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
        require_store_in_scope(cur, identity, store_id)

    def _resolved(self, credential_ref: str | None) -> bool:
        return bool(
            credential_ref
            and self._resolve_secret is not None
            and self._resolve_secret(credential_ref)
        )

    def list_connections(self, identity: ProductIdentity, *, store_id: str) -> list[dict[str, Any]]:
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
                "contract_version": row.get("contract_version"),
                "contract_migration_state": row.get("contract_migration_state"),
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
                    "payload_ref, quality_score, row_count, downstream_status, received_at, "
                    "contract_version, occurred_at, envelope_hash "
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
        event_id: str = "",
        occurred_at: datetime | None = None,
        signature: str = "",
        raw_body: bytes,
        payload: Mapping[str, Any],
        headers: Mapping[str, str] | None = None,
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
                    configured_version = _configured_contract_version(row)
                    if configured_version != POS_WEBHOOK_CONTRACT_VERSION:
                        raise PosWebhookEnvelopeError("contract_version", "connection_not_migrated")
                    envelope_headers = headers or {}
                    try:
                        assert_no_raw_secrets(payload)
                    except InvalidValue as exc:
                        raise PosWebhookEnvelopeError("payload", "raw_secret") from exc
                    signed = parse_pos_signed_envelope(
                        payload=payload,
                        headers=envelope_headers,
                        tenant_id=tenant_id,
                        connection_id=connection_id,
                        store_id=str(row["store_id"]),
                        provider=str(row["provider"]),
                    )
                    supplied_signature = (
                        _header(envelope_headers, POS_WEBHOOK_SIGNATURE_HEADER) or signature
                    )
                    if not supplied_signature:
                        raise PosWebhookEnvelopeError("signature", "required")
                    if event_id and event_id != signed.event_id:
                        raise PosWebhookEnvelopeError("event_id", "header_mismatch")
                    if occurred_at is not None:
                        if _canonical_datetime(occurred_at) != _canonical_datetime(
                            signed.occurred_at
                        ):
                            raise PosWebhookEnvelopeError("occurred_at", "header_mismatch")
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
                        event_id=signed.event_id,
                        occurred_at=signed.occurred_at,
                        signature=supplied_signature,
                        raw_payload_ref=raw_payload_ref,
                    )

                    def persist(batch: SaleBatch) -> bool:
                        return self._persist_batch(
                            cur,
                            connection_id=connection_id,
                            batch=batch,
                            received_at=received_at,
                            contract_version=signed.contract_version,
                            occurred_at=signed.occurred_at,
                            envelope_hash=hashlib.sha256(signed.canonical_bytes).hexdigest(),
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
                        payload=signed.payload,
                        verify_signature=lambda secret_ref, body, supplied: (
                            secret_ref == webhook_secret_ref
                            and _verify_signed_envelope(
                                webhook_secret,
                                signed.canonical_bytes,
                                signed.alternate_canonical_bytes,
                                supplied,
                            )
                        ),
                        normalize=_normalize_sales,
                        persist_if_absent=persist,
                        emit_downstream=lambda batch: mark(batch, "ready"),
                        request_user_input=lambda batch: mark(batch, "user_input_required"),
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
        contract_version: str = POS_WEBHOOK_CONTRACT_VERSION,
        occurred_at: datetime | None = None,
        envelope_hash: str | None = None,
    ) -> bool:
        cur.execute(
            "INSERT INTO pos_webhook_events("
            "id, tenant_id, store_id, connection_id, provider, provider_event_id, "
            "signature_verified, payload_ref, quality_score, row_count, downstream_status, "
            "received_at, contract_version, occurred_at, envelope_hash) "
            "VALUES (%s,%s,%s,%s,%s,%s,true,%s,%s,%s,'pending',%s,%s,%s,%s) "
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
                contract_version,
                occurred_at,
                envelope_hash,
            ),
        )
        if cur.fetchone() is None:
            cur.execute(
                "SELECT store_id, connection_id, payload_ref, contract_version, occurred_at, "
                "envelope_hash FROM pos_webhook_events "
                "WHERE tenant_id=%s AND provider=%s AND provider_event_id=%s FOR SHARE",
                (batch.tenant_id, batch.provider, batch.event_id),
            )
            existing = cur.fetchone()
            existing_envelope_hash = existing.get("envelope_hash") if existing else None
            existing_occurred_at = existing.get("occurred_at") if existing else None
            same_occurred_at = (
                occurred_at is None
                and existing_occurred_at is None
                or (
                    occurred_at is not None
                    and existing_occurred_at is not None
                    and _canonical_datetime(existing_occurred_at)
                    == _canonical_datetime(occurred_at)
                )
            )
            if existing is None or (
                str(existing["store_id"]) != batch.store_id
                or str(existing["connection_id"]) != connection_id
                or (
                    existing_envelope_hash is not None
                    and envelope_hash is not None
                    and existing_envelope_hash != envelope_hash
                )
                or (
                    existing_envelope_hash is None
                    and existing["payload_ref"] != batch.raw_payload_ref
                )
                or str(existing.get("contract_version") or "") != contract_version
                or not same_occurred_at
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


def _verify_signed_envelope(
    secret: str | bytes,
    canonical_bytes: bytes,
    alternates: Sequence[bytes],
    supplied: str,
) -> bool:
    if _verify_hmac(secret, canonical_bytes, supplied):
        return True
    return any(_verify_hmac(secret, candidate, supplied) for candidate in alternates)


def _configured_contract_version(row: Mapping[str, Any]) -> str:
    value = _first_mapping_value(row, "contract_version", "webhook_contract_version")
    if value is _MISSING:
        raise PosWebhookEnvelopeError("contract_version", "connection_unconfigured")
    version = _contract_version(value)
    state = _first_mapping_value(
        row,
        "contract_migration_state",
        "webhook_contract_state",
        "contract_status",
    )
    if state is not _MISSING:
        if not isinstance(state, str) or state.strip().casefold() not in {
            "active",
            "complete",
            "completed",
            "migrated",
        }:
            raise PosWebhookEnvelopeError("contract_version", "connection_not_active")
    migrated = _first_mapping_value(row, "contract_migrated", "webhook_contract_migrated")
    if migrated is not _MISSING and migrated is not True:
        raise PosWebhookEnvelopeError("contract_version", "connection_not_migrated")
    return version


def _parse_pos_decimal(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation:
        raise PosSalesNormalizationError("number", "invalid_format") from None


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PosWebhookEnvelopeError("payload", "duplicate_key")
        result[key] = value
    return result


def _normalization_payload(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    if "data" not in payload:
        return payload
    nested = payload["data"]
    if not isinstance(nested, Mapping):
        raise PosSalesNormalizationError("data", "invalid_type")
    return nested


def _normalize_sales(
    event: PosWebhookEvent, payload: Mapping[str, Any]
) -> Sequence[NormalizedSale]:
    normalized_payload = _normalization_payload(payload)
    if event.provider == "codef":
        snapshot = map_codef_card_sales(normalized_payload, tenant_id=event.tenant_id)
        business_date = str(
            normalized_payload.get("resSalesEndDate")
            or normalized_payload.get("endDate")
            or kst_date(event.occurred_at).isoformat()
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
        return resolve_http_product_identity(
            request, identity_resolver, _log, "POS identity verification unavailable"
        )

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PosSalesNormalizationError):
            raise HTTPException(status_code=422, detail="invalid_pos_sales") from exc
        if isinstance(exc, PosWebhookEnvelopeError):
            raise HTTPException(status_code=422, detail="invalid_pos_envelope") from exc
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
            items = configured().list_connections(identity(request), store_id=str(store_id))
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
        signature = request.headers.get(POS_WEBHOOK_SIGNATURE_HEADER, "")
        if not signature:
            raise HTTPException(status_code=422, detail="missing_webhook_headers")
        try:
            occurred_at = (
                datetime.fromisoformat(occurred_value.replace("Z", "+00:00"))
                if occurred_value
                else None
            )
            # Preserve numeric tokens before the mapper decides whether KRW is integral.
            parsed = json.loads(
                raw_body,
                parse_float=_parse_pos_decimal,
                object_pairs_hook=_reject_duplicate_json_keys,
            )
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
                headers=request.headers,
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="invalid_webhook_json") from exc
        except Exception as exc:
            translate(exc)
        if result.status == "duplicate":
            return JSONResponse(status_code=200, content={"status": "duplicate"})
        assert result.batch is not None
        marker = "ready" if result.batch.quality.downstream_enabled else "user_input_required"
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
