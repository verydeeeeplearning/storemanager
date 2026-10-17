"""P71-C04: production dossier worker, durable lifecycle and settled model trace."""

from __future__ import annotations

import uuid
from hashlib import sha256
from types import SimpleNamespace

import pytest
from src.domain.interfaces.ports import ModelToolCall
from src.domain.services.observability import prepare_trace_export
from src.infrastructure.agents.deep_agent_jobs import PostgresDeepAgentJobStore
from src.infrastructure.composition import config, parts, runtime
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.observability import runtime_trace
from src.infrastructure.observability.dossier_trace import PostgresDossierTraceProjection
from src.infrastructure.observability.langsmith_sink import (
    PostgresTraceRootClock,
    build_langsmith_span_sink,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_model_usage
from test.integration.test_dossier_runner_pg import _produce, _seed_budgeted_parent
from test.integration.test_dossier_transition_currency_pg import _open_case, _withdraw_consent
from test.integration.test_dossier_transition_currency_pg import env as env  # noqa: F401
from test.support.trace_sink_kit import FakeTransport, settings

pytestmark = [pytest.mark.integration, pytest.mark.security]


class RecordingSink:
    def __init__(self, delegate=None):
        self.spans = []
        self.flushes = 0
        self.closed = False
        self.delegate = delegate

    def export(self, envelope, payload=None, *, usage=None, **kwargs):
        self.spans.append((envelope, usage, kwargs.get("termination_reason")))
        public = prepare_trace_export(envelope, payload, usage=usage)
        assert "actor_id" not in str(public) and "PRIVATE" not in str(public)
        return (
            self.delegate.export(envelope, payload, usage=usage, **kwargs)
            if self.delegate
            else True
        )

    def force_flush(self, timeout_millis=5000):
        assert timeout_millis == 5000
        self.flushes += 1
        return self.delegate.force_flush(timeout_millis) if self.delegate else True

    def shutdown(self):
        self.closed = True
        if self.delegate:
            self.delegate.shutdown()


@pytest.mark.parametrize(
    "path",
    [
        "success",
        "reclaimed",
        "cancelled",
        "provider_failure",
        "opt_out",
        "late_cancel",
        "parent_completed",
        "purpose_withdrawn",
    ],
)
@pytest.mark.parametrize("sink_kind", ["recording", "langsmith"])
def test_worker_trace_reuses_parent_authority_and_charges_each_model_request_once(
    env, run_store, scope_a, app_conn_factory, pg_admin, monkeypatch, path, sink_kind
):
    parent = _seed_budgeted_parent(
        run_store,
        scope_a,
        pg_admin,
        env.identity.store_id,
        trace_policy_ref="metrics-only-v1",
        redaction_policy_ref="redact-business-v1",
        trace_retention_policy={"external_export": "disabled"} if path == "opt_out" else {},
    )
    from src.infrastructure.agents.dossier_link_seam import PostgresDossierJobLink

    case_id = _open_case(env, "trace-worker", fields=[])
    job_id = _produce(parent, scope_a, app_conn_factory, case_id)
    PostgresDossierJobLink(app_conn_factory, scope_a, env.clock)(case_id, job_id)
    store = PostgresDeepAgentJobStore(app_conn_factory)
    if path == "reclaimed":
        store.claim_next(worker_id="old-worker", scope=scope_a)
        pg_admin.execute(
            "UPDATE deep_agent_jobs SET lease_expires_at=now()-interval '1 second' WHERE job_id=%s",
            (job_id,),
        )
    if path == "cancelled":
        store.cancel(job_id=job_id, scope=scope_a)
    if path == "purpose_withdrawn":
        _withdraw_consent(env, case_id)
    if path == "parent_completed":
        state = run_store.load(parent.identity.run_id, scope_a)
        for status in ("context_loading", "planning", "running", "completed"):
            state = run_store.compare_and_set(state, status, scope_a)
    before = run_store.load(parent.identity.run_id, scope_a)
    calls = []

    def provider(payload):
        calls.append(payload)
        if path == "provider_failure":
            raise ValueError("PRIVATE provider exception")
        if path == "late_cancel":
            store.cancel(job_id=job_id, scope=scope_a)
        return (
            "",
            make_model_usage(
                input_tokens=10, output_tokens=20, model_name=parent.identity.model_name
            ),
            (
                ModelToolCall(
                    "MON03DossierDraft",
                    {
                        "field_evidence_map": [
                            {"field": "annual_revenue_krw", "evidence_ref": "safe-fact:a"}
                        ],
                        "citations": ["https://x/1"],
                        "unresolved_conflicts": [],
                    },
                    "draft-call",
                ),
            ),
        )

    gateway = StaticModelGateway(
        provider=provider,
        provider_name=parent.policy.provider_allowlist[0],
        model_name=parent.identity.model_name,
        budget_ledger=PostgresModelBudgetLedger(app_conn_factory),
    )
    monkeypatch.setattr(config, "_list_tenant_ids", lambda _factory: [scope_a.tenant_id])
    monkeypatch.setattr(parts, "build_runtime_artifact_resolver", lambda: None)
    transport = FakeTransport()
    delegate = (
        build_langsmith_span_sink(
            settings(),
            worker=True,
            transport=transport,
            root_started_at=PostgresTraceRootClock(app_conn_factory),
        )
        if sink_kind == "langsmith"
        else None
    )
    sink = RecordingSink(delegate)
    objects = {}
    worker = runtime.build_dossier_worker(
        app_factory=app_conn_factory,
        storage=SimpleNamespace(
            put=lambda key, body, **_kw: objects.__setitem__(key, body), get=objects.__getitem__
        ),
        gateway=gateway,
        worker_id="trace-worker",
        trace_exporter=sink,
        clock=env.clock,
    )
    report = worker.run_once()
    assert bool(report["errors"]) is (
        path in {"provider_failure", "late_cancel", "parent_completed", "purpose_withdrawn"}
    )
    assert report["trace_projection_errors"] == [] and report["trace_dropped_events"] == 0
    rows = pg_admin.execute(
        "SELECT event_name,span_id,parent_span_id,cost_ref,payload_ref,occurred_at "
        "FROM agent_trajectory_events WHERE run_id=%s ORDER BY event_seq",
        (parent.identity.run_id,),
    ).fetchall()
    roots = [row for row in rows if row["event_name"] == "agent.run"]
    assert len(roots) == 1 and roots[0]["parent_span_id"] is None
    assert all(row["parent_span_id"] == roots[0]["span_id"] for row in rows if row is not roots[0])
    created = pg_admin.execute(
        "SELECT created_at FROM graph_runs WHERE run_id=%s", (parent.identity.run_id,)
    ).fetchone()["created_at"]
    assert roots[0]["occurred_at"] == created
    assert all(row["event_name"] != "trace.persist" for row in rows)
    refs = {row["payload_ref"] for row in rows if row["payload_ref"]}
    lifecycle = pg_admin.execute(
        "SELECT event_ref FROM deep_agent_job_events WHERE job_id=%s AND event_name<>'heartbeat'",
        (job_id,),
    ).fetchall()
    assert {row["event_ref"] for row in lifecycle}.issubset(refs)
    costs = [row["cost_ref"] for row in rows if row["event_name"] == "model.turn"]
    settled = pg_admin.execute(
        "SELECT request_id,actual_cost_krw FROM model_budget_reservations "
        "WHERE deep_agent_job_id=%s AND status='settled'",
        (job_id,),
    ).fetchall()
    assert costs == [f"model-budget:{row['request_id']}" for row in settled]
    attempt = pg_admin.execute(
        "SELECT attempts FROM deep_agent_jobs WHERE job_id=%s", (job_id,)
    ).fetchone()["attempts"]
    expected_model_spans = {
        sha256(
            f"{parent.identity.run_id}:dossier:{job_id}:attempt:{attempt}:"
            f"model:{row['request_id']}:turn".encode()
        ).hexdigest()[:32]
        for row in settled
    }
    assert {
        row["span_id"] for row in rows if row["event_name"] == "model.turn"
    } == expected_model_spans
    if path in {"success", "reclaimed", "late_cancel"}:
        assert len(calls) == len(costs) == 1
        assert sink.spans and sum(
            u["estimated_cost_krw"] for e, u, _r in sink.spans if e.event_name == "model.turn"
        ) == sum(row["actual_cost_krw"] for row in settled)
    if path in {"cancelled", "parent_completed", "purpose_withdrawn"}:
        assert calls == [] and any(row["event_name"] == "guardrail.block" for row in rows)
    if path == "opt_out":
        assert len(calls) == len(costs) == 1 and sink.spans == []
    assert run_store.load(parent.identity.run_id, scope_a) == before
    size = len(rows)
    worker.run_once()
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM agent_trajectory_events WHERE run_id=%s",
            (parent.identity.run_id,),
        ).fetchone()["n"]
        == size
    )
    worker.shutdown()
    assert sink.flushes == 1 and sink.closed
    if delegate is not None:
        assert delegate.export_counts.failed == 0
        if path == "opt_out":
            assert transport.bodies == []
        else:
            bodies = transport.bodies
            assert len(bodies) == len(rows)
            root = next(body for body in bodies if body["name"] == "agent.run")
            assert all(
                body["trace_id"] == root["id"] and body["parent_run_id"] == root["id"]
                for body in bodies
                if body is not root
            )
            assert "actor" not in transport.raw.lower()
            assert parent.identity.actor_id not in transport.raw and "PRIVATE" not in transport.raw
            turns = [body for body in bodies if body["name"] == "model.turn"]
            assert len(turns) == len(costs)
            assert all(
                body["extra"]["metadata"]["usage_metadata"]
                == {"input_tokens": 10, "output_tokens": 20, "total_tokens": 30}
                for body in turns
            )


