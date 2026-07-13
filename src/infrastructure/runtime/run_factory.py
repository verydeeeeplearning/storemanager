"""Production creation of frozen, canary-assigned agent runs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RuntimeIdentity
from src.infrastructure.kernel.run_state_store import _validate_snapshot_bundle
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver
from src.infrastructure.runtime.canary import (
    PostgresRuntimeCanaryAllocator,
    RuntimeCanaryAssignment,
    runtime_variant_from_registry,
)

_CAPABILITY_SLUGS = frozenset({"mon03", "exe01", "peo01", "peo02", "lab01"})


@dataclass(frozen=True)
class CreatedAgentRun:
    run_id: str
    status: str
    assignment: str
    variant_ref: str
    model_name: str
    created: bool
    execution_mode: str = "live"
    run_version: int = 0
    lease_owner: str | None = None


class PostgresAgentRunFactory:
    """Create graph run + immutable canary assignment in one transaction.

    Routing is consulted only for a genuinely new deterministic run id.  A retry
    returns the already-frozen identity/assignment even if rollout traffic changed.
    """

    def __init__(
        self,
        conn_factory: Any,
        *,
        policy_provider: Any,
        artifact_resolver: RuntimeArtifactResolver | None = None,
    ) -> None:
        self._connect = conn_factory
        self._policy_provider = policy_provider
        self._artifacts = artifact_resolver
        self._allocator = PostgresRuntimeCanaryAllocator(
            conn_factory, artifact_resolver=artifact_resolver
        )

    def create(
        self,
        *,
        tenant_id: str,
        store_id: str,
        actor_id: str,
        actor_role: str,
        session_id: str,
        capability: str,
        idempotency_key: str,
        salt_version: str,
    ) -> CreatedAgentRun:
        values = {
            "tenant_id": tenant_id,
            "store_id": store_id,
            "actor_id": actor_id,
            "actor_role": actor_role,
            "session_id": session_id,
            "capability": capability,
            "idempotency_key": idempotency_key,
            "salt_version": salt_version,
        }
        if any(not value.strip() for value in values.values()):
            raise InvalidValue("agent run identity, capability, and routing salt are required")
        if capability not in _CAPABILITY_SLUGS:
            raise InvalidValue("agent run capability must use the canonical runtime slug")
        run_id = str(uuid5(NAMESPACE_URL, f"store-os:run:{tenant_id}:{idempotency_key}"))
        existing = self._existing(
            tenant_id=tenant_id,
            run_id=run_id,
            store_id=store_id,
            actor_id=actor_id,
            actor_role=actor_role,
            session_id=session_id,
            capability=capability,
            idempotency_key=idempotency_key,
        )
        if existing is not None:
            return existing

        scope = GucTenantScope(tenant_id)

        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # A missing row cannot be locked.  Serialize deterministic run ids so
                # concurrent idempotent creates cannot both pass the absence check.
                cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (run_id,))
                cur.execute(
                    "SELECT status,runtime_identity,capability,store_id FROM graph_runs "
                    "WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
                    (tenant_id, run_id),
                )
                raced = cur.fetchone()
                if raced is not None:
                    return self._validate_existing_row(
                        cur,
                        row=dict(raced),
                        tenant_id=tenant_id,
                        run_id=run_id,
                        store_id=store_id,
                        actor_id=actor_id,
                        actor_role=actor_role,
                        session_id=session_id,
                        capability=capability,
                        idempotency_key=idempotency_key,
                    )
                assignment = self._allocator.plan_from_cursor(
                    cur,
                    tenant_id=tenant_id,
                    run_id=run_id,
                    capability=capability,
                    salt_version=salt_version,
                )
                variant = assignment.selected
                identity = RuntimeIdentity(
                    tenant_id=tenant_id,
                    store_id=store_id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    session_id=session_id,
                    thread_id=f"thread:{tenant_id}:{store_id}:{session_id}",
                    run_id=run_id,
                    trace_id=f"trace:{run_id}",
                    event_id=f"event:{run_id}",
                    idempotency_key=idempotency_key,
                    graph_version=variant.graph_version,
                    prompt_version=variant.prompt_version,
                    agent_version=variant.agent_version,
                    model_name=variant.model_name,
                    tool_registry_version=variant.tool_registry_version,
                    model_policy_version=variant.model_policy_version,
                    policy_version=variant.policy_version,
                    okf_commit_sha=variant.okf_commit_sha,
                    ruleset_version=variant.ruleset_version,
                    auth_type="on_behalf_of",
                    caller_actor_id=actor_id,
                )
                policy = self._policy_provider.snapshot_from_cursor(
                    cur, identity, capability=capability
                )
                _validate_snapshot_bundle(
                    identity,
                    policy,
                    tenant_id=tenant_id,
                    run_id=run_id,
                    store_id=store_id,
                )
                cur.execute(
                    "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status,"
                    "capability,runtime_identity,policy_snapshot,snapshot_schema_version) "
                    "VALUES (%s,%s,%s,0,'created',%s,%s,%s,1) RETURNING status",
                    (
                        run_id,
                        tenant_id,
                        store_id,
                        capability,
                        Jsonb(asdict(identity)),
                        Jsonb(asdict(policy)),
                    ),
                )
                inserted = cur.fetchone()
                assert inserted is not None
                self._insert_assignment(cur, assignment)
        return CreatedAgentRun(
            run_id=run_id,
            status=str(inserted["status"]),
            assignment=assignment.assignment,
            variant_ref=assignment.selected.variant_ref,
            model_name=assignment.selected.model_name,
            created=True,
        )

    def create_shadow_candidate(
        self,
        *,
        tenant_id: str,
        store_id: str,
        capability: str,
        candidate_version: str,
        idempotency_key: str,
        job_id: str,
        worker_id: str,
        deadline_at: datetime,
    ) -> CreatedAgentRun:
        """Freeze a server-owned 0%-traffic candidate run for one golden case.

        The current golden-job lease is the only authority allowed to create or
        reclaim the shadow run.  It is never visible to the normal `/tick` queue.
        """

        values = {
            "tenant_id": tenant_id,
            "store_id": store_id,
            "capability": capability,
            "candidate_version": candidate_version,
            "idempotency_key": idempotency_key,
            "job_id": job_id,
            "worker_id": worker_id,
        }
        if any(not value.strip() for value in values.values()):
            raise InvalidValue("shadow run identity, candidate, and job claim are required")
        if capability not in _CAPABILITY_SLUGS:
            raise InvalidValue("shadow run capability must use the canonical runtime slug")
        if deadline_at.utcoffset() is None:
            raise InvalidValue("shadow run deadline must be timezone-aware")
        run_id = str(
            uuid5(NAMESPACE_URL, f"store-os:shadow-run:{tenant_id}:{idempotency_key}")
        )
        lease_owner = f"golden-eval:{job_id}:{worker_id}"
        if len(lease_owner) > 240:
            raise InvalidValue("shadow run lease owner is too long")

        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (run_id,))
                self._assert_golden_job_claim(
                    cur,
                    tenant_id=tenant_id,
                    job_id=job_id,
                    worker_id=worker_id,
                    dataset_capability=capability,
                    candidate_version=candidate_version,
                    deadline_at=deadline_at,
                )
                cur.execute(
                    "SELECT * FROM graph_runs WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
                    (tenant_id, run_id),
                )
                existing = cur.fetchone()
                if existing is not None:
                    return self._claim_existing_shadow(
                        cur,
                        row=dict(existing),
                        tenant_id=tenant_id,
                        run_id=run_id,
                        store_id=store_id,
                        capability=capability,
                        candidate_version=candidate_version,
                        idempotency_key=idempotency_key,
                        lease_owner=lease_owner,
                        deadline_at=deadline_at,
                    )

                cur.execute(
                    "SELECT version,model_name,status,traffic_percent,version_bundle,created_at "
                    "FROM model_versions WHERE tenant_id=%s AND capability=%s "
                    "AND version=%s AND status='candidate' FOR SHARE",
                    (tenant_id, capability, candidate_version),
                )
                candidate_row = cur.fetchone()
                if candidate_row is None:
                    raise InvalidValue("shadow evaluation requires a registered candidate")
                candidate = runtime_variant_from_registry(dict(candidate_row))
                cur.execute(
                    "SELECT version,model_name,status,traffic_percent,version_bundle,created_at "
                    "FROM model_versions WHERE tenant_id=%s AND capability=%s "
                    "AND status='known_good' ORDER BY traffic_percent DESC,created_at DESC,id DESC "
                    "LIMIT 2 FOR SHARE",
                    (tenant_id, capability),
                )
                baselines = cur.fetchall()
                if not baselines:
                    raise InvalidValue("shadow evaluation requires a known-good baseline")
                baseline = runtime_variant_from_registry(dict(baselines[0]))
                if self._artifacts is not None:
                    self._artifacts.require(
                        capability,
                        candidate,
                        artifact_ref=candidate.variant_ref,
                    )
                    self._artifacts.require(
                        capability,
                        baseline,
                        artifact_ref=baseline.variant_ref,
                    )
                if candidate.digest == baseline.digest:
                    raise InvalidValue("shadow candidate must differ from known-good")
                identity = RuntimeIdentity(
                    tenant_id=tenant_id,
                    store_id=store_id,
                    actor_id="system:golden-eval",
                    actor_role="system",
                    session_id=f"golden-eval:{job_id}",
                    thread_id=f"thread:{tenant_id}:{store_id}:golden-eval:{job_id}",
                    run_id=run_id,
                    trace_id=f"trace:{run_id}",
                    event_id=f"event:{run_id}",
                    idempotency_key=idempotency_key,
                    graph_version=candidate.graph_version,
                    prompt_version=candidate.prompt_version,
                    agent_version=candidate.agent_version,
                    model_name=candidate.model_name,
                    tool_registry_version=candidate.tool_registry_version,
                    model_policy_version=candidate.model_policy_version,
                    policy_version=candidate.policy_version,
                    okf_commit_sha=candidate.okf_commit_sha,
                    ruleset_version=candidate.ruleset_version,
                    auth_type="platform_service_account",
                )
                policy = self._policy_provider.snapshot_from_cursor(
                    cur, identity, capability=capability
                )
                _validate_snapshot_bundle(
                    identity,
                    policy,
                    tenant_id=tenant_id,
                    run_id=run_id,
                    store_id=store_id,
                )
                cur.execute(
                    "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status,"
                    "capability,runtime_identity,policy_snapshot,snapshot_schema_version,"
                    "execution_mode,lease_owner,lease_expires_at) "
                    "VALUES (%s,%s,%s,1,'running',%s,%s,%s,1,'shadow',%s,%s)",
                    (
                        run_id,
                        tenant_id,
                        store_id,
                        capability,
                        Jsonb(asdict(identity)),
                        Jsonb(asdict(policy)),
                        lease_owner,
                        deadline_at,
                    ),
                )
                assignment = RuntimeCanaryAssignment(
                    tenant_id=tenant_id,
                    run_id=run_id,
                    capability=capability,
                    assignment="candidate",
                    bucket=(
                        int.from_bytes(
                            hashlib.sha256(
                                f"{tenant_id}:{run_id}:{capability}:golden-shadow-v1".encode()
                            ).digest()[:8],
                            "big",
                        )
                        % 10_000
                    ),
                    rollout_percent=0,
                    salt_version="golden-shadow-v1",
                    baseline=baseline,
                    candidate=candidate,
                    selected=candidate,
                )
                self._insert_assignment(cur, assignment)
        return CreatedAgentRun(
            run_id=run_id,
            status="running",
            assignment="candidate",
            variant_ref=candidate_version,
            model_name=candidate.model_name,
            created=True,
            execution_mode="shadow",
            run_version=1,
            lease_owner=lease_owner,
        )

    @staticmethod
    def _assert_golden_job_claim(
        cur: Any,
        *,
        tenant_id: str,
        job_id: str,
        worker_id: str,
        dataset_capability: str,
        candidate_version: str,
        deadline_at: datetime,
    ) -> None:
        cur.execute(
            "SELECT capability,candidate_version,deadline_at FROM golden_eval_jobs "
            "WHERE tenant_id=%s AND job_id=%s AND status='running' AND lease_owner=%s "
            "AND lease_expires_at>now() AND deadline_at>now() FOR UPDATE",
            (tenant_id, job_id, worker_id),
        )
        job = cur.fetchone()
        if job is None:
            raise PermissionError("shadow run requires the active golden-job lease")
        if (
            job["capability"] != dataset_capability
            or job["candidate_version"] != candidate_version
            or job["deadline_at"] != deadline_at
        ):
            raise InvalidValue("shadow run request differs from the frozen golden job")

    def _claim_existing_shadow(
        self,
        cur: Any,
        *,
        row: dict[str, Any],
        tenant_id: str,
        run_id: str,
        store_id: str,
        capability: str,
        candidate_version: str,
        idempotency_key: str,
        lease_owner: str,
        deadline_at: datetime,
    ) -> CreatedAgentRun:
        identity = row["runtime_identity"]
        if isinstance(identity, str):
            identity = json.loads(identity)
        if (
            row.get("execution_mode") != "shadow"
            or str(row.get("store_id")) != store_id
            or row.get("capability") != capability
            or identity.get("tenant_id") != tenant_id
            or identity.get("idempotency_key") != idempotency_key
            or identity.get("auth_type") != "platform_service_account"
            or identity.get("actor_id") != "system:golden-eval"
        ):
            raise InvalidValue("shadow run replay changed frozen authority")
        cur.execute(
            "SELECT assignment,selected_variant FROM runtime_canary_assignments "
            "WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, run_id),
        )
        frozen = cur.fetchone()
        if frozen is None:
            raise InvalidValue("shadow run has no frozen candidate assignment")
        selected = frozen["selected_variant"]
        if isinstance(selected, str):
            selected = json.loads(selected)
        if frozen["assignment"] != "candidate" or selected.get("variant_ref") != candidate_version:
            raise InvalidValue("shadow run differs from the requested candidate")
        status = str(row["status"])
        run_version = int(row["run_version"])
        owner = row.get("lease_owner")
        terminal_statuses = {
            "completed",
            "failed",
            "timed_out",
            "budget_exhausted",
            "cancelled",
            "approval_rejected",
            "policy_denied",
            "model_blocked",
            "policy_drift",
        }
        if status not in terminal_statuses:
            if owner != lease_owner:
                cur.execute(
                    "UPDATE graph_runs SET lease_owner=%s,lease_expires_at=%s,"
                    "run_version=run_version+1,updated_at=now() "
                    "WHERE tenant_id=%s AND run_id=%s AND execution_mode='shadow' "
                    "RETURNING run_version",
                    (lease_owner, deadline_at, tenant_id, run_id),
                )
                claimed = cur.fetchone()
                assert claimed is not None
                run_version = int(claimed["run_version"])
            else:
                cur.execute(
                    "UPDATE graph_runs SET lease_expires_at=%s,updated_at=now() "
                    "WHERE tenant_id=%s AND run_id=%s",
                    (deadline_at, tenant_id, run_id),
                )
        return CreatedAgentRun(
            run_id=run_id,
            status=status,
            assignment="candidate",
            variant_ref=candidate_version,
            model_name=str(selected["model_name"]),
            created=False,
            execution_mode="shadow",
            run_version=run_version,
            lease_owner=lease_owner if status == "running" else None,
        )

    def _existing(
        self,
        *,
        tenant_id: str,
        run_id: str,
        store_id: str,
        actor_id: str,
        actor_role: str,
        session_id: str,
        capability: str,
        idempotency_key: str,
    ) -> CreatedAgentRun | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status,runtime_identity,capability,store_id,execution_mode "
                    "FROM graph_runs "
                    "WHERE tenant_id=%s AND run_id=%s",
                    (tenant_id, run_id),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                return self._validate_existing_row(
                    cur,
                    row=dict(row),
                    tenant_id=tenant_id,
                    run_id=run_id,
                    store_id=store_id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    session_id=session_id,
                    capability=capability,
                    idempotency_key=idempotency_key,
                )

    @staticmethod
    def _validate_existing_row(
        cur: Any,
        *,
        row: dict[str, Any],
        tenant_id: str,
        run_id: str,
        store_id: str,
        actor_id: str,
        actor_role: str,
        session_id: str,
        capability: str,
        idempotency_key: str,
    ) -> CreatedAgentRun:
        identity = row["runtime_identity"]
        if isinstance(identity, str):
            identity = json.loads(identity)
        if (
            str(row["store_id"]) != store_id
            or row["capability"] != capability
            or identity.get("tenant_id") != tenant_id
            or identity.get("actor_id") != actor_id
            or identity.get("actor_role") != actor_role
            or identity.get("session_id") != session_id
            or identity.get("idempotency_key") != idempotency_key
        ):
            raise InvalidValue("agent run idempotency key was reused with different authority")
        cur.execute(
            "SELECT assignment,selected_variant FROM runtime_canary_assignments "
            "WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, run_id),
        )
        frozen = cur.fetchone()
        if frozen is None:
            raise InvalidValue("existing agent run has no frozen runtime assignment")
        selected = frozen["selected_variant"]
        if isinstance(selected, str):
            selected = json.loads(selected)
        if any(
            identity.get(field) != selected.get(field)
            for field in (
                "graph_version",
                "prompt_version",
                "agent_version",
                "model_name",
                "tool_registry_version",
                "model_policy_version",
                "policy_version",
                "okf_commit_sha",
                "ruleset_version",
            )
        ):
            raise InvalidValue("existing run identity differs from canary assignment")
        return CreatedAgentRun(
            run_id=run_id,
            status=str(row["status"]),
            assignment=str(frozen["assignment"]),
            variant_ref=str(selected["variant_ref"]),
            model_name=str(selected["model_name"]),
            created=False,
            execution_mode=str(row.get("execution_mode") or "live"),
        )

    @staticmethod
    def _insert_assignment(cur: Any, assignment: RuntimeCanaryAssignment) -> None:
        assignment_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:canary:{assignment.tenant_id}:{assignment.run_id}",
            )
        )
        cur.execute(
            "INSERT INTO runtime_canary_assignments("
            "id,tenant_id,run_id,capability,assignment,bucket,rollout_percent,"
            "salt_version,baseline_variant,candidate_variant,selected_variant,"
            "selected_variant_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                assignment_id,
                assignment.tenant_id,
                assignment.run_id,
                assignment.capability,
                assignment.assignment,
                assignment.bucket,
                assignment.rollout_percent,
                assignment.salt_version,
                Jsonb(asdict(assignment.baseline)),
                Jsonb(asdict(assignment.candidate)) if assignment.candidate is not None else None,
                Jsonb(asdict(assignment.selected)),
                assignment.selected.digest,
            ),
        )
