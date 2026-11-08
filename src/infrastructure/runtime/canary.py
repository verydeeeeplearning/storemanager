"""Deterministic per-run runtime canary assignment (PLAN_39 M2)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.entities.phase2_foundations import CanaryMetrics, CanaryPolicy
from src.domain.interfaces.ports import RuntimeIdentity
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.value_objects.executable_digest import require_executable_digest
from src.domain.value_objects.run_state import TERMINAL_STATES, RunStatus
from src.infrastructure.observability.runtime_trace import trajectory_coverage
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver


@dataclass(frozen=True)
class RuntimeVariant:
    variant_ref: str
    graph_version: str
    executable_digest: str
    prompt_version: str
    agent_version: str
    model_name: str
    tool_registry_version: str
    model_policy_version: str
    policy_version: str
    okf_commit_sha: str
    ruleset_version: str

    def __post_init__(self) -> None:
        if any(not str(value).strip() for value in asdict(self).values()):
            raise ValueError("runtime variant fields must be non-empty")
        require_executable_digest(self.executable_digest)

    @property
    def digest(self) -> str:
        payload = json.dumps(
            asdict(self), ensure_ascii=False, separators=(",", ":"), sort_keys=True
        )
        return hashlib.sha256(payload.encode()).hexdigest()

    def matches(self, identity: RuntimeIdentity) -> bool:
        return all(
            getattr(identity, field) == getattr(self, field)
            for field in (
                "graph_version",
                "executable_digest",
                "prompt_version",
                "agent_version",
                "model_name",
                "tool_registry_version",
                "model_policy_version",
                "policy_version",
                "okf_commit_sha",
                "ruleset_version",
            )
        )


@dataclass(frozen=True)
class RuntimeCanaryAssignment:
    tenant_id: str
    run_id: str
    capability: str
    assignment: Literal["baseline", "candidate"]
    bucket: int
    rollout_percent: int
    salt_version: str
    baseline: RuntimeVariant
    candidate: RuntimeVariant | None
    selected: RuntimeVariant


@dataclass(frozen=True)
class ServerCanaryEvidence:
    evidence_ref: str
    tenant_id: str
    capability: str
    candidate_version: str
    rollout_percent: int
    window_started_at: datetime
    window_ended_at: datetime
    metrics: CanaryMetrics
    policy: CanaryPolicy
    run_set_digest: str


@dataclass(frozen=True)
class RuntimeCanaryReconcileResult:
    """One fixed-window server reconciliation outcome."""

    tenant_id: str
    proposal_id: str
    capability: str
    candidate_version: str
    evidence_ref: str
    action: Literal["hold", "promote", "rollback"]
    rollout_percent: int


def choose_runtime_variant(
    *,
    tenant_id: str,
    run_id: str,
    capability: str,
    baseline: RuntimeVariant,
    candidate: RuntimeVariant | None,
    rollout_percent: int,
    salt_version: str,
) -> RuntimeCanaryAssignment:
    if not tenant_id or not run_id or not capability or not salt_version:
        raise ValueError("canary identity, capability, and salt are required")
    if not 0 <= rollout_percent <= 100:
        raise ValueError("rollout_percent must be in [0, 100]")
    if rollout_percent and candidate is None:
        raise ValueError("candidate variant is required for non-zero rollout")
    bucket = (
        int.from_bytes(
            hashlib.sha256(f"{tenant_id}:{run_id}:{capability}:{salt_version}".encode()).digest()[
                :8
            ],
            "big",
        )
        % 10_000
    )
    use_candidate = candidate is not None and bucket < rollout_percent * 100
    return RuntimeCanaryAssignment(
        tenant_id=tenant_id,
        run_id=run_id,
        capability=capability,
        assignment="candidate" if use_candidate else "baseline",
        bucket=bucket,
        rollout_percent=rollout_percent,
        salt_version=salt_version,
        baseline=baseline,
        candidate=candidate,
        selected=candidate if use_candidate and candidate is not None else baseline,
    )


def _variant(value: Any) -> RuntimeVariant:
    return RuntimeVariant(**dict(value))


def runtime_variant_from_registry(row: dict[str, Any]) -> RuntimeVariant:
    bundle = row["version_bundle"]
    if isinstance(bundle, str):
        bundle = json.loads(bundle)
    if not isinstance(bundle, dict):
        raise ValueError("runtime version bundle must be an object")
    model_name = str(row["model_name"])
    if not model_name or model_name == "__version_unavailable__":
        raise ValueError("runtime model version is unavailable")
    try:
        return RuntimeVariant(
            variant_ref=str(row["version"]),
            graph_version=str(bundle["graph_version"]),
            executable_digest=str(bundle["executable_digest"]),
            prompt_version=str(bundle["prompt_version"]),
            agent_version=str(bundle["agent_version"]),
            model_name=model_name,
            tool_registry_version=str(bundle["tool_registry_version"]),
            model_policy_version=str(bundle["model_policy_version"]),
            policy_version=str(bundle["policy_version"]),
            okf_commit_sha=str(bundle["okf_commit_sha"]),
            ruleset_version=str(bundle["ruleset_version"]),
        )
    except KeyError as exc:
        raise ValueError("runtime version bundle is incomplete") from exc


def _assignment(row: dict[str, Any]) -> RuntimeCanaryAssignment:
    return RuntimeCanaryAssignment(
        tenant_id=str(row["tenant_id"]),
        run_id=str(row["run_id"]),
        capability=str(row["capability"]),
        assignment=row["assignment"],
        bucket=int(row["bucket"]),
        rollout_percent=int(row["rollout_percent"]),
        salt_version=str(row["salt_version"]),
        baseline=_variant(row["baseline_variant"]),
        candidate=(
            _variant(row["candidate_variant"]) if row["candidate_variant"] is not None else None
        ),
        selected=_variant(row["selected_variant"]),
    )


def _canary_evidence(row: dict[str, Any]) -> ServerCanaryEvidence:
    return ServerCanaryEvidence(
        evidence_ref=row["evidence_ref"],
        tenant_id=str(row["tenant_id"]),
        capability=row["capability"],
        candidate_version=row["candidate_version"],
        rollout_percent=int(row["rollout_percent"]),
        window_started_at=row["window_started_at"],
        window_ended_at=row["window_ended_at"],
        metrics=CanaryMetrics(
            samples=int(row["samples"]),
            successes=int(row["successes"]),
            errors=int(row["errors"]),
            average_cost_krw=int(row["average_cost_krw"]),
        ),
        policy=CanaryPolicy(
            min_samples=int(row["min_samples"]),
            min_success_rate=float(row["min_success_rate"]),
            max_error_rate=float(row["max_error_rate"]),
            max_average_cost_krw=int(row["max_average_cost_krw"]),
            rollout_step_percent=int(row["rollout_step_percent"]),
        ),
        run_set_digest=row["run_set_digest"],
    )


class PostgresRuntimeCanaryMonitor:
    """Derive immutable canary evidence from frozen terminal runs, never API scores."""

    _ERROR_STATES = frozenset(
        state.value
        for state in TERMINAL_STATES
        if state
        not in {
            RunStatus.COMPLETED,
            RunStatus.POLICY_DENIED,
            RunStatus.MODEL_BLOCKED,
            RunStatus.APPROVAL_REJECTED,
        }
    )

    def __init__(self, conn_factory: Any) -> None:
        self._connect = conn_factory

    def collect(
        self,
        *,
        tenant_id: str,
        capability: str,
        candidate_version: str,
        window_started_at: datetime,
        window_ended_at: datetime,
        policy: CanaryPolicy,
    ) -> ServerCanaryEvidence:
        if (
            window_started_at.utcoffset() is None
            or window_ended_at.utcoffset() is None
            or window_ended_at <= window_started_at
        ):
            raise ValueError("canary evidence requires an ordered timezone-aware window")
        window_started_at = window_started_at.astimezone(UTC)
        window_ended_at = window_ended_at.astimezone(UTC)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status,traffic_percent,model_name FROM model_versions "
                    "WHERE tenant_id=%s AND capability=%s AND version=%s FOR SHARE",
                    (tenant_id, capability, candidate_version),
                )
                version = cur.fetchone()
                if (
                    version is None
                    or version["status"] not in {"canary", "active"}
                    or version["model_name"] == "__version_unavailable__"
                ):
                    raise ValueError("canary evidence requires an available activated candidate")
                rollout_percent = int(version["traffic_percent"])
                cur.execute(
                    "SELECT a.run_id::text AS run_id,r.status,"
                    "COALESCE((SELECT array_agg(e.event_name ORDER BY e.event_seq) "
                    "FROM agent_trajectory_events AS e "
                    "WHERE e.tenant_id=a.tenant_id AND e.run_id=a.run_id "
                    "),ARRAY[]::text[]) AS trace_events,"
                    "(SELECT e.payload_ref FROM agent_trajectory_events AS e "
                    "WHERE e.tenant_id=a.tenant_id AND e.run_id=a.run_id "
                    "AND e.event_name='trace.persist' "
                    "ORDER BY e.event_seq DESC LIMIT 1) AS terminal_payload_ref,"
                    "(SELECT b.required_events_by_path "
                    "FROM agent_trajectory_events AS e "
                    "JOIN agent_trace_baselines AS b ON b.tenant_id=e.tenant_id "
                    "AND b.capability=e.capability AND b.baseline_ref=e.baseline_ref "
                    "WHERE e.tenant_id=a.tenant_id AND e.run_id=a.run_id "
                    "ORDER BY e.event_seq LIMIT 1) AS trace_baseline,"
                    "(SELECT count(DISTINCT e.baseline_ref) "
                    "FROM agent_trajectory_events AS e "
                    "WHERE e.tenant_id=a.tenant_id AND e.run_id=a.run_id) "
                    "AS trace_baseline_count,"
                    "COALESCE((SELECT sum(b.actual_cost_krw) "
                    "FROM model_budget_reservations AS b WHERE b.tenant_id=a.tenant_id "
                    "AND b.run_id=a.run_id AND b.status='settled'),0)::bigint AS cost_krw "
                    "FROM runtime_canary_assignments AS a "
                    "JOIN graph_runs AS r ON r.tenant_id=a.tenant_id AND r.run_id=a.run_id "
                    "WHERE a.tenant_id=%s AND a.capability=%s AND a.assignment='candidate' "
                    "AND r.execution_mode='live' "
                    "AND a.selected_variant->>'variant_ref'=%s "
                    "AND a.rollout_percent=%s "
                    "AND a.assigned_at >= %s AND a.assigned_at < %s "
                    "AND r.status = ANY(%s) ORDER BY a.run_id",
                    (
                        tenant_id,
                        capability,
                        candidate_version,
                        rollout_percent,
                        window_started_at,
                        window_ended_at,
                        [state.value for state in TERMINAL_STATES],
                    ),
                )
                runs = []
                for result in cur.fetchall():
                    row = dict(result)
                    event_names = tuple(row.pop("trace_events") or ())
                    terminal_payload_ref = row.pop("terminal_payload_ref")
                    baseline = row.pop("trace_baseline") or {}
                    baseline_count = int(row.pop("trace_baseline_count") or 0)
                    try:
                        if baseline_count != 1:
                            raise ValueError("canary trajectory requires one frozen baseline")
                        coverage = trajectory_coverage(
                            event_names,
                            baseline,
                            terminal_status=str(row["status"]),
                            terminal_payload_ref=terminal_payload_ref,
                        )
                        row["terminal_path"] = coverage.terminal_path
                        row["trace_complete"] = coverage.complete
                    except ValueError:
                        row["terminal_path"] = "unavailable"
                        row["trace_complete"] = False
                    runs.append(row)
                samples = len(runs)
                successes = sum(
                    row["status"] == RunStatus.COMPLETED.value and row["trace_complete"]
                    for row in runs
                )
                errors = sum(
                    not row["trace_complete"]
                    or (
                        row["status"] in self._ERROR_STATES
                        and row["terminal_path"] != "case_terminal"
                    )
                    for row in runs
                )
                average_cost = (
                    sum(int(row["cost_krw"]) for row in runs) // samples if samples else 0
                )
                digest_payload = {
                    "tenant_id": tenant_id,
                    "capability": capability,
                    "candidate_version": candidate_version,
                    "rollout_percent": rollout_percent,
                    "window_started_at": window_started_at.isoformat(),
                    "window_ended_at": window_ended_at.isoformat(),
                    "policy": asdict(policy),
                    "runs": runs,
                }
                run_set_digest = hashlib.sha256(
                    json.dumps(
                        digest_payload,
                        ensure_ascii=False,
                        separators=(",", ":"),
                        sort_keys=True,
                    ).encode()
                ).hexdigest()
                evidence_ref = f"canary-evidence:{run_set_digest}"
                evidence_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:canary-evidence:{tenant_id}:{run_set_digest}",
                    )
                )
                cur.execute(
                    "INSERT INTO runtime_canary_evidence("
                    "id,tenant_id,capability,candidate_version,rollout_percent,"
                    "window_started_at,window_ended_at,samples,successes,errors,"
                    "average_cost_krw,min_samples,min_success_rate,max_error_rate,"
                    "max_average_cost_krw,rollout_step_percent,run_set_digest,evidence_ref) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id,evidence_ref) DO NOTHING",
                    (
                        evidence_id,
                        tenant_id,
                        capability,
                        candidate_version,
                        rollout_percent,
                        window_started_at,
                        window_ended_at,
                        samples,
                        successes,
                        errors,
                        average_cost,
                        policy.min_samples,
                        policy.min_success_rate,
                        policy.max_error_rate,
                        policy.max_average_cost_krw,
                        policy.rollout_step_percent,
                        run_set_digest,
                        evidence_ref,
                    ),
                )
                cur.execute(
                    "SELECT * FROM runtime_canary_evidence WHERE tenant_id=%s AND evidence_ref=%s",
                    (tenant_id, evidence_ref),
                )
                row = cur.fetchone()
                assert row is not None
                return _canary_evidence(dict(row))


class PostgresRuntimeCanaryReconciler:
    """Advance approved canaries from complete, non-overlapping fixed windows.

    The reconciler owns no public authority.  Its evaluator callback must be the
    internal/system boundary of the promotion service.  Each stage starts at the
    approval or previous promotion decision, and each consumed evidence window
    advances the cursor exactly once.  A crash after evidence persistence but
    before evaluation reuses the deterministic evidence row for the same window.
    """

    def __init__(
        self,
        conn_factory: Any,
        *,
        evaluate_canary: Callable[..., dict[str, Any]],
        policy: CanaryPolicy,
        window_size: timedelta = timedelta(hours=1),
        actor_id: str = "system:runtime-canary",
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if window_size.total_seconds() <= 0:
            raise ValueError("canary reconciliation window must be positive")
        if not actor_id.strip():
            raise ValueError("canary reconciliation actor is required")
        self._connect = conn_factory
        self._evaluate_canary = evaluate_canary
        self._policy = policy
        self._window_size = window_size
        self._actor_id = actor_id
        self._clock = clock or (lambda: datetime.now(UTC))
        self._monitor = PostgresRuntimeCanaryMonitor(conn_factory)

    def reconcile_tenant(self, tenant_id: str) -> tuple[RuntimeCanaryReconcileResult, ...]:
        if not tenant_id.strip():
            raise ValueError("tenant_id is required")
        now = self._clock()
        if now.utcoffset() is None:
            raise ValueError("canary reconciliation clock must be timezone-aware")
        now = now.astimezone(UTC)
        stages = self._active_stages(tenant_id)
        results: list[RuntimeCanaryReconcileResult] = []
        for stage in stages:
            result = self._reconcile_stage(tenant_id=tenant_id, stage=stage, now=now)
            if result is not None:
                results.append(result)
        return tuple(results)

    def _active_stages(self, tenant_id: str) -> tuple[dict[str, Any], ...]:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT p.id::text AS proposal_id,p.capability,p.candidate_version,"
                    "c.traffic_percent,COALESCE((SELECT max(d.created_at) "
                    "FROM promotion_decisions AS d WHERE d.tenant_id=p.tenant_id "
                    "AND d.capability=p.capability "
                    "AND d.candidate_version=p.candidate_version "
                    "AND d.evidence->>'action'='promote'),p.decided_at) AS stage_started_at "
                    "FROM promotion_proposals AS p JOIN model_versions AS c "
                    "ON c.tenant_id=p.tenant_id AND c.capability=p.capability "
                    "AND c.version=p.candidate_version "
                    "WHERE p.tenant_id=%s AND p.status='approved' "
                    "AND c.status='canary' AND c.traffic_percent BETWEEN 1 AND 99 "
                    "ORDER BY p.decided_at,p.id",
                    (tenant_id,),
                )
                return tuple(dict(row) for row in cur.fetchall())

    def _last_consumed_window_end(
        self,
        *,
        tenant_id: str,
        stage: dict[str, Any],
    ) -> datetime | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT max(e.window_ended_at) FROM runtime_canary_evidence AS e "
                    "JOIN runtime_canary_evidence_consumptions AS c "
                    "ON c.tenant_id=e.tenant_id AND c.evidence_ref=e.evidence_ref "
                    "WHERE e.tenant_id=%s AND e.capability=%s "
                    "AND e.candidate_version=%s AND e.rollout_percent=%s "
                    "AND e.window_started_at >= %s",
                    (
                        tenant_id,
                        stage["capability"],
                        stage["candidate_version"],
                        int(stage["traffic_percent"]),
                        stage["stage_started_at"],
                    ),
                )
                row = cur.fetchone()
                return row[0] if row is not None else None

    def _reconcile_stage(
        self,
        *,
        tenant_id: str,
        stage: dict[str, Any],
        now: datetime,
    ) -> RuntimeCanaryReconcileResult | None:
        stage_started_at = stage["stage_started_at"]
        if stage_started_at is None or stage_started_at.utcoffset() is None:
            raise ValueError("approved canary requires a timezone-aware stage start")
        stage_started_at = stage_started_at.astimezone(UTC)
        consumed_end = self._last_consumed_window_end(tenant_id=tenant_id, stage=stage)
        window_started_at = (
            max(stage_started_at, consumed_end.astimezone(UTC))
            if consumed_end is not None
            else stage_started_at
        )
        window_ended_at = window_started_at + self._window_size
        if window_ended_at > now:
            return None
        evidence = self._monitor.collect(
            tenant_id=tenant_id,
            capability=str(stage["capability"]),
            candidate_version=str(stage["candidate_version"]),
            window_started_at=window_started_at,
            window_ended_at=window_ended_at,
            policy=self._policy,
        )
        outcome = self._evaluate_canary(
            tenant_id=tenant_id,
            proposal_id=str(stage["proposal_id"]),
            evidence_ref=evidence.evidence_ref,
            actor_id=self._actor_id,
        )
        action = str(outcome["status"])
        if action not in {"hold", "promote", "rollback"}:
            raise ValueError(f"unexpected canary reconciliation action: {action}")
        return RuntimeCanaryReconcileResult(
            tenant_id=tenant_id,
            proposal_id=str(stage["proposal_id"]),
            capability=str(stage["capability"]),
            candidate_version=str(stage["candidate_version"]),
            evidence_ref=evidence.evidence_ref,
            action=action,  # type: ignore[arg-type]
            rollout_percent=int(outcome["rollout_percent"]),
        )


class PostgresRuntimeCanaryAllocator:
    """Freeze one deterministic variant on an already-created immutable run."""

    def __init__(
        self,
        conn_factory: Any,
        *,
        artifact_resolver: RuntimeArtifactResolver | None = None,
    ) -> None:
        self._connect = conn_factory
        self._artifacts = artifact_resolver

    def plan_from_registry(
        self,
        *,
        tenant_id: str,
        run_id: str,
        capability: str,
        salt_version: str,
    ) -> RuntimeCanaryAssignment:
        """Read traffic once for a new run; callers freeze the selected variant in identity."""
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.plan_from_cursor(
                    cur,
                    tenant_id=tenant_id,
                    run_id=run_id,
                    capability=capability,
                    salt_version=salt_version,
                )

    def plan_from_cursor(
        self,
        cur: Any,
        *,
        tenant_id: str,
        run_id: str,
        capability: str,
        salt_version: str,
    ) -> RuntimeCanaryAssignment:
        """Plan while holding registry rows in the caller's run-create transaction."""
        cur.execute(
            "SELECT version,model_name,status,traffic_percent,version_bundle,created_at "
            "FROM model_versions WHERE tenant_id=%s AND capability=%s "
            "AND status IN ('known_good','canary','active') "
            "ORDER BY created_at DESC,id DESC FOR SHARE",
            (tenant_id, capability),
        )
        rows = [dict(row) for row in cur.fetchall()]
        baselines = sorted(
            (row for row in rows if row["status"] == "known_good"),
            key=lambda row: (int(row["traffic_percent"]), row["created_at"]),
            reverse=True,
        )
        candidates = [
            row
            for row in rows
            if row["status"] in {"canary", "active"} and int(row["traffic_percent"]) > 0
        ]
        if not baselines or len(candidates) > 1:
            raise ValueError("runtime registry has no unique known-good/candidate route")
        baseline_row = baselines[0]
        candidate_row = candidates[0] if candidates else None
        candidate_percent = int(candidate_row["traffic_percent"]) if candidate_row else 0
        baseline_percent = int(baseline_row["traffic_percent"])
        if baseline_percent + candidate_percent != 100:
            raise ValueError("runtime registry traffic must total 100 percent")
        baseline = runtime_variant_from_registry(baseline_row)
        try:
            candidate = runtime_variant_from_registry(candidate_row) if candidate_row else None
        except ValueError as exc:
            if self._artifacts is not None:
                raise VersionUnavailable(
                    "runtime canary candidate is not a valid deployed artifact"
                ) from exc
            # A known-good bundle is the only safe route when an activated candidate
            # artifact/model can no longer be resolved.  The failed candidate is never
            # copied into the new run identity, and existing assignments stay frozen.
            candidate = None
            candidate_percent = 0
        if self._artifacts is not None:
            self._artifacts.require(
                capability,
                baseline,
                artifact_ref=baseline.variant_ref,
            )
            if candidate is not None:
                self._artifacts.require(
                    capability,
                    candidate,
                    artifact_ref=candidate.variant_ref,
                )
        if candidate is not None and candidate.digest == baseline.digest:
            raise ValueError("candidate and known-good variants must differ")
        return choose_runtime_variant(
            tenant_id=tenant_id,
            run_id=run_id,
            capability=capability,
            baseline=baseline,
            candidate=candidate,
            rollout_percent=candidate_percent,
            salt_version=salt_version,
        )

    def freeze(
        self,
        identity: RuntimeIdentity,
        *,
        capability: str,
        baseline: RuntimeVariant,
        candidate: RuntimeVariant | None,
        rollout_percent: int,
        salt_version: str,
    ) -> RuntimeCanaryAssignment:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT runtime_identity, capability FROM graph_runs "
                    "WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
                    (identity.tenant_id, identity.run_id),
                )
                run = cur.fetchone()
                if run is None:
                    raise ValueError("canary run does not exist in tenant scope")
                if run["capability"] != capability:
                    raise ValueError("canary capability differs from frozen run")
                if json.dumps(
                    run["runtime_identity"], sort_keys=True, separators=(",", ":")
                ) != json.dumps(asdict(identity), sort_keys=True, separators=(",", ":")):
                    raise ValueError("canary identity differs from frozen run identity")
                cur.execute(
                    "SELECT * FROM runtime_canary_assignments WHERE tenant_id=%s AND run_id=%s",
                    (identity.tenant_id, identity.run_id),
                )
                existing = cur.fetchone()
                if existing is not None:
                    return _assignment(dict(existing))

                selected = choose_runtime_variant(
                    tenant_id=identity.tenant_id,
                    run_id=identity.run_id,
                    capability=capability,
                    baseline=baseline,
                    candidate=candidate,
                    rollout_percent=rollout_percent,
                    salt_version=salt_version,
                )
                if self._artifacts is not None:
                    self._artifacts.require(
                        capability,
                        selected.selected,
                        artifact_ref=selected.selected.variant_ref,
                    )
                if not selected.selected.matches(identity):
                    raise ValueError("selected canary variant differs from frozen run versions")
                assignment_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:canary:{identity.tenant_id}:{identity.run_id}",
                    )
                )
                cur.execute(
                    "INSERT INTO runtime_canary_assignments("
                    "id,tenant_id,run_id,capability,assignment,bucket,rollout_percent,"
                    "salt_version,baseline_variant,candidate_variant,selected_variant,"
                    "selected_variant_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id,run_id) DO NOTHING",
                    (
                        assignment_id,
                        identity.tenant_id,
                        identity.run_id,
                        capability,
                        selected.assignment,
                        selected.bucket,
                        selected.rollout_percent,
                        selected.salt_version,
                        Jsonb(asdict(selected.baseline)),
                        Jsonb(asdict(selected.candidate))
                        if selected.candidate is not None
                        else None,
                        Jsonb(asdict(selected.selected)),
                        selected.selected.digest,
                    ),
                )
                cur.execute(
                    "SELECT * FROM runtime_canary_assignments WHERE tenant_id=%s AND run_id=%s",
                    (identity.tenant_id, identity.run_id),
                )
                row = cur.fetchone()
                assert row is not None
                return _assignment(dict(row))

    def get(self, *, tenant_id: str, run_id: str) -> RuntimeCanaryAssignment | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM runtime_canary_assignments WHERE tenant_id=%s AND run_id=%s",
                    (tenant_id, run_id),
                )
                row = cur.fetchone()
                return _assignment(dict(row)) if row is not None else None
