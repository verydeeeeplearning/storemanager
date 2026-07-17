"""Production shadow execution for server-owned golden evaluation cases.

The outer LangGraph remains the lifecycle owner.  Checkpointed state contains
references only; frozen identity/policy are always rehydrated from graph_runs.
The active capability sensor and decision service are reused, while the outer
act path is intentionally absent so a 0%-traffic candidate cannot create an
approval, outbox row, or external effect during pre-promotion evaluation.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from psycopg.rows import dict_row
from src.domain.interfaces.ports import Observation
from src.domain.services.safe_model_data import contains_sensitive_identity_data
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.node_safety import (
    GRAPH_TASK_FAILURE_REF,
    VERSION_UNAVAILABLE_FAILURE_REF,
    checkpoint_failure_reason,
    safe_graph_node,
)


class GoldenShadowState(TypedDict, total=False):
    """Ref-only durable state; no identity, policy, facts, or raw model payloads."""

    run_id: str
    tenant_id: str
    case_id: str
    store_id: str
    input_ref_acl: str
    output_ref: str | None
    termination_reason: str


class GoldenShadowClaim(TypedDict):
    lease_owner: str
    run_version: int
    input_ref: str


def golden_observation_ref(observation: Observation) -> str:
    """Return a run-id-independent digest of the active sensor projection."""

    if any(
        fact.contains_pii or contains_sensitive_identity_data(fact.text)
        for fact in observation.facts
    ):
        raise ValueError("golden shadow observation contains sensitive fact text")

    value = {
        "capability": observation.capability,
        "signals": dict(sorted(observation.signals.items())),
        "facts": [
            {
                "fact_ref": fact.fact_ref,
                "text": fact.text,
                "citation_ref": fact.citation_ref,
                "data_class": fact.data_class,
                "trust_level": fact.trust_level,
                "contains_pii": fact.contains_pii,
            }
            for fact in sorted(observation.facts, key=lambda item: item.fact_ref)
        ],
    }
    digest = hashlib.sha256(
        json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    ).hexdigest()
    return f"sha256:{digest}"


class PostgresGoldenShadowCaseExecutor:
    """Execute one curated case against its frozen candidate in a durable outer graph."""

    def __init__(
        self,
        *,
        tenant_id: str,
        conn_factory: Any,
        run_factory: Any,
        ctx_resolver: Any,
        service: Any,
        sensor_resolver: Any,
        runtime_tracer: Any,
        checkpointer: Any,
    ) -> None:
        if not tenant_id.strip():
            raise ValueError("shadow executor tenant_id is required")
        if checkpointer is None:
            raise ValueError("shadow executor requires a durable outer checkpointer")
        if os.environ.get("APP_ENV") == "prod" and checkpointer.__class__.__module__.endswith(
            ".memory"
        ):
            raise RuntimeError("production shadow evaluation forbids an in-memory checkpointer")
        self._tenant_id = tenant_id
        self._connect = conn_factory
        self._runs = run_factory
        self._contexts = ctx_resolver
        self._service = service
        self._sensors = sensor_resolver
        self._tracer = runtime_tracer
        self._graph = self._build_graph(checkpointer)

    def close(self) -> None:
        """Release the tenant-bound checkpointer connection owned by this executor."""

        checkpointer = getattr(
            self._graph, "checkpointer", getattr(self._graph, "_checkpointer", None)
        )
        conn = getattr(checkpointer, "conn", None)
        if conn is not None and not getattr(conn, "closed", False):
            conn.close()

    def _build_graph(self, checkpointer: Any) -> Any:
        def execute(
            state: GoldenShadowState,
            runtime: Runtime[GoldenShadowClaim],
        ) -> dict[str, Any]:
            ctx = self._context(state, runtime, "execute")
            if (
                ctx.identity.auth_type != "platform_service_account"
                or ctx.identity.actor_id != "system:golden-eval"
                or ctx.identity.store_id != state["store_id"]
            ):
                raise PermissionError("shadow graph authority differs from frozen identity")
            sensor = self._sensors(ctx.capability)
            if sensor is None:
                raise ValueError("golden shadow capability has no active sensor")
            scope = GucTenantScope(state["tenant_id"])
            observe_context = getattr(sensor, "observe_context", None)
            observed = (
                observe_context(ctx, scope)
                if callable(observe_context)
                else sensor.observe(ctx.identity, scope)
            )
            if observed.capability != ctx.capability:
                raise ValueError("active sensor returned a different capability")
            input_ref = runtime.context["input_ref"]
            if golden_observation_ref(observed) != input_ref:
                raise ValueError("active sensor projection differs from the curated input ref")
            observation = Observation(
                capability=observed.capability,
                summary_ref=input_ref,
                signals=observed.signals,
                facts=observed.facts,
            )
            acl = state["input_ref_acl"]
            self._tracer.record(ctx, "agent.run", "shadow:run:start")
            self._tracer.record(
                ctx,
                "agent.step",
                f"shadow:case:{state['case_id']}:input",
                payload_ref=input_ref,
                payload_ref_acl=acl,
            )
            has_context = bool(observation.signals or observation.facts)
            if has_context:
                self._tracer.record(ctx, "privacy.policy_decision", "shadow:model:privacy")
                self._tracer.record(ctx, "redaction.apply", "shadow:model:redaction")
            decision = self._service.decide(ctx, observation)
            output_ref = (
                decision.model_result.output_ref if decision.model_result is not None else None
            )
            if decision.model_result is not None:
                cost_ref = self._tracer.model_cost_ref(
                    ctx, decision.model_result.request_id
                )
                if cost_ref is None:
                    raise RuntimeError("shadow model call has no durable cost reservation")
                self._tracer.record(
                    ctx,
                    "model.turn",
                    f"shadow:model:{decision.model_result.request_id}",
                    payload_ref=output_ref,
                    payload_ref_acl=acl,
                    cost_ref=cost_ref,
                )
                self._tracer.record(
                    ctx,
                    "output.sanitize",
                    f"shadow:output:{decision.model_result.request_id}",
                    payload_ref=output_ref,
                    payload_ref_acl=acl,
                )
                self._tracer.record(
                    ctx,
                    "eval.sample_decision",
                    f"shadow:eval:{decision.model_result.request_id}",
                )
            termination = decision.termination_reason.value
            if decision.tool_call is not None:
                self._tracer.record(
                    ctx,
                    "tool.call",
                    f"shadow:tool:{decision.tool_call.tool_call_id}",
                    payload_ref=decision.tool_call.input_payload_ref,
                    payload_ref_acl=acl,
                )
                self._tracer.record(
                    ctx,
                    "guardrail.block",
                    f"shadow:tool:{decision.tool_call.tool_call_id}:dry-run",
                )
                termination = "policy_denied"
            elif decision.blocked or termination != "completed":
                self._tracer.record(
                    ctx,
                    "guardrail.block",
                    f"shadow:guardrail:{termination}",
                )
            return {"output_ref": output_ref, "termination_reason": termination}

        def terminal(
            state: GoldenShadowState,
            runtime: Runtime[GoldenShadowClaim],
        ) -> dict[str, Any]:
            ctx = self._context(state, runtime, "terminal")
            self._tracer.record(
                ctx,
                "trace.persist",
                f"shadow:case:{state['case_id']}:persist",
                payload_ref=state.get("output_ref"),
                payload_ref_acl=state["input_ref_acl"],
            )
            return {}

        graph = StateGraph(GoldenShadowState, context_schema=GoldenShadowClaim)
        graph.add_node(
            "execute_read_only",
            safe_graph_node("shadow:execute_read_only", execute),
        )
        graph.add_node(
            "persist_terminal",
            safe_graph_node("shadow:persist_terminal", terminal),
        )
        graph.add_edge(START, "execute_read_only")
        graph.add_edge("execute_read_only", "persist_terminal")
        graph.add_edge("persist_terminal", END)
        return graph.compile(checkpointer=checkpointer)

    def _context(
        self,
        state: GoldenShadowState,
        runtime: Runtime[GoldenShadowClaim],
        node: str,
    ) -> Any:
        claim = runtime.context
        return self._contexts.resolve(
            state["run_id"],
            GucTenantScope(state["tenant_id"]),
            lease_owner=claim["lease_owner"],
            run_version=claim["run_version"],
            model_call_id=f"shadow:{state['case_id']}:{node}",
        )

    def __call__(self, request: Any) -> str:
        if request.tenant_id != self._tenant_id:
            raise PermissionError("shadow executor is bound to another tenant")
        if request.deadline_at.utcoffset() is None or datetime.now(UTC) >= request.deadline_at:
            raise TimeoutError("golden shadow execution deadline exceeded")
        self._validate_case(request)
        created = self._runs.create_shadow_candidate(
            tenant_id=request.tenant_id,
            store_id=request.case.store_id,
            capability=request.capability,
            candidate_version=request.candidate_version,
            idempotency_key=request.idempotency_key,
            job_id=request.job_id,
            worker_id=request.worker_id,
            deadline_at=request.deadline_at,
        )
        if created.status in {state.value for state in TERMINAL_STATES}:
            self._assert_terminal(request, created.run_id)
            return created.run_id
        if created.execution_mode != "shadow" or not created.lease_owner:
            raise RuntimeError("golden shadow run was not created with a durable claim")
        config = {
            "configurable": {
                "thread_id": f"{request.tenant_id}:{created.run_id}"
            },
            "recursion_limit": 8,
        }
        context: GoldenShadowClaim = {
            "lease_owner": created.lease_owner,
            "run_version": created.run_version,
            "input_ref": request.case.input_ref,
        }
        snapshot = self._graph.get_state(config)
        failure = self._checkpoint_failure(snapshot)
        if failure is not None:
            return self._finish_checkpoint_failure(request, created, failure)
        if snapshot.created_at is None:
            payload: dict[str, Any] | None = {
                "run_id": created.run_id,
                "tenant_id": request.tenant_id,
                "case_id": request.case.case_id,
                "store_id": request.case.store_id,
                "input_ref_acl": request.case.input_ref_acl,
            }
        elif snapshot.next:
            payload = None
        else:
            payload = None
        if snapshot.created_at is None or snapshot.next:
            try:
                self._graph.invoke(payload, config, context=context)
            except Exception:
                # A safe node failure is already durable when invoke re-raises.  Do
                # not wait for another worker tick, but never swallow raw failures.
                try:
                    failure = self._checkpoint_failure(self._graph.get_state(config))
                except Exception:
                    failure = None
                if failure is not None:
                    return self._finish_checkpoint_failure(request, created, failure)
                raise
        final = self._graph.get_state(config)
        failure = self._checkpoint_failure(final)
        if failure is not None:
            return self._finish_checkpoint_failure(request, created, failure)
        if final.next or final.created_at is None:
            raise RuntimeError("golden shadow graph did not reach a terminal checkpoint")
        values = final.values
        termination = str(values.get("termination_reason") or "failed")
        self._finalize(
            request,
            run_id=created.run_id,
            run_version=created.run_version,
            lease_owner=created.lease_owner,
            termination_reason=termination,
        )
        self._assert_terminal(request, created.run_id)
        return created.run_id

    @staticmethod
    def _checkpoint_failure(snapshot: Any) -> str | None:
        """Classify a persisted task failure without replaying or exposing it."""

        for task in getattr(snapshot, "tasks", ()):
            error = getattr(task, "error", None)
            if error is not None:
                reason = checkpoint_failure_reason(error)
                if reason is not None:
                    return reason
        return None

    def _finish_checkpoint_failure(
        self,
        request: Any,
        created: Any,
        termination_reason: str,
    ) -> str:
        """Close a failed durable task without re-entering its provider or sensor."""

        failure_ref = (
            VERSION_UNAVAILABLE_FAILURE_REF
            if termination_reason == "version_unavailable"
            else GRAPH_TASK_FAILURE_REF
        )
        run_id = created.run_id
        acl = request.case.input_ref_acl
        for event_name, logical_key, payload_ref in (
            ("agent.run", f"shadow:case:{request.case.case_id}:failure:start", None),
            (
                "agent.step",
                f"shadow:case:{request.case.case_id}:failure:input",
                request.case.input_ref,
            ),
            (
                "guardrail.block",
                f"shadow:case:{request.case.case_id}:failure:{termination_reason}",
                None,
            ),
            (
                "trace.persist",
                f"shadow:case:{request.case.case_id}:failure:persist",
                failure_ref,
            ),
        ):
            self._tracer.record_run(
                run_id,
                request.tenant_id,
                event_name,
                logical_key,
                payload_ref=payload_ref,
                payload_ref_acl=acl if payload_ref is not None else None,
            )
        self._finalize(
            request,
            run_id=run_id,
            run_version=created.run_version,
            lease_owner=created.lease_owner,
            termination_reason=termination_reason,
        )
        self._assert_terminal(request, run_id)
        return run_id

    def _validate_case(self, request: Any) -> None:
        expected_acl = f"store:{request.case.store_id}:read"
        if request.case.input_ref_acl != expected_acl:
            raise PermissionError("golden input ACL is not bound to its store")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(request.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT c.dataset_id::text,c.input_ref,c.expected_output_ref,"
                    "c.required_events,s.store_id::text,s.input_ref_acl,d.capability "
                    "FROM eval_golden_cases AS c JOIN eval_golden_case_scopes AS s "
                    "ON s.tenant_id=c.tenant_id AND s.golden_case_id=c.id "
                    "JOIN eval_datasets AS d ON d.tenant_id=c.tenant_id AND d.id=c.dataset_id "
                    "WHERE c.tenant_id=%s AND c.id=%s",
                    (request.tenant_id, request.case.case_id),
                )
                row = cur.fetchone()
        if row is None or (
            row["dataset_id"] != request.dataset_id
            or row["capability"] != request.capability
            or row["store_id"] != request.case.store_id
            or row["input_ref_acl"] != request.case.input_ref_acl
            or row["input_ref"] != request.case.input_ref
            or row["expected_output_ref"] != request.case.expected_output_ref
            or tuple(row["required_events"]) != request.case.required_events
        ):
            raise PermissionError("golden case differs from its server-curated store scope")

    def _finalize(
        self,
        request: Any,
        *,
        run_id: str,
        run_version: int,
        lease_owner: str,
        termination_reason: str,
    ) -> None:
        terminal_values = {state.value for state in TERMINAL_STATES}
        status = (
            "failed"
            if termination_reason == "version_unavailable"
            else termination_reason
            if termination_reason in terminal_values
            else "completed"
        )
        with self._connect() as conn, conn.transaction():
            GucTenantScope(request.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "UPDATE graph_runs SET status=%s,termination_reason=%s,lease_owner=NULL,"
                    "lease_expires_at=NULL,run_version=run_version+1,updated_at=now() "
                    "WHERE tenant_id=%s AND run_id=%s AND execution_mode='shadow' "
                    "AND status='running' AND lease_owner=%s AND run_version=%s RETURNING status",
                    (
                        status,
                        termination_reason,
                        request.tenant_id,
                        run_id,
                        lease_owner,
                        run_version,
                    ),
                )
                transitioned = cur.fetchone()
                if transitioned is None:
                    cur.execute(
                        "SELECT status FROM graph_runs WHERE tenant_id=%s AND run_id=%s "
                        "AND execution_mode='shadow'",
                        (request.tenant_id, run_id),
                    )
                    existing = cur.fetchone()
                    if existing is None or existing["status"] != status:
                        raise RuntimeError("golden shadow finalization lost its graph-run claim")

    def _assert_terminal(self, request: Any, run_id: str) -> None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(request.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT r.status,r.runtime_identity,"
                    "EXISTS(SELECT 1 FROM agent_trajectory_events AS e "
                    "WHERE e.tenant_id=r.tenant_id AND e.run_id=r.run_id "
                    "AND e.event_name='agent.step' AND e.payload_ref=%s "
                    "AND e.payload_ref_acl=%s) AS input_bound,"
                    "EXISTS(SELECT 1 FROM agent_trajectory_events AS e "
                    "WHERE e.tenant_id=r.tenant_id AND e.run_id=r.run_id "
                    "AND e.event_name='trace.persist') AS trace_complete,"
                    "EXISTS(SELECT 1 FROM approval_requests AS p "
                    "WHERE p.tenant_id=r.tenant_id AND p.run_id=r.run_id) AS has_approval,"
                    "EXISTS(SELECT 1 FROM outbox AS o "
                    "WHERE o.tenant_id=r.tenant_id AND o.idempotency_key=%s) AS has_outbox "
                    "FROM graph_runs AS r JOIN runtime_canary_assignments AS a "
                    "ON a.tenant_id=r.tenant_id AND a.run_id=r.run_id "
                    "WHERE r.tenant_id=%s AND r.run_id=%s AND r.execution_mode='shadow' "
                    "AND r.status=ANY(%s) AND a.assignment='candidate' "
                    "AND a.selected_variant->>'variant_ref'=%s",
                    (
                        request.case.input_ref,
                        request.case.input_ref_acl,
                        f"act:{run_id}",
                        request.tenant_id,
                        run_id,
                        [state.value for state in TERMINAL_STATES],
                        request.candidate_version,
                    ),
                )
                row = cur.fetchone()
        if row is None:
            raise RuntimeError("golden shadow run is not terminal on the frozen candidate")
        identity = row["runtime_identity"]
        if (
            not row["input_bound"]
            or not row["trace_complete"]
            or row["has_approval"]
            or row["has_outbox"]
            or identity.get("store_id") != request.case.store_id
            or identity.get("auth_type") != "platform_service_account"
        ):
            raise RuntimeError("golden shadow run violated input, trace, or dry-run invariants")
