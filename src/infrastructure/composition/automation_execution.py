"""Native execution of the existing scheduler's real service-owned graph run."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID, uuid5

from psycopg.rows import dict_row

from src.application.run_context import RunContextResolver
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext, TenantScope
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.agent_execution.authority import (
    ExecutionAuthority,
    FrozenExecution,
    payload_digest,
)
from src.infrastructure.agent_execution.dispatch import ResultPending
from src.infrastructure.agent_execution.postgres_ledger import PostgresExecutionLedger
from src.infrastructure.agent_execution.postgres_source import request_execution_stop
from src.infrastructure.agent_execution.service import ExecutionService
from src.infrastructure.agent_execution.service_scope import ServiceExecutionScope, ServiceIdentity
from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
from src.infrastructure.agents.instructions import executes, instruction_for
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import _to_state


class AutomationExecutionSource:
    def __init__(self, owner: PostgresAutomationExecutionOwner):
        self.owner = owner

    def freeze(self, identity: Any, run_id: str) -> FrozenExecution:
        self.owner.prepare(identity, run_id)
        with self.owner.frame(run_id) as frame:
            return self.owner.frozen(*frame)

    def current(self, record: FrozenExecution) -> FrozenExecution:
        with self.owner.frame(record.run_id) as frame:
            return self.owner.frozen(*frame)

    def payload(self, record: FrozenExecution) -> dict[str, Any]:
        with self.owner.frame(record.run_id) as frame:
            if self.owner.frozen(*frame) != record:
                raise PermissionDenied("scheduled input changed")
            return self.owner.input(frame[2])

    def stop(self, record: FrozenExecution, identity: Any) -> None:
        self.current(record)
        request_execution_stop(self.owner.connect, self.owner.scope, record, identity)

    def resume(self, *_args: Any) -> Any:
        raise PermissionDenied("canonical scheduled approval-resume owner is not connected")


class PostgresAutomationExecutionOwner:
    def __init__(
        self, *, connect: Any, scope: ServiceExecutionScope, input_ttl_seconds: int = 3600
    ):
        if type(input_ttl_seconds) is not int or not 30 <= input_ttl_seconds <= 3600:
            raise InvalidValue(
                "scheduled input TTL must fit the configured 60-minute checkpoint TTL"
            )
        self.connect, self.scope = connect, scope
        self.ttl = timedelta(seconds=input_ttl_seconds)
        self.queue = PostgresRunQueue(connect)
        self.source = AutomationExecutionSource(self)

    def owned(self, identity: Any) -> None:
        if not isinstance(identity, ServiceIdentity) or (identity.tenant_id, identity.actor_id) != (
            self.scope.tenant_id,
            self.scope.actor_id,
        ):
            raise PermissionDenied("scheduled execution requires its actual platform principal")

    @contextmanager
    def frame(self, run_id: str, *, lock: bool = False):
        with self.connect() as conn, conn.transaction():
            self.scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM graph_runs WHERE tenant_id=%s AND run_id=%s"
                    + (" FOR UPDATE" if lock else ""),
                    (self.scope.tenant_id, run_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise PermissionDenied("scheduled source unavailable")
                state = _to_state(row)
                self.scope.assert_identity(cur, state.identity)
                authority = state.identity.authority_context
                if (
                    authority.get("authority_kind") != "automation"
                    or state.policy is None
                    or state.identity.store_id is None
                    or state.workflow is not None
                ):
                    raise PermissionDenied(
                        "scheduled source requires its supported frozen automation"
                    )
                cur.execute(
                    "SELECT enabled,capability,store_id FROM automation_registry "
                    "WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (self.scope.tenant_id, authority["automation_id"]),
                )
                registration = cur.fetchone()
                if (
                    registration is None
                    or registration["capability"] != state.capability
                    or str(registration["store_id"]) != state.identity.store_id
                ):
                    raise PermissionDenied(
                        "scheduled registration no longer matches its frozen source"
                    )
                ctx = RunContext(
                    identity=state.identity,
                    policy=state.policy,
                    capability=state.capability,
                    control=RunContextResolver._control_from_policy(state.policy, state.capability),
                    run_version=state.run_version,
                    lease_owner=row["lease_owner"],
                )
                if instruction_for(ctx.capability) is None:
                    raise PermissionDenied("scheduled capability has no admitted instruction")
                yield cur, {**row, "registration_enabled": registration["enabled"]}, ctx

    @staticmethod
    def worker(run_id: str) -> str:
        return "remote-automation:" + str(UUID(run_id))

    @staticmethod
    def input(ctx: Any) -> dict[str, Any]:
        return {"messages": [{"role": "user", "content": instruction_for(ctx.capability)}]}

    def require_lease(self, cur: Any, row: Any) -> None:
        cur.execute("SELECT clock_timestamp() AS now")
        if (
            row["execution_backend"] != "langsmith"
            or row["lease_owner"] != self.worker(str(row["run_id"]))
            or row["lease_expires_at"] is None
            or row["lease_expires_at"] <= cur.fetchone()["now"]
            or row["status"] in TERMINAL_STATES
        ):
            raise PermissionDenied("scheduled execution lost its actual remote lease")

    def prepare(self, identity: Any, run_id: str) -> None:
        self.owned(identity)
        with self.frame(run_id, lock=True) as (cur, row, ctx):
            deadline = row["created_at"] + self.ttl
            if row["execution_backend"] == "langsmith" and row["stop_requested_at"] is not None:
                return
            if not row["registration_enabled"]:
                raise PermissionDenied("scheduled registration is disabled")
            if row["execution_backend"] == "local":
                cur.execute(
                    "SELECT 1 FROM deep_agent_jobs WHERE tenant_id=%s AND parent_run_id=%s LIMIT 1",
                    (self.scope.tenant_id, run_id),
                )
                if cur.fetchone() is not None:
                    raise PermissionDenied("local parent already delegated canonical child work")
                if (
                    row["status"] != "created"
                    or row["lease_owner"] is not None
                    or row["stop_requested_at"] is not None
                ):
                    raise PermissionDenied("local worker already owns the scheduled run")
                increment = 1
            elif row["lease_owner"] == self.worker(run_id) and row["status"] not in TERMINAL_STATES:
                increment = 0
            else:
                raise PermissionDenied("scheduled run is terminal or owned by another executor")
            cur.execute(
                "UPDATE graph_runs SET execution_backend='langsmith',lease_owner=%s,"
                "lease_expires_at=LEAST(clock_timestamp()+interval '600 seconds',%s),"
                "run_version=run_version+%s,updated_at=clock_timestamp() "
                "WHERE tenant_id=%s AND run_id=%s AND run_version=%s "
                "AND stop_requested_at IS NULL AND clock_timestamp()<%s RETURNING run_id",
                (
                    self.worker(run_id),
                    deadline,
                    increment,
                    self.scope.tenant_id,
                    run_id,
                    ctx.run_version,
                    deadline,
                ),
            )
            if cur.fetchone() is None:
                raise PermissionDenied("scheduled admission expired or changed")

    def frozen(self, cur: Any, row: Any, ctx: Any) -> FrozenExecution:
        stopped = (
            row["stop_requested_at"] is not None
            or row["status"] in TERMINAL_STATES
            or not row["registration_enabled"]
        )
        if not stopped:
            self.require_lease(cur, row)
        return FrozenExecution(
            ctx.identity.run_id,
            ctx.identity.tenant_id,
            ctx.identity.store_id,
            ctx.identity.actor_id,
            "concierge" if executes(ctx.capability) else "patrol",
            ctx.run_version,
            str(ctx.identity.authority_context["source_payload_ref"]),
            row["created_at"] + self.ttl,
            payload_digest(self.input(ctx)),
            stopped,
            payload_digest({"identity": asdict(ctx.identity), "policy": asdict(ctx.policy)}),
        )

    def context(self, record: FrozenExecution, *, require_lease: bool = True) -> Any:
        with self.frame(record.run_id) as (cur, row, ctx):
            current = self.frozen(cur, row, ctx)
            if ctx.run_version != record.run_version and (
                require_lease or row["status"] not in TERMINAL_STATES
            ):
                raise PermissionDenied("scheduled generation changed")
            if replace(current, run_version=record.run_version, stopped=record.stopped) != record:
                raise PermissionDenied("scheduled authority changed")
            if require_lease:
                self.require_lease(cur, row)
            return (
                ctx
                if require_lease
                else replace(
                    ctx,
                    run_version=record.run_version,
                    lease_owner=None if row["status"] in TERMINAL_STATES else ctx.lease_owner,
                )
            )

    def saved(self, cur: Any, record: FrozenExecution, row: Any) -> Any:
        cur.execute(
            "SELECT * FROM agent_remote_executions WHERE tenant_id=%s AND run_id=%s",
            (record.tenant_id, record.run_id),
        )
        receipt = cur.fetchone()
        if receipt is None or FrozenExecution.parse(receipt["source"]) != record:
            raise PermissionDenied("scheduled receipt unavailable")
        if receipt["result_ref"] is not None and (
            receipt["result_status"] != row["status"]
            or receipt["settled_run_version"] != row["run_version"]
            or row["lease_owner"] is not None
        ):
            raise PermissionDenied("scheduled terminal receipt no longer matches its source")
        return receipt

    def heartbeat(self, record: FrozenExecution) -> None:
        self.context(record)
        if not self.queue.renew(
            record.run_id,
            self.scope,
            worker_id=self.worker(record.run_id),
            run_version=record.run_version,
            lease_seconds=600,
        ):
            raise PermissionDenied("scheduled heartbeat lost its current lease")

    def receipt(self, record: FrozenExecution, key: str) -> str | None:
        with self.frame(record.run_id) as (cur, row, _):
            saved = self.saved(cur, record, row)
            if saved["result_ref"] is None:
                return None
            if str(saved["result_key"]) != key:
                raise InvalidValue("scheduled result key changed")
            return str(saved["result_ref"])

    def apply(self, record: FrozenExecution, result: Any, key: str) -> str:
        digest = payload_digest(dict(result))
        with self.frame(record.run_id, lock=True) as (cur, row, ctx):
            saved = self.saved(cur, record, row)
            if saved["result_ref"] is not None:
                if str(saved["result_key"]) != key or saved["result_sha256"] != digest:
                    raise InvalidValue("scheduled result idempotency conflict")
                return str(saved["result_ref"])
            current = self.frozen(cur, row, ctx)
            if replace(current, stopped=record.stopped) != record:
                raise PermissionDenied("scheduled result authority changed")
            self.require_lease(cur, row)
            native = result.get("native_run_id")
            expected = str(uuid5(UUID(record.run_id), f"result:{record.run_version}:{native}"))
            cur.execute(
                "SELECT 1 FROM agent_remote_operations WHERE tenant_id=%s AND run_id=%s "
                "AND native_run_id=%s AND consumed AND value->>'action' IN ('start','resume') "
                "AND (value->>'run_version')::bigint=%s",
                (record.tenant_id, record.run_id, native, record.run_version),
            )
            if (
                key != expected
                or cur.fetchone() is None
                or result.get("run_id") != record.run_id
                or result.get("thread_id") != record.thread_id
            ):
                raise PermissionDenied("scheduled result has no consumed Native operation")
            stopped = row["stop_requested_at"] is not None
            status = (
                "cancelled"
                if stopped
                else {"success": "completed", "error": "failed", "timeout": "timed_out"}.get(
                    result.get("native_status")
                )
            )
            if (
                status is None
                or status == "completed"
                and (
                    result.get("next") or any(t.get("interrupts") for t in result.get("tasks", []))
                )
            ):
                raise InvalidValue("unfinished scheduled execution cannot be completed")
            cur.execute(
                "SELECT j.job_id,j.status,c.state AS case_state FROM deep_agent_jobs j "
                "LEFT JOIN grant_dossier_cases c ON c.tenant_id=j.tenant_id "
                "AND c.deep_agent_job_id=j.job_id WHERE j.tenant_id=%s AND j.parent_run_id=%s",
                (record.tenant_id, record.run_id),
            )
            children = cur.fetchall()
            if status == "completed":
                if any(
                    child["status"] in {"failed", "timed_out", "cancelled"} for child in children
                ):
                    status = "failed"
                elif any(
                    child["status"] != "completed"
                    or child["case_state"] in {None, "dossier_researching"}
                    for child in children
                ):
                    raise ResultPending("canonical dossier result is not yet visible")
            if status != "completed":
                jobs = PostgresDeepAgentJobStore(self.connect)
                for child in children:
                    if child["status"] in {"queued", "running"}:
                        jobs.cancel(
                            job_id=str(child["job_id"]),
                            scope=cast(TenantScope, self.scope),
                            connection=cur.connection,
                        )
            if stopped:
                done = self.queue.consume_stop_request(
                    record.run_id,
                    self.scope,
                    worker_id=self.worker(record.run_id),
                    run_version=record.run_version,
                    connection=cur.connection,
                )
            else:
                done = self.queue.complete(
                    record.run_id,
                    self.scope,
                    worker_id=self.worker(record.run_id),
                    run_version=record.run_version,
                    termination_reason=status,
                    connection=cur.connection,
                )
            if not done:
                raise PermissionDenied("scheduled terminal transition lost its lease")
            ref = str(uuid5(UUID(record.run_id), "automation-settlement:" + key))
            cur.execute(
                "SELECT run_version FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
                (record.tenant_id, record.run_id),
            )
            final = cur.fetchone()["run_version"]
            cur.execute(
                "INSERT INTO graph_checkpoints(tenant_id,run_id,event_name,payload_ref) "
                "VALUES (%s,%s,%s,%s)",
                (record.tenant_id, record.run_id, "agent_remote_" + status, "remote-result:" + ref),
            )
            cur.execute(
                "UPDATE agent_remote_executions SET result_key=%s,result_ref=%s,result_sha256=%s,"
                "result_status=%s,result_native_run_id=%s,settled_run_version=%s "
                "WHERE tenant_id=%s AND run_id=%s AND result_ref IS NULL",
                (key, ref, digest, status, native, final, record.tenant_id, record.run_id),
            )
            if cur.rowcount != 1:
                raise PermissionDenied("scheduled receipt changed")
            return ref

    def completed(self, identity: Any, run_id: str) -> Any:
        self.owned(identity)
        with self.frame(run_id) as (cur, row, _):
            cur.execute(
                "SELECT source FROM agent_remote_executions WHERE tenant_id=%s AND run_id=%s",
                (self.scope.tenant_id, run_id),
            )
            source = cur.fetchone()
            if source is None:
                return None
            record = FrozenExecution.parse(source["source"])
            saved = self.saved(cur, record, row)
            if saved["result_ref"] is None:
                return None
            return {
                "run_id": run_id,
                "thread_id": record.thread_id,
                "delivery": "submitted",
                "business_status": saved["result_status"],
                "completion_scope": "execution",
                "native_run_id": str(saved["result_native_run_id"]),
                "native_status": "success" if saved["result_status"] == "completed" else "error",
                "stopped": saved["result_status"] == "cancelled",
                "result_ref": str(saved["result_ref"]),
            }


@dataclass(frozen=True)
class AutomationExecutionBindings:
    owner: PostgresAutomationExecutionOwner
    service: ExecutionService


def build_automation_execution(
    *,
    connect: Any,
    scope: ServiceExecutionScope,
    client_for: Any,
    signing_key: bytes,
    flags: Any,
    input_ttl_seconds: int = 3600,
) -> AutomationExecutionBindings | None:
    if not flags.enabled("AGENT_REMOTE_EXECUTION"):
        return None
    owner = PostgresAutomationExecutionOwner(
        connect=connect, scope=scope, input_ttl_seconds=input_ttl_seconds
    )
    ledger = PostgresExecutionLedger(connect, scope)
    authority = ExecutionAuthority(
        key=signing_key,
        ledger=ledger,
        current=owner.source.current,
        clock=lambda: datetime.now(UTC),
    )
    service = ExecutionService(
        authority,
        owner.source,
        client_for,
        completion_for=owner.completed,
        prepare_dispatch=owner.prepare,
    )
    return AutomationExecutionBindings(owner, service)