def test_worker_in_another_tenant_cannot_claim_or_trace_the_first_tenants_job(
    seed_tenants, run_store, scope_a, app_conn_factory, pg_admin, monkeypatch
):
    scope_b = GucTenantScope(seed_tenants["tenant_b"])
    parent = _seed_budgeted_parent(
        run_store,
        scope_a,
        pg_admin,
        seed_tenants["store_a"],
        trace_policy_ref="metrics-only-v1",
        redaction_policy_ref="redact-business-v1",
    )
    job_id = _produce(parent, scope_a, app_conn_factory, f"case-{uuid.uuid4()}")
    monkeypatch.setattr(config, "_list_tenant_ids", lambda _factory: [scope_b.tenant_id])
    monkeypatch.setattr(parts, "build_runtime_artifact_resolver", lambda: None)
    sink = RecordingSink()
    worker = runtime.build_dossier_worker(
        app_factory=app_conn_factory,
        gateway=object(),
        storage=object(),
        worker_id="tenant-b-worker",
        trace_exporter=sink,
    )
    result = worker.run_once()
    assert result["completed"] == 0 and result["errors"] == []
    assert result["trace_projection_errors"] == [] and sink.spans == []
    assert (
        pg_admin.execute(
            "SELECT status FROM deep_agent_jobs WHERE job_id=%s", (job_id,)
        ).fetchone()["status"]
        == "queued"
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM agent_trajectory_events WHERE run_id=%s",
            (parent.identity.run_id,),
        ).fetchone()["n"]
        == 0
    )
    worker.shutdown()


