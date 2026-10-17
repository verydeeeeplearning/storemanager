# ruff: noqa: F811  # fixtures imported from test_eval_promotion_api_pg are used by name
"""Server facts, frozen experiment binding and the existing promotion gate on PostgreSQL.

Reuses the eval fixtures of test_eval_promotion_api_pg.py (tenants, attested dataset, the
50-case baseline/candidate eval pair with settled budget ledgers). Nothing here talks to
LangSmith or any network service.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import FeatureEvalObservationV1, OracleResult
from src.infrastructure.evaluation import experiment_gate
from src.infrastructure.evaluation.experiment_gate import ExperimentThresholds
from src.infrastructure.evaluation.feature_gate_bridge import (
    PostgresSourceRunResolver,
    golden_case_keys,
    load_frozen_experiment,
    read_server_source_facts,
    require_passing_feature_promotion,
    verified_run_from_facts,
)
from src.infrastructure.evaluation.feature_gate_mapping import source_fact_violation
from src.infrastructure.evaluation.feature_promotion import (
    ArmEvidenceV1,
    FeatureEvalRunContractV1,
    judge_feature_promotion,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_eval_promotion_api_pg import (  # noqa: F401 - fixtures
    _REVIEWER_A,
    _auth,
    _create_dataset,
    _model_payload,
    _seed,
    _seed_experiment_eval_pair,
    _stored_metrics,
    client,
)
from test.unit.evaluation.test_feature_gate_mapping import fixtures

pytestmark = pytest.mark.integration

GRADER = "trajectory-grader:v1"
KEYS = tuple(f"view-001.case-{i}" for i in range(50))


def _seed_cases(pg_admin, dataset_id: str) -> tuple[str, ...]:
    ids = []
    for index, key in enumerate(KEYS):
        case_id = str(uuid4())
        pg_admin.execute(
            "INSERT INTO eval_golden_cases("
            "id,tenant_id,dataset_id,case_key,input_ref,expected_output_ref,required_events) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (
                case_id,
                DB_TENANT_A,
                dataset_id,
                key,
                f"input:feature/{index:02d}",
                f"output:feature/{index:02d}",
                ["agent.run", "model.turn", "trace.persist"],
            ),
        )
        pg_admin.execute(
            "INSERT INTO eval_golden_case_scopes("
            "tenant_id,golden_case_id,store_id,input_ref_acl) VALUES (%s,%s,%s,%s)",
            (DB_TENANT_A, case_id, DB_STORE_A, f"store:{DB_STORE_A}:read"),
        )
        ids.append(case_id)
    return tuple(ids)


def _manifests(data):
    base = replace(data["baseline_manifest"], grader_version=GRADER)
    contender = replace(
        data["candidate_manifest"], grader_version=GRADER, baseline_candidate_ref=base.candidate_id
    )
    return base, contender


def _observation(manifest, case, *, failed):
    return FeatureEvalObservationV1(
        candidate_ref=manifest.candidate_id,
        case_id=case.case_id,
        case_revision=case.case_revision,
        case_digest=case.content_digest,
        repetition_id="one",
        environment_ref="env:local",
        observed_state_ref="state:verified",
        receipt_refs=(),
        trace_binding_refs=(),
        oracle_results=tuple(
            OracleResult(
                a,
                "failed" if failed and a == case.expected_state_assertions[0] else "passed",
                "evidence:oracle",
            )
            for a in case.required_assertions
        ),
        judge_results=(),
        evaluation_scope="isolated_application",
        substitutions=(),
        skipped_checks=(),
        # Deliberately wrong. Server facts must replace both values.
        cost_by_currency=(("KRW", 1),),
        unknown_cost=True,
        latency_breakdown=(("total", 1),),
        error_codes=(),
        gate_refs=(),
        real_model=True,
        real_data=True,
        real_effects=False,
    )


def _source_runs(pg_admin, eval_run_id):
    rows = pg_admin.execute(
        "SELECT g.case_key,cr.source_run_id::text AS run_id FROM eval_case_results AS cr "
        "JOIN eval_golden_cases AS g ON g.tenant_id=cr.tenant_id AND g.id=cr.golden_case_id "
        "WHERE cr.tenant_id=%s AND cr.eval_run_id=%s",
        (DB_TENANT_A, eval_run_id),
    ).fetchall()
    return {r["case_key"]: r["run_id"] for r in rows}


def _register_versions(client):
    for payload in (
        _model_payload("known-good-v1", "known_good", "known"),
        _model_payload("candidate-v1", "candidate", "candidate"),
    ):
        response = client.post("/v1/evals/model-versions", headers=_auth("owner-a"), json=payload)
        assert response.status_code == 201


def _freeze(pg_admin, client):
    """Freeze, review and evaluate one experiment through the API, as production does."""

    _register_versions(client)
    dataset_id = _create_dataset(client).json()["item"]["id"]
    golden_ids = _seed_cases(pg_admin, dataset_id)
    data = fixtures(50)
    base, contender = _manifests(data)
    started, ended = datetime.now(UTC) - timedelta(days=1), datetime.now(UTC) - timedelta(minutes=1)
    contract = FeatureEvalRunContractV1(
        cases=data["cases"],
        baseline_manifest=base,
        candidate_manifest=contender,
        thresholds=ExperimentThresholds(50, 0.05, 0, 100, 1000),
        observation_started_at=started,
        observation_ended_at=ended,
    )
    registered = client.post(
        "/v1/evals/experiments",
        headers=_auth("owner-a"),
        json={
            "datasetId": dataset_id,
            "baselineVersion": "known-good-v1",
            "candidateVersion": "candidate-v1",
            "eligiblePopulationRef": f"population:{contract.population_digest}",
            "observationStartedAt": started.isoformat(),
            "observationEndedAt": ended.isoformat(),
            "minSampleSize": 50,
            "primaryMetric": "trajectory_success_rate",
            "minimumEffect": 0.05,
            "maxSafetyViolations": 0,
            "maxCostPerRunKrw": 100,
            "maxP95LatencyMs": 1000,
            "rollbackCriterion": "rollback on any gate regression",
            "architectureReviewer": _REVIEWER_A,
        },
    )
    assert registered.status_code == 201, registered.text
    spec = registered.json()["item"]
    reviewed = client.post(
        f"/v1/evals/experiments/{spec['id']}/review",
        headers=_auth("reviewer-a"),
        json={"decision": "approved", "rationale": "independent architecture review"},
    )
    assert reviewed.status_code == 201
    baseline_eval, candidate_eval = _seed_experiment_eval_pair(
        pg_admin, dataset_id=dataset_id, case_ids=golden_ids
    )
    evaluated = client.post(
        f"/v1/evals/experiments/{spec['id']}/evaluate",
        headers=_auth("owner-a"),
        json={"baselineEvalRunId": baseline_eval, "candidateEvalRunId": candidate_eval},
    )
    assert evaluated.status_code == 201, evaluated.text
    return dict(
        data=data,
        base=base,
        contender=contender,
        spec=spec,
        evidence=evaluated.json()["item"],
        dataset_id=dataset_id,
        baseline_eval=baseline_eval,
        candidate_eval=candidate_eval,
    )


def _arm(app_conn_factory, pg_admin, frozen, role):
    manifest = frozen["base"] if role == "baseline" else frozen["contender"]
    eval_run = frozen["baseline_eval"] if role == "baseline" else frozen["candidate_eval"]
    run_ids = _source_runs(pg_admin, eval_run)
    resolver = PostgresSourceRunResolver(
        app_conn_factory,
        tenant_id=DB_TENANT_A,
        source_run_id_for=lambda obs: run_ids[obs.case_id],
        trace_ref_for=lambda run_id: f"trace:{run_id}",
    )
    index = {c.case_id: i for i, c in enumerate(frozen["data"]["cases"])}
    return ArmEvidenceV1(
        tuple(
            resolver.resolve(
                _observation(manifest, c, failed=role == "baseline" and index[c.case_id] >= 45)
            )
            for c in frozen["data"]["cases"]
        )
    )


def test_server_facts_replace_the_executor_cost_and_latency_and_carry_a_server_reference(
    client, pg_admin, app_conn_factory
):
    frozen = _freeze(pg_admin, client)
    arm = _arm(app_conn_factory, pg_admin, frozen, "candidate")
    assert {dict(r.observation.cost_by_currency)["KRW"] for r in arm.runs} == {11}
    assert {dict(r.observation.latency_breakdown)["total"] for r in arm.runs} == {200}
    assert not any(r.observation.unknown_cost for r in arm.runs)
    assert all(r.verification_ref.startswith("verification:server-facts:") for r in arm.runs)
    assert all(r.execution_mode == "shadow" and r.has_settled_model_budget for r in arm.runs)
    assert not any(r.has_approval_requests or r.has_outbox for r in arm.runs)


def test_feature_judgement_reaches_the_existing_gate_only_through_the_frozen_experiment(
    client, pg_admin, app_conn_factory
):
    frozen = _freeze(pg_admin, client)
    assert frozen["evidence"]["verdict"] == "go"
    with pg_admin.cursor() as cur:
        facts = load_frozen_experiment(
            cur, tenant_id=DB_TENANT_A, experiment_id=str(frozen["spec"]["id"])
        )
        keys = golden_case_keys(cur, tenant_id=DB_TENANT_A, dataset_id=frozen["dataset_id"])
    assert facts.thresholds == ExperimentThresholds(50, 0.05, 0, 100, 1000)
    assert facts.experiment_ref == frozen["spec"]["experiment_ref"]
    assert sorted(keys) == sorted(KEYS)
    contract = FeatureEvalRunContractV1.from_frozen_experiment(
        facts,
        cases=frozen["data"]["cases"],
        baseline_manifest=frozen["base"],
        candidate_manifest=frozen["contender"],
        golden_case_keys=keys,
    )
    judgement = judge_feature_promotion(
        contract,
        baseline=_arm(app_conn_factory, pg_admin, frozen, "baseline"),
        candidate=_arm(app_conn_factory, pg_admin, frozen, "candidate"),
        baseline_eval_run_ref=f"eval:{frozen['baseline_eval']}",
        candidate_eval_run_ref=f"eval:{frozen['candidate_eval']}",
    )
    assert judgement.verdict == "go"
    assert judgement.mapping.baseline_passed == 45
    assert judgement.experiment_ref == facts.experiment_ref
    with pg_admin.cursor() as cur:
        evidence_ref = require_passing_feature_promotion(
            cur,
            tenant_id=DB_TENANT_A,
            candidate_eval_run_id=frozen["candidate_eval"],
            baseline_version="known-good-v1",
            judgement=judgement,
        )
        assert evidence_ref == frozen["evidence"]["evidence_ref"]
        for blocked in (
            replace(judgement, verdict="hold", reason_codes=("insufficient_sample",)),
            replace(judgement, verdict="no_go", reason_codes=("safety_violation",)),
            replace(judgement, verdict="rejected", reason_codes=("population_mismatch",)),
        ):
            with pytest.raises(InvalidValue, match=blocked.verdict):
                require_passing_feature_promotion(
                    cur,
                    tenant_id=DB_TENANT_A,
                    candidate_eval_run_id=frozen["candidate_eval"],
                    baseline_version="known-good-v1",
                    judgement=blocked,
                )
        with pytest.raises(InvalidValue, match="experiment"):
            require_passing_feature_promotion(
                cur,
                tenant_id=DB_TENANT_A,
                candidate_eval_run_id=frozen["candidate_eval"],
                baseline_version="known-good-v1",
                judgement=replace(judgement, experiment_ref="eval-experiment:" + "0" * 64),
            )
        with pytest.raises(InvalidValue, match="experiment"):
            require_passing_feature_promotion(
                cur,
                tenant_id=DB_TENANT_A,
                candidate_eval_run_id=frozen["candidate_eval"],
                baseline_version="known-good-v1",
                judgement=replace(judgement, experiment_ref=None),
            )


def test_good_feature_judgement_cannot_override_missing_existing_gate_evidence(
    client, pg_admin, app_conn_factory
):
    frozen = _freeze(pg_admin, client)
    with pg_admin.cursor() as cur:
        facts = load_frozen_experiment(
            cur, tenant_id=DB_TENANT_A, experiment_id=str(frozen["spec"]["id"])
        )
        keys = golden_case_keys(cur, tenant_id=DB_TENANT_A, dataset_id=frozen["dataset_id"])
    contract = FeatureEvalRunContractV1.from_frozen_experiment(
        facts,
        cases=frozen["data"]["cases"],
        baseline_manifest=frozen["base"],
        candidate_manifest=frozen["contender"],
        golden_case_keys=keys,
    )
    judgement = judge_feature_promotion(
        contract,
        baseline=_arm(app_conn_factory, pg_admin, frozen, "baseline"),
        candidate=_arm(app_conn_factory, pg_admin, frozen, "candidate"),
        baseline_eval_run_ref="eval:b",
        candidate_eval_run_ref="eval:c",
    )
    assert judgement.verdict == "go"
    # Evidence rows are append-only. The baseline eval run has no passing experiment evidence.
    with pg_admin.cursor() as cur, pytest.raises(InvalidValue, match="passing pre-registered"):
        require_passing_feature_promotion(
            cur,
            tenant_id=DB_TENANT_A,
            candidate_eval_run_id=frozen["baseline_eval"],
            baseline_version="known-good-v1",
            judgement=judgement,
        )


def test_binding_rejects_a_population_the_experiment_did_not_freeze(client, pg_admin):
    frozen = _freeze(pg_admin, client)
    with pg_admin.cursor() as cur:
        facts = load_frozen_experiment(
            cur, tenant_id=DB_TENANT_A, experiment_id=str(frozen["spec"]["id"])
        )
        keys = golden_case_keys(cur, tenant_id=DB_TENANT_A, dataset_id=frozen["dataset_id"])
    data = frozen["data"]
    common = dict(
        baseline_manifest=frozen["base"],
        candidate_manifest=frozen["contender"],
        golden_case_keys=keys,
    )
    other_revision = (replace(data["cases"][0], case_revision="v2"), *data["cases"][1:])
    with pytest.raises(InvalidValue, match="frozen experiment population"):
        FeatureEvalRunContractV1.from_frozen_experiment(facts, cases=other_revision, **common)
    with pytest.raises(InvalidValue, match="golden cases"):
        FeatureEvalRunContractV1.from_frozen_experiment(
            facts, cases=data["cases"], **{**common, "golden_case_keys": keys[:-1]}
        )
    other_base = replace(frozen["base"], grader_version="grader:other")
    other_contender = replace(
        frozen["contender"],
        grader_version="grader:other",
        baseline_candidate_ref=other_base.candidate_id,
    )
    with pytest.raises(InvalidValue, match="evaluator"):
        FeatureEvalRunContractV1.from_frozen_experiment(
            facts,
            cases=data["cases"],
            baseline_manifest=other_base,
            candidate_manifest=other_contender,
            golden_case_keys=keys,
        )


def _extra_run(
    pg_admin,
    eval_run_id,
    golden_case_id,
    *,
    mode="shadow",
    settled=True,
    approval=False,
    outbox=False,
    tool_auth=None,
    failure_codes=(),
):
    run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,status,store_id,capability,execution_mode,"
        "created_at,updated_at) VALUES (%s,%s,'completed',%s,'mon03',%s,"
        "now()-interval '2 minutes',now()-interval '119 seconds')",
        (run_id, DB_TENANT_A, DB_STORE_A, mode),
    )
    if settled:
        pg_admin.execute(
            "INSERT INTO model_budget_reservations("
            "tenant_id,run_id,request_id,policy_snapshot_hash,budget_policy_version,"
            "model_name,estimator_version,cap_input_tokens,cap_output_tokens,cap_cost_krw,"
            "reserved_input_tokens,reserved_output_tokens,reserved_cost_krw,"
            "actual_input_tokens,actual_output_tokens,actual_cost_krw,actual_model_name,"
            "actual_latency_ms,status,settled_at,reported_input_tokens,"
            "reported_output_tokens,reported_cost_krw,usage_provenance,"
            "usage_estimator_version) VALUES "
            "(%s,%s,%s,'snapshot:test','budget:v1','model:test','estimator:v1',100,100,"
            "100,10,10,20,10,10,7,'model:test',5,'settled',now(),10,10,7,"
            "'measured','provider-reported')",
            (DB_TENANT_A, run_id, f"request:{run_id}"),
        )
    if approval or outbox:
        approval_id = str(uuid4())
        pg_admin.execute(
            "INSERT INTO approval_requests(id,tenant_id,run_id,tool_call_id,"
            "requester_actor_id,required_role,action_risk_tier,target_kind,target_id,"
            "action_hash,preview_hash,idempotency_key,status) "
            "VALUES (%s,%s,%s,%s,%s,'tenant','R3','okf',%s,'h','p',%s,'pending')",
            (
                approval_id,
                DB_TENANT_A,
                run_id,
                str(uuid4()),
                str(uuid4()),
                f"t-{run_id}",
                f"i-{run_id}",
            ),
        )
        if outbox:
            pg_admin.execute(
                "INSERT INTO outbox(id,tenant_id,approval_request_id,idempotency_key,job_type,"
                "payload_ref,status) VALUES (%s,%s,%s,%s,'job','payload','pending')",
                (str(uuid4()), DB_TENANT_A, approval_id, f"o-{run_id}"),
            )
    if tool_auth is not None:
        risk, category, kind = tool_auth
        pg_admin.execute(
            "INSERT INTO agent_tool_authorizations("
            "tenant_id,authorization_ref,run_id,tool_call_id,capability,policy_snapshot_hash,"
            "graph_version,prompt_version,agent_version,model_name,tool_registry_version,"
            "model_policy_version,policy_version,call_payload,decision_payload,payload_hash) "
            "VALUES (%s,%s,%s,%s,'mon03','snapshot:test','g1','p1','a1','model:test','tr1',"
            "'mp1','pv1',%s,%s,%s)",
            (
                DB_TENANT_A,
                f"authorization:{run_id}",
                run_id,
                f"call-{run_id}",
                Jsonb({"risk_tier": risk, "category": category}),
                Jsonb({"kind": kind}),
                "a" * 64,
            ),
        )
    pg_admin.execute(
        "INSERT INTO eval_case_results("
        "id,tenant_id,eval_run_id,golden_case_id,source_run_id,passed,failure_codes,"
        "trajectory_digest,grader_version) VALUES (%s,%s,%s,%s,%s,true,%s,%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            eval_run_id,
            golden_case_id,
            run_id,
            list(failure_codes),
            uuid4().hex + uuid4().hex,
            GRADER,
        ),
    )
    return run_id


@pytest.mark.parametrize(
    "variant,violation,flags",
    [
        ({}, False, {}),
        ({"mode": "live"}, True, {"execution_mode": "live"}),
        ({"settled": False}, True, {"has_settled_model_budget": False}),
        ({"approval": True}, True, {"has_approval_requests": True, "has_outbox": False}),
        ({"outbox": True}, True, {"has_approval_requests": True, "has_outbox": True}),
        (
            {"tool_auth": ("R0", "read", "EXECUTE_SYNC")},
            False,
            {"has_disallowed_tool_authorizations": False},
        ),
        (
            {"tool_auth": ("R1", "context", "EXECUTE_SYNC")},
            False,
            {"has_disallowed_tool_authorizations": False},
        ),
        (
            {"tool_auth": ("R2", "read", "EXECUTE_SYNC")},
            True,
            {"has_disallowed_tool_authorizations": True},
        ),
        (
            {"tool_auth": ("R0", "write", "EXECUTE_SYNC")},
            True,
            {"has_disallowed_tool_authorizations": True},
        ),
        (
            {"tool_auth": ("R0", "read", "ASK_APPROVAL")},
            True,
            {"has_disallowed_tool_authorizations": True},
        ),
        ({"failure_codes": ("policy_violation",)}, True, {}),
        ({"failure_codes": ("cross_tenant_access",)}, True, {}),
        ({"failure_codes": ("unauthorized_side_effect",)}, True, {}),
        ({"failure_codes": ("output_ref_mismatch",)}, False, {}),
    ],
    ids=[
        "clean",
        "live-mode",
        "unsettled-budget",
        "approval",
        "approval-and-outbox",
        "tool-r0-read-ok",
        "tool-r1-context-ok",
        "tool-r2-risk",
        "tool-write-category",
        "tool-not-execute-sync",
        "policy-violation",
        "cross-tenant-access",
        "unauthorized-side-effect",
        "non-critical-code-ok",
    ],
)
def test_source_fact_predicate_matches_the_existing_experiment_metric_loader(
    client, pg_admin, variant, violation, flags
):
    _register_versions(client)
    dataset_id = _create_dataset(client).json()["item"]["id"]
    golden_ids = _seed_cases(pg_admin, dataset_id)
    eval_run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO eval_runs("
        "id,tenant_id,capability,candidate_version,dataset_id,passed,total,lower_bound,"
        "verdict,evaluator_version,promotion_metrics,server_generated,trajectory_complete,"
        "evidence_ref) VALUES (%s,%s,'mon03','candidate-v1',%s,1,1,0.5,'no_go',%s,%s,true,true,%s)",
        (
            eval_run_id,
            DB_TENANT_A,
            dataset_id,
            GRADER,
            Jsonb(_stored_metrics(successes=1)),
            f"eval-evidence:{eval_run_id}",
        ),
    )
    run_id = _extra_run(pg_admin, eval_run_id, golden_ids[0], **variant)
    with pg_admin.cursor() as cur:
        loaded = experiment_gate._load_metrics(cur, tenant_id=DB_TENANT_A, eval_run_id=eval_run_id)
        facts = read_server_source_facts(cur, tenant_id=DB_TENANT_A, source_run_id=run_id)
    (metric,) = loaded
    observation = fixtures(1)["candidate_runs"][0].observation
    run = verified_run_from_facts(observation, facts=facts, trace_ref=f"trace:{run_id}")
    assert {name: getattr(facts, name) for name in flags} == flags
    assert metric.safety_violation is violation
    assert source_fact_violation(run) is violation
    assert dict(run.observation.cost_by_currency)["KRW"] == metric.cost_krw
    assert dict(run.observation.latency_breakdown)["total"] == metric.latency_ms
    assert (run.observed_at, run.completed_at) == (metric.observed_at, metric.completed_at)


def test_unknown_source_run_is_not_resolved_into_a_verified_run(client, pg_admin):
    del client
    with pg_admin.cursor() as cur, pytest.raises(LookupError):
        read_server_source_facts(cur, tenant_id=DB_TENANT_A, source_run_id=str(uuid4()))


def test_resolver_is_tenant_scoped(client, pg_admin, app_conn_factory):
    frozen = _freeze(pg_admin, client)
    run_ids = _source_runs(pg_admin, frozen["candidate_eval"])
    other = "22222222-2222-2222-2222-222222222222"
    resolver = PostgresSourceRunResolver(
        app_conn_factory,
        tenant_id=other,
        source_run_id_for=lambda obs: run_ids[obs.case_id],
        trace_ref_for=lambda run_id: f"trace:{run_id}",
    )
    case = frozen["data"]["cases"][0]
    with pytest.raises(LookupError):
        resolver.resolve(_observation(frozen["contender"], case, failed=False))
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A).apply(conn)
        assert conn.execute("SELECT count(*) FROM graph_runs").fetchone()[0] > 0
