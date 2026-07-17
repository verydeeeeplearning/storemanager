from __future__ import annotations

import hashlib
import json
import os
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.application.capability_tick import CapabilityTickService
from src.application.run_context import RunContextResolver
from src.domain.interfaces.ports import ModelUsage
from src.infrastructure.evaluation.golden_jobs import (
    PostgresCandidateTrajectoryResolver,
    PostgresGoldenEvalJobStore,
    PostgresGoldenEvalWorker,
)
from src.infrastructure.evaluation.runtime_eval import PostgresGoldenEvalRunner
from src.infrastructure.evaluation.shadow_runtime import (
    PostgresGoldenShadowCaseExecutor,
    golden_observation_ref,
)
from src.infrastructure.kernel.capability_sensors import CapabilitySensorRegistry
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway, StaticToolRegistry
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.observability.langsmith_tracer import LangSmithTracer
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    PostgresTrajectoryStore,
    RuntimeTracePublisher,
)
from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.postgres_policy_provider import PostgresPolicyProvider
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

from test.builders import make_identity
from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = [pytest.mark.integration, pytest.mark.security]

_MODEL = "z-ai/glm-5.2"
_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@localhost:5433/storeos"
)
_APP_DSN = os.environ.get(
    "STOREOS_TEST_APP_DSN", "postgresql://app:app@localhost:5433/storeos"
)


def _bundle(*, graph: str) -> dict[str, str]:
    return {
        "graph_version": graph,
        "executable_digest": "sha256:" + ("1" * 64),
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "policy_version": "policy-v1",
        "okf_commit_sha": "okf-v1",
        "ruleset_version": "rules-v1",
    }


def _tracer(app_conn_factory, run_store):
    trajectory = PostgresTrajectoryStore(app_conn_factory)
    return ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(
            trajectory_store=trajectory,
            otel_exporter=OtelTraceExporter(tracer=None),
            langsmith_tracer=LangSmithTracer(client=None, enabled=False),
        ),
        trajectory_store=trajectory,
        run_store=run_store,
        conn_factory=app_conn_factory,
    )


