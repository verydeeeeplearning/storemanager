"""Project immutable dossier lifecycle receipts into the parent's existing trajectory."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from psycopg.rows import dict_row

from src.domain.errors import InvalidValue

_FAILURES = frozenset({"failed", "cancelled", "timed_out", "budget_exhausted"})


@dataclass(frozen=True)
class DossierAttemptTracer:
    inner: Any
    job_id: str
    attempt: int

    def __post_init__(self) -> None:
        if type(self.attempt) is not int or self.attempt < 1:
            raise InvalidValue("dossier trace requires a claimed attempt")

    def _key(self, logical_key: str) -> str:
        return f"dossier:{self.job_id}:attempt:{self.attempt}:{logical_key}"

    def record_guarded(self, ctx: Any, event: str, key: str, **kwargs: Any) -> Any:
        return self.inner.record_guarded(ctx, event, self._key(key), **kwargs)

    def record_many_guarded(self, ctx: Any, specs: Any) -> None:
        self.inner.record_many_guarded(
            ctx, [(event, self._key(key), kwargs) for event, key, kwargs in specs]
        )

    def model_settlement(self, ctx: Any, request_id: str) -> Any:
        return self.inner.model_settlement(ctx, request_id)


@dataclass(frozen=True)
class PostgresDossierTraceProjection:
    conn_factory: Callable[[], Any]
    run_store: Any
    tracer: Any

    def run_once(self, scope: Any, *, limit: int = 200) -> None:
        if type(limit) is not int or not 1 <= limit <= 200:
            raise InvalidValue("dossier trace projection limit must be between one and 200")
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # Match ActiveRuntimeTracer's span key; redaction may change payload_ref.
                cur.execute(
                    "SELECT e.event_id::text,e.event_ref,e.event_name,e.created_at,"
                    "j.parent_run_id::text,g.created_at AS run_created_at "
                    "FROM deep_agent_job_events e JOIN deep_agent_jobs j "
                    "ON j.tenant_id=e.tenant_id AND j.job_id=e.job_id "
                    "JOIN graph_runs g ON g.tenant_id=j.tenant_id AND g.run_id=j.parent_run_id "
                    "WHERE e.tenant_id=%s AND j.capability='mon03' "
                    "AND j.job_kind='mon03_grant_dossier' AND e.event_name<>'heartbeat' "
                    "AND NOT EXISTS ("
                    "SELECT 1 FROM agent_trajectory_events t WHERE t.tenant_id=e.tenant_id "
                    "AND t.run_id=j.parent_run_id AND t.span_id=substr(encode(sha256(convert_to("
                    "(g.runtime_identity->>'run_id') || ':dossier:event:' || e.event_id::text,"
                    "'UTF8')),'hex'),1,32)) "
                    "ORDER BY e.created_at,e.job_id,e.event_seq LIMIT %s",
                    (scope.tenant_id, limit),
                )
                rows = cur.fetchall()
        for row in rows:
            state = self.run_store.load(row["parent_run_id"], scope)
            if state.policy is None:
                raise InvalidValue("dossier trace requires its frozen parent policy")
            ctx = SimpleNamespace(
                identity=state.identity, policy=state.policy, capability=state.capability
            )
            # Original run time preserves routing across a sink switch and process restart.
            self.tracer.record_guarded(
                ctx,
                "agent.run",
                f"agent:run:{state.identity.run_id}:start",
                started_at=row["run_created_at"],
            )
            self.tracer.record_guarded(
                ctx,
                "guardrail.block" if row["event_name"] in _FAILURES else "agent.step",
                f"dossier:event:{row['event_id']}",
                payload_ref=row["event_ref"],
                started_at=row["created_at"],
            )
