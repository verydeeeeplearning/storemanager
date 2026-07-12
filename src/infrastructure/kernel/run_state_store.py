"""Durable run state machine — RunStateStore/Checkpointer 구현 (PLAN_27 Task 1, SPEC §3.0.2).

전이는 DB compare-and-set(run_version + status)로만 수행하고, 허용 규칙은 도메인
`run_transition`이 강제한다. terminal immutable. checkpoint는 모든 런타임 경계에 기록.
HITL resume nonce는 graph_resumes UNIQUE로 정확히 한 번만 소비한다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.interfaces.ports import RuntimeControlKnobs, RuntimeIdentity, RuntimeState
from src.domain.value_objects.run_state import TERMINAL_STATES, RunStatus, run_transition

ConnFactory = Callable[[], Connection]


class RunCASConflict(Exception):
    """compare-and-set 실패 — run_version/status가 기대와 다름(동시성)."""


class ResumeAlreadyConsumed(Exception):
    """동일 approval_request_id/resume_nonce 재소비 시도 (멱등 위반)."""


def _stub_identity(tenant_id: str, run_id: str, store_id: str | None) -> RuntimeIdentity:
    """Scheduler-origin run identity until user-origin identity persistence is wired."""
    return RuntimeIdentity(
        tenant_id=tenant_id,
        store_id=store_id,
        actor_id=str(uuid5(NAMESPACE_URL, f"storeos:platform-service-account:{tenant_id}")),
        actor_role="agent",
        session_id="",
        thread_id="",
        run_id=run_id,
        trace_id="",
        event_id="",
        idempotency_key="",
        graph_version="",
        prompt_version="",
        agent_version="",
        model_name=None,
        tool_registry_version="",
        model_policy_version="",
        policy_version="",
        okf_commit_sha="",
        ruleset_version="",
        auth_type="platform_service_account",
        caller_actor_id=None,
    )


def _to_state(row: dict[str, Any]) -> RuntimeState:
    return RuntimeState(
        run_id=str(row["run_id"]),
        run_version=row["run_version"],
        status=row["status"],
        identity=_stub_identity(
            str(row["tenant_id"]),
            str(row["run_id"]),
            str(row["store_id"]) if row.get("store_id") is not None else None,
        ),
        control=RuntimeControlKnobs(),
        termination_reason=None,
        capability=row.get("capability") or "",  # NULL/미존재 → '' (F-D-2)
    )


class PostgresRunStateStore:
    """RunStateStore 포트 구현 (app role 커넥션 + TenantScope GUC)."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def create(
        self,
        run_id: str,
        scope: Any,
        status: RunStatus = RunStatus.CREATED,
        *,
        capability: str | None = None,
        store_id: str | None = None,
    ) -> RuntimeState:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "INSERT INTO graph_runs(run_id, tenant_id, store_id, run_version, "
                    "status, capability) "
                    "VALUES (%s, %s, %s, 0, %s, %s) "
                    "ON CONFLICT (run_id) DO UPDATE SET "
                    "updated_at = graph_runs.updated_at "
                    "WHERE graph_runs.tenant_id = EXCLUDED.tenant_id "
                    "AND graph_runs.store_id IS NOT DISTINCT FROM EXCLUDED.store_id "
                    "RETURNING *",
                    (run_id, scope.tenant_id, store_id, status.value, capability),
                )
                row = cur.fetchone()
                assert row is not None
                return _to_state(row)

    def load(self, run_id: str, scope: Any) -> RuntimeState:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT * FROM graph_runs WHERE run_id = %s", (run_id,))
                row = cur.fetchone()
                if row is None:
                    raise KeyError(f"run not found: {run_id}")
                return _to_state(row)

    def compare_and_set(self, current: RuntimeState, next_status: str, scope: Any) -> RuntimeState:
        # 도메인이 허용 전이/terminal immutability를 강제(불법 시 IllegalTransition).
        target = run_transition(RunStatus(current.status), RunStatus(next_status))
        termination = target.value if target in TERMINAL_STATES else None
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "UPDATE graph_runs SET status = %s, run_version = run_version + 1, "
                    "termination_reason = COALESCE(%s, termination_reason), updated_at = now() "
                    "WHERE run_id = %s AND run_version = %s AND status = %s RETURNING *",
                    (
                        target.value,
                        termination,
                        current.run_id,
                        current.run_version,
                        current.status,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    raise RunCASConflict(
                        f"CAS 실패: run={current.run_id} "
                        f"expected v{current.run_version}/{current.status}"
                    )
                return _to_state(row)

    def checkpoint(self, run_id: str, event_name: str, payload_ref: str | None, scope: Any) -> None:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            conn.execute(
                "INSERT INTO graph_checkpoints(tenant_id, run_id, event_name, payload_ref) "
                "VALUES (%s, %s, %s, %s)",
                (scope.tenant_id, run_id, event_name, payload_ref),
            )

    def checkpoints(self, run_id: str, scope: Any) -> list[str]:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT event_name FROM graph_checkpoints WHERE run_id = %s ORDER BY seq",
                    (run_id,),
                )
                return [r[0] for r in cur.fetchall()]

    def consume_resume_nonce(
        self, run_id: str, approval_request_id: str, resume_nonce: str, scope: Any
    ) -> None:
        """graph_resumes UNIQUE로 정확히 한 번만 소비 — 중복 시 ResumeAlreadyConsumed."""
        from psycopg.errors import UniqueViolation

        with self._connect() as conn:
            try:
                with conn.transaction():
                    scope.apply(conn)
                    conn.execute(
                        "INSERT INTO graph_resumes(id, tenant_id, run_id, approval_request_id, "
                        "resume_nonce, consumed_at) "
                        "VALUES (gen_random_uuid(), %s, %s, %s, %s, now())",
                        (scope.tenant_id, run_id, approval_request_id, resume_nonce),
                    )
            except UniqueViolation as exc:
                raise ResumeAlreadyConsumed(
                    f"resume 재소비 거부: approval={approval_request_id}"
                ) from exc


class PostgresResumeNonceConsumer:
    """graph_resumes 단일소비 어댑터 — capability 그래프 consume_resume 노드 백킹 (INV-2/INV-6).

    `PostgresRunStateStore.consume_resume_nonce`를 재사용(단일 구현). run당 결정적 nonce로
    INSERT를 시도하고, UNIQUE 충돌이면 False(이미 소비)를 반환해 노드가 act를 우회하게 한다.
    """

    def __init__(self, store: PostgresRunStateStore) -> None:
        self._store = store

    def __call__(self, run_id: str, approval_request_id: str, scope: Any) -> bool:
        nonce = f"{run_id}:resume"
        try:
            self._store.consume_resume_nonce(run_id, approval_request_id, nonce, scope)
            return True
        except ResumeAlreadyConsumed:
            return False
