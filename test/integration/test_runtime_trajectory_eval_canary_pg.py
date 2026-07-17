from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from psycopg.types.json import Jsonb
from src.domain.entities.phase2_foundations import CanaryPolicy
from src.domain.interfaces.ports import ObservabilityEnvelope
from src.infrastructure.evaluation.runtime_eval import (
    PostgresGoldenEvalRunner,
    assert_server_generated_promotion,
)
from src.infrastructure.observability.runtime_trace import PostgresTrajectoryStore
from src.infrastructure.runtime.canary import (
    PostgresRuntimeCanaryAllocator,
    PostgresRuntimeCanaryMonitor,
    RuntimeVariant,
)

from test.builders import make_identity, make_policy
from test.conftest import DB_TENANT_A, DB_TENANT_B


def _variant(ref: str, *, graph: str = "g1") -> RuntimeVariant:
    return RuntimeVariant(
        ref,
        graph,
        "sha256:" + ("1" * 64),
        "p1",
        "a1",
        "claude",
        "tr1",
        "mp1",
        "pv1",
        "sha1",
        "rs1",
    )


def _envelope(identity, policy, seq: int, name: str, *, payload_ref: str | None = None):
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
        payload_ref_acl="tenant:read" if payload_ref else None,
        cost_ref="model-cost:1" if name == "model.turn" else None,
        eval_ref=None,
    )


@pytest.mark.integration
def test_active_append_assigns_sequence_and_deduplicates_logical_span(
    seed_tenants, run_store, scope_a, app_conn_factory
):
    run_id = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        trace_id=f"trace:{run_id}",
        event_id=f"event:{run_id}",
        idempotency_key=f"run:{run_id}",
    )
    policy = make_policy(
        tenant_id=DB_TENANT_A,
        redaction_policy_ref="redact-contact-v1",
        trace_policy_ref="trace-redacted-v1",
    )
    run_store.create(identity, policy, scope_a, capability="mon03")
    trajectory = PostgresTrajectoryStore(app_conn_factory)
    trajectory.register_baseline(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        baseline_ref="trace-baseline:active-test",
        revision=1,
        required_events_by_path={"no_action": ("agent.run", "trace.persist")},
    )

    template = _envelope(identity, policy, 9, "agent.run")
    created, stored = trajectory.append_next(
        template,
        identity,
        policy,
        baseline_ref="trace-baseline:active-test",
    )
    retry, replayed = trajectory.append_next(
        replace(template, started_at="2026-07-13T01:00:00+00:00"),
        identity,
        policy,
        baseline_ref="trace-baseline:active-test",
    )
    second, second_event = trajectory.append_next(
        replace(template, span_id="terminal", event_name="trace.persist"),
        identity,
        policy,
        baseline_ref="trace-baseline:active-test",
    )

    assert created.created and not retry.created and second.created
    assert stored.event_seq == replayed.event_seq == 1
    assert stored.started_at == replayed.started_at
    assert second_event.event_seq == 2
    assert trajectory.baseline_ref_for_run(
        tenant_id=DB_TENANT_A, run_id=run_id
    ) == "trace-baseline:active-test"


