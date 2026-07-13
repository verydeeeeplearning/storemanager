"""Atomic tool-call quota reservations using the existing tenant-RLS audit_log."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from psycopg import Connection

from src.domain.interfaces.ports import ToolCallEnvelope
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]
_RESERVATION_NAMESPACE = uuid.UUID("ad42f0ca-7908-5d72-b366-aa5b044f8367")


@dataclass(frozen=True)
class PostgresToolQuotaEnforcer:
    """Reserve one durable charge per call under run/day advisory locks."""

    connect: ConnFactory

    def admit(
        self,
        call: ToolCallEnvelope,
        *,
        per_run_limit: int,
        tenant_daily_limit: int,
    ) -> bool:
        if per_run_limit < 0 or tenant_daily_limit < 0:
            raise ValueError("tool quota limits must be non-negative")
        tenant_id = call.identity.tenant_id
        run_id = call.identity.run_id
        if not tenant_id or not run_id or not call.tool_call_id:
            raise ValueError("tool quota requires tenant/run/call identity")
        reservation_id = str(
            uuid.uuid5(
                _RESERVATION_NAMESPACE,
                f"{tenant_id}:{run_id}:{call.tool_call_id}",
            )
        )
        scope = GucTenantScope(tenant_id)
        with self.connect() as conn, conn.transaction():
            scope.apply(conn)
            for lock_key in sorted(
                (f"tool-quota:day:{tenant_id}", f"tool-quota:run:{tenant_id}:{run_id}")
            ):
                conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (lock_key,),
                )
            existing = conn.execute(
                "SELECT 1 FROM audit_log WHERE tenant_id=%s AND id=%s",
                (tenant_id, reservation_id),
            ).fetchone()
            if existing is not None:
                return True

            # ponytail: migration-free audit_log counts; add partial indexes on
            # (tenant_id, action, ts) and target when production p95 requires them.
            if per_run_limit:
                run_count = conn.execute(
                    "SELECT count(*) FROM audit_log "
                    "WHERE tenant_id=%s AND action='tool_policy.quota_reserve' "
                    "AND diff_ref::jsonb ->> 'run_id'=%s",
                    (tenant_id, run_id),
                ).fetchone()
                assert run_count is not None
                if int(run_count[0]) >= per_run_limit:
                    return False
            if tenant_daily_limit:
                daily_count = conn.execute(
                    "SELECT count(*) FROM audit_log "
                    "WHERE tenant_id=%s AND action='tool_policy.quota_reserve' "
                    "AND (ts AT TIME ZONE 'Asia/Seoul')::date="
                    "(now() AT TIME ZONE 'Asia/Seoul')::date",
                    (tenant_id,),
                ).fetchone()
                assert daily_count is not None
                if int(daily_count[0]) >= tenant_daily_limit:
                    return False

            diff_ref = json.dumps(
                {
                    "audit_event_id": f"tool:{tenant_id}:{run_id}:{call.tool_call_id}:quota",
                    "event": "quota_reserve",
                    "policy_version": call.policy_version,
                    "run_id": run_id,
                    "tool_call_id": call.tool_call_id,
                    "tool_name": call.tool_name,
                    "tool_registry_version": call.identity.tool_registry_version,
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            conn.execute(
                "INSERT INTO audit_log(id, tenant_id, actor_id, action, target, diff_ref) "
                "VALUES (%s,%s,%s,'tool_policy.quota_reserve',%s,%s)",
                (
                    reservation_id,
                    tenant_id,
                    _uuid_or_none(call.identity.actor_id),
                    call.tool_call_id,
                    diff_ref,
                ),
            )
        return True


def _uuid_or_none(value: str) -> str | None:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return None
