"""MON-03 dossier Deep Agent 작업의 durable lease queue (PLAN_45 Phase 3.5 · C7).

PLAN_44가 에이전트 실행 층과 함께 이 저장소(638 LOC)를 지웠다. 그런데 `0033` 스키마와
F06(`0060_f06_dossier_cases.sql`)이 **DB 레벨에서 하드 결합**돼 있어 테이블은 drop되지
않았고, `grants.py`가 여전히 `deep_agent_jobs`를 **소비**한다 —
`link_dossier_job`은 활성 job이 없으면 `InvalidValue`, `attach_artifact`는 완료된
`deep_agent_results`가 없으면 거부한다. 생산자만 사라져서 F06 dossier 조사가 죽어 있었다.

**왜 동기 실행으로 대체하지 않았나.** `deep_agent_jobs.timeout_seconds`는 최대
**86400초(24시간)** 인데 run lease는 최대 3600초다(`run_queue._validate_lease_seconds`).
즉 tick 안에서 조사를 끝내는 설계는 스키마가 이미 배제한다. 게다가 `deep_agent_job_events`가
`claimed`·`reclaimed`·`heartbeat`를 이벤트로 갖는다 — 0033은 처음부터 **async 큐**다.
F06 FK 때문에 스키마를 바꿀 수도 없으므로, 복구가 유일한 정합 경로다.

**복구 원칙**: 이 저장소는 0033 스키마에 대한 **순수 영속화**라 그래프 모양에 의존하지
않는다. 그래서 삭제 시점 계약을 그대로 되살린다. 삭제된 `mon03_deep_agent.py`(1268 LOC)에
있던 보조 심볼 4개만 여기로 인라인했다 — 그 모듈 전체는 도너로 대체됐으므로 되살리지 않는다.

DB가 강제하는 것(트리거)은 여기서 다시 구현하지 않는다:
- `deep_agent_parent_freeze` — 부모 run의 frozen identity·정책·**보유 중인 리스**와
  전부 일치해야 INSERT된다. 따라서 enqueue는 **tick 안에서만** 성공한다.
- `deep_agent_job_transition` — 불변 권위 변경 금지 · terminal 불변 · 전이표 강제
- `enforce_deep_agent_event_sequence` — event_seq 연속성
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from dataclasses import asdict, dataclass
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
from src.domain.services.dossier_result_contract import DOSSIER_JOB_SCHEMA
from src.domain.value_objects.deep_agent_job_state import (
    DEEP_AGENT_FAILURE,
    DEEP_AGENT_TERMINAL,
)

_FINDING_SCHEMA_REF = "schema:mon03-research-finding.v1"
DOSSIER_JOB_OUTPUT_SCHEMA = DOSSIER_JOB_SCHEMA


class DeepAgentDenied(RuntimeError):
    """frozen authority · privacy · budget · tool 불변식 위반."""


class DeepAgentCancelled(DeepAgentDenied):
    """durable 부모 job이 더 이상 살아있는 실행 리스를 갖고 있지 않다."""


@dataclass(frozen=True)
class DeepAgentSpecialist:
    """고정된 leaf specialist 1개. custom subagent는 도구·스킬을 상속하지 않는다."""

    name: str
    description: str
    system_prompt: str
    tool_names: tuple[str, ...]
    skill_name: str
    skill_content: str
    input_schema_ref: str
    output_schema_ref: str = _FINDING_SCHEMA_REF


def encode_projection(projection: AgentContextProjection) -> dict[str, Any]:
    """durable job 어댑터가 쓰는 canonical JSON-safe projection."""

    return asdict(projection)


def encode_model_request(request: ModelRequest) -> dict[str, Any]:
    """frozen request 계약만 저장한다 — raw 메시지·identity는 여기 오지 않는다.

    0033의 CHECK가 이 제거를 **DB에서도** 강제한다:
    `NOT model_request ?| ARRAY['identity','raw_payload','context_projection',
    'lease_owner','run_version']`. 즉 이 함수가 빠뜨리면 INSERT가 거부된다.
    """

    data = asdict(request)
    for key in ("identity", "raw_payload", "context_projection", "lease_owner", "run_version"):
        data.pop(key, None)
    return data


_REF = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*:[^\s]{1,300}$")
_WORKER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}$")
_ERROR = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,119}$")
# 🔒 **정본은 도메인이다** (PLAN_60 P0.8, `domain/value_objects/deep_agent_job_state.py`).
#    종전에는 이 두 줄이 `api/deep_agent_jobs.py:27` 에도(2026-10-07 PLAN_70 B4 에서 그 파일을
#    삭제했다) **똑같이** 있었고, `_FAILURE`
#    는 terminal 에서 파생되지 않고 별도 리터럴이었다 — terminal 이 자라면 조용히 낡는다.
# ⚠️ 그 파일을 여기서 import 하지 않고 **둘 다 도메인을 읽는** 이유: 이 파일은 701줄에
#    런타임 의존을 들고 있어, API 표면이 상수 하나 때문에 그걸 짊어지면 안 된다
#    (`[[import-pulls-the-whole-file]]`).
_TERMINAL = DEEP_AGENT_TERMINAL
_FAILURE = DEEP_AGENT_FAILURE
"""store가 받는 계량 키 정본. 러너가 따로 적으면 드리프트한다 — 여기서 가져다 쓴다."""
USAGE_KEYS = frozenset(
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
        if (
            not idempotency_key
            or len(idempotency_key) > 240
            or any(ord(char) < 32 for char in idempotency_key)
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
            "output_schema_ref": DOSSIER_JOB_OUTPUT_SCHEMA,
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
        job_id: str | None = None,
        execution_backend: Literal["local", "langsmith"] = "local",
        connection: Any = None,
    ) -> Mapping[str, Any] | None:
        """Claim one queued/expired job; concurrent workers receive disjoint rows."""

        _require_worker(worker_id)
        if execution_backend not in {"local", "langsmith"} or (
            execution_backend == "langsmith" and job_id is None
        ):
            raise ValueError("remote job adoption requires its canonical job id")
        with nullcontext(connection) if connection is not None else self.conn_factory() as conn:
            with conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        """
                    UPDATE deep_agent_jobs SET
                      status='failed',lease_owner=NULL,lease_expires_at=NULL,
                      error_code='version_unavailable',finished_at=now(),updated_at=now()
                    WHERE tenant_id=%s AND status IN ('queued','running')
                      AND execution_backend='local'
                      AND (%s::uuid IS NULL OR job_id=%s::uuid)
                      AND (
                        executable_digest IS NULL
                        OR executable_digest !~ '^sha256:[0-9a-f]{64}$'
                      )
                    RETURNING job_id
                    """,
                        (scope.tenant_id, job_id, job_id),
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
                      AND execution_backend='local'
                      AND (%s::uuid IS NULL OR job_id=%s::uuid)
                      AND deadline_at <= now()
                    RETURNING job_id
                    """,
                        (scope.tenant_id, job_id, job_id),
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
                    WHERE tenant_id=%s AND status='running' AND execution_backend='local'
                      AND (%s::uuid IS NULL OR job_id=%s::uuid)
                      AND lease_expires_at < now() AND attempts >= max_attempts
                      AND deadline_at > now()
                    RETURNING job_id
                    """,
                        (scope.tenant_id, job_id, job_id),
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
                      WHERE tenant_id=%(tenant_id)s AND execution_backend='local'
                        AND (%(job_id)s::uuid IS NULL OR job_id=%(job_id)s::uuid)
                        AND (%(backend)s='local' OR status='queued')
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
                      status='running',attempts=jobs.attempts+1,execution_backend=%(backend)s,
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
                            "job_id": job_id,
                            "backend": execution_backend,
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
                        raise TimeoutError("Deep Agent job lacks time for another provider call")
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
        connection: Any = None,
    ) -> None:
        _require_worker(worker_id)
        _require_ref(result_ref, field="result_ref")
        if not result_ref.startswith("storage:"):
            raise ValueError("Deep Agent result must be a Storage reference")
        _require_ref(output_schema_ref, field="output_schema_ref")
        if not re.fullmatch(r"[0-9a-f]{64}", output_digest):
            raise ValueError("output_digest must be sha256 hex")
        artifacts = tuple(_require_ref(ref, field="artifact_ref") for ref in artifact_refs)
        provenance = tuple(_require_ref(ref, field="provenance_ref") for ref in provenance_refs)
        if not provenance:
            raise ValueError("Deep Agent completion requires provenance refs")
        if set(usage) != USAGE_KEYS or any(
            not isinstance(value, int) or value < 0 for value in usage.values()
        ):
            raise ValueError("Deep Agent usage must be complete non-negative integers")

        with nullcontext(connection) if connection is not None else self.conn_factory() as conn:
            with conn.transaction():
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
                    # Actual gateway charges take precedence over graph-state counters.
                    cur.execute(
                        "SELECT count(*) AS model_calls,"
                        "COALESCE(sum(actual_input_tokens),0) AS input_tokens,"
                        "COALESCE(sum(actual_output_tokens),0) AS output_tokens,"
                        "COALESCE(sum(actual_cost_krw),0) AS cost_krw,"
                        "COALESCE(sum(actual_latency_ms),0) AS latency_ms "
                        "FROM model_budget_reservations WHERE tenant_id=%s "
                        "AND deep_agent_job_id=%s AND status='settled'",
                        (scope.tenant_id, job_id),
                    )
                    charged = cur.fetchone()
                    if charged["model_calls"]:
                        usage = {**usage, **{name: int(value) for name, value in charged.items()}}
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
        connection: Any = None,
    ) -> bool:
        _require_worker(worker_id)
        if status not in _FAILURE or not _ERROR.fullmatch(error_code):
            raise ValueError("invalid Deep Agent failure status or error code")
        with nullcontext(connection) if connection is not None else self.conn_factory() as conn:
            with conn.transaction():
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
        connection: Any = None,
    ) -> bool:
        """Outer LangGraph authority may cancel, but a child can never self-cancel."""

        with nullcontext(connection) if connection is not None else self.conn_factory() as conn:
            with conn.transaction():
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
