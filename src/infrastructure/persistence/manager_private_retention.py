"""Bounded expired private-record deletion, independent of agent/model assembly."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from psycopg.rows import dict_row

from src.infrastructure.persistence.tenant_scope import GucTenantScope


class PostgresManagerPrivateRetention:
    """Reuse the expired-only database functions with tenant scope and no human identity."""

    def __init__(self, conn_factory: Callable[[], Any], *, batch_size: int = 250) -> None:
        if type(batch_size) is not int or not 1 <= batch_size <= 1000:
            raise ValueError("batch_size must be an integer between one and 1000")
        self._connect, self._batch_size = conn_factory, batch_size

    def purge_outputs(self, tenant_id: str) -> int:
        return self._purge(
            tenant_id, "SELECT app.purge_manager_operational_outputs(%s,%s) AS count"
        )

    def purge_notes(self, tenant_id: str) -> int:
        return self._purge(tenant_id, "SELECT app.purge_manager_agent_case_notes(%s,%s) AS count")

    def purge_attestations(self, tenant_id: str) -> int:
        return self._purge(tenant_id, "SELECT app.purge_manager_human_attestations(%s,%s) AS count")

    def purge_interactions(self, tenant_id: str) -> int:
        tenant = str(UUID(tenant_id))
        with self._connect() as conn, conn.transaction(), conn.cursor() as cur:
            GucTenantScope(tenant).apply(conn)
            cur.execute(
                "WITH expired AS (SELECT tenant_id,namespace,key FROM agent_store "
                "WHERE tenant_id=%s AND namespace[1] IN ('manager_task_interaction',"
                "'manager_message_interaction','manager_task_interaction_receipts','manager_interaction_default','manager_interaction_default_receipts',"
                "'manager_conversation_draft','manager_conversation_draft_receipts','manager_task_feedback',"
                "'manager_conversation_reply_links') "
                "AND (value->>'expires_at')::timestamptz<=clock_timestamp() "
                "ORDER BY updated_at LIMIT %s FOR UPDATE SKIP LOCKED) "
                "DELETE FROM agent_store s USING expired e WHERE s.tenant_id=e.tenant_id "
                "AND s.namespace=e.namespace AND s.key=e.key",
                (tenant, self._batch_size),
            )
            return cur.rowcount

    def _purge(self, tenant_id: str, query: str) -> int:
        tenant = str(UUID(tenant_id))
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            GucTenantScope(tenant).apply(conn)
            cur.execute(query, (tenant, self._batch_size))
            return int(cur.fetchone()["count"])
