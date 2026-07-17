"""Postgres lease queue for stateless MON-03 Deep Agent executions."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid4, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.interfaces.ports import (
    AgentContextProjection,
    ModelRequest,
    RunContext,
    TenantScope,
)
from src.infrastructure.agents.mon03_deep_agent import (
    DeepAgentCancelled,
    DeepAgentSpecialist,
    encode_model_request,
    encode_projection,
)

_REF = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*:[^\s]{1,300}$")
_WORKER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}$")
_ERROR = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,119}$")
_TERMINAL = frozenset(
    {"completed", "failed", "cancelled", "timed_out", "budget_exhausted"}
)
_FAILURE = frozenset({"failed", "timed_out", "budget_exhausted"})
_USAGE_KEYS = frozenset(
    {
        "model_calls",
        "tool_calls",
        "subagent_calls",
        "input_tokens",
        "output_tokens",
        "cost_krw",
        "latency_ms",
    }
)


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _require_ref(value: str, *, field: str) -> str:
    if not isinstance(value, str) or not _REF.fullmatch(value):
        raise ValueError(f"{field} must be a bounded opaque reference")
    return value


def _require_worker(worker_id: str) -> str:
    if not _WORKER.fullmatch(worker_id):
        raise ValueError("worker_id must be a bounded identifier")
    return worker_id


def _specialist_manifest(
    specialists: Sequence[DeepAgentSpecialist],
) -> list[dict[str, Any]]:
    if not 1 <= len(specialists) <= 3:
        raise ValueError("one to three Deep Agent specialists are required")
    manifest: list[dict[str, Any]] = []
    for specialist in specialists:
        manifest.append(
            {
                "name": specialist.name,
                "tool_names": list(specialist.tool_names),
                "skill_name": specialist.skill_name,
                "skill_sha256": hashlib.sha256(
                    specialist.skill_content.encode("utf-8")
                ).hexdigest(),
                "prompt_sha256": hashlib.sha256(
                    specialist.system_prompt.encode("utf-8")
                ).hexdigest(),
                "input_schema_ref": specialist.input_schema_ref,
                "output_schema_ref": specialist.output_schema_ref,
                "max_depth": 1,
                "memory_write_policy": "never",
            }
        )
    return manifest


@dataclass(frozen=True)
class PostgresDeepAgentJobStore:
    """One tenant-RLS transaction per job lifecycle operation."""

    conn_factory: Any
    lease_seconds: int = 120

    def __post_init__(self) -> None:
        if not 30 <= self.lease_seconds <= 3600:
            raise ValueError("Deep Agent lease must be between 30 and 3600 seconds")

    def enqueue(
        self,
        *,
        run: RunContext,
        request: ModelRequest,
        projection: AgentContextProjection,
        specialists: Sequence[DeepAgentSpecialist],
        parent_step_id: str,
        task_ref: str,
        input_ref: str,
        idempotency_key: str,
        scope: TenantScope,
        timeout_seconds: int = 240,
        max_attempts: int = 3,
    ) -> str:
        """Create one immutable job, or return the exact idempotent replay."""

        if run.identity.tenant_id != scope.tenant_id or request.identity != run.identity:
            raise PermissionError("Deep Agent enqueue identity/scope mismatch")
        if (
            not isinstance(run.lease_owner, str)
            or not run.lease_owner.strip()
            or type(run.run_version) is not int
            or run.run_version < 0
        ):
            raise PermissionError("Deep Agent enqueue requires a live parent run claim")
        if run.capability != "mon03" or projection.capability != "mon03":
            raise PermissionError("Deep Agent jobs are MON-03 only")
        if request.context_projection != projection or request.raw_payload:
            raise PermissionError("Deep Agent enqueue requires the admitted projection only")
        if not parent_step_id.strip() or len(parent_step_id) > 200:
            raise ValueError("parent_step_id must be bounded")
        _require_ref(task_ref, field="task_ref")
        _require_ref(input_ref, field="input_ref")
        if not idempotency_key or len(idempotency_key) > 240 or any(
            ord(char) < 32 for char in idempotency_key
        ):
            raise ValueError("idempotency_key must be a bounded printable value")
        if not 30 <= timeout_seconds <= 86_400:
            raise ValueError("timeout_seconds must be between 30 and 86400")
        if not 1 <= max_attempts <= 10:
            raise ValueError("max_attempts must be between one and ten")

        projection_data = encode_projection(projection)
        request_data = encode_model_request(request)
        manifest = _specialist_manifest(specialists)
        identity, policy = run.identity, run.policy
        immutable = {
            "tenant_id": identity.tenant_id,
            "parent_run_id": identity.run_id,
            "parent_run_version": run.run_version,
            "enqueued_by_lease_owner": run.lease_owner,
            "parent_step_id": parent_step_id,
            "capability": "mon03",
            "job_kind": "mon03_grant_dossier",
            "task_ref": task_ref,
            "input_ref": input_ref,
            "input_schema_ref": "schema:mon03-deep-agent-job.v1",
            "output_schema_ref": "schema:mon03-dossier.v1",
            "policy_snapshot_hash": policy.snapshot_hash,
            "graph_version": identity.graph_version,
            "executable_digest": identity.executable_digest,
            "prompt_version": identity.prompt_version,
            "agent_version": identity.agent_version,
            "model_name": identity.model_name,
            "tool_registry_version": identity.tool_registry_version,
            "model_policy_version": identity.model_policy_version,
            "policy_version": identity.policy_version,
            "context_projection": projection_data,
            "model_request": request_data,
            "specialist_manifest": manifest,
            "idempotency_key": idempotency_key,
            "timeout_seconds": timeout_seconds,
            "max_attempts": max_attempts,
        }
        payload_hash = hashlib.sha256(_canonical(immutable)).hexdigest()
        job_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:deep-agent:{identity.tenant_id}:{idempotency_key}",
            )
        )
        params = {
            **immutable,
            "job_id": job_id,
            "payload_hash": payload_hash,
            "context_projection": Jsonb(projection_data),
            "model_request": Jsonb(request_data),
            "specialist_manifest": Jsonb(manifest),
        }
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    INSERT INTO deep_agent_jobs(
                      job_id,tenant_id,parent_run_id,parent_run_version,
                      enqueued_by_lease_owner,parent_step_id,capability,job_kind,
                      task_ref,input_ref,input_schema_ref,output_schema_ref,
                      policy_snapshot_hash,graph_version,executable_digest,prompt_version,
                      agent_version,model_name,tool_registry_version,model_policy_version,
                      policy_version,
                      context_projection,model_request,specialist_manifest,payload_hash,
                      idempotency_key,timeout_seconds,max_attempts,deadline_at
                    ) VALUES (
                      %(job_id)s,%(tenant_id)s,%(parent_run_id)s,%(parent_run_version)s,
                      %(enqueued_by_lease_owner)s,%(parent_step_id)s,
                      %(capability)s,%(job_kind)s,%(task_ref)s,%(input_ref)s,
                      %(input_schema_ref)s,%(output_schema_ref)s,%(policy_snapshot_hash)s,
                      %(graph_version)s,%(executable_digest)s,%(prompt_version)s,
                      %(agent_version)s,%(model_name)s,%(tool_registry_version)s,
                      %(model_policy_version)s,%(policy_version)s,
                      %(context_projection)s,%(model_request)s,%(specialist_manifest)s,
                      %(payload_hash)s,%(idempotency_key)s,%(timeout_seconds)s,%(max_attempts)s,
                      now() + make_interval(secs => %(timeout_seconds)s)
                    ) ON CONFLICT (tenant_id,idempotency_key) DO NOTHING
                    """,
                    params,
                )
                created = cur.rowcount == 1
                cur.execute(
                    "SELECT job_id,payload_hash FROM deep_agent_jobs "
                    "WHERE tenant_id=%s AND idempotency_key=%s",
                    (scope.tenant_id, idempotency_key),
                )
                stored = cur.fetchone()
                if stored is None:
                    raise RuntimeError("Deep Agent job insert was not visible")
                if str(stored["job_id"]) != job_id or stored["payload_hash"] != payload_hash:
                    raise RuntimeError("Deep Agent idempotent replay changed immutable input")
                if created:
                    self._append_event(
                        cur,
                        tenant_id=scope.tenant_id,
                        job_id=job_id,
                        event_name="queued",
                        details={"attempt": 0},
                    )
        return job_id

    def claim_next(
        self,
        *,
        worker_id: str,
        scope: TenantScope,
    ) -> Mapping[str, Any] | None:
        """Claim one queued/expired job; concurrent workers receive disjoint rows."""

        _require_worker(worker_id)
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    UPDATE deep_agent_jobs SET
                      status='failed',lease_owner=NULL,lease_expires_at=NULL,
                      error_code='version_unavailable',finished_at=now(),updated_at=now()
                    WHERE tenant_id=%s AND status IN ('queued','running')
                      AND (
                        executable_digest IS NULL
                        OR executable_digest !~ '^sha256:[0-9a-f]{64}$'
                      )
                    RETURNING job_id
                    """,
                    (scope.tenant_id,),
                )
                for unavailable in cur.fetchall():
                    self._append_event(
                        cur,
                        tenant_id=scope.tenant_id,
                        job_id=str(unavailable["job_id"]),
                        event_name="failed",
                        details={"error_code": "version_unavailable"},
                    )
                cur.execute(
                    """
                    UPDATE deep_agent_jobs SET
                      status='timed_out',lease_owner=NULL,lease_expires_at=NULL,
                      error_code='deadline_exceeded',finished_at=now(),updated_at=now()
                    WHERE tenant_id=%s AND status IN ('queued','running')
                      AND deadline_at <= now()
                    RETURNING job_id
                    """,
                    (scope.tenant_id,),
                )
                for expired in cur.fetchall():
                    self._append_event(
                        cur,
                        tenant_id=scope.tenant_id,
                        job_id=str(expired["job_id"]),
                        event_name="timed_out",
                        details={"error_code": "deadline_exceeded"},
                    )
                cur.execute(
                    """
                    UPDATE deep_agent_jobs SET
                      status='failed',lease_owner=NULL,lease_expires_at=NULL,
                      error_code='max_attempts_exhausted',finished_at=now(),updated_at=now()
                    WHERE tenant_id=%s AND status='running'
                      AND lease_expires_at < now() AND attempts >= max_attempts
                      AND deadline_at > now()
                    RETURNING job_id
                    """,
                    (scope.tenant_id,),
                )
                for exhausted in cur.fetchall():
                    self._append_event(
                        cur,
                        tenant_id=scope.tenant_id,
                        job_id=str(exhausted["job_id"]),
                        event_name="failed",
                        details={"error_code": "max_attempts_exhausted"},
                    )
                cur.execute(
                    """
                    WITH candidate AS (
                      SELECT job_id FROM deep_agent_jobs
                      WHERE tenant_id=%(tenant_id)s
                        AND (
                          status='queued'
                          OR (status='running' AND lease_expires_at < now())
                        )
                        AND attempts < max_attempts AND deadline_at > now()
                      ORDER BY created_at, job_id
                      FOR UPDATE SKIP LOCKED
                      LIMIT 1
                    )
                    UPDATE deep_agent_jobs AS jobs SET
                      status='running',attempts=jobs.attempts+1,
                      lease_owner=%(worker_id)s,
                      lease_expires_at=now() + make_interval(secs => %(lease_seconds)s),
                      started_at=COALESCE(jobs.started_at,now()),error_code=NULL,updated_at=now()
                    FROM candidate WHERE jobs.job_id=candidate.job_id
                    RETURNING jobs.*
                    """,
                    {
                        "tenant_id": scope.tenant_id,
                        "worker_id": worker_id,
                        "lease_seconds": self.lease_seconds,
                    },
                )
                row = cur.fetchone()
                if row is None:
                    return None
                self._append_event(
                    cur,
                    tenant_id=scope.tenant_id,
                    job_id=str(row["job_id"]),
                    event_name="claimed" if row["attempts"] == 1 else "reclaimed",
                    details={"attempt": int(row["attempts"])},
                )
                return dict(row)

    def assert_running(
        self,
        *,
        job_id: str,
        worker_id: str,
        scope: TenantScope,
        min_remaining_seconds: int = 0,
    ) -> None:
        """Verify ownership and extend the lease at every model/tool boundary."""

        _require_worker(worker_id)
        if type(min_remaining_seconds) is not int or not 0 <= min_remaining_seconds <= 3600:
            raise ValueError("min_remaining_seconds must be between zero and 3600")
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    UPDATE deep_agent_jobs SET
                      lease_expires_at=now() + make_interval(secs => %s),updated_at=now()
                    WHERE tenant_id=%s AND job_id=%s AND status='running'
                      AND lease_owner=%s AND lease_expires_at > now()
                      AND deadline_at > now() + make_interval(secs => %s)
                    RETURNING job_id
                    """,
                    (
                        self.lease_seconds,
                        scope.tenant_id,
                        job_id,
                        worker_id,
                        min_remaining_seconds,
                    ),
                )
                if cur.fetchone() is None:
                    cur.execute(
                        "SELECT status,lease_owner,lease_expires_at > now() AS lease_live,"
                        "deadline_at > now() AS deadline_live FROM deep_agent_jobs "
                        "WHERE tenant_id=%s AND job_id=%s",
                        (scope.tenant_id, job_id),
                    )
                    current = cur.fetchone()
                    if (
                        current is not None
                        and current["status"] == "running"
                        and current["lease_owner"] == worker_id
                        and current["lease_live"]
                        and current["deadline_live"]
                        and min_remaining_seconds > 0
                    ):
                        raise TimeoutError(
                            "Deep Agent job lacks time for another provider call"
                        )
                    raise DeepAgentCancelled("Deep Agent job lease is no longer active")
                self._append_event(
                    cur,
                    tenant_id=scope.tenant_id,
                    job_id=job_id,
                    event_name="heartbeat",
                    details={"worker_id": worker_id},
                )

    def complete(
        self,
        *,
        job_id: str,
        worker_id: str,
        result_ref: str,
        output_schema_ref: str,
        output_digest: str,
        artifact_refs: Sequence[str],
        provenance_refs: Sequence[str],
        usage: Mapping[str, int],
        scope: TenantScope,
    ) -> None:
        _require_worker(worker_id)
        _require_ref(result_ref, field="result_ref")
        if not result_ref.startswith("storage:"):
            raise ValueError("Deep Agent result must be a Storage reference")
        _require_ref(output_schema_ref, field="output_schema_ref")
        if not re.fullmatch(r"[0-9a-f]{64}", output_digest):
            raise ValueError("output_digest must be sha256 hex")
        artifacts = tuple(_require_ref(ref, field="artifact_ref") for ref in artifact_refs)
        provenance = tuple(
            _require_ref(ref, field="provenance_ref") for ref in provenance_refs
        )
        if not provenance:
            raise ValueError("Deep Agent completion requires provenance refs")
        if set(usage) != _USAGE_KEYS or any(
            not isinstance(value, int) or value < 0 for value in usage.values()
        ):
            raise ValueError("Deep Agent usage must be complete non-negative integers")

        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status,lease_owner,lease_expires_at,deadline_at "
                    "FROM deep_agent_jobs WHERE tenant_id=%s AND job_id=%s FOR UPDATE",
                    (scope.tenant_id, job_id),
                )
                job = cur.fetchone()
                cur.execute(
                    "SELECT result_ref,output_digest FROM deep_agent_results "
                    "WHERE tenant_id=%s AND job_id=%s",
                    (scope.tenant_id, job_id),
                )
                existing = cur.fetchone()
                if job is not None and job["status"] == "completed" and existing is not None:
                    if (
                        existing["result_ref"] == result_ref
                        and existing["output_digest"] == output_digest
                    ):
                        return
                    raise RuntimeError("Deep Agent completion replay changed result")
                cur.execute(
                    """
                    SELECT 1 FROM deep_agent_jobs
                    WHERE tenant_id=%s AND job_id=%s AND status='running'
                      AND lease_owner=%s AND lease_expires_at > now() AND deadline_at > now()
                    """,
                    (scope.tenant_id, job_id, worker_id),
                )
                if cur.fetchone() is None:
                    raise DeepAgentCancelled("Deep Agent completion lost its lease")
                cur.execute(
                    """
                    INSERT INTO deep_agent_results(
                      result_id,tenant_id,job_id,result_ref,output_schema_ref,output_digest,
                      artifact_refs,provenance_refs,usage
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (
                        str(uuid4()),
                        scope.tenant_id,
                        job_id,
                        result_ref,
                        output_schema_ref,
                        output_digest,
                        Jsonb(list(artifacts)),
                        Jsonb(list(provenance)),
                        Jsonb(dict(usage)),
                    ),
                )
                cur.execute(
                    """
                    UPDATE deep_agent_jobs SET
                      status='completed',lease_owner=NULL,lease_expires_at=NULL,
                      error_code=NULL,finished_at=now(),updated_at=now()
                    WHERE tenant_id=%s AND job_id=%s
                    """,
                    (scope.tenant_id, job_id),
                )
                self._append_event(
                    cur,
                    tenant_id=scope.tenant_id,
                    job_id=job_id,
                    event_name="completed",
                    details={
                        "result_ref": result_ref,
                        "output_digest": output_digest,
                        "model_calls": int(usage["model_calls"]),
                        "tool_calls": int(usage["tool_calls"]),
                        "subagent_calls": int(usage["subagent_calls"]),
                    },
                )

    def fail(
        self,
        *,
        job_id: str,
        worker_id: str,
        status: Literal["failed", "timed_out", "budget_exhausted"],
        error_code: str,
        scope: TenantScope,
    ) -> bool:
        _require_worker(worker_id)
        if status not in _FAILURE or not _ERROR.fullmatch(error_code):
            raise ValueError("invalid Deep Agent failure status or error code")
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    UPDATE deep_agent_jobs SET
                      status=%s,lease_owner=NULL,lease_expires_at=NULL,error_code=%s,
                      finished_at=now(),updated_at=now()
                    WHERE tenant_id=%s AND job_id=%s AND status='running'
                      AND lease_owner=%s AND lease_expires_at > now()
                      AND deadline_at > now()
                    RETURNING job_id
                    """,
                    (status, error_code, scope.tenant_id, job_id, worker_id),
                )
                if cur.fetchone() is None:
                    return False
                self._append_event(
                    cur,
                    tenant_id=scope.tenant_id,
                    job_id=job_id,
                    event_name=status,
                    details={"error_code": error_code},
                )
                return True

    def cancel(
        self,
        *,
        job_id: str,
        scope: TenantScope,
    ) -> bool:
        """Outer LangGraph authority may cancel, but a child can never self-cancel."""

        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    UPDATE deep_agent_jobs SET
                      status='cancelled',lease_owner=NULL,lease_expires_at=NULL,
                      error_code='cancelled',finished_at=now(),updated_at=now()
                    WHERE tenant_id=%s AND job_id=%s AND status IN ('queued','running')
                    RETURNING job_id
                    """,
                    (scope.tenant_id, job_id),
                )
                if cur.fetchone() is None:
                    return False
                self._append_event(
                    cur,
                    tenant_id=scope.tenant_id,
                    job_id=job_id,
                    event_name="cancelled",
                    details={"error_code": "cancelled"},
                )
                return True

    def load(self, *, job_id: str, scope: TenantScope) -> Mapping[str, Any]:
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM deep_agent_jobs WHERE tenant_id=%s AND job_id=%s",
                    (scope.tenant_id, job_id),
                )
                row = cur.fetchone()
        if row is None:
            raise KeyError(job_id)
        return dict(row)

    @staticmethod
    def _append_event(
        cur: Any,
        *,
        tenant_id: str,
        job_id: str,
        event_name: str,
        details: Mapping[str, Any],
    ) -> None:
        cur.execute(
            "SELECT COALESCE(max(event_seq),0)+1 AS next_seq FROM deep_agent_job_events "
            "WHERE tenant_id=%s AND job_id=%s",
            (tenant_id, job_id),
        )
        event_seq = int(cur.fetchone()["next_seq"])
        event_ref = f"audit:deep-agent:{job_id}:{event_seq}:{event_name}"
        cur.execute(
            """
            INSERT INTO deep_agent_job_events(
              event_id,tenant_id,job_id,event_seq,event_name,event_ref,details
            ) VALUES (%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                str(uuid4()),
                tenant_id,
                job_id,
                event_seq,
                event_name,
                event_ref,
                Jsonb(dict(details)),
            ),
        )
