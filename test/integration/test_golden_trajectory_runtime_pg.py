"""Production golden evaluation runtime on PostgreSQL (PLAN71 P71-C05).

`PostgresCandidateTrajectoryResolver` had no caller or test. These tests pin its selection
rules against real rows, then run the whole queue → tick → server-generated eval evidence path
with the opt-in flag and no model gateway.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.infrastructure.evaluation.golden_jobs import (
    GoldenCaseExecution,
    PostgresCandidateTrajectoryResolver,
    PostgresGoldenEvalJobStore,
)
from src.infrastructure.evaluation.runtime_eval import (
    GoldenTrajectoryCase,
    PostgresGoldenEvalRunner,
)
from src.infrastructure.evaluation.trajectory_runtime import (
    build_trajectory_golden_eval_runtime_factory,
)
from src.infrastructure.observability.runtime_trace import PostgresTrajectoryStore
from src.infrastructure.runtime.canary import PostgresRuntimeCanaryAllocator, RuntimeVariant

from test.builders import make_identity, make_policy
from test.conftest import DB_STORE_A, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

GRADER = "trajectory-grader:v1"
INPUT_REF = "sha256:" + "a" * 64
OUTPUT_REF = "sha256:" + "b" * 64
ACL = f"store:{DB_STORE_A}:read"  # the ACL register_cases freezes for the case store
BASELINE = "model-version:known-good-v1"
EVENTS = (
    ("agent.step", INPUT_REF),
    ("privacy.policy_decision", None),
    ("redaction.apply", None),
    ("model.turn", OUTPUT_REF),
    ("output.sanitize", OUTPUT_REF),
    ("eval.sample_decision", None),
    ("trace.persist", OUTPUT_REF),
)


def _variant(ref: str, *, graph: str = "g1") -> RuntimeVariant:
    return RuntimeVariant(
        ref, graph, "sha256:" + ("1" * 64), "p1", "a1", "claude", "tr1", "mp1", "pv1", "sha1", "rs1"
    )


def _envelope(identity, policy, seq, name, payload_ref):
    return ObservabilityEnvelope(
        trace_id=identity.trace_id,
        span_id=f"span-{seq}",
        parent_span_id=f"span-{seq - 1}" if seq > 1 else None,
        traceparent=None,
        run_id=identity.run_id,
        session_id=identity.session_id,
        tenant_id=identity.tenant_id,
        store_id=identity.store_id,
        actor_id=identity.actor_id,
        actor_role=identity.actor_role,
        capability="mon03",
        event_seq=seq,
        event_name=name,
        span_kind="agent.step",
        started_at=f"2026-07-13T00:00:{seq:02d}+00:00",
        ended_at=None,
        service_name="store-os",
        service_version="1",
        deployment_env="test",
        graph_version=identity.graph_version,
        prompt_version=identity.prompt_version,
        agent_version=identity.agent_version,
        model_name=identity.model_name,
        tool_registry_version=identity.tool_registry_version,
        model_policy_version=identity.model_policy_version,
        policy_snapshot_hash=policy.snapshot_hash,
        data_class="internal",
        redaction_profile="default",
        redaction_policy_ref=policy.redaction_policy_ref,
        trace_policy_ref=policy.trace_policy_ref,
        retention_class="trace_standard",
        payload_ref=payload_ref,
        payload_ref_acl=ACL if payload_ref else None,
        cost_ref="model-cost:1" if name == "model.turn" else None,
        eval_ref=None,
    )


@pytest.fixture
def world(seed_tenants, run_store, scope_a, app_conn_factory, pg_admin):
    trajectory = PostgresTrajectoryStore(app_conn_factory)
    trajectory.register_baseline(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        baseline_ref=BASELINE,
        revision=1,
        required_events_by_path={"sync_success": tuple(n for n, _ in EVENTS)},
    )
    allocator = PostgresRuntimeCanaryAllocator(app_conn_factory)
    for version, status, bundle_variant in (
        ("known-good:v1", "known_good", _variant("known-good:v1", graph="g0")),
        ("candidate:v2", "candidate", _variant("candidate:v2")),
    ):
        pg_admin.execute(
            "INSERT INTO model_versions("
            "id,tenant_id,capability,version,model_name,status,traffic_percent,version_bundle) "
            "VALUES (%s,%s,'mon03',%s,'claude',%s,0,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                version,
                status,
                Jsonb(
                    {
                        k: v
                        for k, v in asdict(bundle_variant).items()
                        if k not in {"variant_ref", "model_name"}
                    }
                ),
            ),
        )

    def candidate_run(
        *,
        variant: str = "candidate:v2",
        mode: str = "shadow",
        terminal: bool = True,
        tenant: str = DB_TENANT_A,
    ) -> str:
        run_id = str(uuid4())
        identity = make_identity(
            tenant_id=tenant,
            run_id=run_id,
            trace_id=f"trace:{run_id}",
            event_id=f"event:{run_id}",
            idempotency_key=f"run:{run_id}",
            store_id=seed_tenants["store_a"],
        )
        policy = make_policy(
            tenant_id=tenant,
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref="trace-redacted-v1",
        )
        run_store.create(identity, policy, scope_a, capability="mon03")
        for seq, (name, ref) in enumerate(EVENTS, 1):
            if name == "trace.persist" and not terminal:
                continue
            trajectory.append(
                _envelope(identity, policy, seq, name, ref), identity, policy, baseline_ref=BASELINE
            )
        allocator.freeze(
            identity,
            capability="mon03",
            baseline=_variant("known-good:v1", graph="g0"),
            candidate=_variant(variant),
            rollout_percent=100,
            salt_version="canary-salt:v1",
        )
        # execution_mode is immutable after insert and run_store.create inserts 'live'. A fixture
        # may bypass that trigger the way test_runtime_trajectory_eval_canary_pg.py does.
        with pg_admin.transaction():
            pg_admin.execute("SET LOCAL session_replication_role = replica")
            pg_admin.execute(
                "UPDATE graph_runs SET status='completed',execution_mode=%s "
                "WHERE tenant_id=%s AND run_id=%s",
                (mode, tenant, run_id),
            )
        return run_id

    return {"trajectory": trajectory, "candidate_run": candidate_run}


def _request(tenant=DB_TENANT_A, candidate_version="candidate:v2", acl=ACL):
    return GoldenCaseExecution(
        job_id=str(uuid4()),
        tenant_id=tenant,
        dataset_id=str(uuid4()),
        capability="mon03",
        candidate_version=candidate_version,
        evaluator_version=GRADER,
        case=GoldenTrajectoryCase(
            case_id=str(uuid4()),
            case_key="case-1",
            store_id=str(uuid4()),
            input_ref_acl=acl,
            input_ref=INPUT_REF,
            expected_output_ref=OUTPUT_REF,
            required_events=tuple(n for n, _ in EVENTS),
            capability="mon03",
        ),
        idempotency_key="golden-eval:job:case",
        worker_id="tick:golden:1",
        deadline_at=datetime.now(UTC) + timedelta(minutes=5),
    )


def test_resolver_returns_the_one_finished_candidate_shadow_run(world, app_conn_factory):
    run_id = world["candidate_run"]()
    resolve = PostgresCandidateTrajectoryResolver(app_conn_factory)
    assert resolve(_request()) == run_id


@pytest.mark.parametrize(
    "case",
    [
        {"variant": "candidate:v9"},
        {"mode": "live"},
        {"terminal": False},
    ],
    ids=["other-candidate-variant", "live-run-not-shadow", "no-terminal-trace"],
)
def test_resolver_ignores_runs_that_are_not_finished_candidate_shadow_trajectories(
    world, app_conn_factory, case
):
    world["candidate_run"](**case)
    with pytest.raises(LookupError):
        PostgresCandidateTrajectoryResolver(app_conn_factory)(_request())


def test_resolver_is_scoped_by_tenant_variant_and_acl(world, app_conn_factory):
    world["candidate_run"]()
    resolve = PostgresCandidateTrajectoryResolver(app_conn_factory)
    with pytest.raises(LookupError):
        resolve(_request(tenant=DB_TENANT_B))
    with pytest.raises(LookupError):
        resolve(_request(candidate_version="known-good:v1"))
    with pytest.raises(LookupError):
        resolve(_request(acl="tenant:other"))


def test_resolver_refuses_to_guess_between_two_matching_trajectories(world, app_conn_factory):
    world["candidate_run"]()
    world["candidate_run"]()
    with pytest.raises(ValueError, match="multiple"):
        PostgresCandidateTrajectoryResolver(app_conn_factory)(_request())


def _register_dataset_and_case(app_conn_factory, pg_admin, seed_tenants):
    dataset_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO eval_datasets(id,tenant_id,capability,version,sha256,as_of,redacted) "
        "VALUES (%s,%s,'mon03','golden:v1',%s,now(),true)",
        (dataset_id, DB_TENANT_A, "a" * 64),
    )
    PostgresGoldenEvalRunner(
        app_conn_factory, PostgresTrajectoryStore(app_conn_factory)
    ).register_cases(
        tenant_id=DB_TENANT_A,
        dataset_id=dataset_id,
        cases=(
            ("case-1", seed_tenants["store_a"], INPUT_REF, OUTPUT_REF, tuple(n for n, _ in EVENTS)),
        ),
    )
    return dataset_id


def _enqueue(app_conn_factory, scope_a, dataset_id):
    store = PostgresGoldenEvalJobStore(app_conn_factory, evaluator_version=GRADER)
    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            return store.enqueue_from_cursor(
                cur,
                tenant_id=DB_TENANT_A,
                dataset_id=dataset_id,
                capability="mon03",
                candidate_version="candidate:v2",
                idempotency_key="golden:c05",
                requested_by="owner-a",
            )


def test_factory_runtime_turns_a_queued_job_into_server_generated_eval_evidence(
    world, app_conn_factory, pg_admin, seed_tenants, scope_a
):
    run_id = world["candidate_run"]()
    dataset_id = _register_dataset_and_case(app_conn_factory, pg_admin, seed_tenants)
    job = _enqueue(app_conn_factory, scope_a, dataset_id)
    factory = build_trajectory_golden_eval_runtime_factory(
        conn_factory=app_conn_factory,
        trajectory_store=world["trajectory"],
        evaluator_version=GRADER,
        max_cases=5,
    )
    runtime = factory(DB_TENANT_A)
    outcome = runtime.run_next(worker_id="tick:golden:1")
    assert outcome is not None and outcome.status == "completed", outcome
    assert (outcome.eval_run.passed, outcome.eval_run.total) == (1, 1)
    assert runtime.run_next(worker_id="tick:golden:1") is None
    runtime.close()
    row = pg_admin.execute(
        "SELECT r.server_generated,r.trajectory_complete,r.evaluator_version,"
        "cr.source_run_id::text AS source_run_id FROM eval_runs AS r "
        "JOIN eval_case_results AS cr ON cr.tenant_id=r.tenant_id AND cr.eval_run_id=r.id "
        "WHERE r.tenant_id=%s AND r.id=%s",
        (DB_TENANT_A, outcome.eval_run.eval_run_id),
    ).fetchone()
    assert row == {
        "server_generated": True,
        "trajectory_complete": True,
        "evaluator_version": GRADER,
        "source_run_id": run_id,
    }
    stored = pg_admin.execute(
        "SELECT status,eval_run_id::text AS eval_run_id FROM golden_eval_jobs WHERE job_id=%s",
        (job["job_id"],),
    ).fetchone()
    assert stored == {"status": "completed", "eval_run_id": outcome.eval_run.eval_run_id}


def test_job_without_a_finished_candidate_trajectory_is_retried_with_a_bounded_code(
    world, app_conn_factory, pg_admin, seed_tenants, scope_a
):
    dataset_id = _register_dataset_and_case(app_conn_factory, pg_admin, seed_tenants)
    _enqueue(app_conn_factory, scope_a, dataset_id)
    factory = build_trajectory_golden_eval_runtime_factory(
        conn_factory=app_conn_factory,
        trajectory_store=world["trajectory"],
        evaluator_version=GRADER,
        max_cases=5,
    )
    outcome = factory(DB_TENANT_A).run_next(worker_id="tick:golden:1")
    assert outcome is not None
    assert (outcome.status, outcome.error_code) == ("retrying", "LookupError")
    assert pg_admin.execute("SELECT count(*) AS n FROM eval_runs").fetchone()["n"] == 0


def test_tick_in_the_production_shape_drains_the_golden_job_when_the_flag_is_on(
    world, app_conn_factory, admin_conn_factory, pg_admin, seed_tenants, scope_a, monkeypatch
):
    from src.infrastructure.composition import build_tick_runtime

    monkeypatch.setenv("GOLDEN_EVAL_RUNTIME_ENABLED", "true")
    world["candidate_run"]()
    dataset_id = _register_dataset_and_case(app_conn_factory, pg_admin, seed_tenants)
    _enqueue(app_conn_factory, scope_a, dataset_id)
    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),  # type: ignore[arg-type]
        worker_id="tick-golden-c05",
    )
    assert runner is not None
    report = runner()
    assert report["golden_eval_configured"] is True
    assert report["golden_eval_skipped_reason"] is None
    assert [o["status"] for o in report["golden_eval_outcomes"]] == ["completed"]
    assert report["golden_eval_errors"] == []
    assert [e for e in report["errors"] if str(e).startswith("golden:")] == []
