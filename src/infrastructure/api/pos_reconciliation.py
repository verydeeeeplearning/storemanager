"""POS-04 operator reconciliation over immutable webhook and sales evidence.

The source webhook marker and its normalized ``sales`` rows are never rewritten here.
An authorized operator can append a manual-attestation correction or backfill and the
append-only reconciliation ledger keeps the explicit relation and lifecycle visible.
Provider cancellation/refund semantics remain outside this local contract.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, time
from typing import Annotated, Any, Literal, NoReturn, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.value_objects.approval import canonical_payload_hash
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.pos_reconciliation")

ConnFactory = Callable[[], Connection]
Clock = Callable[[], datetime]

_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_WRITE_ROLES = frozenset({"owner", "hq_admin"})
_MAX_ROWS = 100
_MAX_TEXT = 500
_EVENT_STATUSES = frozenset({"pending", "ready", "user_input_required"})

OperationKind = Literal["backfill", "correction"]
SourceStatus = Literal["pending", "ready", "user_input_required"]
OperationStatus = Literal["already_ready", "awaiting_review", "applied"]


class PosReconciliationNotFound(Exception):
    """The requested event is outside the tenant/store scope or does not exist."""


class PosReconciliationConflict(Exception):
    """The operation cannot safely converge with the current source state."""


class _ReconciliationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class PosReconciliationRowBody(_ReconciliationModel):
    """One operator-attested line to append to ``sales``."""

    original_sale_id: UUID | None = Field(default=None, alias="originalSaleId")
    menu_id: str = Field(min_length=1, max_length=200, alias="menuId")
    units_sold: int = Field(ge=0, alias="unitsSold")
    business_date: date = Field(alias="businessDate")


class PosReconciliationRequest(_ReconciliationModel):
    """A bounded correction/backfill request.

    ``rows`` carries normalized facts only.  It deliberately has no provider-specific
    cancel/refund field; those meanings require the D66-02 source contract first.
    """

    store_id: UUID = Field(alias="storeId")
    provider: str = Field(min_length=1, max_length=100)
    provider_event_id: str = Field(min_length=1, max_length=512, alias="providerEventId")
    operation_kind: Literal["backfill", "correction"] = Field(alias="operationKind")
    evidence_ref: str = Field(min_length=1, max_length=_MAX_TEXT, alias="evidenceRef")
    reason: str = Field(min_length=1, max_length=1000)
    idempotency_key: str = Field(min_length=8, max_length=200, alias="idempotencyKey")
    rows: tuple[PosReconciliationRowBody, ...] = Field(default=(), max_length=_MAX_ROWS)


class PosReconciliationItemDTO(_ReconciliationModel):
    """Event-level reconciliation read model; source and correction remain distinct."""

    event_id: str = Field(alias="eventId")
    store_id: str = Field(alias="storeId")
    provider: str
    provider_event_id: str = Field(alias="providerEventId")
    source_status: Literal["pending", "ready", "user_input_required"] = Field(alias="sourceStatus")
    quality_score: float | None = Field(default=None, alias="qualityScore")
    declared_row_count: int = Field(alias="declaredRowCount")
    normalized_row_count: int = Field(alias="normalizedRowCount")
    correction_row_count: int = Field(alias="correctionRowCount")
    operation_id: str | None = Field(default=None, alias="operationId")
    operation_kind: Literal["backfill", "correction"] | None = Field(
        default=None, alias="operationKind"
    )
    operation_status: Literal["already_ready", "awaiting_review", "applied"] | None = Field(
        default=None, alias="operationStatus"
    )
    evidence_ref: str | None = Field(default=None, alias="evidenceRef")
    reason: str | None = None
    received_at: datetime = Field(alias="receivedAt")
    operation_created_at: datetime | None = Field(default=None, alias="operationCreatedAt")


class PosReconciliationWriteDTO(_ReconciliationModel):
    operation_id: str = Field(alias="operationId")
    provider_event_id: str = Field(alias="providerEventId")
    operation_kind: Literal["backfill", "correction"] = Field(alias="operationKind")
    status: Literal["already_ready", "awaiting_review", "applied"]
    source_status: Literal["pending", "ready", "user_input_required"] = Field(alias="sourceStatus")
    original_sale_ids: tuple[str, ...] = Field(alias="originalSaleIds")
    corrected_sale_ids: tuple[str, ...] = Field(alias="correctedSaleIds")
    evidence_ref: str = Field(alias="evidenceRef")
    deduplicated: bool = False


def _normalized_text(value: str, *, field: str, maximum: int) -> str:
    result = value.strip()
    if not result or len(result) > maximum or any(ord(char) < 0x20 for char in result):
        raise InvalidValue(f"{field} is invalid")
    return result


def _request_hash(
    request: PosReconciliationRequest,
    *,
    provider: str,
    provider_event_id: str,
    evidence_ref: str,
    reason: str,
    idempotency_key: str,
) -> str:
    payload = request.model_dump(mode="json")
    payload.update(
        {
            "provider": provider,
            "provider_event_id": provider_event_id,
            "evidence_ref": evidence_ref,
            "reason": reason,
            "idempotency_key": idempotency_key,
        }
    )
    return canonical_payload_hash(payload)


def _classify_reconciliation(
    *,
    event_status: str,
    source_sale_ids: set[str],
    request: PosReconciliationRequest,
) -> Literal["already_ready", "awaiting_review", "applied"]:
    """Choose a monotonic operation state without interpreting provider semantics."""

    status = event_status.strip().lower()
    if status == "ready":
        # A replay of a verified event never creates another sale row.
        return "already_ready"
    if status == "pending":
        if request.rows:
            raise PosReconciliationConflict("event_still_pending")
        return "awaiting_review"
    if status != "user_input_required":
        raise InvalidValue("unsupported POS source status")
    if not request.rows:
        raise InvalidValue("reconciliation rows are required")
    if request.operation_kind == "backfill" and source_sale_ids:
        raise PosReconciliationConflict("backfill_requires_missing_rows")
    if request.operation_kind == "correction" and not source_sale_ids:
        raise InvalidValue("correction_requires_original_rows")
    return "applied"


def _validate_correction_rows(
    rows: tuple[PosReconciliationRowBody, ...],
    *,
    source_sale_ids: set[str],
    operation_kind: Literal["backfill", "correction"],
) -> tuple[PosReconciliationRowBody, ...]:
    """Require explicit source relation; never guess a row by menu or position."""

    seen: set[str] = set()
    for row in rows:
        original = row.original_sale_id
        if operation_kind == "backfill":
            if original is not None:
                raise InvalidValue("backfill rows cannot name an original_sale_id")
            continue
        if original is None:
            raise InvalidValue("correction rows require original_sale_id")
        original_id = str(original)
        if original_id not in source_sale_ids:
            raise ValueError("original_sale_id does not belong to this POS event")
        if original_id in seen:
            raise PosReconciliationConflict("duplicate_original_sale_id")
        seen.add(original_id)
    return rows


def _actor_uuid(actor_id: str) -> str | None:
    try:
        return str(UUID(actor_id))
    except (ValueError, AttributeError):
        return None


class PostgresPosReconciliationService:
    """Append-only operator correction and event-level reconciliation service."""

    def __init__(self, conn_factory: ConnFactory, *, clock: Clock | None = None) -> None:
        self._connect = conn_factory
        self._clock = clock or (lambda: datetime.now(UTC))

    @staticmethod
    def _require_read(identity: ProductIdentity) -> None:
        if identity.role not in _READ_ROLES:
            raise PermissionDenied("POS reconciliation is restricted to operations roles")

    @staticmethod
    def _require_write(identity: ProductIdentity) -> None:
        if identity.role not in _WRITE_ROLES:
            raise PermissionDenied("POS reconciliation writes require an owner or HQ admin")

    @staticmethod
    def _event(
        cur: Any,
        *,
        tenant_id: str,
        store_id: str,
        provider: str,
        provider_event_id: str,
    ) -> dict[str, Any]:
        cur.execute(
            "SELECT id::text AS event_id, store_id::text AS store_id, provider, "
            "provider_event_id, payload_ref, quality_score, row_count, downstream_status, "
            "received_at FROM pos_webhook_events "
            "WHERE tenant_id=%s AND store_id=%s AND provider=%s AND provider_event_id=%s "
            "FOR UPDATE",
            (tenant_id, store_id, provider, provider_event_id),
        )
        event = cur.fetchone()
        if event is None:
            raise PosReconciliationNotFound("POS event not found")
        return dict(event)

    @staticmethod
    def _source_sales(cur: Any, event: Mapping[str, Any], tenant_id: str) -> list[dict[str, Any]]:
        cur.execute(
            "SELECT id::text AS id, menu_id, units_sold, qty, business_date, source "
            "FROM sales WHERE tenant_id=%s AND store_id=%s "
            "AND lower(source)=lower(%s) AND raw_payload_ref=%s "
            "ORDER BY ingested_at, id FOR SHARE",
            (
                tenant_id,
                event["store_id"],
                event["provider"],
                event["payload_ref"],
            ),
        )
        return [dict(row) for row in cur.fetchall()]

    @staticmethod
    def _existing_operation(
        cur: Any, *, tenant_id: str, idempotency_key: str
    ) -> dict[str, Any] | None:
        # The append-only ledger deliberately gives ``app`` no UPDATE privilege,
        # so row-locking clauses would require a broader grant.  A transaction
        # advisory lock serializes the check/insert for this tenant/key while
        # keeping the table itself append-only.
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"pos-reconciliation:{tenant_id}:{idempotency_key}",),
        )
        cur.execute(
            "SELECT id::text AS operation_id, tenant_id, store_id::text AS store_id, provider, "
            "provider_event_id, operation_kind, status, evidence_ref, reason, request_hash "
            "FROM pos_reconciliation_operations "
            "WHERE tenant_id=%s AND idempotency_key=%s",
            (tenant_id, idempotency_key),
        )
        row = cur.fetchone()
        return None if row is None else dict(row)

    @staticmethod
    def _link_ids(
        cur: Any, *, tenant_id: str, operation_id: str
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        cur.execute(
            "SELECT original_sale_id::text AS original_sale_id, "
            "corrected_sale_id::text AS corrected_sale_id "
            "FROM pos_reconciliation_links WHERE tenant_id=%s AND operation_id=%s "
            "ORDER BY ordinal",
            (tenant_id, operation_id),
        )
        original: list[str] = []
        corrected: list[str] = []
        for row in cur.fetchall():
            if row["original_sale_id"] is not None:
                original.append(str(row["original_sale_id"]))
            if row["corrected_sale_id"] is not None:
                corrected.append(str(row["corrected_sale_id"]))
        return tuple(original), tuple(corrected)

    def _write_result(
        self,
        cur: Any,
        *,
        operation: Mapping[str, Any],
        source_status: str,
        deduplicated: bool,
    ) -> tuple[PosReconciliationWriteDTO, bool]:
        original, corrected = self._link_ids(
            cur,
            tenant_id=str(operation["tenant_id"]),
            operation_id=str(operation["operation_id"]),
        )
        return (
            PosReconciliationWriteDTO(
                operationId=str(operation["operation_id"]),
                providerEventId=str(operation["provider_event_id"]),
                operationKind=cast(OperationKind, str(operation["operation_kind"])),
                status=cast(OperationStatus, str(operation["status"])),
                sourceStatus=cast(SourceStatus, source_status),
                originalSaleIds=original,
                correctedSaleIds=corrected,
                evidenceRef=str(operation["evidence_ref"]),
                deduplicated=deduplicated,
            ),
            deduplicated,
        )

    @staticmethod
    def _audit(
        cur: Any,
        *,
        identity: ProductIdentity,
        operation_id: str,
        action: str,
        payload: Mapping[str, Any],
    ) -> None:
        diff = {"operation_id": operation_id, **payload}
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref) "
            "VALUES (%s,%s,%s,%s,%s,clock_timestamp(),%s)",
            (
                str(uuid4()),
                identity.tenant_id,
                _actor_uuid(identity.actor_id),
                action,
                operation_id,
                json.dumps(diff, ensure_ascii=False, sort_keys=True),
            ),
        )

    def submit(
        self, identity: ProductIdentity, request: PosReconciliationRequest
    ) -> tuple[PosReconciliationWriteDTO, bool]:
        self._require_write(identity)
        store_id = str(request.store_id)
        provider = _normalized_text(request.provider, field="provider", maximum=100).lower()
        provider_event_id = _normalized_text(
            request.provider_event_id, field="provider_event_id", maximum=512
        )
        evidence_ref = _normalized_text(
            request.evidence_ref, field="evidence_ref", maximum=_MAX_TEXT
        )
        reason = _normalized_text(request.reason, field="reason", maximum=1000)
        idempotency_key = _normalized_text(
            request.idempotency_key, field="idempotency_key", maximum=200
        )
        request_hash = _request_hash(
            request,
            provider=provider,
            provider_event_id=provider_event_id,
            evidence_ref=evidence_ref,
            reason=reason,
            idempotency_key=idempotency_key,
        )
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, identity, store_id)
                existing = self._existing_operation(
                    cur, tenant_id=identity.tenant_id, idempotency_key=idempotency_key
                )
                if existing is not None:
                    if str(existing["request_hash"]) != request_hash:
                        raise PosReconciliationConflict("idempotency_conflict")
                    event = self._event(
                        cur,
                        tenant_id=identity.tenant_id,
                        store_id=str(existing["store_id"]),
                        provider=str(existing["provider"]),
                        provider_event_id=str(existing["provider_event_id"]),
                    )
                    return self._write_result(
                        cur,
                        operation=existing,
                        source_status=str(event["downstream_status"]),
                        deduplicated=True,
                    )

                event = self._event(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    provider=provider,
                    provider_event_id=provider_event_id,
                )
                event_store_id = event.get("store_id")
                if event_store_id is None or str(event_store_id) != store_id:
                    raise PosReconciliationNotFound("POS event is not store-bound")
                source_rows = self._source_sales(cur, event, identity.tenant_id)
                source_sale_ids = {str(row["id"]) for row in source_rows}
                status = _classify_reconciliation(
                    event_status=str(event["downstream_status"]),
                    source_sale_ids=source_sale_ids,
                    request=request,
                )
                _validate_correction_rows(
                    request.rows,
                    source_sale_ids=source_sale_ids,
                    operation_kind=request.operation_kind,
                )

                operation_id = str(uuid4())
                cur.execute(
                    "INSERT INTO pos_reconciliation_operations("
                    "id,tenant_id,store_id,provider,provider_event_id,operation_kind,status,"
                    "evidence_ref,reason,idempotency_key,request_hash,requested_by) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        operation_id,
                        identity.tenant_id,
                        store_id,
                        provider,
                        provider_event_id,
                        request.operation_kind,
                        status,
                        evidence_ref,
                        reason,
                        idempotency_key,
                        request_hash,
                        identity.actor_id,
                    ),
                )

                if status in {"already_ready", "awaiting_review"}:
                    for ordinal, source in enumerate(source_rows):
                        cur.execute(
                            "INSERT INTO pos_reconciliation_links("
                            "tenant_id,operation_id,ordinal,relation_kind,original_sale_id) "
                            "VALUES (%s,%s,%s,'source',%s)",
                            (identity.tenant_id, operation_id, ordinal, source["id"]),
                        )
                else:
                    now = self._clock()
                    corrected_ids: list[str] = []
                    if request.operation_kind == "correction":
                        original_ids = [str(row.original_sale_id) for row in request.rows]
                        cur.execute(
                            "SELECT original_sale_id::text AS original_sale_id "
                            "FROM pos_reconciliation_links "
                            "WHERE tenant_id=%s AND relation_kind='correction' "
                            "AND original_sale_id=ANY(%s::uuid[])",
                            (identity.tenant_id, original_ids),
                        )
                        if cur.fetchone() is not None:
                            raise PosReconciliationConflict("original_sale_already_corrected")

                    for ordinal, row in enumerate(request.rows):
                        corrected_id = str(uuid4())
                        corrected_ids.append(corrected_id)
                        source_row_id = f"reconciliation:{operation_id}:{ordinal}"
                        idempotency = f"pos-reconciliation:{operation_id}:{ordinal}"
                        sold_at = datetime.combine(row.business_date, time.min, tzinfo=UTC)
                        cur.execute(
                            "INSERT INTO sales("
                            "id,tenant_id,store_id,sold_at,menu_id,qty,units_sold,amount,source,"
                            "source_row_id,business_date,raw_payload_ref,idempotency_key,"
                            "ingested_at) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s,NULL,'manual_attestation',%s,%s,%s,"
                            "%s,%s)",
                            (
                                corrected_id,
                                identity.tenant_id,
                                store_id,
                                sold_at,
                                row.menu_id,
                                row.units_sold,
                                row.units_sold,
                                source_row_id,
                                row.business_date,
                                evidence_ref,
                                idempotency,
                                now,
                            ),
                        )
                        cur.execute(
                            "INSERT INTO pos_reconciliation_links("
                            "tenant_id,operation_id,ordinal,relation_kind,original_sale_id,"
                            "corrected_sale_id) VALUES (%s,%s,%s,'correction',%s,%s)",
                            (
                                identity.tenant_id,
                                operation_id,
                                ordinal,
                                (
                                    None
                                    if row.original_sale_id is None
                                    else str(row.original_sale_id)
                                ),
                                corrected_id,
                            ),
                        )

                    self._audit(
                        cur,
                        identity=identity,
                        operation_id=operation_id,
                        action="pos.reconciliation.applied",
                        payload={
                            "provider": provider,
                            "provider_event_id": provider_event_id,
                            "store_id": store_id,
                            "operation_kind": request.operation_kind,
                            "status": status,
                            "evidence_ref": evidence_ref,
                            "reason": reason,
                            "original_sale_ids": [
                                str(row.original_sale_id)
                                for row in request.rows
                                if row.original_sale_id is not None
                            ],
                            "corrected_sale_ids": corrected_ids,
                        },
                    )

                if status != "applied":
                    self._audit(
                        cur,
                        identity=identity,
                        operation_id=operation_id,
                        action="pos.reconciliation.observed",
                        payload={
                            "provider": provider,
                            "provider_event_id": provider_event_id,
                            "store_id": store_id,
                            "operation_kind": request.operation_kind,
                            "status": status,
                            "evidence_ref": evidence_ref,
                            "reason": reason,
                        },
                    )

                operation = {
                    "operation_id": operation_id,
                    "tenant_id": identity.tenant_id,
                    "store_id": store_id,
                    "provider": provider,
                    "provider_event_id": provider_event_id,
                    "operation_kind": request.operation_kind,
                    "status": status,
                    "evidence_ref": evidence_ref,
                }
                return self._write_result(
                    cur,
                    operation=operation,
                    source_status=str(event["downstream_status"]),
                    deduplicated=False,
                )

    def list_events(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        provider: str | None = None,
        provider_event_id: str | None = None,
        operation_status: Literal["unreconciled", "already_ready", "awaiting_review", "applied"]
        | None = None,
        limit: int = 50,
    ) -> list[PosReconciliationItemDTO]:
        self._require_read(identity)
        store_id = _normalized_text(store_id, field="store_id", maximum=100)
        provider = (
            None
            if provider is None
            else _normalized_text(provider, field="provider", maximum=100).lower()
        )
        provider_event_id = (
            None
            if provider_event_id is None
            else _normalized_text(provider_event_id, field="provider_event_id", maximum=512)
        )
        scope = GucTenantScope(identity.tenant_id)
        where = ["event.tenant_id=%s", "event.store_id=%s"]
        params: list[Any] = [identity.tenant_id, store_id]
        if provider is not None:
            where.append("event.provider=%s")
            params.append(provider)
        if provider_event_id is not None:
            where.append("event.provider_event_id=%s")
            params.append(provider_event_id)
        if operation_status == "unreconciled":
            where.append("latest.operation_id IS NULL")
        elif operation_status is not None:
            where.append("latest.status=%s")
            params.append(operation_status)
        params.extend([limit])
        query = (
            "WITH latest AS ("
            "SELECT DISTINCT ON (tenant_id,provider,provider_event_id) "
            "id::text AS operation_id,tenant_id,store_id::text AS store_id,provider,"
            "provider_event_id,operation_kind,status,evidence_ref,reason,created_at "
            "FROM pos_reconciliation_operations WHERE tenant_id=%s AND store_id=%s "
            "ORDER BY tenant_id,provider,provider_event_id,created_at DESC,id DESC) "
            "SELECT event.id::text AS event_id,event.store_id::text AS store_id,event.provider,"
            "event.provider_event_id,event.downstream_status AS source_status,event.quality_score,"
            "event.row_count AS declared_row_count,event.received_at,"
            "latest.operation_id,latest.operation_kind,latest.status AS operation_status,"
            "latest.evidence_ref,latest.reason,latest.created_at AS operation_created_at,"
            "(SELECT count(*)::int FROM sales source_sale "
            "WHERE source_sale.tenant_id=event.tenant_id "
            "AND source_sale.store_id=event.store_id "
            "AND lower(source_sale.source)=lower(event.provider) "
            "AND source_sale.raw_payload_ref=event.payload_ref) AS normalized_row_count,"
            "(SELECT count(*)::int FROM pos_reconciliation_links correction_link "
            "WHERE correction_link.tenant_id=event.tenant_id "
            "AND correction_link.operation_id=latest.operation_id::uuid "
            "AND correction_link.relation_kind='correction') AS correction_row_count "
            "FROM pos_webhook_events event LEFT JOIN latest ON latest.tenant_id=event.tenant_id "
            "AND latest.store_id=event.store_id::text AND latest.provider=event.provider "
            "AND latest.provider_event_id=event.provider_event_id WHERE "
            + " AND ".join(where)
            + " ORDER BY event.received_at DESC,event.id DESC LIMIT %s"
        )
        # The CTE parameters precede the event filters, even when filters are optional.
        query_params = [identity.tenant_id, store_id, *params]
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, identity, store_id)
                cur.execute(query, query_params)
                rows = []
                for row in cur.fetchall():
                    rows.append(
                        PosReconciliationItemDTO(
                            eventId=str(row["event_id"]),
                            storeId=str(row["store_id"]),
                            provider=str(row["provider"]),
                            providerEventId=str(row["provider_event_id"]),
                            sourceStatus=cast(SourceStatus, str(row["source_status"])),
                            qualityScore=(
                                None
                                if row["quality_score"] is None
                                else float(row["quality_score"])
                            ),
                            declaredRowCount=int(row["declared_row_count"]),
                            normalizedRowCount=int(row["normalized_row_count"]),
                            correctionRowCount=int(row["correction_row_count"]),
                            operationId=(
                                None if row["operation_id"] is None else str(row["operation_id"])
                            ),
                            operationKind=row["operation_kind"],
                            operationStatus=row["operation_status"],
                            evidenceRef=row["evidence_ref"],
                            reason=row["reason"],
                            receivedAt=row["received_at"],
                            operationCreatedAt=row["operation_created_at"],
                        )
                    )
                return rows


def create_pos_reconciliation_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresPosReconciliationService | None,
) -> APIRouter:
    router = APIRouter()

    def configured() -> PostgresPosReconciliationService:
        if service is None:
            raise HTTPException(status_code=503, detail="pos_reconciliation_not_configured")
        return service

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "POS reconciliation identity verification unavailable",
        )

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, PosReconciliationNotFound):
            raise HTTPException(status_code=404, detail="pos_event_not_found") from exc
        if isinstance(exc, PosReconciliationConflict):
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if isinstance(exc, (InvalidValue, ValueError)):
            raise HTTPException(status_code=422, detail="invalid_pos_reconciliation") from exc
        if isinstance(exc, UniqueViolation):
            raise HTTPException(status_code=409, detail="pos_reconciliation_conflict") from exc
        raise exc

    @router.get("/v1/pos/reconciliation")
    def list_reconciliation(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        provider: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
        provider_event_id: Annotated[
            str | None, Query(alias="providerEventId", min_length=1, max_length=512)
        ] = None,
        operation_status: Annotated[
            Literal["unreconciled", "already_ready", "awaiting_review", "applied"] | None,
            Query(alias="operationStatus"),
        ] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        try:
            items = configured().list_events(
                identity(request),
                store_id=str(store_id),
                provider=provider,
                provider_event_id=provider_event_id,
                operation_status=operation_status,
                limit=limit,
            )
        except Exception as exc:
            translate(exc)
        return {
            "status": "ok",
            "items": [item.model_dump(mode="json", by_alias=True) for item in items],
        }

    @router.post("/v1/pos/reconciliation", status_code=201)
    def submit_reconciliation(
        body: PosReconciliationRequest, request: Request, response: Response
    ) -> dict[str, Any]:
        try:
            result, deduplicated = configured().submit(identity(request), body)
        except Exception as exc:
            translate(exc)
        response.status_code = 200 if deduplicated else 201
        return {"status": "ok", "item": result.model_dump(mode="json", by_alias=True)}

    return router
