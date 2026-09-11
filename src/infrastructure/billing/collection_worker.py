"""Executable collection boundary: explicit period authorization -> durable charge.

Reconciliation remains enabled when admission of new charges is disabled. Only
the service-role job can authorize or dispatch; the product app can read via RLS.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.infrastructure.billing.policy import PostgresBillingPolicyStore
from src.infrastructure.billing.recurring import (
    ChargeIntentConflict,
    ChargeLedgerStatus,
    PostgresRecurringBillingService,
    RecurringChargeRequest,
    charge_id_for,
)

ConnFactory = Callable[[], Connection]
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CollectionAuthorization:
    tenant_id: str
    billing_period: str
    billing_revision: int
    snapshot_hash: str
    currency: str
    amount_minor: int
    tax_free_amount_minor: int
    tax_exemption_amount_minor: int
    approval_ref: str
    order_name: str
    due_at: datetime

    def __post_init__(self) -> None:
        if self.currency != "KRW":
            raise ValueError("only explicit KRW collection is supported")
        for field in ("amount_minor", "tax_free_amount_minor", "tax_exemption_amount_minor"):
            value = getattr(self, field)
            if type(value) is not int or value < 0:
                raise ValueError(f"{field} must be a non-negative integer")
        if self.amount_minor == 0 or (
            self.tax_free_amount_minor + self.tax_exemption_amount_minor > self.amount_minor
        ):
            raise ValueError("collection amount or tax components are invalid")
        if self.due_at.tzinfo is None:
            raise ValueError("due_at must include timezone")
        for field, maximum in (("approval_ref", 300), ("order_name", 100)):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                raise ValueError(f"{field} is required and must be bounded")
            if any(ord(char) < 32 for char in value):
                raise ValueError(f"{field} contains a control character")

    @property
    def order_id(self) -> str:
        return "storeos-" + charge_id_for(
            tenant_id=self.tenant_id,
            billing_period=self.billing_period,
            billing_revision=self.billing_revision,
        )


_AUTH_COLUMNS = (
    "tenant_id::text AS tenant_id,billing_period,billing_revision,snapshot_hash,"
    "currency,amount_minor,tax_free_amount_minor,tax_exemption_amount_minor,"
    "approval_ref,order_name,due_at"
)


class PostgresCollectionAuthorizationStore:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory
        self._policies = PostgresBillingPolicyStore(conn_factory)

    def authorize(self, authorization: CollectionAuthorization) -> CollectionAuthorization:
        """Freeze FIN's explicit final amount against an existing immutable snapshot."""
        snapshot = self._policies.get_period_input(
            tenant_id=authorization.tenant_id,
            billing_period=authorization.billing_period,
            billing_revision=authorization.billing_revision,
        )
        if (
            snapshot is None
            or snapshot.snapshot_hash != authorization.snapshot_hash
            or snapshot.currency != authorization.currency
            or snapshot.subtotal_minor is None
        ):
            raise ChargeIntentConflict("approved_snapshot_missing_or_mismatched")
        values = tuple(
            getattr(authorization, name)
            for name in (
                "tenant_id",
                "billing_period",
                "billing_revision",
                "snapshot_hash",
                "currency",
                "amount_minor",
                "tax_free_amount_minor",
                "tax_exemption_amount_minor",
                "approval_ref",
                "order_name",
                "due_at",
            )
        )
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT id FROM billing_subscriptions WHERE tenant_id=%s FOR UPDATE",
                (authorization.tenant_id,),
            )
            if cur.fetchone() is None:
                raise ChargeIntentConflict("subscription_missing")
            cur.execute(
                "SELECT charge_id FROM billing_charges WHERE tenant_id=%s "
                "AND billing_period=%s AND billing_revision<>%s AND status<>'NOT_SENT' LIMIT 1",
                (
                    authorization.tenant_id,
                    authorization.billing_period,
                    authorization.billing_revision,
                ),
            )
            if cur.fetchone() is not None:
                raise ChargeIntentConflict("another_revision_already_has_a_charge_intent")
            cur.execute(
                "INSERT INTO billing_collection_authorizations "
                "(tenant_id,billing_period,billing_revision,snapshot_hash,currency,amount_minor,"
                "tax_free_amount_minor,tax_exemption_amount_minor,approval_ref,order_name,due_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (tenant_id,billing_period) DO NOTHING",
                values,
            )
            cur.execute(
                f"SELECT {_AUTH_COLUMNS} FROM billing_collection_authorizations "
                "WHERE tenant_id=%s AND billing_period=%s",
                (authorization.tenant_id, authorization.billing_period),
            )
            row = cur.fetchone()
            if row is None or CollectionAuthorization(**row) != authorization:
                raise ChargeIntentConflict("period_collection_authorization_is_immutable")
        return authorization

    def for_intent(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        amount_ref: str | None = None,
        plan_ref: str | None = None,
    ) -> CollectionAuthorization:
        """Resolve only an actual durable intent; never parse a price out of an opaque ref."""
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT a.* FROM billing_collection_authorizations a "
                "JOIN billing_charges c USING(tenant_id,billing_period,billing_revision) "
                "JOIN billing_period_charge_inputs p USING(tenant_id,billing_period,"
                "billing_revision) WHERE c.tenant_id=%s AND c.idempotency_key=%s "
                "AND a.snapshot_hash=p.snapshot_hash AND c.amount_ref=p.amount_ref "
                "AND c.plan_ref=p.plan_ref AND c.billable_stores=p.billable_stores "
                "AND (%s::text IS NULL OR c.amount_ref=%s) "
                "AND (%s::text IS NULL OR c.plan_ref=%s)",
                (tenant_id, idempotency_key, amount_ref, amount_ref, plan_ref, plan_ref),
            )
            row = cur.fetchone()
        if row is None:
            raise ChargeIntentConflict("approved_charge_intent_missing_or_mismatched")
        row.pop("created_at")
        row["tenant_id"] = str(row["tenant_id"])
        return CollectionAuthorization(**row)