def test_redacted_receipt_refs_do_not_block_the_next_bounded_projection(
    seed_tenants, run_store, scope_a, app_conn_factory, pg_admin, monkeypatch
):
    parent = _seed_budgeted_parent(
        run_store,
        scope_a,
        pg_admin,
        seed_tenants["store_a"],
        trace_policy_ref="metrics-only-v1",
        redaction_policy_ref="redact-business-v1",
    )
    job_id = _produce(parent, scope_a, app_conn_factory, f"case-{uuid.uuid4()}")
    original = runtime_trace._safe_ref

    def redact_receipt(value):
        if value and value.startswith("audit:deep-agent:"):
            return "sha256:" + sha256(value.encode()).hexdigest()
        return original(value)

    monkeypatch.setattr(runtime_trace, "_safe_ref", redact_receipt)
    tracer = runtime.build_active_runtime_tracer(
        app_conn_factory, run_store=run_store, trace_exporter=RecordingSink()
    )
    projection = PostgresDossierTraceProjection(app_conn_factory, run_store, tracer)
    projection.run_once(scope_a, limit=1)
    PostgresDeepAgentJobStore(app_conn_factory).cancel(job_id=job_id, scope=scope_a)
    projection.run_once(scope_a, limit=1)
    events = pg_admin.execute(
        "SELECT event_name,payload_ref FROM agent_trajectory_events WHERE run_id=%s",
        (parent.identity.run_id,),
    ).fetchall()
    assert len(events) == 3
    assert {row["event_name"] for row in events} == {"agent.run", "agent.step", "guardrail.block"}
    assert all(row["payload_ref"].startswith("sha256:") for row in events if row["payload_ref"])
    projection.run_once(scope_a, limit=1)
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM agent_trajectory_events WHERE run_id=%s",
            (parent.identity.run_id,),
        ).fetchone()["n"]
        == 3
    )
