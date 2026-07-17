"""Durable runtime trajectory and active trace fan-out (PLAN_39 M0.5)."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.interfaces.ports import ObservabilityEnvelope, PolicySnapshot, RuntimeIdentity
from src.domain.services.observability import REQUIRED_SPAN_NAMES, prepare_trace_export
from src.infrastructure.app_env import app_env, is_prod
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger(__name__)

ACTIVE_TRACE_BASELINE_REF = "trace-baseline:runtime-v3"
ACTIVE_TRACE_BASELINE: dict[str, tuple[str, ...]] = {
    "no_action": ("agent.run", "agent.step", "trace.persist"),
    "model_no_action": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "trace.persist",
    ),
    "model_block": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "guardrail.block",
        "trace.persist",
    ),
    "model_no_cost_block": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "guardrail.block",
        "trace.persist",
    ),
    "policy_deny": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "tool.call",
        "guardrail.block",
        "trace.persist",
    ),
    "sync_success": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "tool.call",
        "driver.call",
        "trace.persist",
    ),
    "sync_failure": ("agent.run", "guardrail.block", "trace.persist"),
    "model_failure": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "guardrail.block",
        "trace.persist",
    ),
    "tool_failure": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "tool.call",
        "guardrail.block",
        "trace.persist",
    ),
    "interrupt": (
        "agent.run",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "tool.call",
        "approval.gate",
        "trace.persist",
    ),
    "resume_approve": ("agent.run", "approval.gate", "driver.call", "trace.persist"),
    "resume_reject": ("agent.run", "approval.gate", "trace.persist"),
    "outbox_success": ("agent.run", "outbox.dispatch", "trace.persist"),
    "outbox_failure": (
        "agent.run",
        "outbox.dispatch",
        "guardrail.block",
        "trace.persist",
    ),
}


class TracePublishError(RuntimeError):
    """A required durable or external trace sink did not accept an event."""


@dataclass(frozen=True)
class TrajectoryEventView:
    event_seq: int
    event_name: str
    span_id: str
    payload_ref: str | None
    cost_ref: str | None
    eval_ref: str | None
    graph_version: str
    prompt_version: str
    agent_version: str
    model_name: str | None
    tool_registry_version: str
    model_policy_version: str
    policy_version: str


@dataclass(frozen=True)
class TrajectoryAppendResult:
    event_id: str
    created: bool


@dataclass(frozen=True)
class TrajectoryCoverage:
    terminal_path: str
    required: int
    observed: int
    missing: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return not self.missing


TERMINAL_TRACE_PATHS = frozenset(
    {
        "no_action",
        "model_no_action",
        "model_block",
        "model_no_cost_block",
        "policy_deny",
        "sync_success",
        "sync_failure",
        "model_failure",
        "tool_failure",
        "interrupt",
        "resume_approve",
        "resume_reject",
        "outbox_success",
        "outbox_failure",
    }
)

_TRACE_FAILURE_STATUSES = frozenset(
    {"failed", "timed_out", "cancelled", "version_unavailable", "no_progress", "stalled"}
)


def trajectory_coverage(
    event_names: tuple[str, ...],
    required_events_by_path: dict[str, tuple[str, ...]] | dict[str, list[str]],
    *,
    terminal_path: str | None = None,
    terminal_status: str | None = None,
) -> TrajectoryCoverage:
    """Evaluate the ordered frozen baseline for the path the run actually took."""
    if terminal_path is None:
        paths = tuple(required_events_by_path)
        if len(paths) == 1:
            terminal_path = paths[0]
        else:
            names = frozenset(event_names)
            if "outbox.dispatch" in names:
                terminal_path = "outbox_failure" if "guardrail.block" in names else "outbox_success"
            elif terminal_status in _TRACE_FAILURE_STATUSES:
                if "tool.call" in names or "driver.call" in names:
                    terminal_path = "tool_failure"
                elif names.intersection(
                    {
                        "privacy.policy_decision",
                        "redaction.apply",
                        "model.turn",
                        "output.sanitize",
                        "eval.sample_decision",
                    }
                ):
                    terminal_path = "model_failure"
                else:
                    terminal_path = "sync_failure"
            elif terminal_status == "approval_rejected":
                terminal_path = "resume_reject"
            elif terminal_status == "waiting_approval":
                terminal_path = "interrupt"
            elif terminal_status in {"policy_denied", "policy_drift"}:
                terminal_path = "policy_deny"
            elif terminal_status in {"model_blocked", "budget_exhausted"}:
                terminal_path = "model_block" if "model.turn" in names else "model_no_cost_block"
            elif "approval.gate" in names and "driver.call" in names:
                terminal_path = "resume_approve"
            elif "driver.call" in names:
                terminal_path = "sync_success"
            elif "model.turn" in names:
                terminal_path = "model_block" if "guardrail.block" in names else "model_no_action"
            elif "guardrail.block" in names:
                terminal_path = "sync_failure"
            else:
                terminal_path = "no_action"
    required = tuple(required_events_by_path.get(terminal_path, ()))
    if not required:
        raise ValueError("terminal path is absent from the frozen baseline")
    cursor = 0
    missing: list[str] = []
    for required_event in required:
        try:
            cursor = event_names.index(required_event, cursor) + 1
        except ValueError:
            missing.append(required_event)
    return TrajectoryCoverage(
        terminal_path,
        len(required),
        len(required) - len(missing),
        tuple(missing),
    )


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _require_ref(value: str | None, name: str, *, optional: bool = False) -> None:
    if optional and value is None:
        return
    if not value or ":" not in value or any(char.isspace() for char in value):
        raise ValueError(f"{name} must be an opaque reference")


def _safe_ref(value: str | None) -> str | None:
    if value is None:
        return None
    if ":" in value and not any(char.isspace() for char in value):
        return value
    return "sha256:" + sha256(value.encode()).hexdigest()


def _validate_envelope(
    envelope: ObservabilityEnvelope,
    identity: RuntimeIdentity,
    policy: PolicySnapshot,
    baseline_ref: str,
) -> None:
    _require_ref(baseline_ref, "baseline_ref")
    for name, value in (
        ("trace_id", envelope.trace_id),
        ("span_id", envelope.span_id),
        ("run_id", envelope.run_id),
        ("session_id", envelope.session_id),
        ("capability", envelope.capability),
        ("retention_class", envelope.retention_class),
    ):
        if not value or not value.strip():
            raise ValueError(f"{name} must be non-empty")
    if envelope.parent_span_id is not None and not envelope.parent_span_id.strip():
        raise ValueError("parent_span_id must be non-empty when present")
    for ref_name, ref_value in (
        ("payload_ref", envelope.payload_ref),
        ("payload_ref_acl", envelope.payload_ref_acl),
        ("cost_ref", envelope.cost_ref),
        ("eval_ref", envelope.eval_ref),
    ):
        _require_ref(ref_value, ref_name, optional=True)
    if envelope.event_name not in REQUIRED_SPAN_NAMES:
        raise ValueError("unknown runtime trace event")
    if envelope.event_seq <= 0:
        raise ValueError("event_seq must be positive")
    if envelope.event_name == "model.turn" and envelope.cost_ref is None:
        raise ValueError("model.turn requires a durable cost_ref")
    try:
        occurred_at = datetime.fromisoformat(envelope.started_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("started_at must be ISO-8601") from exc
    if occurred_at.utcoffset() is None:
        raise ValueError("started_at must be timezone-aware")

    identity_pairs = {
        "tenant_id": identity.tenant_id,
        "store_id": identity.store_id,
        "actor_id": identity.actor_id,
        "actor_role": identity.actor_role,
        "session_id": identity.session_id,
        "run_id": identity.run_id,
        "trace_id": identity.trace_id,
        "graph_version": identity.graph_version,
        "prompt_version": identity.prompt_version,
        "agent_version": identity.agent_version,
        "model_name": identity.model_name,
        "tool_registry_version": identity.tool_registry_version,
        "model_policy_version": identity.model_policy_version,
    }
    for field, expected in identity_pairs.items():
        if getattr(envelope, field) != expected:
            raise ValueError(f"trace {field} does not match frozen identity")
    policy_pairs = {
        "tenant_id": policy.tenant_id,
        "policy_snapshot_hash": policy.snapshot_hash,
        "tool_registry_version": policy.tool_registry_version,
        "model_policy_version": policy.model_policy_version,
        "redaction_policy_ref": policy.redaction_policy_ref,
        "trace_policy_ref": policy.trace_policy_ref,
    }
    for field, expected in policy_pairs.items():
        if getattr(envelope, field) != expected:
            raise ValueError(f"trace {field} does not match frozen policy")
    if identity.policy_version != policy.policy_version:
        raise ValueError("identity and policy version mismatch")


class PostgresTrajectoryStore:
    """Append-only, RLS-scoped trajectory store with exact run snapshot binding."""

    def __init__(self, conn_factory: Any) -> None:
        self._connect = conn_factory

    def register_baseline(
        self,
        *,
        tenant_id: str,
        capability: str,
        baseline_ref: str,
        revision: int,
        required_events_by_path: dict[str, tuple[str, ...]],
    ) -> str:
        _require_ref(baseline_ref, "baseline_ref")
        if revision <= 0 or not required_events_by_path:
            raise ValueError("baseline revision and terminal paths are required")
        for path, events in required_events_by_path.items():
            if (
                path not in TERMINAL_TRACE_PATHS
                or not events
                or any(event not in REQUIRED_SPAN_NAMES for event in events)
            ):
                raise ValueError("invalid terminal trace baseline")
        baseline_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:trace-baseline:{tenant_id}:{capability}:{baseline_ref}",
            )
        )
        payload = {path: list(events) for path, events in sorted(required_events_by_path.items())}
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "INSERT INTO agent_trace_baselines("
                    "id,tenant_id,capability,baseline_ref,revision,required_events_by_path) "
                    "VALUES (%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id,capability,baseline_ref) DO NOTHING",
                    (
                        baseline_id,
                        tenant_id,
                        capability,
                        baseline_ref,
                        revision,
                        Jsonb(payload),
                    ),
                )
                cur.execute(
                    "SELECT revision,required_events_by_path FROM agent_trace_baselines "
                    "WHERE tenant_id=%s AND capability=%s AND baseline_ref=%s",
                    (tenant_id, capability, baseline_ref),
                )
                frozen = cur.fetchone()
                assert frozen is not None
                if int(frozen["revision"]) != revision or _canonical(
                    frozen["required_events_by_path"]
                ) != _canonical(payload):
                    raise ValueError("baseline_ref is already frozen to another revision")
        return baseline_ref

    def append(
        self,
        envelope: ObservabilityEnvelope,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        *,
        baseline_ref: str,
    ) -> TrajectoryAppendResult:
        _validate_envelope(envelope, identity, policy, baseline_ref)
        event_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:trajectory:{identity.tenant_id}:{identity.run_id}:"
                f"{envelope.event_seq}:{envelope.span_id}",
            )
        )
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT runtime_identity, policy_snapshot, capability "
                    "FROM graph_runs WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
                    (identity.tenant_id, identity.run_id),
                )
                run = cur.fetchone()
                if run is None:
                    raise ValueError("trajectory run does not exist in tenant scope")
                if _canonical(run["runtime_identity"]) != _canonical(asdict(identity)):
                    raise ValueError("trajectory identity differs from frozen run identity")
                if _canonical(run["policy_snapshot"]) != _canonical(asdict(policy)):
                    raise ValueError("trajectory policy differs from frozen run policy")
                if run["capability"] != envelope.capability:
                    raise ValueError("trajectory capability differs from frozen run")
                cur.execute(
                    "SELECT * FROM agent_trajectory_events "
                    "WHERE tenant_id=%s AND run_id=%s AND event_seq=%s",
                    (identity.tenant_id, identity.run_id, envelope.event_seq),
                )
                existing = cur.fetchone()
                if existing is not None:
                    occurred_at = datetime.fromisoformat(envelope.started_at.replace("Z", "+00:00"))
                    expected = {
                        "id": event_id,
                        "trace_id": identity.trace_id,
                        "session_id": identity.session_id,
                        "capability": envelope.capability,
                        "event_name": envelope.event_name,
                        "span_id": envelope.span_id,
                        "parent_span_id": envelope.parent_span_id,
                        "occurred_at": occurred_at,
                        "graph_version": identity.graph_version,
                        "prompt_version": identity.prompt_version,
                        "agent_version": identity.agent_version,
                        "model_name": identity.model_name,
                        "tool_registry_version": identity.tool_registry_version,
                        "model_policy_version": identity.model_policy_version,
                        "policy_version": identity.policy_version,
                        "policy_snapshot_hash": policy.snapshot_hash,
                        "redaction_policy_ref": policy.redaction_policy_ref,
                        "trace_policy_ref": policy.trace_policy_ref,
                        "data_class": envelope.data_class,
                        "retention_class": envelope.retention_class,
                        "payload_ref": envelope.payload_ref,
                        "payload_ref_acl": envelope.payload_ref_acl,
                        "cost_ref": envelope.cost_ref,
                        "eval_ref": envelope.eval_ref,
                        "baseline_ref": baseline_ref,
                    }
                    if all(
                        (str(existing[name]) if name == "id" else existing[name]) == value
                        for name, value in expected.items()
                    ):
                        return TrajectoryAppendResult(event_id, False)
                    raise ValueError("trajectory retry differs from the immutable stored event")
                cur.execute(
                    "INSERT INTO agent_trajectory_events("
                    "id,tenant_id,run_id,trace_id,session_id,capability,event_seq,event_name,"
                    "span_id,parent_span_id,occurred_at,graph_version,prompt_version,agent_version,"
                    "model_name,tool_registry_version,model_policy_version,policy_version,"
                    "policy_snapshot_hash,redaction_policy_ref,trace_policy_ref,data_class,"
                    "retention_class,payload_ref,payload_ref_acl,cost_ref,eval_ref,baseline_ref) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                    "%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        event_id,
                        identity.tenant_id,
                        identity.run_id,
                        identity.trace_id,
                        identity.session_id,
                        envelope.capability,
                        envelope.event_seq,
                        envelope.event_name,
                        envelope.span_id,
                        envelope.parent_span_id,
                        envelope.started_at,
                        identity.graph_version,
                        identity.prompt_version,
                        identity.agent_version,
                        identity.model_name,
                        identity.tool_registry_version,
                        identity.model_policy_version,
                        identity.policy_version,
                        policy.snapshot_hash,
                        policy.redaction_policy_ref,
                        policy.trace_policy_ref,
                        envelope.data_class,
                        envelope.retention_class,
                        envelope.payload_ref,
                        envelope.payload_ref_acl,
                        envelope.cost_ref,
                        envelope.eval_ref,
                        baseline_ref,
                    ),
                )
        return TrajectoryAppendResult(event_id, True)

    def append_next(
        self,
        envelope: ObservabilityEnvelope,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        *,
        baseline_ref: str,
    ) -> tuple[TrajectoryAppendResult, ObservabilityEnvelope]:
        """Append one logical event with a DB-assigned sequence.

        ``span_id`` is the durable idempotency key.  This keeps node retry and
        process-restart replay exact without putting a mutable counter in a
        LangGraph checkpoint.
        """
        candidate = replace(envelope, event_seq=1)
        _validate_envelope(candidate, identity, policy, baseline_ref)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT runtime_identity,policy_snapshot,capability FROM graph_runs "
                    "WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
                    (identity.tenant_id, identity.run_id),
                )
                run = cur.fetchone()
                if run is None:
                    raise ValueError("trajectory run does not exist in tenant scope")
                if _canonical(run["runtime_identity"]) != _canonical(asdict(identity)):
                    raise ValueError("trajectory identity differs from frozen run identity")
                if _canonical(run["policy_snapshot"]) != _canonical(asdict(policy)):
                    raise ValueError("trajectory policy differs from frozen run policy")
                if run["capability"] != envelope.capability:
                    raise ValueError("trajectory capability differs from frozen run")
                cur.execute(
                    "SELECT * FROM agent_trajectory_events "
                    "WHERE tenant_id=%s AND run_id=%s AND span_id=%s",
                    (identity.tenant_id, identity.run_id, envelope.span_id),
                )
                existing = cur.fetchone()
                if existing is not None:
                    expected = {
                        "event_name": envelope.event_name,
                        "parent_span_id": envelope.parent_span_id,
                        "data_class": envelope.data_class,
                        "retention_class": envelope.retention_class,
                        "payload_ref": envelope.payload_ref,
                        "payload_ref_acl": envelope.payload_ref_acl,
                        "cost_ref": envelope.cost_ref,
                        "eval_ref": envelope.eval_ref,
                        "baseline_ref": baseline_ref,
                    }
                    if any(existing[name] != value for name, value in expected.items()):
                        raise ValueError("trajectory retry differs from the immutable stored event")
                    stored = replace(
                        envelope,
                        event_seq=int(existing["event_seq"]),
                        started_at=existing["occurred_at"].isoformat(),
                    )
                    return TrajectoryAppendResult(str(existing["id"]), False), stored

                cur.execute(
                    "SELECT COALESCE(max(event_seq),0)+1 AS next_seq "
                    "FROM agent_trajectory_events WHERE tenant_id=%s AND run_id=%s",
                    (identity.tenant_id, identity.run_id),
                )
                event_seq = int(cur.fetchone()["next_seq"])
                stored = replace(envelope, event_seq=event_seq)
                event_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:trajectory:{identity.tenant_id}:{identity.run_id}:"
                        f"{event_seq}:{stored.span_id}",
                    )
                )
                cur.execute(
                    "INSERT INTO agent_trajectory_events("
                    "id,tenant_id,run_id,trace_id,session_id,capability,event_seq,event_name,"
                    "span_id,parent_span_id,occurred_at,graph_version,prompt_version,agent_version,"
                    "model_name,tool_registry_version,model_policy_version,policy_version,"
                    "policy_snapshot_hash,redaction_policy_ref,trace_policy_ref,data_class,"
                    "retention_class,payload_ref,payload_ref_acl,cost_ref,eval_ref,baseline_ref) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                    "%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        event_id,
                        identity.tenant_id,
                        identity.run_id,
                        identity.trace_id,
                        identity.session_id,
                        stored.capability,
                        stored.event_seq,
                        stored.event_name,
                        stored.span_id,
                        stored.parent_span_id,
                        stored.started_at,
                        identity.graph_version,
                        identity.prompt_version,
                        identity.agent_version,
                        identity.model_name,
                        identity.tool_registry_version,
                        identity.model_policy_version,
                        identity.policy_version,
                        policy.snapshot_hash,
                        policy.redaction_policy_ref,
                        policy.trace_policy_ref,
                        stored.data_class,
                        stored.retention_class,
                        stored.payload_ref,
                        stored.payload_ref_acl,
                        stored.cost_ref,
                        stored.eval_ref,
                        baseline_ref,
                    ),
                )
        return TrajectoryAppendResult(event_id, True), stored

    def list_run(self, *, tenant_id: str, run_id: str) -> tuple[TrajectoryEventView, ...]:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT event_seq,event_name,span_id,payload_ref,cost_ref,eval_ref,"
                    "graph_version,prompt_version,agent_version,model_name,tool_registry_version,"
                    "model_policy_version,policy_version FROM agent_trajectory_events "
                    "WHERE tenant_id=%s AND run_id=%s ORDER BY event_seq",
                    (tenant_id, run_id),
                )
                return tuple(TrajectoryEventView(**dict(row)) for row in cur.fetchall())

    def baseline_ref_for_run(self, *, tenant_id: str, run_id: str) -> str | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT baseline_ref FROM agent_trajectory_events "
                    "WHERE tenant_id=%s AND run_id=%s",
                    (tenant_id, run_id),
                )
                refs = tuple(row[0] for row in cur.fetchall())
        if len(refs) > 1:
            raise ValueError("trajectory contains mixed frozen baselines")
        return refs[0] if refs else None

    def coverage_for_run(
        self,
        *,
        tenant_id: str,
        run_id: str,
        terminal_path: str | None = None,
        terminal_status: str | None = None,
    ) -> TrajectoryCoverage:
        if terminal_path is not None and terminal_path not in TERMINAL_TRACE_PATHS:
            raise ValueError("unknown terminal trace path")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT capability,baseline_ref,"
                    "array_agg(event_name ORDER BY event_seq) AS events "
                    "FROM agent_trajectory_events WHERE tenant_id=%s AND run_id=%s "
                    "GROUP BY capability,baseline_ref",
                    (tenant_id, run_id),
                )
                trajectories = cur.fetchall()
                if not trajectories:
                    raise ValueError("trajectory does not exist in tenant scope")
                if len(trajectories) != 1:
                    raise ValueError("trajectory contains mixed frozen baselines")
                trajectory = trajectories[0]
                cur.execute(
                    "SELECT required_events_by_path FROM agent_trace_baselines "
                    "WHERE tenant_id=%s AND capability=%s AND baseline_ref=%s",
                    (tenant_id, trajectory["capability"], trajectory["baseline_ref"]),
                )
                baseline = cur.fetchone()
                if baseline is None:
                    raise ValueError("trajectory baseline is unavailable")
        return trajectory_coverage(
            tuple(trajectory["events"]),
            baseline["required_events_by_path"],
            terminal_path=terminal_path,
            terminal_status=terminal_status,
        )


class RuntimeTracePublisher:
    """Persist first, then fan out the same redacted envelope to OTel and LangSmith."""

    def __init__(
        self,
        *,
        trajectory_store: Any,
        otel_exporter: Any,
        langsmith_tracer: Any,
        fail_closed: bool = False,
    ) -> None:
        self._store = trajectory_store
        self._otel = otel_exporter
        self._langsmith = langsmith_tracer
        self._fail_closed = fail_closed

    def publish(
        self,
        envelope: ObservabilityEnvelope,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        *,
        baseline_ref: str,
        payload: dict[str, Any] | None = None,
        tenant_trace_enabled: bool = True,
    ) -> TrajectoryAppendResult:
        result = self._store.append(envelope, identity, policy, baseline_ref=baseline_ref)
        return self._fan_out(
            result,
            envelope,
            payload=payload,
            tenant_trace_enabled=tenant_trace_enabled,
        )

    def publish_next(
        self,
        envelope: ObservabilityEnvelope,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        *,
        baseline_ref: str,
        payload: dict[str, Any] | None = None,
        tenant_trace_enabled: bool = True,
    ) -> TrajectoryAppendResult:
        result, stored = self._store.append_next(
            envelope, identity, policy, baseline_ref=baseline_ref
        )
        return self._fan_out(
            result,
            stored,
            payload=payload,
            tenant_trace_enabled=tenant_trace_enabled,
        )

    def _fan_out(
        self,
        result: TrajectoryAppendResult,
        envelope: ObservabilityEnvelope,
        *,
        payload: dict[str, Any] | None,
        tenant_trace_enabled: bool,
    ) -> TrajectoryAppendResult:
        if not result.created:
            return result
        failures: list[str] = []
        try:
            projection = prepare_trace_export(
                envelope, payload, tenant_trace_enabled=tenant_trace_enabled
            )
        except (TypeError, ValueError) as exc:
            failures.append(f"privacy:{type(exc).__name__}")
            if self._fail_closed:
                raise TracePublishError(
                    "required trace sinks unavailable: " + ",".join(failures)
                ) from exc
            return result
        if not projection["external_export"]:
            return result
        try:
            if not self._otel.export(
                envelope,
                payload,
                span_name=envelope.event_name,
                tenant_trace_enabled=tenant_trace_enabled,
            ):
                failures.append("otel")
        except Exception as exc:  # sink details remain behind the publisher boundary
            failures.append(f"otel:{type(exc).__name__}")
        try:
            if not self._langsmith.record_run(
                envelope, payload, tenant_trace_enabled=tenant_trace_enabled
            ):
                failures.append("langsmith")
        except Exception as exc:  # sink details remain behind the publisher boundary
            failures.append(f"langsmith:{type(exc).__name__}")
        if failures and self._fail_closed:
            raise TracePublishError("required trace sinks unavailable: " + ",".join(failures))
        return result


class ActiveRuntimeTracer:
    """Build and persist ref-only envelopes for the active graph/outbox path."""

    def __init__(
        self,
        *,
        publisher: RuntimeTracePublisher,
        trajectory_store: PostgresTrajectoryStore,
        run_store: Any,
        conn_factory: Any,
    ) -> None:
        self._publisher = publisher
        self._trajectory = trajectory_store
        self._runs = run_store
        self._connect = conn_factory
        self._registered: set[tuple[str, str]] = set()

    @staticmethod
    def _span_id(identity: RuntimeIdentity, logical_key: str) -> str:
        return sha256(f"{identity.run_id}:{logical_key}".encode()).hexdigest()[:32]

    def record(
        self,
        ctx: Any,
        event_name: str,
        logical_key: str,
        *,
        payload_ref: str | None = None,
        cost_ref: str | None = None,
        eval_ref: str | None = None,
        data_class: str = "confidential",
        payload_ref_acl: str | None = None,
    ) -> TrajectoryAppendResult:
        return self._record_snapshot(
            identity=ctx.identity,
            policy=ctx.policy,
            capability=ctx.capability,
            event_name=event_name,
            logical_key=logical_key,
            payload_ref=payload_ref,
            cost_ref=cost_ref,
            eval_ref=eval_ref,
            data_class=data_class,
            payload_ref_acl=payload_ref_acl,
        )

    def record_run(
        self,
        run_id: str,
        tenant_id: str,
        event_name: str,
        logical_key: str,
        *,
        payload_ref: str | None = None,
        cost_ref: str | None = None,
        eval_ref: str | None = None,
        data_class: str = "confidential",
        payload_ref_acl: str | None = None,
    ) -> TrajectoryAppendResult:
        state = self._runs.load(run_id, GucTenantScope(tenant_id))
        if state.policy is None:
            raise ValueError("runtime trace requires the frozen policy snapshot")
        return self._record_snapshot(
            identity=state.identity,
            policy=state.policy,
            capability=state.capability,
            event_name=event_name,
            logical_key=logical_key,
            payload_ref=payload_ref,
            cost_ref=cost_ref,
            eval_ref=eval_ref,
            data_class=data_class,
            payload_ref_acl=payload_ref_acl,
        )

    def model_cost_ref(self, ctx: Any, request_id: str) -> str | None:
        """Return a cost ref only when the active ledger row actually exists."""
        with self._connect() as conn, conn.transaction():
            GucTenantScope(ctx.identity.tenant_id).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM model_budget_reservations "
                    "WHERE tenant_id=%s AND run_id=%s AND request_id=%s "
                    "AND status='settled' AND actual_cost_krw IS NOT NULL",
                    (ctx.identity.tenant_id, ctx.identity.run_id, request_id),
                )
                if cur.fetchone() is not None or not is_prod():
                    return f"model-budget:{request_id}"
                return None

    def validate_terminal(
        self, run_id: str, tenant_id: str, terminal_status: str
    ) -> TrajectoryCoverage:
        coverage = self._trajectory.coverage_for_run(
            tenant_id=tenant_id,
            run_id=run_id,
            terminal_status=terminal_status,
        )
        if not coverage.complete:
            raise TracePublishError(
                f"incomplete {coverage.terminal_path} trace: {','.join(coverage.missing)}"
            )
        return coverage

    def _record_snapshot(
        self,
        *,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        capability: str,
        event_name: str,
        logical_key: str,
        payload_ref: str | None,
        cost_ref: str | None,
        eval_ref: str | None,
        data_class: str,
        payload_ref_acl: str | None,
    ) -> TrajectoryAppendResult:
        payload_ref = _safe_ref(payload_ref)
        resolver = getattr(self._trajectory, "baseline_ref_for_run", None)
        baseline_ref = (
            resolver(tenant_id=identity.tenant_id, run_id=identity.run_id)
            if callable(resolver)
            else None
        )
        baseline_ref = baseline_ref or ACTIVE_TRACE_BASELINE_REF
        key = (identity.tenant_id, capability)
        if baseline_ref == ACTIVE_TRACE_BASELINE_REF and key not in self._registered:
            self._trajectory.register_baseline(
                tenant_id=identity.tenant_id,
                capability=capability,
                baseline_ref=ACTIVE_TRACE_BASELINE_REF,
                revision=3,
                required_events_by_path=ACTIVE_TRACE_BASELINE,
            )
            self._registered.add(key)
        root_span = self._span_id(identity, "run:start")
        span_id = self._span_id(identity, logical_key)
        now = datetime.now(UTC).isoformat()
        envelope = ObservabilityEnvelope(
            trace_id=identity.trace_id,
            span_id=span_id,
            parent_span_id=None if event_name == "agent.run" else root_span,
            traceparent=None,
            run_id=identity.run_id,
            session_id=identity.session_id,
            tenant_id=identity.tenant_id,
            store_id=identity.store_id,
            actor_id=identity.actor_id,
            actor_role=identity.actor_role,
            capability=capability,
            event_seq=1,
            event_name=event_name,
            span_kind=event_name,
            started_at=now,
            ended_at=now,
            service_name="store-os",
            service_version=os.environ.get("SERVICE_VERSION", "dev"),
            deployment_env=app_env(),
            graph_version=identity.graph_version,
            prompt_version=identity.prompt_version,
            agent_version=identity.agent_version,
            model_name=identity.model_name,
            tool_registry_version=identity.tool_registry_version,
            model_policy_version=identity.model_policy_version,
            policy_snapshot_hash=policy.snapshot_hash,
            data_class=data_class,
            redaction_profile="default",
            redaction_policy_ref=policy.redaction_policy_ref,
            trace_policy_ref=policy.trace_policy_ref,
            retention_class=policy.trace_retention_policy.get("runtime", "trace_standard"),
            payload_ref=payload_ref,
            payload_ref_acl=(payload_ref_acl or "tenant:read") if payload_ref else None,
            cost_ref=cost_ref,
            eval_ref=eval_ref,
        )
        return self._publisher.publish_next(
            envelope,
            identity,
            policy,
            baseline_ref=baseline_ref,
            payload=None,
        )

    def record_outbox(self, job: dict[str, Any], status: str, _raw_ref: str | None = None) -> None:
        tenant_id = str(job["tenant_id"])
        run_id = self._outbox_run_id(job, tenant_id)
        if run_id is None:
            return
        attempt = int(job["attempts"])
        key = f"outbox:{job['id']}:{attempt}"
        payload_ref = f"outbox:{job['id']}"
        self.record_run(
            run_id,
            tenant_id,
            "outbox.dispatch",
            key,
            payload_ref=payload_ref,
        )
        if status != "dispatched":
            self.record_run(
                run_id,
                tenant_id,
                "guardrail.block",
                f"{key}:failed",
                payload_ref=payload_ref,
            )
        self.record_run(
            run_id,
            tenant_id,
            "trace.persist",
            f"{key}:persist",
            payload_ref=payload_ref,
        )

    def _outbox_run_id(self, job: dict[str, Any], tenant_id: str) -> str | None:
        idempotency_key = str(job.get("idempotency_key") or "")
        if idempotency_key.startswith("act:"):
            return idempotency_key.removeprefix("act:") or None
        approval_id = job.get("approval_request_id")
        if approval_id is None:
            return None
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT run_id FROM approval_requests WHERE tenant_id=%s AND id=%s",
                    (tenant_id, approval_id),
                )
                row = cur.fetchone()
                return str(row["run_id"]) if row is not None and row["run_id"] else None