@dataclass(frozen=True)
class BillingWorkerResult:
    reconciled: int
    dispatched: int
    unresolved: int
    errors: int


class RecurringBillingWorker:
    def __init__(
        self,
        conn_factory: ConnFactory,
        service: PostgresRecurringBillingService,
        *,
        collection_enabled: bool,
    ) -> None:
        self._connect = conn_factory
        self._service = service
        self._collection_enabled = collection_enabled

    def run_once(self, *, limit: int = 100) -> BillingWorkerResult:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT tenant_id::text AS tenant_id,billing_period,billing_revision,amount_ref,"
                "plan_ref,billable_stores FROM billing_charges WHERE status IN ('PENDING',"
                "'UNKNOWN') AND started_at IS NOT NULL "
                "AND (retry_not_before IS NULL OR retry_not_before<=now()) "
                "AND (lease_expires_at IS NULL OR lease_expires_at<=now()) "
                "ORDER BY COALESCE(retry_not_before,created_at),charge_id LIMIT %s",
                (limit,),
            )
            reconciliation = cur.fetchall()
            scheduled: list[dict[str, Any]] = []
            if self._collection_enabled:
                cur.execute(
                    "SELECT p.tenant_id::text AS tenant_id,p.billing_period,p.billing_revision,"
                    "p.amount_ref,p.plan_ref,p.billable_stores FROM billing_period_charge_inputs p "
                    "JOIN billing_collection_authorizations a USING(tenant_id,billing_period,"
                    "billing_revision) LEFT JOIN billing_charges c USING(tenant_id,billing_period,"
                    "billing_revision) LEFT JOIN billing_collection_dispatch_attempts d "
                    "ON d.tenant_id=p.tenant_id AND d.billing_period=p.billing_period "
                    "AND d.billing_revision=p.billing_revision "
                    "WHERE a.due_at<=now() AND a.snapshot_hash=p.snapshot_hash "
                    "AND (d.retry_not_before IS NULL OR d.retry_not_before<=now()) "
                    "AND (c.charge_id IS NULL OR (c.status='PENDING' AND c.started_at IS NULL)) "
                    "ORDER BY a.due_at,p.tenant_id LIMIT %s",
                    (limit,),
                )
                scheduled = cur.fetchall()
        reconciled = dispatched = unresolved = errors = 0
        for query_only, rows in ((True, reconciliation), (False, scheduled)):
            for row in rows:
                try:
                    request = RecurringChargeRequest(**row)
                    # The service validates the frozen period's actual bounds
                    # under its final admission lock, then records NOT_SENT if
                    # lifecycle facts changed. Do not reconstruct a UTC month here.
                    result = (
                        self._service.reconcile(request)
                        if query_only
                        else self._service.charge(request)
                    )
                    reconciled += int(query_only)
                    dispatched += int(not query_only)
                    unresolved += int(
                        result.status
                        in {
                            ChargeLedgerStatus.UNKNOWN,
                            ChargeLedgerStatus.PENDING,
                        }
                    )
                except Exception as exc:  # noqa: BLE001 - isolate a poisoned tenant
                    errors += 1
                    if not query_only:
                        self._defer_failed_dispatch(row, type(exc).__name__)
                    _log.error(
                        "billing item failed tenant=%s period=%s revision=%s kind=%s",
                        row["tenant_id"],
                        row["billing_period"],
                        row["billing_revision"],
                        type(exc).__name__,
                    )
        return BillingWorkerResult(reconciled, dispatched, unresolved, errors)

    def _defer_failed_dispatch(self, row: dict[str, Any], error_kind: str) -> None:
        """Keep a poisoned oldest schedule from monopolizing every bounded batch."""
        with self._connect() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "INSERT INTO billing_collection_dispatch_attempts "
                "(tenant_id,billing_period,billing_revision,last_error_kind,retry_not_before) "
                "VALUES (%s,%s,%s,%s,now()+interval '5 minutes') "
                "ON CONFLICT (tenant_id,billing_period,billing_revision) DO UPDATE SET "
                "attempt_count=billing_collection_dispatch_attempts.attempt_count+1, "
                "last_error_kind=EXCLUDED.last_error_kind,last_attempt_at=now(), "
                "retry_not_before=EXCLUDED.retry_not_before",
                (
                    row["tenant_id"],
                    row["billing_period"],
                    row["billing_revision"],
                    error_kind[:100],
                ),
            )
