"""발송 허용·기존 알림/outbox·시도 이력을 같은 트랜잭션에서 연결합니다."""

import hashlib
import json
from collections.abc import Callable
from contextlib import nullcontext
from typing import Any

from psycopg import Connection, Rollback
from psycopg.rows import dict_row

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.domain.services.reminder_policy import (
    ReminderAttempt,
    ReminderPolicy,
    evaluate_dispatch_reminder,
)
from src.domain.value_objects.driver_data import DeliveryResult
from src.infrastructure.drivers.notify import _delivery_receipt
from src.infrastructure.kernel.run_state_store import _to_state
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.wakeup_claim_repository import db_now


class PostgresNotificationAdmission:
    def __init__(
        self,
        connect: Callable[[], Connection],
        *,
        context: RunContext,
        scope: Any,
        policy: ReminderPolicy,
        connection: Connection | None = None,
        recipient_ref: str | None = None,
        native_receipt_id: str | None = None,
    ) -> None:
        self._connect, self._context, self._scope, self._policy = connect, context, scope, policy
        self._connection = connection
        self._recipient = recipient_ref or context.identity.actor_id
        self._native_receipt = native_receipt_id
        if not policy.minimum_interval.total_seconds().is_integer():
            raise InvalidValue("notification interval requires whole seconds")

    def dispatch(
        self,
        *,
        case_ref: str,
        attempt_ref: str,
        notification_key: str,
        channel: str,
        emit: Callable[[Connection], DeliveryResult],
    ) -> DeliveryResult:
        ctx, scope = self._context, self._scope
        identity = ctx.identity
        if not identity.store_id or str(scope.tenant_id) != identity.tenant_id:
            raise PermissionDenied("notification requires its actual tenant and store")
        topic = hashlib.sha256(
            f"{identity.tenant_id}\0{identity.store_id}\0{case_ref}\0{self._recipient}".encode()
        ).hexdigest()
        result: DeliveryResult
        with (
            (
                nullcontext(self._connection) if self._connection is not None else self._connect()
            ) as conn,
            conn.transaction() as transaction,
            conn.cursor(row_factory=dict_row) as cur,
        ):
            scope.apply(conn)
            cur.execute(
                "SELECT * FROM graph_runs WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
                (identity.tenant_id, identity.run_id),
            )
            run = cur.fetchone()
            frozen = _to_state(dict(run)) if run is not None else None
            if frozen is None or frozen.identity != identity or frozen.policy != ctx.policy:
                raise PermissionDenied("notification differs from its frozen runtime")
            PostgresManagerAgentMessages._require_lease(cur, run, ctx)
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (f"notification:{topic}",)
            )
            cur.execute(
                "SELECT a.*,n.published_at,n.accepted_at FROM notification_reminder_attempts a "
                "LEFT JOIN notification_deliveries n ON n.tenant_id=a.tenant_id "
                "AND n.idempotency_key=a.notification_key AND n.target_ref=a.recipient_ref "
                "WHERE a.tenant_id=%s AND a.store_id=%s AND a.topic_ref=%s "
                "ORDER BY a.created_at,a.attempt_ref",
                (identity.tenant_id, identity.store_id, topic),
            )
            history = cur.fetchall()
            existing = next((r for r in history if r["attempt_ref"] == attempt_ref), None)
            if existing is not None:
                if existing["disposition"] == "suppressed":
                    return DeliveryResult(
                        status="skipped_frequency",
                        channel=channel,
                        target_id=self._recipient,
                        detail=existing["suppression_reason"],
                        retry_at=existing["retry_at"],
                    )
                return self._receipt(cur, existing["notification_key"], channel)
            # 같은 키가 개정 전 이미 만들어졌다면 새 효과 없이 현재 행을 연결합니다.
            cur.execute(
                "SELECT 1 FROM notification_deliveries WHERE tenant_id=%s AND idempotency_key=%s "
                "UNION ALL SELECT 1 FROM outbox WHERE tenant_id=%s AND idempotency_key=%s LIMIT 1",
                (identity.tenant_id, notification_key, identity.tenant_id, notification_key),
            )
            replay = cur.fetchone() is not None
            if not replay:
                legacy = not history and self._legacy_unknown(cur, case_ref)
                decision = evaluate_dispatch_reminder(
                    attempts=tuple(
                        ReminderAttempt(
                            attempt_ref=r["attempt_ref"],
                            successful_at=r["published_at"] or r["accepted_at"],
                        )
                        for r in history
                        if r["disposition"] == "admitted"
                    ),
                    now=db_now(cur),
                    policy=self._policy,
                )
                if legacy or not decision.allowed:
                    result = DeliveryResult(
                        status="skipped_frequency",
                        channel=channel,
                        target_id=self._recipient,
                        detail="legacy_outcome" if legacy else decision.reason,
                        retry_at=decision.retry_at,
                    )
                    if self._native_receipt is not None:
                        self._insert_attempt(
                            cur, case_ref, attempt_ref, topic, notification_key, result=result
                        )
                    return result
                result = emit(conn)
            else:
                result = self._receipt(cur, notification_key, channel)
            if result.status == "skipped_opt_out" and self._native_receipt is not None:
                result = DeliveryResult(
                    status="skipped_opt_out",
                    channel=channel,
                    target_id=self._recipient,
                    detail="opt_out",
                )
                self._insert_attempt(
                    cur, case_ref, attempt_ref, topic, notification_key, result=result
                )
                return result
            if result.status in {
                "failed",
                "rejected_channel",
                "skipped_opt_out",
                "skipped_frequency",
            }:
                raise Rollback(transaction)
            cur.execute(
                "SELECT id FROM notification_deliveries WHERE tenant_id=%s AND idempotency_key=%s",
                (identity.tenant_id, notification_key),
            )
            note = cur.fetchone()
            cur.execute(
                "SELECT id FROM outbox WHERE tenant_id=%s AND idempotency_key=%s",
                (identity.tenant_id, notification_key),
            )
            outbox = cur.fetchone()
            if note is None and outbox is None:
                raise Rollback(transaction)
            self._insert_attempt(
                cur,
                case_ref,
                attempt_ref,
                topic,
                notification_key,
                notification_ref=str(note["id"]) if note else None,
                outbox_ref=str(outbox["id"]) if outbox and not note else None,
            )
        return result

    def _insert_attempt(
        self,
        cur: Any,
        case_ref: str,
        attempt_ref: str,
        topic: str,
        key: str,
        *,
        notification_ref: str | None = None,
        outbox_ref: str | None = None,
        result: DeliveryResult | None = None,
    ) -> None:
        ctx = self._context
        identity = ctx.identity
        cur.execute(
            "INSERT INTO notification_reminder_attempts(tenant_id,store_id,attempt_ref,"
            "topic_ref,case_ref,run_id,run_version,lease_owner,recipient_ref,notification_key,"
            "notification_ref,outbox_ref,policy_version,max_repeats,minimum_interval_seconds,"
            "native_receipt_id,disposition,suppression_reason,retry_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                identity.tenant_id,
                identity.store_id,
                attempt_ref,
                topic,
                case_ref,
                identity.run_id,
                ctx.run_version,
                ctx.lease_owner,
                self._recipient,
                key,
                notification_ref,
                outbox_ref,
                identity.policy_version,
                self._policy.max_repeats,
                int(self._policy.minimum_interval.total_seconds()),
                self._native_receipt,
                "suppressed" if result else "admitted",
                result.detail if result else None,
                result.retry_at if result else None,
            ),
        )

    def record_native_failure(self, *, case_ref: str, attempt_ref: str, key: str) -> None:
        """The failed publication's savepoint rolled back; keep the visible Case's reason."""
        if self._connection is None or self._native_receipt is None:
            raise InvalidValue("native failure needs its owning transaction and receipt")
        identity = self._context.identity
        topic = hashlib.sha256(
            f"{identity.tenant_id}\0{identity.store_id}\0{case_ref}\0{self._recipient}".encode()
        ).hexdigest()
        with self._connection.cursor(row_factory=dict_row) as cur:
            self._insert_attempt(
                cur,
                case_ref,
                attempt_ref,
                topic,
                key,
                result=DeliveryResult(
                    status="failed",
                    channel="app",
                    target_id=self._recipient,
                    detail="publication_failed",
                ),
            )

    def _legacy_unknown(self, cur: Any, case_ref: str) -> bool:
        identity = self._context.identity
        prefix = f"/{case_ref}/delivery-"
        cur.execute(
            "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s "
            "AND left(key,length(%s::text))=%s",
            (identity.tenant_id, ["ledger", identity.store_id], prefix, prefix),
        )
        for row in cur.fetchall():
            try:
                record = json.loads(row["value"]["content"])
                if (
                    not isinstance(record, dict)
                    or not isinstance(record.get("receipt_ref"), str)
                    or not record["receipt_ref"].strip()
                    or record.get("delivery_stage")
                    not in {"app_published", "provider_accepted", "reached", "read"}
                ):
                    return True
            except (KeyError, TypeError, ValueError):
                return True
        return False

    def _receipt(self, cur: Any, key: str, channel: str) -> DeliveryResult:
        identity = self._context.identity
        cur.execute(
            "SELECT * FROM notification_deliveries WHERE tenant_id=%s AND idempotency_key=%s",
            (identity.tenant_id, key),
        )
        row = cur.fetchone()
        if row is not None:
            return _delivery_receipt(row, channel=row["channel"], target_id=self._recipient)
        cur.execute(
            "SELECT id,status FROM outbox WHERE tenant_id=%s AND idempotency_key=%s",
            (identity.tenant_id, key),
        )
        row = cur.fetchone()
        return DeliveryResult(
            status="queued" if row and row["status"] in {"pending", "leased"} else "unknown",
            channel=channel,
            target_id=self._recipient,
            receipt_ref=str(row["id"]) if row else key,
            detail="pending_outcome",
        )
