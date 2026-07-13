"""Durable tenant-scoped worker for server-owned golden evaluations."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.evaluation.runtime_eval import (
    GoldenEvalRunResult,
    GoldenTrajectoryCase,
    PostgresGoldenEvalRunner,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_WORKER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}$")
_ERROR = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,119}$")


def _canonical_digest(value: Mapping[str, str]) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class GoldenEvalIdempotencyConflict(ValueError):
    """A replay key was reused for a different immutable execution request."""


def golden_eval_job_item(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "job_id": str(row["job_id"]),
        "dataset_id": str(row["dataset_id"]),
        "capability": str(row["capability"]),
        "candidate_version": str(row["candidate_version"]),
        "evaluator_version": str(row["evaluator_version"]),
        "status": str(row["status"]),
        "attempts": int(row["attempts"]),
        "max_attempts": int(row["max_attempts"]),
        "eval_run_id": str(row["eval_run_id"]) if row["eval_run_id"] else None,
        "error_code": row["error_code"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
    }


@dataclass(frozen=True)
class GoldenCaseExecution:
    """Only frozen refs and a stable replay key cross the case-executor boundary."""

    job_id: str
    tenant_id: str
    dataset_id: str
    capability: str
    candidate_version: str
    evaluator_version: str
    case: GoldenTrajectoryCase
    idempotency_key: str
    worker_id: str
    deadline_at: datetime


class GoldenCaseExecutor(Protocol):
    def __call__(self, request: GoldenCaseExecution) -> str:
        """Return the durable candidate run id for this exact replay key."""


@dataclass(frozen=True)
class PostgresCandidateTrajectoryResolver:
    """Resolve one executed candidate/shadow trajectory per curated input ref."""

    conn_factory: Any

    def __call__(self, request: GoldenCaseExecution) -> str:
        with self.conn_factory() as conn, conn.transaction():
            GucTenantScope(request.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT r.run_id::text AS run_id FROM graph_runs AS r "
                    "JOIN runtime_canary_assignments AS a "
                    "ON a.tenant_id=r.tenant_id AND a.run_id=r.run_id "
                    "JOIN agent_trajectory_events AS input "
                    "ON input.tenant_id=r.tenant_id AND input.run_id=r.run_id "
                    "AND input.event_name='agent.step' AND input.payload_ref=%s "
                    "AND input.payload_ref_acl=%s "
                    "WHERE r.tenant_id=%s AND r.capability=%s AND r.status=ANY(%s) "
                    "AND r.execution_mode='shadow' "
                    "AND a.assignment='candidate' "
                    "AND a.selected_variant->>'variant_ref'=%s "
                    "AND EXISTS (SELECT 1 FROM agent_trajectory_events AS terminal "
                    "WHERE terminal.tenant_id=r.tenant_id AND terminal.run_id=r.run_id "
                    "AND terminal.event_name='trace.persist') "
                    "ORDER BY r.created_at,r.run_id LIMIT 2",
                    (
                        request.case.input_ref,
                        request.case.input_ref_acl,
                        request.tenant_id,
                        request.capability,
                        [state.value for state in TERMINAL_STATES],
                        request.candidate_version,
                    ),
                )
                rows = cur.fetchall()
        if not rows:
            raise LookupError("no terminal candidate trajectory matches the curated input ref")
        if len(rows) != 1:
            raise ValueError("curated input ref resolves to multiple candidate trajectories")
        return str(rows[0]["run_id"])


@dataclass(frozen=True)
class GoldenEvalJobOutcome:
    job_id: str
    status: Literal["completed", "retrying", "failed", "timed_out"]
    eval_run: GoldenEvalRunResult | None = None
    error_code: str | None = None


@dataclass(frozen=True)
class PostgresGoldenEvalJobStore:
    conn_factory: Any
    evaluator_version: str = "trajectory-grader:v1"
    lease_seconds: int = 120
    timeout_seconds: int = 900
    max_attempts: int = 3
    max_cases: int = 100

    def __post_init__(self) -> None:
        if (
            not self.evaluator_version.strip()
            or len(self.evaluator_version) > 200
            or any(char.isspace() for char in self.evaluator_version)
        ):
            raise ValueError("server evaluator_version must be a bounded value")
        if not 30 <= self.lease_seconds <= 900:
            raise ValueError("golden eval lease_seconds must be in [30, 900]")
        if not 60 <= self.timeout_seconds <= 86_400:
            raise ValueError("golden eval timeout_seconds must be in [60, 86400]")
        if not 1 <= self.max_attempts <= 5:
            raise ValueError("golden eval max_attempts must be in [1, 5]")
        if type(self.max_cases) is not int or not 1 <= self.max_cases <= 10_000:
            raise ValueError("golden eval max_cases must be in [1, 10000]")

    def enqueue_from_cursor(
        self,
        cur: Any,
        *,
        tenant_id: str,
        dataset_id: str,
        capability: str,
        candidate_version: str,
        idempotency_key: str,
        requested_by: str,
    ) -> dict[str, Any]:
        if (
            not idempotency_key
            or len(idempotency_key) > 240
            or any(ord(char) < 32 for char in idempotency_key)
        ):
            raise ValueError("idempotency_key must be bounded printable text")
        if not requested_by.strip():
            raise ValueError("requested_by is required")
        immutable = {
            "tenant_id": tenant_id,
            "dataset_id": dataset_id,
            "capability": capability,
            "candidate_version": candidate_version,
            "evaluator_version": self.evaluator_version,
            "idempotency_key": idempotency_key,
            "requested_by": requested_by,
        }
        request_digest = _canonical_digest(immutable)
        job_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:golden-eval:{tenant_id}:{idempotency_key}",
            )
        )
        cur.execute(
            "INSERT INTO golden_eval_jobs("
            "job_id,tenant_id,dataset_id,capability,candidate_version,evaluator_version,"
            "idempotency_key,request_digest,requested_by,max_attempts,deadline_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
            "now()+make_interval(secs => %s)) "
            "ON CONFLICT (tenant_id,idempotency_key) DO NOTHING",
            (
                job_id,
                tenant_id,
                dataset_id,
                capability,
                candidate_version,
                self.evaluator_version,
                idempotency_key,
                request_digest,
                requested_by,
                self.max_attempts,
                self.timeout_seconds,
            ),
        )
        cur.execute(
            "SELECT * FROM golden_eval_jobs WHERE tenant_id=%s AND idempotency_key=%s",
            (tenant_id, idempotency_key),
        )
        row = cur.fetchone()
        if row is None:
            raise RuntimeError("golden eval enqueue was not visible")
        if str(row["job_id"]) != job_id or row["request_digest"] != request_digest:
            raise GoldenEvalIdempotencyConflict(
                "golden eval idempotency key changed immutable request"
            )
        return golden_eval_job_item(row)

    def get(self, *, tenant_id: str, job_id: str) -> dict[str, Any] | None:
        with self.conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM golden_eval_jobs WHERE tenant_id=%s AND job_id=%s",
                    (tenant_id, job_id),
                )
                row = cur.fetchone()
                return golden_eval_job_item(row) if row is not None else None

    def claim_next(self, *, tenant_id: str, worker_id: str) -> dict[str, Any] | None:
        if not _WORKER.fullmatch(worker_id):
            raise ValueError("worker_id must be a bounded identifier")
        with self.conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "UPDATE golden_eval_jobs SET status='timed_out',lease_owner=NULL,"
                    "lease_expires_at=NULL,error_code='deadline_exceeded',finished_at=now(),"
                    "updated_at=now() WHERE tenant_id=%s AND status IN ('queued','running') "
                    "AND deadline_at<=now()",
                    (tenant_id,),
                )
                cur.execute(
                    "UPDATE golden_eval_jobs SET status='failed',lease_owner=NULL,"
                    "lease_expires_at=NULL,error_code='max_attempts_exhausted',"
                    "finished_at=now(),updated_at=now() WHERE tenant_id=%s "
                    "AND status='running' AND lease_expires_at<now() "
                    "AND attempts>=max_attempts AND deadline_at>now()",
                    (tenant_id,),
                )
                cur.execute(
                    "WITH candidate AS (SELECT job_id FROM golden_eval_jobs "
                    "WHERE tenant_id=%(tenant)s AND attempts<max_attempts "
                    "AND deadline_at>now() AND (status='queued' OR "
                    "(status='running' AND lease_expires_at<now())) "
                    "ORDER BY created_at,job_id FOR UPDATE SKIP LOCKED LIMIT 1) "
                    "UPDATE golden_eval_jobs AS jobs SET status='running',"
                    "attempts=jobs.attempts+1,lease_owner=%(worker)s,"
                    "lease_expires_at=now()+make_interval(secs => %(lease)s),"
                    "started_at=COALESCE(jobs.started_at,now()),error_code=NULL,updated_at=now() "
                    "FROM candidate WHERE jobs.job_id=candidate.job_id RETURNING jobs.*",
                    {
                        "tenant": tenant_id,
                        "worker": worker_id,
                        "lease": self.lease_seconds,
                    },
                )
                row = cur.fetchone()
                return dict(row) if row is not None else None

    def complete(
        self,
        *,
        tenant_id: str,
        job_id: str,
        worker_id: str,
        eval_run_id: str,
    ) -> None:
        with self.conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status,eval_run_id FROM golden_eval_jobs "
                    "WHERE tenant_id=%s AND job_id=%s FOR UPDATE",
                    (tenant_id, job_id),
                )
                current = cur.fetchone()
                if current is not None and current["status"] == "completed":
                    if str(current["eval_run_id"]) == eval_run_id:
                        return
                    raise RuntimeError("golden eval completion replay changed eval_run_id")
                cur.execute(
                    "UPDATE golden_eval_jobs SET status='completed',lease_owner=NULL,"
                    "lease_expires_at=NULL,eval_run_id=%s,error_code=NULL,finished_at=now(),"
                    "updated_at=now() WHERE tenant_id=%s AND job_id=%s AND status='running' "
                    "AND lease_owner=%s AND lease_expires_at>now() RETURNING job_id",
                    (eval_run_id, tenant_id, job_id, worker_id),
                )
                if cur.fetchone() is None:
                    raise RuntimeError("golden eval completion lost its lease")

    def heartbeat(self, *, tenant_id: str, job_id: str, worker_id: str) -> None:
        """Extend ownership before every case boundary; a stale worker stops."""

        with self.conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE golden_eval_jobs SET lease_expires_at=now()+"
                    "make_interval(secs => %s),updated_at=now() WHERE tenant_id=%s "
                    "AND job_id=%s AND status='running' AND lease_owner=%s "
                    "AND lease_expires_at>now() AND deadline_at>now() RETURNING job_id",
                    (self.lease_seconds, tenant_id, job_id, worker_id),
                )
                if cur.fetchone() is None:
                    raise RuntimeError("golden eval heartbeat lost its lease")

    def fail(
        self,
        *,
        tenant_id: str,
        job_id: str,
        worker_id: str,
        error_code: str,
        retryable: bool,
    ) -> Literal["retrying", "failed", "timed_out"]:
        if not _ERROR.fullmatch(error_code):
            error_code = "execution_error"
        with self.conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT attempts,max_attempts,deadline_at<=now() AS expired "
                    "FROM golden_eval_jobs WHERE tenant_id=%s AND job_id=%s "
                    "AND status='running' AND lease_owner=%s AND lease_expires_at>now() "
                    "FOR UPDATE",
                    (tenant_id, job_id, worker_id),
                )
                job = cur.fetchone()
                if job is None:
                    raise RuntimeError("golden eval failure lost its lease")
                if job["expired"]:
                    status: Literal["failed", "timed_out"] = "timed_out"
                    code = "deadline_exceeded"
                else:
                    status = "failed"
                    code = error_code
                if retryable and not job["expired"] and job["attempts"] < job["max_attempts"]:
                    cur.execute(
                        "UPDATE golden_eval_jobs SET lease_expires_at=now(),error_code=%s,"
                        "updated_at=now() WHERE tenant_id=%s AND job_id=%s",
                        (error_code, tenant_id, job_id),
                    )
                    return "retrying"
                cur.execute(
                    "UPDATE golden_eval_jobs SET status=%s,lease_owner=NULL,"
                    "lease_expires_at=NULL,error_code=%s,finished_at=now(),updated_at=now() "
                    "WHERE tenant_id=%s AND job_id=%s",
                    (status, code, tenant_id, job_id),
                )
                return status


class PostgresGoldenEvalWorker:
    def __init__(
        self,
        *,
        jobs: PostgresGoldenEvalJobStore,
        runner: PostgresGoldenEvalRunner,
        execute_case: GoldenCaseExecutor,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._jobs = jobs
        self._runner = runner
        self._execute_case = execute_case
        self._clock = clock or (lambda: datetime.now(UTC))

    def run_next(
        self,
        *,
        tenant_id: str,
        worker_id: str,
        deadline_at: datetime | None = None,
    ) -> GoldenEvalJobOutcome | None:
        if deadline_at is not None and deadline_at.utcoffset() is None:
            raise ValueError("golden worker deadline_at must be timezone-aware")
        job = self._jobs.claim_next(tenant_id=tenant_id, worker_id=worker_id)
        if job is None:
            return None
        job_id = str(job["job_id"])

        def execute(case: GoldenTrajectoryCase) -> str:
            deadline = job["deadline_at"]
            if deadline_at is not None:
                deadline = min(deadline, deadline_at)
            if deadline.utcoffset() is None or self._clock().astimezone(UTC) >= deadline:
                raise TimeoutError("golden eval deadline exceeded")
            self._jobs.heartbeat(
                tenant_id=tenant_id, job_id=job_id, worker_id=worker_id
            )
            return self._execute_case(
                GoldenCaseExecution(
                    job_id=job_id,
                    tenant_id=tenant_id,
                    dataset_id=str(job["dataset_id"]),
                    capability=str(job["capability"]),
                    candidate_version=str(job["candidate_version"]),
                    evaluator_version=str(job["evaluator_version"]),
                    case=case,
                    idempotency_key=f"golden-eval:{job_id}:{case.case_id}",
                    worker_id=worker_id,
                    deadline_at=deadline,
                )
            )

        try:
            result = self._runner.run(
                tenant_id=tenant_id,
                dataset_id=str(job["dataset_id"]),
                candidate_version=str(job["candidate_version"]),
                grader_version=str(job["evaluator_version"]),
                execute_case=execute,
                execution_id=job_id,
            )
            self._jobs.heartbeat(
                tenant_id=tenant_id, job_id=job_id, worker_id=worker_id
            )
            self._jobs.complete(
                tenant_id=tenant_id,
                job_id=job_id,
                worker_id=worker_id,
                eval_run_id=result.eval_run_id,
            )
            return GoldenEvalJobOutcome(job_id, "completed", eval_run=result)
        except Exception as exc:  # worker records bounded error codes, never raw payloads
            retryable = not isinstance(exc, (ValueError, PermissionError))
            code = re.sub(r"[^A-Za-z0-9_.-]", "_", type(exc).__name__)[:120]
            status = self._jobs.fail(
                tenant_id=tenant_id,
                job_id=job_id,
                worker_id=worker_id,
                error_code=code or "execution_error",
                retryable=retryable,
            )
            return GoldenEvalJobOutcome(job_id, status, error_code=code)
