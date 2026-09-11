"""Durable recovery for model budget provider-result and settlement gaps.

``ModelBudgetLedger`` reservations happen before provider I/O.  A process can
therefore die after the reservation, or a provider can return successfully
while the following database write is unavailable.  BUD-02 keeps that fact in
an UNKNOWN queue instead of pretending that the reservation was never used.

The queue stores only bounded usage evidence and a reason code.  Reconciliation
locks the queue and source row, writes the original source ledger idempotently,
then marks the queue resolved.  The monthly reservation's stored ``month_start``
is always used; the current clock never re-buckets a late result.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.interfaces.ports import ModelUsage
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]

_USAGE_FIELDS = (
    "input_tokens",
    "output_tokens",
    "model_name",
    "latency_ms",
    "estimated_cost_krw",
    "usage_provenance",
    "usage_estimator_version",
)


@dataclass(frozen=True)
class ReconciliationResult:
    """Outcome of one queue reconciliation attempt."""

    status: str
    reason: str | None = None
    month_start: Any | None = None


def run_reservation_key(run_id: str, request_id: str) -> str:
    """Return the stable cross-source key used by BUD-01 for a run request."""

    return f"{run_id}:{request_id}"


def _safe_usage(usage: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Keep only validated scalar usage evidence in the queue payload."""

    if usage is None or any(field not in usage for field in _USAGE_FIELDS):
        return None
    counters = (usage[field] for field in ("input_tokens", "output_tokens", "latency_ms"))
    cost = usage["estimated_cost_krw"]
    if any(type(value) is not int or value < 0 for value in (*counters, cost)):
        return None
    model_name = usage["model_name"]
    provenance = usage["usage_provenance"]
    estimator = usage["usage_estimator_version"]
    if (
        not isinstance(model_name, str)
        or not model_name.strip()
        or not isinstance(provenance, str)
        or provenance not in {"measured", "estimated"}
        or not isinstance(estimator, str)
        or not estimator.strip()
    ):
        return None
    return {field: usage[field] for field in _USAGE_FIELDS}


def _safe_reason(reason_code: str) -> str:
    """Bound queue reason text and keep provider details out of it."""

    if not isinstance(reason_code, str) or not reason_code.strip():
        return "reconciliation_unknown"
    return " ".join(reason_code.split())[:200]


def _usage_from_payload(payload: Any) -> ModelUsage | None:
    if not isinstance(payload, dict):
        return None
    usage = payload.get("usage")
    safe = _safe_usage(usage) if isinstance(usage, Mapping) else None
    return safe  # type: ignore[return-value]


