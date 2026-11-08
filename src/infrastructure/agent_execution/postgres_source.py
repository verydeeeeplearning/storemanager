"""기존 graph_runs의 동결·원천·현재 권한을 Agent Server 접수에 연결합니다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.errors import PermissionDenied
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.agent_execution.authority import FrozenExecution, payload_digest
from src.infrastructure.kernel.run_state_store import _to_state


class PostgresExecutionSource:
    def __init__(
        self,
        *,
        connect: Callable[[], Any],
        scope: Any,
        access: Any,
        check_runtime: Callable[[Any], None],
        load_payload: Callable[[FrozenExecution], dict[str, Any]],
        resume_from_approval: Callable[
            [FrozenExecution, str, Any], tuple[FrozenExecution, dict[str, Any]]
        ],
    ):
        self._connect, self._scope, self._access = connect, scope, access
        self._check_runtime, self._payload, self._resume = (
            check_runtime,
            load_payload,
            resume_from_approval,
        )

    def _decode(self, row: dict[str, Any], *, now: datetime) -> FrozenExecution:
        state = _to_state(row)  # Existing strict frozen pin/policy decoder.
        if state.policy is None:
            raise PermissionDenied("run has no frozen policy")
        self._check_runtime(state)  # Current delegation, service identity and budget owner.
        identity = state.identity
        context = identity.authority_context
        actor = context.get("acting_for_actor_id")
        role = context.get("acting_for_role")
        if not actor and identity.auth_type == "on_behalf_of":
            actor, role = identity.actor_id, identity.actor_role
        if not isinstance(actor, str) or not isinstance(role, str) or not identity.store_id:
            raise PermissionDenied("run has no frozen acting identity")
        access = self._access.resolve(
            SimpleNamespace(tenant_id=identity.tenant_id, actor_id=actor, role=role, store_id=None)
        )
        if (
            (access.tenant_id, access.actor_id) != (identity.tenant_id, actor)
            or access.role not in {"owner", "hq_admin", "store_manager"}
            or identity.store_id not in access.authorized_store_ids
        ):
            raise PermissionDenied("run no longer has current store membership")
        ref = (
            context.get("source_ref")
            or context.get("manager_message_id")
            or context.get("manager_source_id")
        )
        expiry = context.get("input_expires_at") or context.get("manager_input_expires_at")
        digest = context.get("input_sha256") or context.get("manager_input_sha256")
        graph = context.get("agent_graph") or ("manager" if state.capability == "mgr01" else None)
        if not all(isinstance(value, str) and value for value in (ref, expiry, digest, graph)):
            raise PermissionDenied("run has no canonical input/graph binding")
        deadline = datetime.fromisoformat(str(expiry))
        if deadline.utcoffset() is None or now >= deadline:
            raise PermissionDenied("run input has expired")
        record = FrozenExecution(
            state.run_id,
            identity.tenant_id,
            identity.store_id,
            actor,
            str(graph),
            state.run_version,
            str(ref),
            deadline,
            str(digest),
            stopped=state.stop_requested_at is not None or state.status in TERMINAL_STATES,
            authority_sha256=payload_digest(
                {"identity": asdict(identity), "policy": asdict(state.policy)}
            ),
        )
        if context.get("input_sha256") is None:
            # Existing manager_input_sha256 hashes private source content, not the
            # prepared graph JSON. Its original hash stays pinned in authority_sha256.
            # The required loader reuses that source owner's validation/preparation.
            record = replace(record, input_sha256=payload_digest(self._payload(record)))
        return record

    def freeze(self, identity: Any, run_id: str) -> FrozenExecution:
        with self._connect() as conn, conn.transaction():
            self._scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT *,clock_timestamp() AS checked_at FROM graph_runs WHERE "
                    "tenant_id=%s AND run_id=%s",
                    (self._scope.tenant_id, run_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise PermissionDenied("source run unavailable")
                record = self._decode(row, now=row["checked_at"])
                if (record.tenant_id, record.actor_id) != (identity.tenant_id, identity.actor_id):
                    raise PermissionDenied("source run belongs to another caller")
                if row["execution_backend"] == "local":
                    # The UPDATE serializes with the legacy queue's row lock. Do not
                    # hold it while another input-owner connection prepares the payload.
                    if (
                        row["status"] != "created"
                        or row["lease_owner"] is not None
                        or record.stopped
                    ):
                        raise PermissionDenied("local run is already owned or started")
                    cur.execute(
                        "UPDATE graph_runs SET execution_backend='langsmith' WHERE tenant_id=%s "
                        "AND run_id=%s AND execution_backend='local' AND lease_owner IS NULL "
                        "AND status='created' AND run_version=%s AND stop_requested_at IS NULL "
                        "AND runtime_identity=%s AND policy_snapshot=%s",
                        (
                            record.tenant_id,
                            run_id,
                            record.run_version,
                            Jsonb(row["runtime_identity"]),
                            Jsonb(row["policy_snapshot"]),
                        ),
                    )
                    if cur.rowcount != 1:
                        raise PermissionDenied("run ownership changed")
                return record

    def current(self, original: FrozenExecution) -> FrozenExecution:
        with self._connect() as conn, conn.transaction():
            self._scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT *,clock_timestamp() AS checked_at FROM graph_runs WHERE "
                    "tenant_id=%s AND run_id=%s AND execution_backend='langsmith'",
                    (original.tenant_id, original.run_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise PermissionDenied("remote source unavailable")
                return self._decode(row, now=row["checked_at"])

    def payload(self, record: FrozenExecution) -> dict[str, Any]:
        self.current(record)
        return self._payload(record)

    def stop(self, record: FrozenExecution, identity: Any) -> None:
        self.current(record)
        request_execution_stop(self._connect, self._scope, record, identity)

    def resume(
        self, record: FrozenExecution, approval_id: str, native: Any
    ) -> tuple[FrozenExecution, dict[str, Any]]:
        self.current(record)
        return self._resume(record, approval_id, native)


def request_execution_stop(
    connect: Any, scope: Any, record: FrozenExecution, identity: Any
) -> None:
    if (record.tenant_id, record.actor_id) != (identity.tenant_id, identity.actor_id):
        raise PermissionDenied("stop caller differs")
    with connect() as conn, conn.transaction():
        scope.apply(conn)
        row = conn.execute(
            "UPDATE graph_runs SET "
            "stop_requested_at=COALESCE(stop_requested_at,clock_timestamp()),"
            "stop_requested_by=COALESCE(stop_requested_by,%s::text),"
            "stop_reason=COALESCE(stop_reason,'remote_owner_stop'),"
            "stop_requested_run_version=COALESCE(stop_requested_run_version,run_version) "
            "WHERE tenant_id=%s AND run_id=%s AND execution_backend='langsmith' AND "
            "run_version=%s RETURNING run_id",
            (identity.actor_id, record.tenant_id, record.run_id, record.run_version),
        ).fetchone()
        if row is None:
            raise PermissionDenied("stop source changed")
