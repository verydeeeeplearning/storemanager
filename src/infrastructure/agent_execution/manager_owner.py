"""Canonical manager input, real remote lease and atomic private result settlement."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid5

from langchain_core.messages import convert_to_messages
from psycopg.rows import dict_row

from src.application.run_context import RunContextResolver
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.agent_execution.authority import FrozenExecution, payload_digest
from src.infrastructure.agent_execution.manager_scope import ManagerExecutionScope
from src.infrastructure.agent_execution.postgres_source import PostgresExecutionSource
from src.infrastructure.kernel.run_queue import PostgresRunQueue, _validate_lease_seconds
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now


class _ManagerSource(PostgresExecutionSource):
    def __init__(self, owner: PostgresManagerExecutionOwner):
        self.owner = owner
        super().__init__(
            connect=owner.connect,
            scope=owner.scope,
            access=owner.wakeups._access,
            check_runtime=owner.check_source,
            load_payload=owner.payload,
            resume_from_approval=owner.resume,
        )

    def freeze(self, identity: Any, run_id: str) -> FrozenExecution:
        self.owner.prepare(identity, run_id)
        with self.owner.snapshot(run_id) as frame:
            return self._frozen(frame)

    def _frozen(self, frame: Any) -> FrozenExecution:
        cur, row, ctx, access, body = frame
        if row["execution_backend"] != "langsmith":
            raise PermissionDenied("manager source is not remotely owned")
        stopped = row["stop_requested_at"] is not None or row["status"] in TERMINAL_STATES
        if not stopped:
            self.owner.require_lease(cur, row, ctx)
        authority = ctx.identity.authority_context
        return FrozenExecution(
            ctx.identity.run_id,
            ctx.identity.tenant_id,
            ctx.identity.store_id,
            access.actor_id,
            "manager",
            ctx.run_version,
            str(authority["manager_message_id"]),
            datetime.fromisoformat(str(authority["manager_input_expires_at"])),
            payload_digest(self.owner.initial_payload(ctx, body)),
            stopped,
            payload_digest({"identity": asdict(ctx.identity), "policy": asdict(ctx.policy)}),
        )

    def current(self, original: FrozenExecution) -> FrozenExecution:
        with self.owner.snapshot(original.run_id) as frame:
            return self._frozen(frame)

    def payload(self, record: FrozenExecution) -> dict[str, Any]:
        with self.owner.snapshot(record.run_id) as frame:
            if self._frozen(frame) != record:
                raise PermissionDenied("canonical manager execution input changed")
            return self.owner.initial_payload(frame[2], frame[4])


class PostgresManagerExecutionOwner:
    def __init__(
        self,
        *,
        connect: Callable[[], Any],
        scope: Any,
        wakeups: Any,
        initial_input: Callable[..., dict[str, Any]],
        final_answer: Callable[[Any], str | None],
        lease_seconds: int = 600,
        resume_from_approval: Callable[..., Any] | None = None,
        store_id: str | None = None,
    ):
        self.connect, self.wakeups = connect, wakeups
        self._initial_input, self._final_answer = initial_input, final_answer
        self.scope = ManagerExecutionScope(
            connect, scope.tenant_id, scope.actor_id, scope.actor_role, store_id
        )
        self.lease_seconds = _validate_lease_seconds(lease_seconds)
        self.messages = PostgresManagerAgentMessages(wakeups)
        self.processing = wakeups._inputs._processing
        self.queue = PostgresRunQueue(connect)
        self._resume = resume_from_approval
        self.source = _ManagerSource(self)

    def _context(self, row: Any) -> Any:
        ctx = self.messages._context(row)
        if (
            ctx.capability != "mgr01"
            or ctx.identity.authority_context.get("manager_stage") != "agent"
        ):
            raise PermissionDenied("remote manager requires its canonical message run")
        control = RunContextResolver._control_from_policy(
            ctx.policy,
            ctx.capability,
            staged_admission=self.wakeups._runs._staged_admission,
        )
        return replace(ctx, control=control)

    def _row(self, cur: Any, run_id: str, *, lock: bool = False) -> Any:
        return self.messages._run(cur, run_id, self.scope.tenant_id, lock=lock)

    def _access(self, run_id: str) -> Any:
        with self.connect() as conn, conn.transaction():
            GucTenantScope(self.scope.tenant_id, self.scope.actor_id, self.scope.actor_role).apply(
                conn
            )
            with conn.cursor(row_factory=dict_row) as cur:
                ctx = self._context(self._row(cur, run_id))
        access = self.wakeups.resolve_access(ctx)
        if (access.tenant_id, access.actor_id) != (self.scope.tenant_id, self.scope.actor_id):
            raise PermissionDenied("manager acting identity differs from its database scope")
        if self.scope.store_id is not None and ctx.identity.store_id != self.scope.store_id:
            raise PermissionDenied("manager run differs from the bound store")
        return access

    @contextmanager
    def snapshot(self, run_id: str):
        access = self._access(run_id)
        with self.processing._session(access) as cur:
            self.scope.apply(cur.connection)
            initial = self._context(self._row(cur, run_id))
            body = self.wakeups.validate_in_transaction(cur, access, initial, lock=True)
            row = self._row(cur, run_id, lock=True)
            ctx = self._context(row)
            if ctx.identity != initial.identity or ctx.policy != initial.policy:
                body = self.wakeups.validate_in_transaction(cur, access, ctx)
            yield cur, row, ctx, access, body

    def require_lease(self, cur: Any, row: Any, ctx: Any) -> None:
        if (
            row["execution_backend"] != "langsmith"
            or ctx.lease_owner != "remote-manager:" + ctx.identity.run_id
        ):
            raise VersionUnavailable("manager lease belongs to another executor")
        self.messages._require_lease(cur, row, ctx)

    def identity_for(self, row: Mapping[str, Any]) -> ProductIdentity:
        access = self._access(str(row["run_id"]))
        return ProductIdentity(access.tenant_id, access.actor_id, access.role)

    def prepare(self, identity: Any, run_id: str) -> None:
        access = self._access(run_id)
        if (identity.tenant_id, identity.actor_id) != (access.tenant_id, access.actor_id):
            raise PermissionDenied("remote claim belongs to another manager caller")
        owner = "remote-manager:" + str(UUID(run_id))
        with self.processing._session(access) as cur:
            ctx = self._context(self._row(cur, run_id))
            self.wakeups.validate_in_transaction(cur, access, ctx, lock=True)
            row = self._row(cur, run_id, lock=True)
            ctx = self._context(row)
            self.wakeups.validate_in_transaction(cur, access, ctx)
            if row["status"] in TERMINAL_STATES or row["stop_requested_at"] is not None:
                # A stopped live remote owner must still reconcile, without renewing authority.
                if row["execution_backend"] == "langsmith" and row["lease_owner"] == owner:
                    return
                raise PermissionDenied("a stopped or terminal run cannot be adopted")
            if row["execution_backend"] == "local":
                if row["status"] != "created" or row["lease_owner"] is not None:
                    raise PermissionDenied("local manager is already claimed")
                increment = 1
            elif row["execution_backend"] == "langsmith" and row["lease_owner"] == owner:
                increment = 0  # Same sole Native execution, never a second local attempt.
            else:
                raise PermissionDenied("manager lease belongs to another executor")
            expiry = datetime.fromisoformat(
                str(ctx.identity.authority_context["manager_input_expires_at"])
            )
            cur.execute(
                "UPDATE graph_runs SET execution_backend='langsmith',lease_owner=%s,"
                "lease_expires_at=LEAST(clock_timestamp()+make_interval(secs=>%s),%s),"
                "run_version=run_version+%s,updated_at=clock_timestamp() "
                "WHERE tenant_id=%s AND run_id=%s AND run_version=%s AND stop_requested_at IS NULL",
                (
                    owner,
                    self.lease_seconds,
                    expiry,
                    increment,
                    access.tenant_id,
                    run_id,
                    ctx.run_version,
                ),
            )
            if cur.rowcount != 1:
                raise VersionUnavailable("remote manager claim changed")

    def check_source(self, state: Any) -> None:
        # Read authorization is not an execution lease; the invocation/ports check both.
        ctx = SimpleNamespace(
            identity=state.identity, capability=state.capability, workflow=state.workflow
        )
        self.wakeups.assert_current(ctx)
        RunContextResolver._control_from_policy(
            state.policy,
            state.capability,
            staged_admission=self.wakeups._runs._staged_admission,
        )

    @staticmethod
    def _pins(record: FrozenExecution, ctx: Any) -> None:
        authority = ctx.identity.authority_context
        if (
            (
                ctx.identity.tenant_id,
                ctx.identity.store_id,
                authority.get("acting_for_actor_id"),
                ctx.identity.run_id,
            )
            != (record.tenant_id, record.store_id, record.actor_id, record.run_id)
            or record.graph != "manager"
            or authority.get("manager_message_id") != record.source_ref
            or payload_digest({"identity": asdict(ctx.identity), "policy": asdict(ctx.policy)})
            != record.authority_sha256
        ):
            raise PermissionDenied("remote manager frozen authority changed")

    def context(self, record: FrozenExecution, *, require_lease: bool = True) -> Any:
        with self.snapshot(record.run_id) as (cur, row, ctx, access, body):
            self._pins(record, ctx)
            if ctx.run_version != record.run_version:
                saved = self._saved(cur, row, record) if not require_lease else None
                if saved is None or saved["result_ref"] is None:
                    raise VersionUnavailable("manager source version changed")
                # Reference to the proved completed invocation; never an execution claim.
                ctx = replace(ctx, run_version=record.run_version, lease_owner=None)
            if require_lease:
                self.require_lease(cur, row, ctx)
            return ctx

    def payload(self, record: FrozenExecution) -> dict[str, Any]:
        return self.source.payload(record)

    def initial_payload(self, ctx: Any, body: str) -> dict[str, Any]:
        prepared = datetime.fromisoformat(
            str(ctx.identity.authority_context["manager_input_prepared_at"])
        )
        return self._initial_input(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": mask_identity_in_model_text(body),
                    }
                ]
            },
            prepared_at=prepared,
        )

    def resume(self, record: FrozenExecution, approval_id: str, native: Any) -> Any:
        if self._resume is None:
            raise PermissionDenied("canonical manager approval owner is not connected")
        return self._resume(record, approval_id, native)

    def _saved(self, cur: Any, row: Any, record: FrozenExecution) -> Any:
        cur.execute(
            "SELECT * FROM agent_remote_executions WHERE tenant_id=%s AND run_id=%s",
            (record.tenant_id, record.run_id),
        )
        saved = cur.fetchone()
        if saved is None or FrozenExecution.parse(saved["source"]) != record:
            raise PermissionDenied("canonical manager execution receipt is unavailable")
        self._pins(record, self._context(row))
        if saved["result_ref"] is not None and (
            row["run_version"] != saved["settled_run_version"]
            or row["status"] != saved["result_status"]
            or row["lease_owner"] is not None
        ):
            raise PermissionDenied("manager settlement no longer matches its terminal run")
        return saved

    def _lock_conversation(self, cur: Any, access: Any, ctx: Any) -> None:
        self.processing._load(
            cur,
            str(ctx.identity.authority_context["manager_conversation_id"]),
            access,
            now=db_now(cur),
            lock=True,
        )

    def receipt(self, record: FrozenExecution, key: str) -> str | None:
        access = self._access(record.run_id)
        with self.processing._session(access) as cur:
            self.scope.apply(cur.connection)
            row = self._row(cur, record.run_id)
            self._lock_conversation(cur, access, self._context(row))
            saved = self._saved(cur, row, record)
            if saved["result_ref"] is None:
                return None
            if str(saved["result_key"]) != key:
                raise InvalidValue("manager result key changed")
            return str(saved["result_ref"])

    def apply(self, record: FrozenExecution, result: Mapping[str, Any], key: str) -> str:
        UUID(key)
        access = self._access(record.run_id)
        digest = payload_digest(dict(result))
        with self.processing._session(access) as cur:
            self.scope.apply(cur.connection)
            self._lock_conversation(cur, access, self._context(self._row(cur, record.run_id)))
            row = self._row(cur, record.run_id, lock=True)
            ctx = self._context(row)
            saved = self._saved(cur, row, record)
            if saved["result_ref"] is not None:
                if str(saved["result_key"]) != key or saved["result_sha256"] != digest:
                    raise InvalidValue("manager result receipt was reused with different input")
                return str(saved["result_ref"])
            if row["execution_backend"] != "langsmith" or ctx.run_version != record.run_version:
                raise VersionUnavailable("manager result lost its current remote version")
            self.wakeups.validate_in_transaction(cur, access, ctx)
            stopped = row["stop_requested_at"] is not None
            if ctx.lease_owner != "remote-manager:" + record.run_id:
                raise VersionUnavailable("manager result lease belongs to another executor")
            self.messages._require_lease(cur, row, ctx, allow_stopped=stopped)
            native_id = result.get("native_run_id")
            if native_id is None:
                expected = str(
                    uuid5(UUID(record.run_id), f"result:{record.run_version}:unstarted-stop")
                )
                cur.execute(
                    "SELECT 1 FROM agent_remote_operations WHERE tenant_id=%s AND run_id=%s "
                    "AND value->>'action' IN ('start','resume')",
                    (record.tenant_id, record.run_id),
                )
                if not stopped or result.get("native_status") != "not_started" or cur.fetchone():
                    raise PermissionDenied("unstarted cancellation has an execution operation")
            else:
                expected = str(
                    uuid5(UUID(record.run_id), f"result:{record.run_version}:{native_id}")
                )
                cur.execute(
                    "SELECT 1 FROM agent_remote_operations WHERE tenant_id=%s AND run_id=%s "
                    "AND native_run_id=%s AND consumed AND value->>'action' IN ('start','resume') "
                    "AND (value->>'run_version')::bigint=%s",
                    (record.tenant_id, record.run_id, native_id, record.run_version),
                )
                if cur.fetchone() is None:
                    raise PermissionDenied("manager result has no consumed Native operation")
            if (
                key != expected
                or result.get("thread_id") != record.thread_id
                or result.get("run_id") != record.run_id
            ):
                raise PermissionDenied("manager result differs from its canonical execution")
            status = (
                "cancelled"
                if stopped
                else {"success": "completed", "error": "failed", "timeout": "timed_out"}.get(
                    str(result.get("native_status"))
                )
            )
            if (
                status is None
                or status == "completed"
                and not stopped
                and (
                    result.get("next") or any(t.get("interrupts") for t in result.get("tasks", []))
                )
            ):
                raise InvalidValue("unfinished Native work cannot be settled")
            message_id = None
            if status == "completed":
                answer = self._final_answer(
                    SimpleNamespace(
                        values={
                            **result,
                            "messages": convert_to_messages(result.get("messages", [])),
                        }
                    )
                )
                if answer is None:
                    raise InvalidValue("completed manager has no publishable answer")
                message_id = self.messages.publish_answer_in_transaction(
                    cur, ctx, answer, "remote-result:" + key
                )
            else:
                self.messages._fail_in_transaction(cur, access, ctx)
            if stopped:
                done = self.queue.consume_stop_request(
                    record.run_id,
                    self.scope,
                    worker_id=ctx.lease_owner,
                    run_version=ctx.run_version,
                    connection=cur.connection,
                )
            else:
                done = self.queue.complete(
                    record.run_id,
                    self.scope,
                    worker_id=ctx.lease_owner,
                    run_version=ctx.run_version,
                    termination_reason=status,
                    connection=cur.connection,
                )
            if not done:
                raise VersionUnavailable("manager terminal transition lost its lease")
            final = self._row(cur, record.run_id)
            ref = str(uuid5(UUID(record.run_id), "manager-settlement:" + key))
            cur.execute(
                "UPDATE agent_remote_executions SET result_key=%s,result_ref=%s,result_sha256=%s,"
                "result_status=%s,result_message_id=%s,result_native_run_id=%s,"
                "settled_run_version=%s "
                "WHERE tenant_id=%s AND run_id=%s AND result_ref IS NULL",
                (
                    key,
                    ref,
                    digest,
                    status,
                    message_id,
                    native_id,
                    final["run_version"],
                    record.tenant_id,
                    record.run_id,
                ),
            )
            if cur.rowcount != 1:
                raise VersionUnavailable("manager settlement receipt changed")
            return ref

    def completed(self, identity: Any, run_id: str) -> dict[str, Any] | None:
        access = self._access(run_id)
        if (identity.tenant_id, identity.actor_id) != (access.tenant_id, access.actor_id):
            raise PermissionDenied("manager result belongs to another caller")
        with self.processing._session(access) as cur:
            self.scope.apply(cur.connection)
            row = self._row(cur, run_id)
            self._lock_conversation(cur, access, self._context(row))
            cur.execute(
                "SELECT source FROM agent_remote_executions WHERE tenant_id=%s AND run_id=%s",
                (access.tenant_id, run_id),
            )
            receipt = cur.fetchone()
            if receipt is None:
                return None
            record = FrozenExecution.parse(receipt["source"])
            saved = self._saved(cur, row, record)
            if saved["result_ref"] is None:
                return None
            return {
                "run_id": run_id,
                "thread_id": record.thread_id,
                "delivery": "submitted",
                "native_run_id": str(saved["result_native_run_id"])
                if saved["result_native_run_id"]
                else None,
                "native_status": {"completed": "success", "timed_out": "timeout"}.get(
                    saved["result_status"], "error"
                ),
                "business_status": saved["result_status"],
                "stopped": saved["result_status"] == "cancelled",
                "result_ref": str(saved["result_ref"]),
                "result_message_id": str(saved["result_message_id"])
                if saved["result_message_id"]
                else None,
            }