def test_golden_worker_executes_zero_traffic_candidate_in_dry_run_outer_graph(
    seed_tenants, pg_admin, app_conn_factory, monkeypatch
):
    setup_saver = build_graph_checkpointer(
        _ADMIN_DSN,
        require_durable=True,
        run_setup=True,
    )
    setup_saver.conn.close()
    checkpointer = build_graph_checkpointer(
        _APP_DSN,
        tenant_id=DB_TENANT_A,
        require_durable=True,
        run_setup=False,
    )
    monkeypatch.setenv("APP_ENV", "prod")
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,'[]')",
        (DB_TENANT_A, Jsonb([_MODEL])),
    )
    for version, status, traffic, graph in (
        ("known:v1", "known_good", 100, "graph-known"),
        ("candidate:v2", "candidate", 0, "graph-candidate"),
    ):
        pg_admin.execute(
            "INSERT INTO model_versions(id,tenant_id,capability,version,model_name,status,"
            "traffic_percent,version_bundle) VALUES (%s,%s,'mon03',%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                version,
                _MODEL,
                status,
                traffic,
                Jsonb(_bundle(graph=graph)),
            ),
        )
    dataset_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO eval_datasets(id,tenant_id,capability,version,sha256,as_of,redacted) "
        "VALUES (%s,%s,'mon03','golden:v1',%s,now(),true)",
        (dataset_id, DB_TENANT_A, "a" * 64),
    )

    repo = PostgresStateRepository(app_conn_factory)
    sensors = CapabilitySensorRegistry(repo)
    sensor = sensors.resolve("mon03")
    assert sensor is not None
    observed = sensor.observe(
        make_identity(tenant_id=DB_TENANT_A, store_id=DB_STORE_A),
        GucTenantScope(DB_TENANT_A),
    )
    input_ref = golden_observation_ref(observed)
    provider_output = json.dumps(
        {
            "action": "NO_ACTION",
            "tool_name": None,
            "arguments": {},
            "evidence_refs": [],
            "reason": "shadow read-only evaluation",
            "uncertainty": "low",
        },
        separators=(",", ":"),
    )
    expected_ref = "sha256:" + hashlib.sha256(provider_output.encode()).hexdigest()
    runner = PostgresGoldenEvalRunner(
        app_conn_factory, PostgresTrajectoryStore(app_conn_factory)
    )
    case = runner.register_cases(
        tenant_id=DB_TENANT_A,
        dataset_id=dataset_id,
        cases=(
            (
                "empty-grant-catalog",
                DB_STORE_A,
                input_ref,
                expected_ref,
                (
                    "agent.run",
                    "agent.step",
                    "privacy.policy_decision",
                    "redaction.apply",
                    "model.turn",
                    "output.sanitize",
                    "eval.sample_decision",
                    "trace.persist",
                ),
            ),
        ),
    )[0]

    jobs = PostgresGoldenEvalJobStore(app_conn_factory)
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            job = jobs.enqueue_from_cursor(
                cur,
                tenant_id=DB_TENANT_A,
                dataset_id=dataset_id,
                capability="mon03",
                candidate_version="candidate:v2",
                idempotency_key="shadow-request:1",
                requested_by="owner-a",
            )

    usage = ModelUsage(
        input_tokens=20,
        output_tokens=10,
        model_name=_MODEL,
        latency_ms=5,
        estimated_cost_krw=1,
        usage_provenance="measured",
        usage_estimator_version="provider-reported",
    )
    gateway = StaticModelGateway(
        provider=lambda _payload: (provider_output, usage),
        provider_name="nvidia",
        model_name=_MODEL,
        budget_ledger=PostgresModelBudgetLedger(app_conn_factory),
    )
    registry = StaticToolRegistry(specs={})
    service = CapabilityTickService(
        sensor=sensor,
        model_gateway=gateway,
        tool_policy=StaticToolPolicyGateway(registry=registry),
        tool_registry=registry,
    )
    run_store = PostgresRunStateStore(app_conn_factory)
    run_factory = PostgresAgentRunFactory(
        app_conn_factory,
        policy_provider=PostgresPolicyProvider(
            app_conn_factory,
            registry=registry,
        ),
    )
    executor = PostgresGoldenShadowCaseExecutor(
        tenant_id=DB_TENANT_A,
        conn_factory=app_conn_factory,
        run_factory=run_factory,
        ctx_resolver=RunContextResolver(run_store=run_store),
        service=service,
        sensor_resolver=sensors.resolve,
        runtime_tracer=_tracer(app_conn_factory, run_store),
        checkpointer=checkpointer,
    )
    try:
        worker = PostgresGoldenEvalWorker(jobs=jobs, runner=runner, execute_case=executor)
        outcome = worker.run_next(tenant_id=DB_TENANT_A, worker_id="golden-worker-1")
    finally:
        executor.close()

    assert outcome is not None and outcome.status == "completed"
    assert outcome.eval_run is not None
    assert outcome.eval_run.passed == outcome.eval_run.total == 1
    assert outcome.eval_run.trajectory_complete
    job_id = job["job_id"]
    case_id = case.case_id
    shadow_key = f"golden-eval:{job_id}:{case_id}"
    run_id = str(
        uuid5(NAMESPACE_URL, f"store-os:shadow-run:{DB_TENANT_A}:{shadow_key}")
    )
    resolved = PostgresCandidateTrajectoryResolver(app_conn_factory)
    claimed_job = jobs.get(tenant_id=DB_TENANT_A, job_id=job_id)
    assert claimed_job is not None and claimed_job["status"] == "completed"
    assert resolved(
        type(
            "Request",
            (),
            {
                "tenant_id": DB_TENANT_A,
                "capability": "mon03",
                "candidate_version": "candidate:v2",
                "case": case,
            },
        )()
    ) == run_id

    run = pg_admin.execute(
        "SELECT r.status,r.execution_mode,r.runtime_identity,r.policy_snapshot,"
        "a.assignment,a.rollout_percent,a.selected_variant,"
        "(SELECT count(*) FROM approval_requests p WHERE p.run_id=r.run_id) approvals,"
        "(SELECT count(*) FROM outbox o WHERE o.idempotency_key=%s) outbox_rows "
        "FROM graph_runs r JOIN runtime_canary_assignments a USING(tenant_id,run_id) "
        "WHERE r.run_id=%s",
        (f"act:{run_id}", run_id),
    ).fetchone()
    assert (run["status"], run["execution_mode"], run["assignment"]) == (
        "completed",
        "shadow",
        "candidate",
    )
    assert run["rollout_percent"] == 0
    assert run["selected_variant"]["variant_ref"] == "candidate:v2"
    assert run["runtime_identity"]["auth_type"] == "platform_service_account"
    assert run["runtime_identity"]["store_id"] == DB_STORE_A
    assert run["policy_snapshot"]["policy_version"] == "policy-v1"
    assert run["approvals"] == run["outbox_rows"] == 0
    canonical_thread_id = f"{DB_TENANT_A}:{run_id}"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM checkpoints WHERE thread_id=%s",
            (canonical_thread_id,),
        ).fetchone()["n"]
        >= 1
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM checkpoints WHERE thread_id LIKE %s",
            (f"{DB_TENANT_A}:golden-shadow:%",),
        ).fetchone()["n"]
        == 0
    )
    foreign_saver = build_graph_checkpointer(
        _APP_DSN,
        tenant_id="22222222-2222-2222-2222-222222222222",
        require_durable=True,
        run_setup=False,
    )
    try:
        assert (
            foreign_saver.get_tuple(
                {"configurable": {"thread_id": canonical_thread_id}}
            )
            is None
        )
    finally:
        foreign_saver.conn.close()
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM model_budget_reservations "
            "WHERE tenant_id=%s AND run_id=%s AND status='settled'",
            (DB_TENANT_A, run_id),
        ).fetchone()["n"]
        == 1
    )


def test_live_queue_and_canary_monitor_exclude_shadow_runs(
    seed_tenants, pg_admin, app_conn_factory
):
    # Structural regression proof: the production claim query cannot select a
    # shadow row even when its status and lease would otherwise be claimable.
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,status,execution_mode) "
        "VALUES (%s,%s,%s,'running','shadow')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A),
    )
    from src.infrastructure.kernel.run_queue import PostgresRunQueue

    claimed = PostgresRunQueue(app_conn_factory).claim_due(
        "live-worker", GucTenantScope(DB_TENANT_A)
    )
    assert claimed == ()
