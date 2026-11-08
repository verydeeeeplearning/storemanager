"""Bind the real MON-03 job, parent authority, Storage result and Case projection."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from typing import Any, Literal, cast
from uuid import UUID, uuid5

from psycopg.rows import dict_row

from src.application.run_context import RunContextResolver
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agent_execution.authority import (
    ExecutionAuthority,
    FrozenExecution,
    payload_digest,
)
from src.infrastructure.agent_execution.manager_scope import ManagerExecutionScope
from src.infrastructure.agent_execution.postgres_ledger import PostgresExecutionLedger
from src.infrastructure.agent_execution.service import ExecutionService
from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
from src.infrastructure.agents.dossier_draft_seam import GraphDossierDraft, _projection_input
from src.infrastructure.agents.dossier_graph_seam import _verify_frozen_authority
from src.infrastructure.agents.dossier_result_projection import PostgresDossierResultProjection
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.kernel.run_state_store import _to_state
from src.infrastructure.okf.dossier_documents import PostgresDossierDocuments


class DossierExecutionSource:
    def __init__(self, owner: PostgresDossierExecutionOwner):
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
                raise PermissionDenied("dossier input changed")
            return _projection_input(frame[1])

    def stop(self, record: FrozenExecution, identity: Any) -> None:
        self.owner.owned(identity)
        with self.owner.frame(record.run_id, lock=True) as (cur, job, ctx):
            self.owner.match(record, cur, job, ctx)
            self.owner.jobs.cancel(
                job_id=record.run_id, scope=self.owner.scope, connection=cur.connection
            )

    def resume(self, *_args: Any) -> Any:
        raise PermissionDenied("a frozen dossier has no approval-resume contract")


class PostgresDossierExecutionOwner:
    def __init__(self, *, connect: Any, scope: Any, storage: Any, clock: Any):
        self.connect, self.clock = connect, clock
        self.scope: Any = (
            scope
            if callable(getattr(scope, "assert_identity", None))
            else ManagerExecutionScope(
                connect,
                scope.tenant_id,
                scope.actor_id,
                scope.actor_role,
                getattr(scope, "store_id", None),
            )
        )
        self.jobs = PostgresDeepAgentJobStore(connect, lease_seconds=600)
        self.storage = storage
        self.projection = PostgresDossierResultProjection(connect, storage, clock=clock)
        self.source = DossierExecutionSource(self)

    @staticmethod
    def worker(job_id: str) -> str:
        return "remote-dossier:" + str(UUID(job_id))

    def owned(self, identity: Any) -> None:
        if (identity.tenant_id, identity.actor_id) != (self.scope.tenant_id, self.scope.actor_id):
            raise PermissionDenied("dossier caller differs from its current scope")

    @contextmanager
    def frame(self, job_id: str, *, lock: bool = False):
        with self.connect() as conn, conn.transaction():
            self.scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM deep_agent_jobs WHERE tenant_id=%s AND job_id=%s"
                    + (" FOR UPDATE" if lock else ""),
                    (self.scope.tenant_id, job_id),
                )
                job = cur.fetchone()
                if job is None:
                    raise PermissionDenied("canonical dossier job unavailable")
                cur.execute(
                    "SELECT * FROM graph_runs WHERE tenant_id=%s AND run_id=%s FOR SHARE",
                    (self.scope.tenant_id, job["parent_run_id"]),
                )
                parent = cur.fetchone()
                if parent is None:
                    raise PermissionDenied("canonical dossier parent unavailable")
                state = _to_state(parent)
                if (
                    state.identity.actor_id != self.scope.actor_id
                    or state.identity.store_id is None
                ):
                    raise PermissionDenied("dossier parent differs from its bound actor/store")
                if (
                    getattr(self.scope, "store_id", None) is not None
                    and state.identity.store_id != self.scope.store_id
                ):
                    raise PermissionDenied("dossier parent differs from its bound store")
                if hasattr(self.scope, "assert_identity"):
                    self.scope.assert_identity(cur, state.identity)
                if state.policy is None:
                    raise PermissionDenied("dossier parent policy unavailable")
                ctx = RunContext(
                    identity=state.identity,
                    policy=state.policy,
                    control=RunContextResolver._control_from_policy(state.policy, state.capability),
                    capability=state.capability,
                    lease_owner=f"deep-agent:{job_id}:{self.worker(job_id)}",
                    run_version=job["parent_run_version"],
                )
                _verify_frozen_authority(job, ctx)
                yield cur, dict(job), ctx

    def require_input(self, cur: Any, job: Any, ctx: Any) -> Any:
        cur.execute(
            "SELECT * FROM grant_dossier_cases WHERE tenant_id=%s AND store_id=%s "
            "AND deep_agent_job_id=%s FOR SHARE",
            (self.scope.tenant_id, ctx.identity.store_id, job["job_id"]),
        )
        case = cur.fetchone()
        if case is None or case["state"] != "dossier_researching":
            raise PermissionDenied("dossier job requires its current preparation Case")
        projection = job["context_projection"]
        if (
            projection.get("summary_ref") != "summary:dossier:" + str(case["case_id"])
            or not projection.get("facts")
            or not projection.get("selected_refs")
        ):
            raise PermissionDenied("dossier input is not bound to its admitted Case facts")
        PostgresGrantService(self.connect, clock=self.clock)._require_current_source(
            cur, dict(case), now=self.clock()
        )
        PostgresDossierDocuments(self.connect).assert_current(
            dict(case), job["context_projection"].get("facts", ())
        )
        return case

    def prepare(self, identity: Any, run_id: str) -> None:
        self.owned(identity)
        with self.frame(run_id, lock=True) as (cur, job, ctx):
            if job["status"] == "cancelled" and job["execution_backend"] == "langsmith":
                return
            self.require_input(cur, job, ctx)
            if job["execution_backend"] == "local":
                if job["status"] != "queued" or job["lease_owner"] is not None:
                    raise PermissionDenied("a local dossier worker already owns this job")
                if (
                    self.jobs.claim_next(
                        worker_id=self.worker(run_id),
                        scope=self.scope,
                        job_id=run_id,
                        execution_backend="langsmith",
                        connection=cur.connection,
                    )
                    is None
                ):
                    raise PermissionDenied("dossier adoption lost its current claim")
            elif job["status"] == "running" and job["lease_owner"] == self.worker(run_id):
                cur.execute(
                    "UPDATE deep_agent_jobs SET lease_expires_at=LEAST("
                    "clock_timestamp()+interval '600 seconds',deadline_at),"
                    "updated_at=clock_timestamp() WHERE tenant_id=%s AND job_id=%s "
                    "AND deadline_at>clock_timestamp() RETURNING job_id",
                    (self.scope.tenant_id, run_id),
                )
                if cur.fetchone() is None:
                    raise PermissionDenied("dossier input deadline expired")
            else:
                raise PermissionDenied("dossier job is terminal or belongs to another executor")

    def frozen(self, cur: Any, job: Any, ctx: Any) -> FrozenExecution:
        stopped = job["status"] not in {"queued", "running"}
        if job["execution_backend"] != "langsmith":
            raise PermissionDenied("dossier is locally owned")
        if not stopped:
            self.require_input(cur, job, ctx)
            cur.execute("SELECT clock_timestamp() AS now")
            if (
                job["lease_owner"] != self.worker(str(job["job_id"]))
                or job["lease_expires_at"] <= cur.fetchone()["now"]
            ):
                raise PermissionDenied("dossier remote lease expired or changed")
        return FrozenExecution(
            str(job["job_id"]),
            self.scope.tenant_id,
            ctx.identity.store_id,
            self.scope.actor_id,
            "dossier",
            job["attempts"],
            job["input_ref"],
            job["deadline_at"],
            payload_digest(_projection_input(job)),
            stopped,
            payload_digest({"identity": asdict(ctx.identity), "policy": asdict(ctx.policy)}),
            str(job["parent_run_id"]),
            job["parent_run_version"],
        )

    def match(self, record: FrozenExecution, cur: Any, job: Any, ctx: Any) -> None:
        current = self.frozen(cur, job, ctx)
        if replace(record, stopped=current.stopped) != current:
            raise PermissionDenied("canonical dossier authority changed")

    def context(self, record: FrozenExecution, *, require_lease: bool = True) -> Any:
        with self.frame(record.run_id) as (cur, job, ctx):
            self.match(record, cur, job, ctx)
            if require_lease and job["status"] != "running":
                raise PermissionDenied("dossier no longer executes")
            return ctx if job["status"] == "running" else replace(ctx, lease_owner=None)

    def job(self, record: FrozenExecution) -> Any:
        with self.frame(record.run_id) as (cur, job, ctx):
            self.match(record, cur, job, ctx)
            return job

    def heartbeat(self, record: FrozenExecution) -> None:
        with self.frame(record.run_id) as (cur, job, ctx):
            self.match(record, cur, job, ctx)
        self.jobs.assert_running(
            job_id=record.run_id, worker_id=self.worker(record.run_id), scope=self.scope
        )

    def saved(self, cur: Any, record: FrozenExecution) -> Any:
        cur.execute(
            "SELECT * FROM agent_remote_executions WHERE tenant_id=%s AND run_id=%s",
            (record.tenant_id, record.run_id),
        )
        row = cur.fetchone()
        if row is None or FrozenExecution.parse(row["source"]) != record:
            raise PermissionDenied("dossier execution receipt unavailable")
        return row

    def publish_case(self, job_id: str) -> None:
        with self.frame(job_id) as (cur, job, _):
            if job["status"] != "completed":
                return
            cur.execute(
                "SELECT case_id,state FROM grant_dossier_cases WHERE tenant_id=%s "
                "AND deep_agent_job_id=%s",
                (self.scope.tenant_id, job_id),
            )
            case = cur.fetchone()
        if case is None:
            raise PermissionDenied("completed dossier lost its preparation Case")
        if case["state"] == "dossier_researching" and not self.projection._project(
            self.scope, str(case["case_id"])
        ):
            raise InvalidValue("completed dossier result is not yet admitted by its Case")

    def receipt(self, record: FrozenExecution, key: str) -> str | None:
        with self.frame(record.run_id) as (cur, job, ctx):
            self.match(record, cur, job, ctx)
            row = self.saved(cur, record)
            if row["result_ref"] is None:
                return None
            if str(row["result_key"]) != key or row["result_status"] != job["status"]:
                raise InvalidValue("dossier settlement no longer matches its job")
            ref = str(row["result_ref"])
        self.publish_case(record.run_id)
        return ref

    def apply(self, record: FrozenExecution, result: Any, key: str) -> str:
        digest = payload_digest(dict(result))
        with self.frame(record.run_id, lock=True) as (cur, job, ctx):
            self.match(record, cur, job, ctx)
            row = self.saved(cur, record)
            if row["result_ref"] is not None:
                if str(row["result_key"]) != key or row["result_sha256"] != digest:
                    raise InvalidValue("dossier result idempotency conflict")
                ref = str(row["result_ref"])
            else:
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
                    or result.get("thread_id") != record.thread_id
                    or result.get("run_id") != record.run_id
                ):
                    raise PermissionDenied(
                        "dossier result has no matching consumed Native execution"
                    )
                status = (
                    "cancelled"
                    if job["status"] == "cancelled"
                    else {"success": "completed", "error": "failed", "timeout": "timed_out"}.get(
                        result.get("native_status")
                    )
                )
                if (
                    status is None
                    or status == "completed"
                    and (
                        result.get("next")
                        or any(t.get("interrupts") for t in result.get("tasks", []))
                    )
                ):
                    raise InvalidValue("unfinished dossier cannot be completed")
                if status == "completed":
                    self.require_input(cur, job, ctx)
                    draft = GraphDossierDraft(
                        graph_for=lambda _: None, storage=self.storage
                    ).materialize(job, dict(result))
                    self.jobs.complete(
                        job_id=record.run_id,
                        worker_id=self.worker(record.run_id),
                        result_ref=draft.result_ref,
                        output_schema_ref=job["output_schema_ref"],
                        output_digest=draft.output_digest,
                        artifact_refs=draft.artifact_refs,
                        provenance_refs=draft.provenance_refs,
                        usage=draft.bounded_usage(),
                        scope=self.scope,
                        connection=cur.connection,
                    )
                elif status != "cancelled":
                    if not self.jobs.fail(
                        job_id=record.run_id,
                        worker_id=self.worker(record.run_id),
                        status=cast(Literal["failed", "timed_out"], status),
                        error_code="NativeExecutionFailed",
                        scope=self.scope,
                        connection=cur.connection,
                    ):
                        raise PermissionDenied("dossier failure lost its current lease")
                ref = str(uuid5(UUID(record.run_id), "dossier-settlement:" + key))
                cur.execute(
                    "UPDATE agent_remote_executions SET result_key=%s,result_ref=%s,"
                    "result_sha256=%s,result_status=%s,result_native_run_id=%s,"
                    "settled_run_version=%s "
                    "WHERE tenant_id=%s AND run_id=%s AND result_ref IS NULL",
                    (
                        key,
                        ref,
                        digest,
                        status,
                        native,
                        record.run_version,
                        record.tenant_id,
                        record.run_id,
                    ),
                )
                if cur.rowcount != 1:
                    raise PermissionDenied("dossier settlement lost its receipt")
        self.publish_case(record.run_id)
        return ref

    def completed(self, identity: Any, run_id: str) -> Any:
        self.owned(identity)
        with self.frame(run_id) as (cur, job, _):
            cur.execute(
                "SELECT * FROM agent_remote_executions WHERE tenant_id=%s AND run_id=%s",
                (self.scope.tenant_id, run_id),
            )
            row = cur.fetchone()
            if row is None or row["result_ref"] is None:
                return None
            if (
                row["result_status"] != job["status"]
                or row["settled_run_version"] != job["attempts"]
            ):
                raise PermissionDenied("dossier completion no longer matches its job")
            record = FrozenExecution.parse(row["source"])
            value = {
                "run_id": run_id,
                "thread_id": record.thread_id,
                "native_run_id": str(row["result_native_run_id"]),
                "native_status": "success" if job["status"] == "completed" else "error",
                "business_status": job["status"],
                "stopped": job["status"] == "cancelled",
                "result_ref": str(row["result_ref"]),
                "delivery": "submitted",
            }
        self.publish_case(run_id)
        return value


@dataclass(frozen=True)
class DossierExecutionBindings:
    owner: PostgresDossierExecutionOwner
    service: ExecutionService


def build_dossier_execution(
    *,
    connect: Any,
    scope: Any,
    storage: Any,
    client_for: Any,
    signing_key: bytes,
    clock: Any,
    flags: Any,
) -> DossierExecutionBindings | None:
    if not flags.enabled("AGENT_REMOTE_EXECUTION"):
        return None
    owner = PostgresDossierExecutionOwner(
        connect=connect, scope=scope, storage=storage, clock=clock
    )
    ledger = PostgresExecutionLedger(connect, owner.scope)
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
    return DossierExecutionBindings(owner, service)
