"""현재 scope의 명시적 Agent 후보만 읽습니다. 채택의 CAS는 P3 source가 소유합니다."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.agent_execution.dispatch import AgentWork


class PostgresDispatchQueue:
    def __init__(
        self,
        *,
        connect: Callable[[], Any],
        scope: Any,
        identity_for: Callable[[Mapping[str, Any]], ProductIdentity],
        manager_only: bool = False,
    ):
        self.connect, self.scope, self.identity_for = connect, scope, identity_for
        self.tenant_id = scope.tenant_id
        self.manager_only = manager_only

    def pending(self, limit: int) -> Sequence[AgentWork]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("dispatch candidate limit must be between 1 and 100")
        with self.connect() as conn, conn.transaction():
            self.scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT g.* FROM graph_runs g LEFT JOIN agent_remote_executions e "
                    "ON e.tenant_id=g.tenant_id AND e.run_id=g.run_id WHERE g.tenant_id=%s "
                    "AND NOT(g.status=ANY(%s::text[])) AND (g.execution_backend='langsmith' "
                    "OR (g.execution_backend='local' AND g.status='created' "
                    "AND g.lease_owner IS NULL)) "
                    "AND (g.capability='mgr01' OR g.runtime_identity->'authority_context'->>"
                    "'agent_graph'=ANY(%s::text[])) "
                    "AND (NOT %s OR (g.capability='mgr01' AND g.runtime_identity->"
                    "'authority_context'->>'manager_stage'='agent' AND g.runtime_identity->"
                    "'authority_context'->>'acting_for_actor_id'=%s AND "
                    "(%s::uuid IS NULL OR g.store_id=%s::uuid))) "
                    "ORDER BY COALESCE(e.last_polled_at,g.created_at),g.run_id LIMIT %s",
                    (
                        self.tenant_id,
                        sorted(str(s) for s in TERMINAL_STATES),
                        ["manager", "patrol", "concierge", "dossier", "replay"],
                        self.manager_only,
                        getattr(self.scope, "actor_id", None),
                        getattr(self.scope, "store_id", None),
                        getattr(self.scope, "store_id", None),
                        limit,
                    ),
                )
                rows = cur.fetchall()
        result = []
        for row in rows:
            identity = self.identity_for(row)
            if identity.tenant_id != self.tenant_id:
                raise PermissionDenied("canonical dispatch identity differs from current scope")
            result.append(AgentWork(identity, str(row["run_id"])))
        return result

    def observed(self, item: AgentWork) -> None:
        if item.identity.tenant_id != self.tenant_id:
            raise PermissionDenied("poll marker differs from current scope")
        with self.connect() as conn, conn.transaction():
            self.scope.apply(conn)
            conn.execute(
                "UPDATE agent_remote_executions SET last_polled_at=clock_timestamp() "
                "WHERE tenant_id=%s AND run_id=%s",
                (self.tenant_id, item.run_id),
            )