class PostgresModelBudgetReconciliation:
    """Queue and reconcile UNKNOWN run/runless model budget reservations."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def mark_unknown(
        self,
        *,
        tenant_id: str,
        source: str,
        reservation_key: str,
        reason_code: str,
        usage: Mapping[str, Any] | None = None,
    ) -> bool:
        """Persist one UNKNOWN marker for an existing monthly reservation.

        A later marker updates an unresolved row with better usage evidence but
        cannot reopen a row already reconciled.  The method returns ``False``
        for a missing legacy reservation so callers can keep the old behavior
        during migration rollout.
        """

        reason_code = _safe_reason(reason_code)
        payload: dict[str, Any] = {"error_code": reason_code}
        safe_usage = _safe_usage(usage)
        if safe_usage is not None:
            payload["usage"] = safe_usage
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT month_start,request_id FROM tenant_monthly_model_budget_reservations "
                    "WHERE tenant_id=%s AND source=%s AND reservation_key=%s "
                    "ORDER BY month_start DESC LIMIT 1 FOR SHARE",
                    (tenant_id, source, reservation_key),
                )
                reservation = cur.fetchone()
                if reservation is None:
                    return False
                cur.execute(
                    "INSERT INTO model_budget_reconciliation_queue("
                    "tenant_id,month_start,source,reservation_key,request_id,reason_code,payload) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id,month_start,source,reservation_key) DO UPDATE SET "
                    "reason_code=EXCLUDED.reason_code,"
                    "payload=model_budget_reconciliation_queue.payload || EXCLUDED.payload,"
                    "next_attempt_at=now(),updated_at=now() "
                    "WHERE model_budget_reconciliation_queue.status='unknown'",
                    (
                        tenant_id,
                        reservation["month_start"],
                        source,
                        reservation_key,
                        reservation["request_id"],
                        reason_code,
                        Jsonb(payload),
                    ),
                )
                return True

    def pending(self, *, tenant_id: str, limit: int = 100) -> list[dict[str, Any]]:
        """Read bounded unresolved work for an operator/worker queue."""

        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("reconciliation queue limit must be between 1 and 500")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT month_start,source,reservation_key,request_id,reason_code,payload,"
                    "attempt_count,next_attempt_at,created_at,updated_at "
                    "FROM model_budget_reconciliation_queue "
                    "WHERE tenant_id=%s AND status='unknown' AND next_attempt_at<=now() "
                    "ORDER BY next_attempt_at,created_at "
                    "LIMIT %s",
                    (tenant_id, limit),
                )
                return [dict(row) for row in cur.fetchall()]

    def outstanding(
        self, *, tenant_id: str, limit: int = 100, stale_after_seconds: int = 3600
    ) -> list[dict[str, Any]]:
        """Operator view includes backoff and reservations without a result marker.

        An old reservation proves unfinished accounting, not provider failure.
        Reading it neither releases budget nor contacts a provider.
        """
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("reconciliation queue limit must be between 1 and 500")
        if type(stale_after_seconds) is not int or not 60 <= stale_after_seconds <= 604800:
            raise ValueError("stale age must be between 60 seconds and 7 days")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT m.month_start,m.source,m.reservation_key,m.request_id,"
                    "m.reserved_cost_krw,m.status AS reservation_status,"
                    "COALESCE(q.reason_code,'reservation_without_result') AS reason_code,"
                    "COALESCE(q.attempt_count,0) AS attempt_count,q.next_attempt_at,"
                    "COALESCE(q.payload ? 'usage',false) AS has_usage,m.created_at "
                    "FROM tenant_monthly_model_budget_reservations m "
                    "LEFT JOIN model_budget_reconciliation_queue q "
                    "USING(tenant_id,month_start,source,reservation_key) "
                    "WHERE m.tenant_id=%s AND (q.status='unknown' OR "
                    "(q.tenant_id IS NULL AND m.status='reserved' "
                    "AND m.created_at<=now()-make_interval(secs => %s))) "
                    "ORDER BY m.created_at,m.source,m.reservation_key LIMIT %s",
                    (tenant_id, stale_after_seconds, limit),
                )
                return [dict(row) for row in cur.fetchall()]

    def reconcile(
        self,
        *,
        tenant_id: str,
        source: str,
        reservation_key: str,
        usage: Mapping[str, Any] | None = None,
    ) -> ReconciliationResult:
        """Settle a queued result exactly once, or retain it for retry."""

        try:
            with self._connect() as conn, conn.transaction():
                GucTenantScope(tenant_id).apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT month_start,status,payload,attempt_count "
                        "FROM model_budget_reconciliation_queue "
                        "WHERE tenant_id=%s AND source=%s AND reservation_key=%s "
                        "ORDER BY month_start DESC LIMIT 1 FOR UPDATE",
                        (tenant_id, source, reservation_key),
                    )
                    queue = cur.fetchone()
                    if queue is None:
                        return ReconciliationResult("missing")
                    if queue["status"] == "reconciled":
                        return ReconciliationResult(
                            "already_reconciled", month_start=queue["month_start"]
                        )
                    candidate = usage
                    if candidate is None:
                        candidate = _usage_from_payload(queue["payload"])
                    if candidate is None:
                        self._mark_retry(
                            cur,
                            tenant_id=tenant_id,
                            month_start=queue["month_start"],
                            source=source,
                            reservation_key=reservation_key,
                            attempt_count=int(queue["attempt_count"]),
                            error="provider usage remains unknown",
                        )
                        return ReconciliationResult(
                            "unknown",
                            reason="provider usage remains unknown",
                            month_start=queue["month_start"],
                        )
                    if source == "run":
                        self._settle_run(
                            cur, tenant_id, queue["month_start"], reservation_key, candidate
                        )
                    elif source == "runless":
                        self._settle_runless(
                            cur, tenant_id, queue["month_start"], reservation_key, candidate
                        )
                    else:
                        raise ValueError("reconciliation source is invalid")
                    cur.execute(
                        "UPDATE model_budget_reconciliation_queue SET status='reconciled',"
                        "attempt_count=attempt_count+1,last_error=NULL,updated_at=now(),"
                        "reconciled_at=now() WHERE tenant_id=%s AND month_start=%s AND source=%s "
                        "AND reservation_key=%s",
                        (tenant_id, queue["month_start"], source, reservation_key),
                    )
                    return ReconciliationResult("reconciled", month_start=queue["month_start"])
        except Exception as exc:  # noqa: BLE001 — leave durable queue for a later attempt
            self._record_retry(
                tenant_id=tenant_id,
                source=source,
                reservation_key=reservation_key,
                error=type(exc).__name__,
            )
            return ReconciliationResult("retry", reason=type(exc).__name__)

    @staticmethod
    def _mark_retry(
        cur: Any,
        *,
        tenant_id: str,
        month_start: Any,
        source: str,
        reservation_key: str,
        attempt_count: int,
        error: str,
    ) -> None:
        cur.execute(
            "UPDATE model_budget_reconciliation_queue SET attempt_count=%s,"
            "next_attempt_at=now()+interval '30 seconds',last_error=%s,updated_at=now() "
            "WHERE tenant_id=%s AND month_start=%s AND source=%s AND reservation_key=%s",
            (
                attempt_count + 1,
                error,
                tenant_id,
                month_start,
                source,
                reservation_key,
            ),
        )

    def _record_retry(
        self, *, tenant_id: str, source: str, reservation_key: str, error: str
    ) -> None:
        try:
            with self._connect() as conn, conn.transaction():
                GucTenantScope(tenant_id).apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT month_start,attempt_count FROM model_budget_reconciliation_queue "
                        "WHERE tenant_id=%s AND source=%s AND reservation_key=%s "
                        "ORDER BY month_start DESC LIMIT 1 FOR UPDATE",
                        (tenant_id, source, reservation_key),
                    )
                    row = cur.fetchone()
                    if row is not None:
                        self._mark_retry(
                            cur,
                            tenant_id=tenant_id,
                            month_start=row["month_start"],
                            source=source,
                            reservation_key=reservation_key,
                            attempt_count=int(row["attempt_count"]),
                            error=error,
                        )
        except Exception:
            # If the database itself is unavailable there is no honest local
            # queue to write.  Keep the original caller's failure boundary.
            return

    def _settle_run(
        self,
        cur: Any,
        tenant_id: str,
        month_start: Any,
        reservation_key: str,
        usage: Mapping[str, Any],
    ) -> None:
        from src.infrastructure.model.budget_ledger import (
            _charged_tuple,
            _charged_usage,
            _usage_evidence,
            _usage_tuple,
        )

        reported = _usage_tuple(usage)  # type: ignore[arg-type]
        provenance, estimator_version = _usage_evidence(usage)  # type: ignore[arg-type]
        cur.execute(
            "SELECT run_id,request_id,model_name,reserved_input_tokens,reserved_output_tokens,"
            "reserved_cost_krw,status,actual_input_tokens,actual_output_tokens,actual_cost_krw,"
            "actual_model_name,actual_latency_ms,reported_input_tokens,reported_output_tokens,"
            "reported_cost_krw,usage_provenance,usage_estimator_version "
            "FROM model_budget_reservations WHERE tenant_id=%s AND run_id=("
            "SELECT run_id FROM tenant_monthly_model_budget_reservations WHERE tenant_id=%s "
            "AND month_start=%s AND source='run' AND reservation_key=%s) "
            "AND request_id=(SELECT request_id FROM tenant_monthly_model_budget_reservations "
            "WHERE tenant_id=%s AND month_start=%s AND source='run' AND reservation_key=%s) "
            "FOR UPDATE",
            (
                tenant_id,
                tenant_id,
                month_start,
                reservation_key,
                tenant_id,
                month_start,
                reservation_key,
            ),
        )
        row = cur.fetchone()
        if row is None:
            raise ValueError("model budget reservation missing")
        if reported[3] != row["model_name"]:
            raise ValueError("model budget identity mismatch")
        if row["status"] == "settled":
            stored = (
                int(row["reported_input_tokens"]),
                int(row["reported_output_tokens"]),
                int(row["reported_cost_krw"]),
                row["actual_model_name"],
                int(row["actual_latency_ms"]),
            )
            evidence = (row["usage_provenance"], row["usage_estimator_version"])
            if stored != reported or evidence != (provenance, estimator_version):
                raise ValueError("model budget already settled with different usage")
            charged = (
                int(row["actual_input_tokens"]),
                int(row["actual_output_tokens"]),
                int(row["actual_cost_krw"]),
                row["actual_model_name"],
                int(row["actual_latency_ms"]),
            )
        else:
            reserved = (
                int(row["reserved_input_tokens"]),
                int(row["reserved_output_tokens"]),
                int(row["reserved_cost_krw"]),
            )
            charged = _charged_tuple(_charged_usage(usage, reserved))  # type: ignore[arg-type]
            cur.execute(
                "UPDATE model_budget_reservations SET status='settled',"
                "actual_input_tokens=%s,actual_output_tokens=%s,actual_cost_krw=%s,"
                "actual_model_name=%s,actual_latency_ms=%s,reported_input_tokens=%s,"
                "reported_output_tokens=%s,reported_cost_krw=%s,usage_provenance=%s,"
                "usage_estimator_version=%s,settled_at=now() WHERE tenant_id=%s AND run_id=%s "
                "AND request_id=%s",
                (
                    *charged,
                    *reported[:3],
                    provenance,
                    estimator_version,
                    tenant_id,
                    row["run_id"],
                    row["request_id"],
                ),
            )
        self._settle_monthly(
            cur,
            tenant_id=tenant_id,
            month_start=month_start,
            source="run",
            reservation_key=reservation_key,
            actual_input_tokens=charged[0],
            actual_output_tokens=charged[1],
            actual_cost_krw=charged[2],
        )

    def _settle_runless(
        self,
        cur: Any,
        tenant_id: str,
        month_start: Any,
        reservation_key: str,
        usage: Mapping[str, Any],
    ) -> None:
        from src.infrastructure.model.budget_ledger import _usage_evidence, _usage_tuple

        reported = _usage_tuple(usage)  # type: ignore[arg-type]
        _usage_evidence(usage)  # type: ignore[arg-type]
        cur.execute(
            "SELECT request_id,purpose,model_name,status,actual_input_tokens,"
            "actual_output_tokens,actual_cost_krw FROM tenant_monthly_model_budget_reservations "
            "WHERE tenant_id=%s AND month_start=%s AND source='runless' AND reservation_key=%s "
            "FOR UPDATE",
            (tenant_id, month_start, reservation_key),
        )
        monthly = cur.fetchone()
        if monthly is None:
            raise ValueError("tenant monthly model budget reservation missing")
        if reported[3] != monthly["model_name"]:
            raise ValueError("model budget identity mismatch")
        cur.execute(
            "INSERT INTO model_spend_events(tenant_id,request_id,purpose,model_name,"
            "input_tokens,output_tokens,cost_krw) VALUES (%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (tenant_id,request_id) DO NOTHING",
            (
                tenant_id,
                monthly["request_id"],
                monthly["purpose"],
                usage["model_name"],
                reported[0],
                reported[1],
                reported[2],
            ),
        )
        cur.execute(
            "SELECT purpose,model_name,input_tokens,output_tokens,cost_krw "
            "FROM model_spend_events WHERE tenant_id=%s AND request_id=%s",
            (tenant_id, monthly["request_id"]),
        )
        event = cur.fetchone()
        if event is None or (
            event["purpose"] != monthly["purpose"]
            or event["model_name"] != usage["model_name"]
            or int(event["input_tokens"]) != reported[0]
            or int(event["output_tokens"]) != reported[1]
            or int(event["cost_krw"]) != reported[2]
        ):
            raise ValueError("model spend event already exists with different usage")
        if monthly["status"] == "settled":
            if (
                int(monthly["actual_input_tokens"]) != reported[0]
                or int(monthly["actual_output_tokens"]) != reported[1]
                or int(monthly["actual_cost_krw"]) != reported[2]
            ):
                raise ValueError("tenant monthly model budget already settled with different usage")
        else:
            cur.execute(
                "UPDATE tenant_monthly_model_budget_reservations SET status='settled',"
                "actual_input_tokens=%s,actual_output_tokens=%s,actual_cost_krw=%s,"
                "settled_at=now() "
                "WHERE tenant_id=%s AND month_start=%s AND source='runless' AND reservation_key=%s",
                (
                    reported[0],
                    reported[1],
                    reported[2],
                    tenant_id,
                    month_start,
                    reservation_key,
                ),
            )

    @staticmethod
    def _settle_monthly(
        cur: Any,
        *,
        tenant_id: str,
        month_start: Any,
        source: str,
        reservation_key: str,
        actual_input_tokens: int,
        actual_output_tokens: int,
        actual_cost_krw: int,
    ) -> None:
        cur.execute(
            "UPDATE tenant_monthly_model_budget_reservations SET status='settled',"
            "actual_input_tokens=%s,actual_output_tokens=%s,actual_cost_krw=%s,settled_at=now() "
            "WHERE tenant_id=%s AND month_start=%s AND source=%s AND reservation_key=%s "
            "AND status='reserved'",
            (
                actual_input_tokens,
                actual_output_tokens,
                actual_cost_krw,
                tenant_id,
                month_start,
                source,
                reservation_key,
            ),
        )