@pytest.mark.integration
@pytest.mark.security
def test_runtime_trajectory_canary_and_server_eval_are_durable_and_tenant_scoped(
    seed_tenants, run_store, scope_a, app_conn_factory, pg_admin, make_approval
):
    run_id = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        trace_id=f"trace:{run_id}",
        event_id=f"event:{run_id}",
        idempotency_key=f"run:{run_id}",
        store_id=seed_tenants["store_a"],
    )
    policy = make_policy(
        tenant_id=DB_TENANT_A,
        redaction_policy_ref="redact-contact-v1",
        trace_policy_ref="trace-redacted-v1",
    )
    observation_started_at = datetime.now(UTC) - timedelta(hours=1)
    observation_ended_at = datetime.now(UTC) + timedelta(hours=1)
    run_store.create(identity, policy, scope_a, capability="mon03")

    trajectory = PostgresTrajectoryStore(app_conn_factory)
    input_ref = "sha256:" + "a" * 64
    output_ref = "sha256:" + "b" * 64
    events = (
        ("agent.step", input_ref),
        ("privacy.policy_decision", None),
        ("redaction.apply", None),
        ("model.turn", output_ref),
        ("output.sanitize", output_ref),
        ("eval.sample_decision", None),
        ("trace.persist", output_ref),
    )
    trajectory.register_baseline(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        baseline_ref="model-version:known-good-v1",
        revision=1,
        required_events_by_path={
            "sync_success": tuple(name for name, _ in events),
        },
    )
    for seq, (name, payload_ref) in enumerate(events, 1):
        result = trajectory.append(
            _envelope(identity, policy, seq, name, payload_ref=payload_ref),
            identity,
            policy,
            baseline_ref="model-version:known-good-v1",
        )
        assert result.created
    assert not trajectory.append(
        _envelope(identity, policy, 7, "trace.persist", payload_ref=output_ref),
        identity,
        policy,
        baseline_ref="model-version:known-good-v1",
    ).created
    with pytest.raises(ValueError, match="immutable stored event"):
        trajectory.append(
            replace(
                _envelope(
                    identity,
                    policy,
                    7,
                    "trace.persist",
                    payload_ref=output_ref,
                ),
                eval_ref="eval:changed-retry",
            ),
            identity,
            policy,
            baseline_ref="model-version:known-good-v1",
        )
    assert trajectory.list_run(tenant_id=DB_TENANT_B, run_id=run_id) == ()
    coverage = trajectory.coverage_for_run(
        tenant_id=DB_TENANT_A, run_id=run_id, terminal_path="sync_success"
    )
    assert coverage.complete and coverage.observed == coverage.required == len(events)

    reversed_run_id = str(uuid4())
    reversed_identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=reversed_run_id,
        trace_id=f"trace:{reversed_run_id}",
        event_id=f"event:{reversed_run_id}",
        idempotency_key=f"run:{reversed_run_id}",
        store_id=seed_tenants["store_a"],
    )
    run_store.create(reversed_identity, policy, scope_a, capability="mon03")
    trajectory.register_baseline(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        baseline_ref="model-version:order-check-v1",
        revision=1,
        required_events_by_path={
            "sync_failure": ("agent.run", "guardrail.block", "trace.persist"),
        },
    )
    for seq, event_name in enumerate(
        ("guardrail.block", "agent.run", "trace.persist"), 1
    ):
        trajectory.append(
            _envelope(reversed_identity, policy, seq, event_name),
            reversed_identity,
            policy,
            baseline_ref="model-version:order-check-v1",
        )
    reversed_coverage = trajectory.coverage_for_run(
        tenant_id=DB_TENANT_A,
        run_id=reversed_run_id,
        terminal_path="sync_failure",
    )
    assert not reversed_coverage.complete
    assert reversed_coverage.missing == ("guardrail.block",)

    allocator = PostgresRuntimeCanaryAllocator(app_conn_factory)
    assignment = allocator.freeze(
        identity,
        capability="mon03",
        baseline=_variant("known-good:v1", graph="g0"),
        candidate=_variant("candidate:v2"),
        rollout_percent=100,
        salt_version="canary-salt:v1",
    )
    assert assignment.assignment == "candidate"
    incomplete_assignment = allocator.freeze(
        reversed_identity,
        capability="mon03",
        baseline=_variant("known-good:v1", graph="g0"),
        candidate=_variant("candidate:v2"),
        rollout_percent=100,
        salt_version="canary-salt:v1",
    )
    assert incomplete_assignment.assignment == "candidate"
    frozen = allocator.freeze(
        identity,
        capability="mon03",
        baseline=_variant("known-good:v3", graph="g3"),
        candidate=None,
        rollout_percent=0,
        salt_version="canary-salt:v2",
    )
    assert frozen == assignment
    pg_admin.execute(
        "INSERT INTO model_versions("
        "id,tenant_id,capability,version,model_name,status,traffic_percent,version_bundle) "
        "VALUES (%s,%s,'mon03','candidate:v2','claude','candidate',0,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            Jsonb(
                {
                    key: value
                    for key, value in asdict(_variant("candidate:v2")).items()
                    if key != "variant_ref" and key != "model_name"
                }
            ),
        ),
    )
    pg_admin.execute(
        "UPDATE graph_runs SET status='completed' WHERE tenant_id=%s "
        "AND run_id = ANY(%s)",
        (DB_TENANT_A, [run_id, reversed_run_id]),
    )
    approval_id = make_approval(
        DB_TENANT_A, idem=f"eval-approval:{run_id}", run_id=run_id
    )
    pg_admin.execute(
        "UPDATE approval_requests SET status='approved',decided_at=now(),decided_by=%s "
        "WHERE id=%s",
        (str(uuid4()), approval_id),
    )
    pg_admin.execute(
        "INSERT INTO approval_requests(id,tenant_id,run_id,tool_call_id,requester_actor_id,"
        "required_role,action_risk_tier,target_kind,target_id,action_hash,preview_hash,"
        "idempotency_key,status,created_at,decided_at,decided_by) VALUES "
        "(%s,%s,%s,%s,%s,'tenant','R3','okf',%s,'outside-hash','outside-preview',%s,"
        "'approved',%s,%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            run_id,
            str(uuid4()),
            str(uuid4()),
            f"outside-target:{run_id}",
            f"outside-approval:{run_id}",
            observation_started_at - timedelta(minutes=5),
            observation_started_at - timedelta(minutes=4),
            str(uuid4()),
        ),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,'eval-owner',%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, seed_tenants["store_a"]),
    )
    claims = json.dumps(
        {
            "sub": "eval-owner",
            "app_metadata": {"tenant_id": DB_TENANT_A, "role": "owner"},
        }
    )
    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        conn.execute("SELECT set_config('request.jwt.claims',%s,true)", (claims,))
        conn.execute(
            "INSERT INTO runtime_feedback_events("
            "id,tenant_id,store_id,source_run_id,trace_id,capability,candidate_version,"
            "kind,feedback_source,feedback_key,evidence_ref,actor_id,actor_role,event_digest,"
            "idempotency_key,occurred_at) VALUES "
            "(%s,%s,%s,%s,%s,'mon03','candidate:v2','corrected','explicit',"
            "'citation_failure','feedback:eval-correction','eval-owner','owner',%s,%s,now())",
            (
                str(uuid4()),
                DB_TENANT_A,
                seed_tenants["store_a"],
                run_id,
                identity.trace_id,
                "c" * 64,
                f"feedback:{run_id}:correction",
            ),
        )
        conn.execute(
            "INSERT INTO runtime_feedback_events("
            "id,tenant_id,store_id,source_run_id,trace_id,capability,candidate_version,"
            "kind,feedback_source,feedback_key,evidence_ref,actor_id,actor_role,event_digest,"
            "idempotency_key,occurred_at) VALUES "
            "(%s,%s,%s,%s,%s,'mon03','candidate:v2','accepted','indirect',"
            "'accepted','feedback:outside-cohort','eval-owner','owner',%s,%s,now())",
            (
                str(uuid4()),
                DB_TENANT_A,
                seed_tenants["store_a"],
                reversed_run_id,
                reversed_identity.trace_id,
                "d" * 64,
                f"feedback:{reversed_run_id}:outside-cohort",
            ),
        )
    with pg_admin.transaction():
        pg_admin.execute("SET LOCAL session_replication_role = replica")
        pg_admin.execute(
            "INSERT INTO runtime_feedback_events("
            "id,tenant_id,store_id,source_run_id,trace_id,capability,candidate_version,"
            "kind,feedback_source,feedback_key,evidence_ref,actor_id,actor_role,event_digest,"
            "idempotency_key,occurred_at,created_at) VALUES "
            "(%s,%s,%s,%s,%s,'mon03','candidate:v2','rejected','explicit','silent_wrong',"
            "'feedback:outside-window','eval-owner','owner',%s,%s,%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                seed_tenants["store_a"],
                run_id,
                identity.trace_id,
                "e" * 64,
                f"feedback:{run_id}:outside-window",
                observation_started_at - timedelta(minutes=3),
                observation_started_at - timedelta(minutes=3),
            ),
        )

    dataset_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO eval_datasets("
        "id,tenant_id,capability,version,sha256,as_of,redacted) "
        "VALUES (%s,%s,'mon03','golden:v1',%s,now(),true)",
        (dataset_id, DB_TENANT_A, "a" * 64),
    )
    pg_admin.execute(
        "INSERT INTO model_versions("
        "id,tenant_id,capability,version,model_name,status,traffic_percent,version_bundle) "
        "VALUES (%s,%s,'mon03','known-good:v1','claude','known_good',0,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            Jsonb(
                {
                    key: value
                    for key, value in asdict(_variant("known-good:v1", graph="g0")).items()
                    if key != "variant_ref" and key != "model_name"
                }
            ),
        ),
    )

    runner = PostgresGoldenEvalRunner(app_conn_factory, trajectory)
    registered = runner.register_cases(
        tenant_id=DB_TENANT_A,
        dataset_id=dataset_id,
        cases=(
            (
                "case-1",
                seed_tenants["store_a"],
                input_ref,
                output_ref,
                tuple(name for name, _ in events),
            ),
        ),
    )
    population = (
        {
            "case_id": registered[0].case_id,
            "case_key": registered[0].case_key,
            "input_ref": registered[0].input_ref,
            "expected_output_ref": registered[0].expected_output_ref,
            "required_events": list(registered[0].required_events),
            "store_id": registered[0].store_id,
            "input_ref_acl": registered[0].input_ref_acl,
        },
    )
    population_digest = hashlib.sha256(
        json.dumps(
            population,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
    ).hexdigest()
    pg_admin.execute(
        "INSERT INTO eval_experiment_specs("
        "id,tenant_id,capability,experiment_ref,spec_digest,dataset_id,dataset_sha256,"
        "evaluator_version,baseline_version,candidate_version,eligible_population_ref,"
        "eligible_population_digest,observation_started_at,observation_ended_at,"
        "min_sample_size,primary_metric,minimum_effect,max_safety_violations,"
        "max_cost_per_run_krw,max_p95_latency_ms,rollback_criterion,decision_owner,"
        "architecture_reviewer,frozen_at) VALUES "
        "(%s,%s,'mon03',%s,%s,%s,%s,'trajectory-grader:v1','known-good:v1',"
        "'candidate:v2',%s,%s,%s,%s,50,'trajectory_success_rate',0,0,10000,30000,"
        "'rollback:on-regression','eval-owner','eval-reviewer',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            f"eval-experiment:{'e' * 64}",
            "e" * 64,
            dataset_id,
            "a" * 64,
            f"eligible-population:{population_digest}",
            population_digest,
            observation_started_at,
            observation_ended_at,
            observation_started_at,
        ),
    )
    eval_result = runner.run(
        tenant_id=DB_TENANT_A,
        dataset_id=dataset_id,
        candidate_version="candidate:v2",
        grader_version="trajectory-grader:v1",
        execute_case=lambda _case: run_id,
    )
    assert (eval_result.passed, eval_result.total, eval_result.trajectory_complete) == (1, 1, True)
    assert eval_result.verdict == "no_go"  # one case cannot satisfy the Wilson promotion floor
    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        with conn.cursor() as cur:
            assert_server_generated_promotion(
                cur, tenant_id=DB_TENANT_A, eval_run_id=eval_result.eval_run_id
            )
            cur.execute(
                "SELECT server_generated,trajectory_complete,evidence_ref FROM eval_runs "
                "WHERE tenant_id=%s AND id=%s",
                (DB_TENANT_A, eval_result.eval_run_id),
            )
            assert cur.fetchone() == (True, True, eval_result.evidence_ref)
            cur.execute(
                "SELECT promotion_metrics FROM eval_runs WHERE tenant_id=%s AND id=%s",
                (DB_TENANT_A, eval_result.eval_run_id),
            )
            metrics = cur.fetchone()[0]
            assert metrics["approval_successes"] == metrics["approval_total"] == 1
            assert metrics["unchanged_successes"] == 0
            assert metrics["unchanged_total"] == 1
            assert metrics["user_correction_count"] == 1
            assert metrics["citation_failure_count"] == 1
            assert metrics["silent_wrong_count"] == 0

    pg_admin.execute(
        "UPDATE model_versions SET status='canary',traffic_percent=100 "
        "WHERE tenant_id=%s AND capability='mon03' AND version='candidate:v2'",
        (DB_TENANT_A,),
    )
    planned = allocator.plan_from_registry(
        tenant_id=DB_TENANT_A,
        run_id=str(uuid4()),
        capability="mon03",
        salt_version="promotion:candidate-v2",
    )
    assert planned.assignment == "candidate"
    assert planned.selected.variant_ref == "candidate:v2"
    assert planned.selected.model_name == "claude"

    now = datetime.now(UTC)
    monitor = PostgresRuntimeCanaryMonitor(app_conn_factory)
    monitor_policy = CanaryPolicy(1, 0.9, 0.05, 5000, 25)
    pg_admin.execute(
        "UPDATE model_versions SET traffic_percent=25 "
        "WHERE tenant_id=%s AND capability='mon03' AND version='candidate:v2'",
        (DB_TENANT_A,),
    )
    wrong_stage = monitor.collect(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        candidate_version="candidate:v2",
        window_started_at=now - timedelta(hours=1),
        window_ended_at=now + timedelta(hours=1),
        policy=monitor_policy,
    )
    assert wrong_stage.metrics.samples == 0
    pg_admin.execute(
        "UPDATE model_versions SET traffic_percent=100 "
        "WHERE tenant_id=%s AND capability='mon03' AND version='candidate:v2'",
        (DB_TENANT_A,),
    )
    server_canary_evidence = monitor.collect(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        candidate_version="candidate:v2",
        window_started_at=now - timedelta(hours=1),
        window_ended_at=now + timedelta(hours=1),
        policy=monitor_policy,
    )
    assert server_canary_evidence.metrics.samples == 2
    assert server_canary_evidence.metrics.successes == 1
    assert server_canary_evidence.metrics.errors == 1
    assert server_canary_evidence.metrics.average_cost_krw == 0
    assert server_canary_evidence == monitor.collect(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        candidate_version="candidate:v2",
        window_started_at=now - timedelta(hours=1),
        window_ended_at=now + timedelta(hours=1),
        policy=monitor_policy,
    )

    pg_admin.execute(
        "UPDATE model_versions SET model_name='__version_unavailable__' "
        "WHERE tenant_id=%s AND capability='mon03' AND version='candidate:v2'",
        (DB_TENANT_A,),
    )
    failed_candidate_route = allocator.plan_from_registry(
        tenant_id=DB_TENANT_A,
        run_id=str(uuid4()),
        capability="mon03",
        salt_version="promotion:candidate-v2",
    )
    assert failed_candidate_route.assignment == "baseline"
    assert failed_candidate_route.rollout_percent == 0
    assert failed_candidate_route.selected.variant_ref == "known-good:v1"

    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        with pytest.raises(InsufficientPrivilege):
            conn.execute(
                "UPDATE agent_trajectory_events SET event_name='agent.step' "
                "WHERE tenant_id=%s AND run_id=%s",
                (DB_TENANT_A, run_id),
            )
