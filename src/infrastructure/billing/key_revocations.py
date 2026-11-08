"""Resume committed replaced-key deletion intents; never revoke a current billing key."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from psycopg.rows import dict_row


class BillingKeySchemaNotReady(RuntimeError):
    pass


def require_key_revocation_schema(cur: Any) -> None:
    cur.execute(
        "SELECT count(*)=4 AND EXISTS(SELECT 1 FROM pg_constraint "
        "WHERE conrelid=to_regclass('billing_subscription_operations') "
        "AND conname='billing_replaced_key_status_presence_check') AS ready "
        "FROM pg_attribute WHERE attrelid=to_regclass('billing_subscription_operations') "
        "AND attname::text=ANY(%s::text[]) AND NOT attisdropped",
        (
            [
                "replaced_provider_ref",
                "replaced_key_revoke_status",
                "replaced_key_revoke_attempts",
                "replaced_key_retry_at",
            ],
        ),
    )
    row = cur.fetchone()
    ready = row.get("ready") if isinstance(row, Mapping) else row[0] if row else False
    if ready is not True:
        raise BillingKeySchemaNotReady("billing_temporarily_unavailable")


@dataclass(frozen=True)
class KeyRevocationBatch:
    checked: int
    revoked: int
    unresolved: int


class PostgresBillingKeyRevocations:
    def __init__(self, connect: Callable[[], Any], revoke: Callable[..., bool]) -> None:
        self._connect = connect
        self._revoke = revoke

    def retry(self, tenant_id: str, operation_id: str) -> bool | None:
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            require_key_revocation_schema(cur)
            # Activation and deletion take this same lock, including the bounded provider call.
            cur.execute(
                "SELECT pg_customer_ref FROM billing_subscriptions WHERE tenant_id=%s FOR UPDATE",
                (tenant_id,),
            )
            current = cur.fetchone()
            cur.execute(
                "SELECT replaced_provider_ref,replaced_key_revoke_status FROM "
                "billing_subscription_operations WHERE tenant_id=%s AND operation_id=%s "
                "AND replaced_key_revoke_status IN ('PENDING','UNKNOWN') "
                "AND replaced_key_retry_at<=now() FOR UPDATE",
                (tenant_id, operation_id),
            )
            row = cur.fetchone()
            if row is None:
                return None
            target = row["replaced_provider_ref"]
            if current is None or current["pg_customer_ref"] == target:
                cur.execute(
                    "UPDATE billing_subscription_operations SET provider_reason=%s,"
                    "replaced_key_retry_at=now()+interval '5 minutes' "
                    "WHERE tenant_id=%s AND operation_id=%s",
                    ("previous_key_is_current", tenant_id, operation_id),
                )
                return False
            try:
                revoked = bool(self._revoke(tenant_id=tenant_id, customer_ref=target))
            except Exception:  # noqa: BLE001 - retain the intent, never provider prose or keys
                revoked = False
            cur.execute(
                "UPDATE billing_subscription_operations SET replaced_key_revoke_status=%s,"
                "replaced_key_revoke_attempts=replaced_key_revoke_attempts+1,"
                "replaced_key_retry_at=CASE WHEN %s THEN NULL ELSE now()+interval '5 minutes' END,"
                "provider_reason=CASE WHEN %s AND provider_reason IN "
                "('previous_key_revoke_unconfirmed','previous_key_is_current') THEN NULL "
                "WHEN NOT %s THEN 'previous_key_revoke_unconfirmed' ELSE provider_reason END "
                "WHERE tenant_id=%s AND operation_id=%s",
                (
                    "SUCCEEDED" if revoked else "UNKNOWN",
                    revoked,
                    revoked,
                    revoked,
                    tenant_id,
                    operation_id,
                ),
            )
            return revoked

    def run_once(self, *, limit: int = 100) -> KeyRevocationBatch:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            require_key_revocation_schema(cur)
            cur.execute(
                "SELECT tenant_id::text,operation_id::text FROM billing_subscription_operations "
                "WHERE replaced_key_revoke_status IN ('PENDING','UNKNOWN') "
                "AND replaced_key_retry_at<=now() ORDER BY replaced_key_retry_at,operation_id "
                "LIMIT %s",
                (limit,),
            )
            rows = cur.fetchall()
        results = [self.retry(row["tenant_id"], row["operation_id"]) for row in rows]
        return KeyRevocationBatch(
            checked=len(rows), revoked=results.count(True), unresolved=results.count(False)
        )
