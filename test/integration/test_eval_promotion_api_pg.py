"""PLAN_11 eval dataset, promotion approval, and canary loop on PostgreSQL."""

from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from psycopg.errors import CheckViolation, InsufficientPrivilege
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.phase2_foundations import CanaryPolicy
from src.infrastructure.api.eval_promotion import PostgresEvalPromotionService
from src.infrastructure.api.main import create_app
from src.infrastructure.evaluation.curation import PostgresGoldenCaseCurator
from src.infrastructure.evaluation.golden_jobs import PostgresGoldenEvalJobStore
from src.infrastructure.evaluation.runtime_eval import PostgresGoldenEvalRunner
from src.infrastructure.evaluation.shadow_runtime import golden_observation_ref
from src.infrastructure.kernel.capability_sensors import CapabilitySensorRegistry
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.observability.runtime_trace import PostgresTrajectoryStore
from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)
from src.infrastructure.runtime.canary import (
    PostgresRuntimeCanaryAllocator,
    PostgresRuntimeCanaryReconciler,
    RuntimeVariant,
    choose_runtime_variant,
)

from test.builders import make_identity, make_policy
from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER_A = "owner-a"
_REVIEWER_A = "reviewer-a"
_STAFF_A = "staff-a"
_STALE_A = "stale-a"
_OWNER_B = "owner-b"


def _test_artifact_resolver() -> RuntimeArtifactResolver:
    artifacts = []
    for artifact_ref, prefix in (
        ("known-good-v1", "known"),
        ("candidate-v1", "candidate"),
    ):
        bundle = _bundle(prefix)
        artifacts.append(
            {
                "artifact_ref": artifact_ref,
                "capability": "mon03",
                "graph_version": bundle["graphVersion"],
                "executable_digest": bundle["executableDigest"],
                "prompt_version": bundle["promptVersion"],
                "agent_version": bundle["agentVersion"],
                "model_name": (
                    "model:candidate" if artifact_ref == "candidate-v1" else "model:test"
                ),
                "tool_registry_version": bundle["toolRegistryVersion"],
                "model_policy_version": bundle["modelPolicyVersion"],
                "policy_version": bundle["policyVersion"],
                "okf_commit_sha": bundle["okfCommitSha"],
                "ruleset_version": bundle["rulesetVersion"],
            }
        )
    return RuntimeArtifactResolver(
        parse_runtime_artifact_manifest(
            {
                "schema_version": 2,
                "deployment_id": "test-eval-deployment",
                "artifacts": artifacts,
            }
        )
    )


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1'), (%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, actor_id, store_id, role, status in (
        (DB_TENANT_A, _OWNER_A, DB_STORE_A, "owner", "active"),
        (DB_TENANT_A, _REVIEWER_A, DB_STORE_A, "owner", "active"),
        (DB_TENANT_A, _STAFF_A, DB_STORE_A, "staff", "active"),
        (DB_TENANT_A, _STALE_A, DB_STORE_A, "owner", "inactive"),
        (DB_TENANT_B, _OWNER_B, DB_STORE_B, "owner", "active"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (str(uuid4()), tenant_id, actor_id, store_id, role, status),
        )


@pytest.fixture
def client(_seed, app_conn_factory):
    return _make_client(app_conn_factory, golden_runner_available=True)


@pytest.fixture
def client_without_golden_runner(_seed, app_conn_factory):
    """서비스 기본값 그대로 - 골든 평가 실행기가 없는 배포 모양이다 (PLAN_70 Phase 3 D-20)."""
    return _make_client(app_conn_factory, golden_runner_available=False)


def _make_client(app_conn_factory, *, golden_runner_available: bool):
    identities = {
        "owner-a": ProductIdentity(DB_TENANT_A, _OWNER_A, "owner", DB_STORE_A),
        "reviewer-a": ProductIdentity(DB_TENANT_A, _REVIEWER_A, "owner", DB_STORE_A),
        "staff-a": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_A),
        "stale-a": ProductIdentity(DB_TENANT_A, _STALE_A, "owner", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }

    def resolve(token: str) -> ProductIdentity:
        try:
            return identities[token]
        except KeyError as exc:
            raise jwt.InvalidTokenError("unknown test token") from exc

    artifact_resolver = _test_artifact_resolver()
    trajectory = PostgresTrajectoryStore(app_conn_factory)
    sensors = CapabilitySensorRegistry(PostgresStateRepository(app_conn_factory))
    curator = PostgresGoldenCaseCurator(
        app_conn_factory,
        sensor_resolver=sensors.resolve,
        case_registry=PostgresGoldenEvalRunner(app_conn_factory, trajectory),
        artifact_resolver=artifact_resolver,
    )
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=resolve,
        eval_promotion_service=PostgresEvalPromotionService(
            app_conn_factory,
            artifact_resolver=artifact_resolver,
            golden_case_curator=curator,
            golden_runner_available=golden_runner_available,
        ),
    )
    return TestClient(app)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _bundle(prefix: str) -> dict[str, str]:
    # One immutable image contains one graph/prompt/agent/tool implementation.
    # A same-image canary may vary the model route, not pretend that uncompiled
    # implementation versions are available. ``prefix`` is retained because the
    # API fixtures describe baseline/candidate records with the same helper.
    del prefix
    return {
        "graphVersion": "g1",
        "executableDigest": "sha256:" + ("1" * 64),
        "promptVersion": "p1",
        "agentVersion": "a1",
        "toolRegistryVersion": "tr1",
        "modelPolicyVersion": "mp1",
        "policyVersion": "pv1",
        "okfCommitSha": "okf1",
        "rulesetVersion": "rules1",
    }


def _model_payload(version: str, status: str, prefix: str) -> dict[str, object]:
    return {
        "capability": "mon03",
        "version": version,
        "modelName": "model:candidate" if version == "candidate-v1" else "model:test",
        "status": status,
        "bundle": _bundle(prefix),
    }


_DATASET_SNAPSHOT = b"redacted-curated-eval-snapshot"


def _attestation_payload(
    *, idempotency_key: str = "attestation:holdout-2026-07"
) -> dict[str, object]:
    return {
        "capability": "mon03",
        "snapshotSha256": hashlib.sha256(_DATASET_SNAPSHOT).hexdigest(),
        "evidenceRef": "review-evidence:holdout-2026-07",
        "evidenceDigest": "e" * 64,
        "idempotencyKey": idempotency_key,
        "candidates": [
            {
                "traceId": "trace:holdout-1",
                "inputsRef": "object://eval/inputs-1",
                "expectedRef": "object://eval/expected-1",
            }
        ],
    }


def _create_attestation(client, *, token: str = "reviewer-a") -> dict[str, object]:
    response = client.post(
        "/v1/evals/attestations",
        headers=_auth(token),
        json=_attestation_payload(),
    )
    assert response.status_code == 201
    return response.json()["item"]


def _dataset_payload(attestation_ref: str) -> dict[str, object]:
    return {
        "capability": "mon03",
        "tag": "holdout-2026-07",
        "asOf": "2026-07-13T00:00:00Z",
        "snapshotBase64": base64.b64encode(_DATASET_SNAPSHOT).decode(),
        "attestationRef": attestation_ref,
    }


def _create_dataset(client, *, token: str = "owner-a"):
    attestation = _create_attestation(client)
    return client.post(
        "/v1/evals/datasets",
        headers=_auth(token),
        json=_dataset_payload(str(attestation["id"])),
    )


def _create_feedback_run(app_conn_factory):
    run_id = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        store_id=DB_STORE_A,
        actor_id=_OWNER_A,
        actor_role="owner",
        run_id=run_id,
        trace_id=f"trace:{run_id}",
        thread_id=f"thread:{run_id}",
        session_id=f"session:{run_id}",
        event_id=f"event:{run_id}",
        idempotency_key=f"run:{run_id}",
    )
    PostgresRunStateStore(app_conn_factory).create(
        identity,
        make_policy(tenant_id=DB_TENANT_A),
        GucTenantScope(DB_TENANT_A),
        capability="mon03",
    )
    return identity


def _metrics() -> dict[str, object]:
    return {
        "adoptionSuccesses": 50,
        "adoptionTotal": 50,
        "approvalSuccesses": 95,
        "approvalTotal": 100,
        "unchangedSuccesses": 100,
        "unchangedTotal": 100,
        "rollbackCount": 0,
        "silentWrongCount": 0,
        "citationFailureCount": 0,
        "userCorrectionCount": 2,
        "baselineUserCorrectionRate": 0.05,
    }


def _stored_metrics(*, successes: int = 50) -> dict[str, object]:
    return {
        "adoption_successes": successes,
        "adoption_total": 50,
        "approval_successes": 95,
        "approval_total": 100,
        "unchanged_successes": 100,
        "unchanged_total": 100,
        "rollback_count": 0,
        "silent_wrong_count": 0,
        "citation_failure_count": 0,
        "user_correction_count": 2,
        "baseline_user_correction_rate": 0.05,
    }


def _promotion_context(bundle: dict[str, str]) -> dict[str, object]:
    return {
        "fromLevel": "L1",
        "toLevel": "L2",
        "mutabilityTier": "T2",
        "knownGoodVersion": "known-good-v1",
        "runtime": {
            "storeId": DB_STORE_A,
            "sessionId": "session:eval-1",
            "threadId": "thread:eval-1",
            "runId": "run:eval-1",
            "traceId": "trace:eval-1",
            "eventId": "event:eval-1",
            "idempotencyKey": "promotion:eval-1",
            "modelName": "model:candidate",
            **bundle,
        },
        "policySnapshot": {
            "snapshotHash": "policy-snapshot-1",
            "policyVersion": bundle["policyVersion"],
            "toolRegistryVersion": bundle["toolRegistryVersion"],
            "modelPolicyVersion": bundle["modelPolicyVersion"],
            "toolPolicyVersion": "tool-policy-1",
            "budgetPolicyVersion": "budget-policy-1",
            "approvalPolicyVersion": "approval-policy-1",
            "dataClassificationPolicyRef": "matrix:internal",
            "redactionPolicyRef": "policy:redaction-v1",
            "tracePolicyRef": "policy:trace-v1",
            "delegationPolicyRef": "delegation-policy:test-default",
            "delegationPolicyVersion": 1,
            "delegationPolicyHash": "d" * 64,
            "compiledAuthorizationDigest": "sha256:" + ("e" * 64),
            "revocationEpoch": 0,
        },
    }


def _seed_passing_experiment_evidence(
    pg_admin,
    *,
    dataset_id: str,
    candidate_eval_run_id: str,
) -> str:
    baseline_eval_run_id = str(uuid4())
    baseline_evidence_ref = f"eval-evidence:{baseline_eval_run_id}"
    pg_admin.execute(
        "INSERT INTO eval_runs("
        "id,tenant_id,capability,candidate_version,dataset_id,passed,total,lower_bound,"
        "verdict,evaluator_version,promotion_metrics,server_generated,trajectory_complete,"
        "evidence_ref) VALUES (%s,%s,'mon03','known-good-v1',%s,49,50,0.89,'no_go',"
        "'evaluator-v1',%s,true,true,%s)",
        (
            baseline_eval_run_id,
            DB_TENANT_A,
            dataset_id,
            Jsonb(_stored_metrics(successes=49)),
            baseline_evidence_ref,
        ),
    )
    pg_admin.execute(
        "INSERT INTO eval_run_evidence("
        "id,tenant_id,eval_run_id,dataset_id,candidate_version,grader_version,case_count,"
        "passed_count,trajectory_digest,evidence_ref) VALUES "
        "(%s,%s,%s,%s,'known-good-v1','evaluator-v1',50,49,%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            baseline_eval_run_id,
            dataset_id,
            "b" * 64,
            baseline_evidence_ref,
        ),
    )
    dataset_sha = pg_admin.execute(
        "SELECT sha256 FROM eval_datasets WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, dataset_id),
    ).fetchone()["sha256"]
    experiment_id = str(uuid4())
    spec_digest = uuid4().hex + uuid4().hex
    experiment_ref = f"eval-experiment:{spec_digest}"
    pg_admin.execute(
        "INSERT INTO eval_experiment_specs("
        "id,tenant_id,capability,experiment_ref,spec_digest,dataset_id,dataset_sha256,"
        "evaluator_version,baseline_version,candidate_version,eligible_population_ref,"
        "eligible_population_digest,"
        "observation_started_at,observation_ended_at,min_sample_size,primary_metric,"
        "minimum_effect,max_safety_violations,max_cost_per_run_krw,max_p95_latency_ms,"
        "rollback_criterion,decision_owner,architecture_reviewer) VALUES "
        "(%s,%s,'mon03',%s,%s,%s,%s,'evaluator-v1','known-good-v1','candidate-v1',"
        "'population:mon03-pilot',%s,now()-interval '7 days',now(),50,"
        "'trajectory_success_rate',0.01,0,5000,8000,'rollback on any gate regression',"
        "'owner-a','reviewer-a')",
        (
            experiment_id,
            DB_TENANT_A,
            experiment_ref,
            spec_digest,
            dataset_id,
            dataset_sha,
            "f" * 64,
        ),
    )
    review_digest = uuid4().hex + uuid4().hex
    review_ref = f"eval-experiment-review:{review_digest}"
    pg_admin.execute(
        "INSERT INTO eval_experiment_reviews("
        "id,tenant_id,experiment_id,reviewer_id,decision,rationale,attestation_digest,review_ref) "
        "VALUES (%s,%s,%s,'reviewer-a','approved','independent architecture review',%s,%s)",
        (str(uuid4()), DB_TENANT_A, experiment_id, review_digest, review_ref),
    )
    source_digest = uuid4().hex + uuid4().hex
    evidence_ref = f"eval-experiment-evidence:{source_digest}"
    pg_admin.execute(
        "INSERT INTO eval_experiment_evidence("
        "id,tenant_id,experiment_id,baseline_eval_run_id,candidate_eval_run_id,"
        "baseline_passed,baseline_total,candidate_passed,candidate_total,primary_effect,"
        "candidate_wilson_lower,baseline_safety_violations,candidate_safety_violations,"
        "candidate_max_cost_per_run_krw,candidate_p95_latency_ms,primary_pass,safety_pass,"
        "cost_pass,latency_pass,verdict,source_digest,evidence_ref,review_ref) VALUES "
        "(%s,%s,%s,%s,%s,49,50,50,50,0.02,0.928,0,0,100,100,true,true,true,true,'go',"
        "%s,%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            experiment_id,
            baseline_eval_run_id,
            candidate_eval_run_id,
            source_digest,
            evidence_ref,
            review_ref,
        ),
    )
    return evidence_ref


def _create_eligible_proposal(client: TestClient, pg_admin) -> tuple[str, str]:
    eval_run_id, candidate_bundle, dataset_id = _seed_eligible_run(client, pg_admin)
    proposal = client.post(
        "/v1/evals/promotions",
        headers=_auth("owner-a"),
        json={"evalRunId": eval_run_id, **_promotion_context(candidate_bundle)},
    )
    assert proposal.status_code == 201
    assert proposal.json()["status"] == "pending"
    return proposal.json()["item"]["id"], dataset_id


def _seed_eligible_run(client: TestClient, pg_admin) -> tuple[str, dict[str, str], str]:
    """승격 제안이 통과할 수 있는 상태까지만 적재한다(제안 POST는 하지 않는다).

    결속 게이트의 네거티브 테스트가 같은 전제 위에서 body만 바꿔 쏘기 위해 분리했다.
    """
    assert (
        client.post(
            "/v1/evals/model-versions",
            headers=_auth("owner-a"),
            json=_model_payload("known-good-v1", "known_good", "known"),
        ).status_code
        == 201
    )
    candidate_bundle = _bundle("candidate")
    assert (
        client.post(
            "/v1/evals/model-versions",
            headers=_auth("owner-a"),
            json={
                "capability": "mon03",
                "version": "candidate-v1",
                "modelName": "model:candidate",
                "status": "candidate",
                "bundle": candidate_bundle,
            },
        ).status_code
        == 201
    )
    dataset = _create_dataset(client)
    assert dataset.status_code == 201
    eval_run_id = str(uuid4())
    evidence_ref = f"eval-evidence:{eval_run_id}"
    pg_admin.execute(
        "INSERT INTO eval_runs("
        "id,tenant_id,capability,candidate_version,dataset_id,passed,total,"
        "lower_bound,verdict,evaluator_version,promotion_metrics,server_generated,"
        "trajectory_complete,evidence_ref) VALUES "
        "(%s,%s,'mon03','candidate-v1',%s,50,50,0.928,'go','evaluator-v1',%s,%s,%s,%s)",
        (
            eval_run_id,
            DB_TENANT_A,
            dataset.json()["item"]["id"],
            Jsonb(_stored_metrics()),
            True,
            True,
            evidence_ref,
        ),
    )
    pg_admin.execute(
        "INSERT INTO eval_run_evidence("
        "id,tenant_id,eval_run_id,dataset_id,candidate_version,grader_version,"
        "case_count,passed_count,trajectory_digest,evidence_ref) "
        "VALUES (%s,%s,%s,%s,'candidate-v1','evaluator-v1',50,50,%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            eval_run_id,
            dataset.json()["item"]["id"],
            "a" * 64,
            evidence_ref,
        ),
    )
    _seed_passing_experiment_evidence(
        pg_admin,
        dataset_id=dataset.json()["item"]["id"],
        candidate_eval_run_id=eval_run_id,
    )
    return eval_run_id, candidate_bundle, dataset.json()["item"]["id"]


def _seed_experiment_cases(pg_admin, *, dataset_id: str) -> tuple[str, ...]:
    case_ids: list[str] = []
    for index in range(50):
        case_id = str(uuid4())
        pg_admin.execute(
            "INSERT INTO eval_golden_cases("
            "id,tenant_id,dataset_id,case_key,input_ref,expected_output_ref,required_events) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (
                case_id,
                DB_TENANT_A,
                dataset_id,
                f"inner-agent-{index:02d}",
                f"input:inner-agent/{index:02d}",
                f"output:inner-agent/{index:02d}",
                ["agent.run", "model.turn", "trace.persist"],
            ),
        )
        pg_admin.execute(
            "INSERT INTO eval_golden_case_scopes("
            "tenant_id,golden_case_id,store_id,input_ref_acl) VALUES (%s,%s,%s,%s)",
            (DB_TENANT_A, case_id, DB_STORE_A, f"store:{DB_STORE_A}:read"),
        )
        case_ids.append(case_id)
    return tuple(case_ids)


def _seed_experiment_eval_pair(
    pg_admin, *, dataset_id: str, case_ids: tuple[str, ...]
) -> tuple[str, str]:
    assert len(case_ids) == 50
    baseline_eval_run_id, candidate_eval_run_id = str(uuid4()), str(uuid4())
    baseline_ref = f"eval-evidence:{baseline_eval_run_id}"
    candidate_ref = f"eval-evidence:{candidate_eval_run_id}"
    for run_id, version, passed, lower, verdict, evidence_ref in (
        (baseline_eval_run_id, "known-good-v1", 45, 0.786, "no_go", baseline_ref),
        (candidate_eval_run_id, "candidate-v1", 50, 0.928, "go", candidate_ref),
    ):
        pg_admin.execute(
            "INSERT INTO eval_runs("
            "id,tenant_id,capability,candidate_version,dataset_id,passed,total,lower_bound,"
            "verdict,evaluator_version,promotion_metrics,server_generated,trajectory_complete,"
            "evidence_ref) VALUES (%s,%s,'mon03',%s,%s,%s,50,%s,%s,"
            "'trajectory-grader:v1',%s,true,true,%s)",
            (
                run_id,
                DB_TENANT_A,
                version,
                dataset_id,
                passed,
                lower,
                verdict,
                Jsonb(_stored_metrics(successes=passed)),
                evidence_ref,
            ),
        )
        pg_admin.execute(
            "INSERT INTO eval_run_evidence("
            "id,tenant_id,eval_run_id,dataset_id,candidate_version,grader_version,"
            "case_count,passed_count,trajectory_digest,evidence_ref) VALUES "
            "(%s,%s,%s,%s,%s,'trajectory-grader:v1',50,%s,%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                run_id,
                dataset_id,
                version,
                passed,
                ("c" if version == "known-good-v1" else "d") * 64,
                evidence_ref,
            ),
        )
    for index, case_id in enumerate(case_ids):
        for role, eval_run_id, passed in (
            ("baseline", baseline_eval_run_id, index < 45),
            ("candidate", candidate_eval_run_id, True),
        ):
            source_run_id = str(uuid4())
            pg_admin.execute(
                "INSERT INTO graph_runs("
                "run_id,tenant_id,status,store_id,capability,execution_mode,created_at,updated_at) "
                "VALUES (%s,%s,'completed',%s,'mon03','shadow',now()-interval '2 minutes',"
                "now()-interval '119.8 seconds')",
                (source_run_id, DB_TENANT_A, DB_STORE_A),
            )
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
                "100,10,10,20,10,10,%s,'model:test',5,'settled',now(),10,10,%s,"
                "'measured','provider-reported')",
                (
                    DB_TENANT_A,
                    source_run_id,
                    f"request:{role}:{index}",
                    10 if role == "baseline" else 11,
                    10 if role == "baseline" else 11,
                ),
            )
            pg_admin.execute(
                "INSERT INTO eval_case_results("
                "id,tenant_id,eval_run_id,golden_case_id,source_run_id,passed,failure_codes,"
                "trajectory_digest,grader_version) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,"
                "'trajectory-grader:v1')",
                (
                    str(uuid4()),
                    DB_TENANT_A,
                    eval_run_id,
                    case_id,
                    source_run_id,
                    passed,
                    [] if passed else ["output_ref_mismatch"],
                    uuid4().hex + uuid4().hex,
                ),
            )
    return baseline_eval_run_id, candidate_eval_run_id


def _canary_evidence(
    pg_admin,
    *,
    rollout_percent: int,
    samples: int,
    successes: int,
    errors: int,
    average_cost_krw: int = 100,
) -> dict[str, str]:
    digest = uuid4().hex + uuid4().hex
    evidence_ref = f"canary-evidence:{digest}"
    pg_admin.execute(
        "INSERT INTO runtime_canary_evidence("
        "id,tenant_id,capability,candidate_version,rollout_percent,"
        "window_started_at,window_ended_at,samples,successes,errors,average_cost_krw,"
        "min_samples,min_success_rate,max_error_rate,max_average_cost_krw,"
        "rollout_step_percent,run_set_digest,evidence_ref) "
        "VALUES (%s,%s,'mon03','candidate-v1',%s,now()-interval '1 hour',now(),"
        "%s,%s,%s,%s,30,0.9,0.05,5000,25,%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            rollout_percent,
            samples,
            successes,
            errors,
            average_cost_krw,
            digest,
            evidence_ref,
        ),
    )
    return {"evidenceRef": evidence_ref}


def test_model_version_registration_requires_explicit_model_name(client):
    payload = _model_payload("candidate-no-model", "candidate", "missing-model")
    payload.pop("modelName")
    response = client.post("/v1/evals/model-versions", headers=_auth("owner-a"), json=payload)
    assert response.status_code == 422


def test_client_supplied_eligible_metrics_cannot_create_promotion(client, pg_admin):
    response = client.post(
        "/v1/evals/runs",
        headers=_auth("owner-a"),
        json={
            "datasetId": str(uuid4()),
            "candidateVersion": "candidate-v1",
            "idempotencyKey": "eval:forged",
            "evaluatorVersion": "attacker-grader",
            "metrics": _metrics(),
        },
    )
    assert response.status_code == 422


def test_inner_agent_rollout_requires_frozen_same_holdout_experiment_evidence(
    client, pg_admin, app_conn_factory
):
    for payload in (
        _model_payload("known-good-v1", "known_good", "known"),
        _model_payload("candidate-v1", "candidate", "candidate"),
    ):
        assert (
            client.post(
                "/v1/evals/model-versions", headers=_auth("owner-a"), json=payload
            ).status_code
            == 201
        )
    dataset = _create_dataset(client)
    assert dataset.status_code == 201
    dataset_id = dataset.json()["item"]["id"]
    case_ids = _seed_experiment_cases(pg_admin, dataset_id=dataset_id)
    observed_now = datetime.now(UTC)
    experiment_payload = {
        "datasetId": dataset_id,
        "baselineVersion": "known-good-v1",
        "candidateVersion": "candidate-v1",
        "eligiblePopulationRef": "population:mon03-inner-agent-pilot",
        "observationStartedAt": (observed_now - timedelta(days=1)).isoformat(),
        "observationEndedAt": (observed_now - timedelta(minutes=1)).isoformat(),
        "minSampleSize": 50,
        "primaryMetric": "trajectory_success_rate",
        "minimumEffect": 0.05,
        "maxSafetyViolations": 0,
        "maxCostPerRunKrw": 100,
        "maxP95LatencyMs": 1000,
        "rollbackCriterion": "rollback on any primary, safety, cost, or p95 regression",
        "architectureReviewer": _REVIEWER_A,
    }
    forged = client.post(
        "/v1/evals/experiments",
        headers=_auth("owner-a"),
        json=experiment_payload | {"evaluatorVersion": "attacker-grader"},
    )
    assert forged.status_code == 422
    frozen = client.post("/v1/evals/experiments", headers=_auth("owner-a"), json=experiment_payload)
    assert frozen.status_code == 201
    assert frozen.json()["item"]["evaluator_version"] == "trajectory-grader:v1"
    with pytest.raises(CheckViolation, match="frozen experiment dataset is immutable"):
        pg_admin.execute(
            "INSERT INTO eval_golden_cases("
            "id,tenant_id,dataset_id,case_key,input_ref,expected_output_ref,required_events) "
            "VALUES (%s,%s,%s,'late-case','input:late','output:late',%s)",
            (str(uuid4()), DB_TENANT_A, dataset_id, ["agent.run"]),
        )

    baseline_eval_run_id, candidate_eval_run_id = _seed_experiment_eval_pair(
        pg_admin, dataset_id=dataset_id, case_ids=case_ids
    )
    promotion_payload = {
        "evalRunId": candidate_eval_run_id,
        **_promotion_context(_bundle("candidate")),
    }
    missing = client.post("/v1/evals/promotions", headers=_auth("owner-a"), json=promotion_payload)
    assert missing.status_code == 422

    unreviewed = client.post(
        f"/v1/evals/experiments/{frozen.json()['item']['id']}/evaluate",
        headers=_auth("owner-a"),
        json={
            "baselineEvalRunId": baseline_eval_run_id,
            "candidateEvalRunId": candidate_eval_run_id,
        },
    )
    assert unreviewed.status_code == 422
    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(
                DB_TENANT_A,
                actor_id=_OWNER_A,
                actor_role="owner",
            ).apply(conn)
            forged_digest = uuid4().hex + uuid4().hex
            conn.execute(
                "INSERT INTO eval_experiment_reviews("
                "id,tenant_id,experiment_id,reviewer_id,decision,rationale,"
                "attestation_digest,review_ref) VALUES "
                "(%s,%s,%s,%s,'approved','forged reviewer identity',%s,%s)",
                (
                    str(uuid4()),
                    DB_TENANT_A,
                    frozen.json()["item"]["id"],
                    _REVIEWER_A,
                    forged_digest,
                    f"eval-experiment-review:{forged_digest}",
                ),
            )
    with pytest.raises(CheckViolation, match="verified active admin reviewer"):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(
                DB_TENANT_A,
                actor_id=_OWNER_A,
                actor_role="owner",
            ).apply(conn)
            forged_digest = uuid4().hex + uuid4().hex
            conn.execute(
                "SELECT * FROM app.insert_eval_experiment_review("
                "%s,%s,%s,%s,'approved','forged reviewer identity',%s,%s)",
                (
                    str(uuid4()),
                    DB_TENANT_A,
                    frozen.json()["item"]["id"],
                    _REVIEWER_A,
                    forged_digest,
                    f"eval-experiment-review:{forged_digest}",
                ),
            )
    with pytest.raises(CheckViolation, match="verified active admin reviewer"):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(
                DB_TENANT_A,
                actor_id=_REVIEWER_A,
                actor_role="owner",
            ).apply(conn)
            cross_tenant_digest = uuid4().hex + uuid4().hex
            conn.execute(
                "SELECT * FROM app.insert_eval_experiment_review("
                "%s,%s,%s,%s,'approved','cross-tenant reviewer identity',%s,%s)",
                (
                    str(uuid4()),
                    DB_TENANT_B,
                    frozen.json()["item"]["id"],
                    _REVIEWER_A,
                    cross_tenant_digest,
                    f"eval-experiment-review:{cross_tenant_digest}",
                ),
            )
    self_review = client.post(
        f"/v1/evals/experiments/{frozen.json()['item']['id']}/review",
        headers=_auth("owner-a"),
        json={"decision": "approved", "rationale": "self review"},
    )
    assert self_review.status_code == 422
    reviewed = client.post(
        f"/v1/evals/experiments/{frozen.json()['item']['id']}/review",
        headers=_auth("reviewer-a"),
        json={"decision": "approved", "rationale": "independent architecture review"},
    )
    assert reviewed.status_code == 201
    assert reviewed.json()["item"]["reviewer_id"] == _REVIEWER_A

    evaluated = client.post(
        f"/v1/evals/experiments/{frozen.json()['item']['id']}/evaluate",
        headers=_auth("owner-a"),
        json={
            "baselineEvalRunId": baseline_eval_run_id,
            "candidateEvalRunId": candidate_eval_run_id,
        },
    )
    assert evaluated.status_code == 201
    evidence = evaluated.json()["item"]
    assert evaluated.json()["status"] == "go"
    assert evidence["primary_pass"] is True
    assert evidence["safety_pass"] is True
    assert evidence["cost_pass"] is True
    assert evidence["latency_pass"] is True
    assert evidence["candidate_max_cost_per_run_krw"] == 11
    assert evidence["candidate_p95_latency_ms"] == 200

    with pytest.raises(CheckViolation, match="server-derived"):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A).apply(conn)
            conn.execute(
                "INSERT INTO eval_experiment_evidence("
                "id,tenant_id,experiment_id,baseline_eval_run_id,candidate_eval_run_id,"
                "baseline_passed,baseline_total,candidate_passed,candidate_total,primary_effect,"
                "candidate_wilson_lower,baseline_safety_violations,candidate_safety_violations,"
                "candidate_max_cost_per_run_krw,candidate_p95_latency_ms,primary_pass,safety_pass,"
                "cost_pass,latency_pass,verdict,source_digest,evidence_ref,review_ref) VALUES "
                "(%s,%s,%s,%s,%s,50,50,50,50,1.0,1.0,0,0,0,1,true,true,true,true,'go',"
                "%s,%s,%s)",
                (
                    str(uuid4()),
                    DB_TENANT_A,
                    frozen.json()["item"]["id"],
                    baseline_eval_run_id,
                    candidate_eval_run_id,
                    "e" * 64,
                    f"eval-experiment-evidence:{'e' * 64}",
                    reviewed.json()["item"]["review_ref"],
                ),
            )

    promoted = client.post("/v1/evals/promotions", headers=_auth("owner-a"), json=promotion_payload)
    assert promoted.status_code == 201
    assert promoted.json()["item"]["experiment_evidence_ref"] == evidence["evidence_ref"]
    approved = client.post(
        f"/v1/evals/promotions/{promoted.json()['item']['id']}/decision",
        headers=_auth("reviewer-a"),
        json={"decision": "approve", "reason": "reviewed experiment passed"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"


@pytest.mark.security
def test_app_cannot_mutate_or_delete_pending_promotion_envelope(client, pg_admin, app_conn_factory):
    proposal_id, _ = _create_eligible_proposal(client, pg_admin)
    mutations = (
        "candidate_bundle = candidate_bundle || '{\"tampered\":true}'::jsonb",
        "candidate_version = known_good_version",
        "experiment_evidence_ref = NULL",
        "proposed_by = 'reviewer-a'",
    )
    for assignment in mutations:
        with pytest.raises(InsufficientPrivilege):
            with app_conn_factory() as conn, conn.transaction():
                GucTenantScope(
                    DB_TENANT_A,
                    actor_id=_OWNER_A,
                    actor_role="owner",
                ).apply(conn)
                conn.execute(
                    f"UPDATE promotion_proposals SET {assignment} WHERE tenant_id=%s AND id=%s",
                    (DB_TENANT_A, proposal_id),
                )

    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(
                DB_TENANT_A,
                actor_id=_OWNER_A,
                actor_role="owner",
            ).apply(conn)
            conn.execute(
                "DELETE FROM promotion_proposals WHERE tenant_id=%s AND id=%s",
                (DB_TENANT_A, proposal_id),
            )

    approved = client.post(
        f"/v1/evals/promotions/{proposal_id}/decision",
        headers=_auth("reviewer-a"),
        json={"decision": "approve", "reason": "legitimate immutable decision"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"


def test_experiment_cannot_evaluate_before_frozen_observation_window_closes(client, pg_admin):
    for payload in (
        _model_payload("known-good-v1", "known_good", "known"),
        _model_payload("candidate-v1", "candidate", "candidate"),
    ):
        assert (
            client.post(
                "/v1/evals/model-versions", headers=_auth("owner-a"), json=payload
            ).status_code
            == 201
        )
    dataset = _create_dataset(client)
    dataset_id = dataset.json()["item"]["id"]
    case_ids = _seed_experiment_cases(pg_admin, dataset_id=dataset_id)
    observed_now = datetime.now(UTC)
    frozen = client.post(
        "/v1/evals/experiments",
        headers=_auth("owner-a"),
        json={
            "datasetId": dataset_id,
            "baselineVersion": "known-good-v1",
            "candidateVersion": "candidate-v1",
            "eligiblePopulationRef": "population:future-window",
            "observationStartedAt": (observed_now - timedelta(minutes=5)).isoformat(),
            "observationEndedAt": (observed_now + timedelta(hours=1)).isoformat(),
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
    assert frozen.status_code == 201
    reviewed = client.post(
        f"/v1/evals/experiments/{frozen.json()['item']['id']}/review",
        headers=_auth("reviewer-a"),
        json={"decision": "approved", "rationale": "independent architecture review"},
    )
    assert reviewed.status_code == 201
    baseline_eval_run_id, candidate_eval_run_id = _seed_experiment_eval_pair(
        pg_admin, dataset_id=dataset_id, case_ids=case_ids
    )

    response = client.post(
        f"/v1/evals/experiments/{frozen.json()['item']['id']}/evaluate",
        headers=_auth("owner-a"),
        json={
            "baselineEvalRunId": baseline_eval_run_id,
            "candidateEvalRunId": candidate_eval_run_id,
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "invalid_eval_input"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM eval_experiment_evidence WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 0
    )


def test_model_version_registration_rejects_artifact_not_in_current_deployment(client, pg_admin):
    response = client.post(
        "/v1/evals/model-versions",
        headers=_auth("owner-a"),
        json=_model_payload("candidate-db-only", "candidate", "db-only"),
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "version_unavailable"
    row = pg_admin.execute(
        "SELECT count(*) FROM model_versions WHERE version='candidate-db-only'"
    ).fetchone()
    assert row["count"] == 0


@pytest.mark.security
def test_golden_eval_request_is_refused_when_no_runner_is_configured(
    client_without_golden_runner, client, pg_admin
):
    """실행기가 없으면 요청을 쌓지 않고 거절한다 (PLAN_70 Phase 3 D-20).

    쌓아 두면 나중에 워커를 켤 때 오래된 요청이 한꺼번에 실행된다. 인가가 먼저다 - 관리자가
    아니면 실행기 상태를 알려 주지 않고 403 이다. 양성 대조: 실행기가 있는 배포는 같은 요청이
    거절 단계를 지나 데이터셋 조회까지 간다(없는 데이터셋이라 404).
    """
    payload = {
        "datasetId": "99999999-9999-4999-8999-999999999999",
        "candidateVersion": "candidate-v1",
        "idempotencyKey": "golden-request:no-runner",
    }

    refused = client_without_golden_runner.post(
        "/v1/evals/runs", headers=_auth("owner-a"), json=payload
    )
    denied = client_without_golden_runner.post(
        "/v1/evals/runs", headers=_auth("staff-a"), json=payload
    )
    control = client.post("/v1/evals/runs", headers=_auth("owner-a"), json=payload)

    assert refused.status_code == 409
    assert refused.json()["detail"] == "golden_eval_runner_unavailable"
    assert denied.status_code == 403
    assert control.status_code == 404
    assert pg_admin.execute("SELECT count(*) AS n FROM golden_eval_jobs").fetchone()["n"] == 0


def test_golden_eval_request_is_server_owned_idempotent_and_tenant_scoped(
    client, pg_admin, app_conn_factory
):
    assert (
        client.post(
            "/v1/evals/model-versions",
            headers=_auth("owner-a"),
            json=_model_payload("known-good-v1", "known_good", "known"),
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/v1/evals/model-versions",
            headers=_auth("owner-a"),
            json=_model_payload("candidate-v1", "candidate", "candidate"),
        ).status_code
        == 201
    )
    dataset = _create_dataset(client)
    assert dataset.status_code == 201
    dataset_id = dataset.json()["item"]["id"]
    case_payload = {
        "caseKey": "case-1",
        "storeId": DB_STORE_A,
        "expectedOutputRef": "output:case-1",
        "requiredEvents": ["agent.run"],
    }
    curated = client.post(
        f"/v1/evals/datasets/{dataset_id}/cases",
        headers=_auth("owner-a"),
        json=case_payload,
    )
    forged = client.post(
        f"/v1/evals/datasets/{dataset_id}/cases",
        headers=_auth("owner-a"),
        json=case_payload
        | {"caseKey": "case-forged", "inputRef": "sha256:attacker", "metrics": {}},
    )
    cross_store = client.post(
        f"/v1/evals/datasets/{dataset_id}/cases",
        headers=_auth("owner-a"),
        json=case_payload | {"caseKey": "case-cross-store", "storeId": DB_STORE_B},
    )
    cross_tenant = client.post(
        f"/v1/evals/datasets/{dataset_id}/cases",
        headers=_auth("owner-b"),
        json=case_payload | {"caseKey": "case-cross-tenant", "storeId": DB_STORE_B},
    )
    assert curated.status_code == 201
    assert "input_ref" not in curated.json()["item"]
    assert forged.status_code == 422
    assert cross_store.status_code == 403
    assert cross_tenant.status_code == 422
    sensor = CapabilitySensorRegistry(PostgresStateRepository(app_conn_factory)).resolve("mon03")
    assert sensor is not None
    expected_input_ref = golden_observation_ref(
        sensor.observe(
            make_identity(tenant_id=DB_TENANT_A, store_id=DB_STORE_A),
            GucTenantScope(DB_TENANT_A),
        )
    )
    frozen_case = pg_admin.execute(
        "SELECT c.input_ref,s.store_id::text,s.input_ref_acl "
        "FROM eval_golden_cases AS c JOIN eval_golden_case_scopes AS s "
        "ON s.tenant_id=c.tenant_id AND s.golden_case_id=c.id "
        "WHERE c.tenant_id=%s AND c.dataset_id=%s",
        (DB_TENANT_A, dataset_id),
    ).fetchone()
    assert frozen_case == {
        "input_ref": expected_input_ref,
        "store_id": DB_STORE_A,
        "input_ref_acl": f"store:{DB_STORE_A}:read",
    }
    payload = {
        "datasetId": dataset_id,
        "candidateVersion": "candidate-v1",
        "idempotencyKey": "golden-request:1",
    }

    created = client.post("/v1/evals/runs", headers=_auth("owner-a"), json=payload)
    replay = client.post("/v1/evals/runs", headers=_auth("owner-a"), json=payload)
    denied = client.post("/v1/evals/runs", headers=_auth("staff-a"), json=payload)
    foreign = client.get(
        f"/v1/evals/runs/{created.json()['item']['job_id']}", headers=_auth("owner-b")
    )

    assert created.status_code == replay.status_code == 202
    assert created.json()["item"]["job_id"] == replay.json()["item"]["job_id"]
    assert created.json()["item"]["evaluator_version"] == "trajectory-grader:v1"
    assert denied.status_code == 403
    assert foreign.status_code == 404
    row = pg_admin.execute(
        "SELECT status,evaluator_version,request_digest FROM golden_eval_jobs WHERE tenant_id=%s",
        (DB_TENANT_A,),
    ).fetchone()
    assert row["status"] == "queued" and row["evaluator_version"] == "trajectory-grader:v1"
    assert len(row["request_digest"]) == 64

    jobs = PostgresGoldenEvalJobStore(app_conn_factory)
    claimed = jobs.claim_next(tenant_id=DB_TENANT_A, worker_id="eval-worker")
    assert claimed is not None and claimed["attempts"] == 1
    assert jobs.claim_next(tenant_id=DB_TENANT_B, worker_id="foreign-worker") is None
    assert (
        jobs.fail(
            tenant_id=DB_TENANT_A,
            job_id=str(claimed["job_id"]),
            worker_id="eval-worker",
            error_code="provider_error",
            retryable=True,
        )
        == "retrying"
    )
    reclaimed = jobs.claim_next(tenant_id=DB_TENANT_A, worker_id="eval-worker-2")
    assert reclaimed is not None and reclaimed["attempts"] == 2
    eval_run_id = str(uuid4())
    with pytest.raises(CheckViolation, match="matching server evidence"):
        jobs.complete(
            tenant_id=DB_TENANT_A,
            job_id=str(reclaimed["job_id"]),
            worker_id="eval-worker-2",
            eval_run_id=eval_run_id,
        )
    evidence_ref = f"eval-evidence:{eval_run_id}"
    pg_admin.execute(
        "INSERT INTO eval_runs("
        "id,tenant_id,capability,candidate_version,dataset_id,passed,total,lower_bound,"
        "verdict,evaluator_version,promotion_metrics,server_generated,trajectory_complete,"
        "evidence_ref) VALUES (%s,%s,'mon03','candidate-v1',%s,1,1,0.2,'no_go',"
        "'trajectory-grader:v1',%s,true,true,%s)",
        (
            eval_run_id,
            DB_TENANT_A,
            dataset_id,
            Jsonb(_stored_metrics(successes=1)),
            evidence_ref,
        ),
    )
    pg_admin.execute(
        "INSERT INTO eval_run_evidence("
        "id,tenant_id,eval_run_id,dataset_id,candidate_version,grader_version,"
        "case_count,passed_count,trajectory_digest,evidence_ref) VALUES "
        "(%s,%s,%s,%s,'candidate-v1','trajectory-grader:v1',1,1,%s,%s)",
        (str(uuid4()), DB_TENANT_A, eval_run_id, dataset_id, "b" * 64, evidence_ref),
    )
    jobs.complete(
        tenant_id=DB_TENANT_A,
        job_id=str(reclaimed["job_id"]),
        worker_id="eval-worker-2",
        eval_run_id=eval_run_id,
    )
    completed = jobs.get(tenant_id=DB_TENANT_A, job_id=str(reclaimed["job_id"]))
    assert completed is not None and completed["status"] == "completed"


@pytest.mark.security
def test_golden_curation_supports_live_canary_and_global_admin_store_scope(client, pg_admin):
    for version, status, prefix in (
        ("known-good-v1", "known_good", "known"),
        ("candidate-v1", "candidate", "candidate"),
    ):
        response = client.post(
            "/v1/evals/model-versions",
            headers=_auth("owner-a"),
            json=_model_payload(version, status, prefix),
        )
        assert response.status_code == 201
    pg_admin.execute(
        "UPDATE model_versions SET traffic_percent=95 WHERE tenant_id=%s "
        "AND capability='mon03' AND version='known-good-v1'",
        (DB_TENANT_A,),
    )
    pg_admin.execute(
        "UPDATE model_versions SET status='canary',traffic_percent=5 WHERE tenant_id=%s "
        "AND capability='mon03' AND version='candidate-v1'",
        (DB_TENANT_A,),
    )
    store_a2 = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
        (store_a2, DB_TENANT_A),
    )
    pg_admin.execute(
        "UPDATE tenant_memberships SET store_id=NULL WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, _OWNER_A),
    )
    dataset = _create_dataset(client)
    assert dataset.status_code == 201
    dataset_id = dataset.json()["item"]["id"]
    payload = {
        "caseKey": "global-owner-case",
        "storeId": store_a2,
        "expectedOutputRef": "output:global-owner",
        "requiredEvents": ["agent.run"],
    }

    curated = client.post(
        f"/v1/evals/datasets/{dataset_id}/cases",
        headers=_auth("owner-a"),
        json=payload,
    )
    foreign_store = client.post(
        f"/v1/evals/datasets/{dataset_id}/cases",
        headers=_auth("owner-a"),
        json=payload | {"caseKey": "foreign", "storeId": DB_STORE_B},
    )

    assert curated.status_code == 201
    assert curated.json()["item"]["store_id"] == store_a2
    assert foreign_store.status_code == 403


def test_eval_promotion_approval_and_canary_rollback_are_durable(client, pg_admin):
    proposal_id, _ = _create_eligible_proposal(client, pg_admin)

    assert (
        client.post(
            f"/v1/evals/promotions/{proposal_id}/decision",
            headers=_auth("staff-a"),
            json={"decision": "approve", "reason": "권한 없음"},
        ).status_code
        == 403
    )
    self_approval = client.post(
        f"/v1/evals/promotions/{proposal_id}/decision",
        headers=_auth("owner-a"),
        json={"decision": "approve", "reason": "offline eval 통과"},
    )
    assert self_approval.status_code == 422
    approved = client.post(
        f"/v1/evals/promotions/{proposal_id}/decision",
        headers=_auth("reviewer-a"),
        json={"decision": "approve", "reason": "independent checker approval"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    approved_traffic = {
        row["version"]: (row["status"], row["traffic_percent"])
        for row in pg_admin.execute(
            "SELECT version,status,traffic_percent FROM model_versions "
            "WHERE tenant_id=%s AND capability='mon03'",
            (DB_TENANT_A,),
        )
    }
    assert approved_traffic == {
        "candidate-v1": ("canary", 5),
        "known-good-v1": ("known_good", 95),
    }
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM autonomy_state "
            "WHERE tenant_id=%s AND capability='mon03'",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 0
    )

    forged = client.post(
        f"/v1/evals/promotions/{proposal_id}/canary",
        headers=_auth("owner-a"),
        json={
            "metrics": {"samples": 10, "successes": 10, "errors": 0, "averageCostKrw": 100},
            "policy": {
                "minSamples": 30,
                "minSuccessRate": 0.9,
                "maxErrorRate": 0.05,
                "maxAverageCostKrw": 5000,
                "rolloutStepPercent": 25,
            },
        },
    )
    assert forged.status_code == 422

    hold_evidence = _canary_evidence(
        pg_admin,
        rollout_percent=5,
        samples=10,
        successes=10,
        errors=0,
    )
    hold = client.post(
        f"/v1/evals/promotions/{proposal_id}/canary",
        headers=_auth("owner-a"),
        json=hold_evidence,
    )
    assert hold.status_code == 200
    assert hold.json()["status"] == "hold"
    replayed_hold = client.post(
        f"/v1/evals/promotions/{proposal_id}/canary",
        headers=_auth("owner-a"),
        json=hold_evidence,
    )
    assert replayed_hold.status_code == 409

    promote_evidence = _canary_evidence(
        pg_admin,
        rollout_percent=5,
        samples=100,
        successes=98,
        errors=1,
    )
    promoted = client.post(
        f"/v1/evals/promotions/{proposal_id}/canary",
        headers=_auth("owner-a"),
        json=promote_evidence,
    )
    assert promoted.status_code == 200
    assert promoted.json()["status"] == "promote"
    assert promoted.json()["rollout_percent"] == 30
    stale_replay = client.post(
        f"/v1/evals/promotions/{proposal_id}/canary",
        headers=_auth("owner-a"),
        json=promote_evidence,
    )
    assert stale_replay.status_code == 422

    rolled_back = client.post(
        f"/v1/evals/promotions/{proposal_id}/canary",
        headers=_auth("owner-a"),
        json=_canary_evidence(
            pg_admin,
            rollout_percent=30,
            samples=100,
            successes=70,
            errors=20,
        ),
    )
    assert rolled_back.status_code == 200
    assert rolled_back.json()["status"] == "rollback"
    versions = {
        row["version"]: (row["status"], row["traffic_percent"])
        for row in pg_admin.execute(
            "SELECT version, status, traffic_percent FROM model_versions "
            "WHERE tenant_id=%s AND capability='mon03'",
            (DB_TENANT_A,),
        )
    }
    assert versions == {
        "candidate-v1": ("rolled_back", 0),
        "known-good-v1": ("known_good", 100),
    }
    assert (
        pg_admin.execute(
            "SELECT level FROM autonomy_state WHERE tenant_id=%s AND capability='mon03'",
            (DB_TENANT_A,),
        ).fetchone()["level"]
        == 1
    )
    decisions = [
        row["decision"]
        for row in pg_admin.execute(
            "SELECT decision FROM promotion_decisions WHERE tenant_id=%s",
            (DB_TENANT_A,),
        )
    ]
    assert decisions.count("approved") == 2
    assert decisions.count("rollback") == 1


def test_system_reconciler_consumes_fixed_stage_window_and_closes_full_rollout(
    client, pg_admin, app_conn_factory
):
    proposal_id, _ = _create_eligible_proposal(client, pg_admin)
    approved = client.post(
        f"/v1/evals/promotions/{proposal_id}/decision",
        headers=_auth("reviewer-a"),
        json={"decision": "approve", "reason": "server eval passed"},
    )
    assert approved.status_code == 200

    baseline = RuntimeVariant(
        variant_ref="known-good-v1",
        graph_version="known-graph",
        executable_digest="sha256:" + ("1" * 64),
        prompt_version="known-prompt",
        agent_version="known-agent",
        model_name="model:test",
        tool_registry_version="known-tools",
        model_policy_version="known-model-policy",
        policy_version="known-policy",
        okf_commit_sha="known-okf",
        ruleset_version="known-rules",
    )
    candidate = RuntimeVariant(
        variant_ref="candidate-v1",
        graph_version="candidate-graph",
        executable_digest="sha256:" + ("1" * 64),
        prompt_version="candidate-prompt",
        agent_version="candidate-agent",
        model_name="model:test",
        tool_registry_version="candidate-tools",
        model_policy_version="candidate-model-policy",
        policy_version="candidate-policy",
        okf_commit_sha="candidate-okf",
        ruleset_version="candidate-rules",
    )
    identity = None
    for _ in range(1_000):
        run_id = str(uuid4())
        routed = choose_runtime_variant(
            tenant_id=DB_TENANT_A,
            run_id=run_id,
            capability="mon03",
            baseline=baseline,
            candidate=candidate,
            rollout_percent=5,
            salt_version="test-canary-v1",
        )
        if routed.assignment == "candidate":
            identity = make_identity(
                tenant_id=DB_TENANT_A,
                store_id=DB_STORE_A,
                actor_id="owner-a",
                actor_role="owner",
                session_id=f"session:{run_id}",
                thread_id=f"thread:{run_id}",
                run_id=run_id,
                trace_id=f"trace:{run_id}",
                event_id=f"event:{run_id}",
                idempotency_key=f"idem:{run_id}",
                graph_version=candidate.graph_version,
                prompt_version=candidate.prompt_version,
                agent_version=candidate.agent_version,
                model_name=candidate.model_name,
                tool_registry_version=candidate.tool_registry_version,
                model_policy_version=candidate.model_policy_version,
                policy_version=candidate.policy_version,
                okf_commit_sha=candidate.okf_commit_sha,
                ruleset_version=candidate.ruleset_version,
            )
            break
    assert identity is not None
    policy_snapshot = make_policy(
        tenant_id=DB_TENANT_A,
        policy_version=candidate.policy_version,
        tool_registry_version=candidate.tool_registry_version,
        model_policy_version=candidate.model_policy_version,
        allowed_models=(candidate.model_name,),
    )
    scope = GucTenantScope(DB_TENANT_A)
    PostgresRunStateStore(app_conn_factory).create(
        identity,
        policy_snapshot,
        scope,
        capability="mon03",
    )
    PostgresRuntimeCanaryAllocator(app_conn_factory).freeze(
        identity,
        capability="mon03",
        baseline=baseline,
        candidate=candidate,
        rollout_percent=5,
        salt_version="test-canary-v1",
    )
    baseline_ref = "model-version:known-good-v1"
    pg_admin.execute(
        "INSERT INTO agent_trace_baselines("
        "id,tenant_id,capability,baseline_ref,revision,required_events_by_path) "
        "VALUES (%s,%s,'mon03',%s,1,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            baseline_ref,
            Jsonb({"sync_success": ["trace.persist"]}),
        ),
    )
    pg_admin.execute(
        "INSERT INTO agent_trajectory_events("
        "id,tenant_id,run_id,trace_id,session_id,capability,event_seq,event_name,"
        "span_id,parent_span_id,occurred_at,graph_version,prompt_version,agent_version,"
        "model_name,tool_registry_version,model_policy_version,policy_version,"
        "policy_snapshot_hash,redaction_policy_ref,trace_policy_ref,data_class,"
        "retention_class,payload_ref,payload_ref_acl,cost_ref,eval_ref,baseline_ref) "
        "VALUES (%s,%s,%s,%s,%s,'mon03',1,'trace.persist',%s,NULL,now(),"
        "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'internal','standard',NULL,NULL,NULL,NULL,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            identity.run_id,
            identity.trace_id,
            identity.session_id,
            f"span:{identity.run_id}",
            candidate.graph_version,
            candidate.prompt_version,
            candidate.agent_version,
            candidate.model_name,
            candidate.tool_registry_version,
            candidate.model_policy_version,
            candidate.policy_version,
            policy_snapshot.snapshot_hash,
            policy_snapshot.redaction_policy_ref,
            policy_snapshot.trace_policy_ref,
            baseline_ref,
        ),
    )
    pg_admin.execute(
        "UPDATE graph_runs SET status='completed' WHERE tenant_id=%s AND run_id=%s",
        (DB_TENANT_A, identity.run_id),
    )
    decided_at = pg_admin.execute(
        "SELECT decided_at FROM promotion_proposals WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, proposal_id),
    ).fetchone()["decided_at"]
    service = PostgresEvalPromotionService(
        app_conn_factory, artifact_resolver=_test_artifact_resolver()
    )
    not_yet_due = PostgresRuntimeCanaryReconciler(
        app_conn_factory,
        evaluate_canary=service.evaluate_canary_system,
        policy=CanaryPolicy(1, 0.90, 0.05, 5_000, 95),
        window_size=timedelta(hours=1),
        clock=lambda: decided_at.astimezone(UTC) + timedelta(minutes=59),
    )
    assert not_yet_due.reconcile_tenant(DB_TENANT_A) == ()
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM runtime_canary_evidence "
            "WHERE tenant_id=%s AND candidate_version='candidate-v1'",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 0
    )
    reconciler = PostgresRuntimeCanaryReconciler(
        app_conn_factory,
        evaluate_canary=service.evaluate_canary_system,
        policy=CanaryPolicy(1, 0.90, 0.05, 5_000, 95),
        window_size=timedelta(hours=1),
        clock=lambda: decided_at.astimezone(UTC) + timedelta(hours=2),
    )

    result = reconciler.reconcile_tenant(DB_TENANT_A)
    assert len(result) == 1
    assert (result[0].action, result[0].rollout_percent) == ("promote", 100)
    assert reconciler.reconcile_tenant(DB_TENANT_A) == ()
    versions = {
        row["version"]: (row["status"], row["traffic_percent"])
        for row in pg_admin.execute(
            "SELECT version,status,traffic_percent FROM model_versions "
            "WHERE tenant_id=%s AND capability='mon03'",
            (DB_TENANT_A,),
        )
    }
    assert versions == {
        "candidate-v1": ("known_good", 100),
        "known-good-v1": ("rolled_back", 0),
    }
    assert (
        pg_admin.execute(
            "SELECT level FROM autonomy_state WHERE tenant_id=%s AND capability='mon03'",
            (DB_TENANT_A,),
        ).fetchone()["level"]
        == 2
    )
    consumption = pg_admin.execute(
        "SELECT action,actor_id,rollout_before,rollout_after "
        "FROM runtime_canary_evidence_consumptions WHERE tenant_id=%s",
        (DB_TENANT_A,),
    ).fetchone()
    assert consumption == {
        "action": "promote",
        "actor_id": "system:runtime-canary",
        "rollout_before": 5,
        "rollout_after": 100,
    }
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B).apply(conn)
        assert (
            conn.execute("SELECT evidence_ref FROM runtime_canary_evidence_consumptions").fetchall()
            == []
        )
    next_run = PostgresRuntimeCanaryAllocator(app_conn_factory).plan_from_registry(
        tenant_id=DB_TENANT_A,
        run_id=str(uuid4()),
        capability="mon03",
        salt_version="next-generation-v1",
    )
    assert (next_run.assignment, next_run.selected.variant_ref) == (
        "baseline",
        "candidate-v1",
    )


def test_eval_attestation_is_authenticated_append_only_and_idempotent(
    client, app_conn_factory, pg_admin
):
    created = client.post(
        "/v1/evals/attestations",
        headers=_auth("reviewer-a"),
        json=_attestation_payload(),
    )
    assert created.status_code == 201
    item = created.json()["item"]
    assert created.json()["status"] == "created"
    assert item["reviewer_id"] == _REVIEWER_A
    assert item["reviewer_role"] == "owner"
    assert item["reviewed_at"]
    assert item["evidence_ref"] == "review-evidence:holdout-2026-07"
    assert item["evidence_digest"] == "e" * 64

    replay = client.post(
        "/v1/evals/attestations",
        headers=_auth("reviewer-a"),
        json=_attestation_payload(),
    )
    assert replay.status_code == 201
    assert replay.json()["status"] == "replayed"
    assert replay.json()["item"]["id"] == item["id"]
    conflict = _attestation_payload()
    conflict["evidenceDigest"] = "f" * 64
    assert (
        client.post(
            "/v1/evals/attestations",
            headers=_auth("reviewer-a"),
            json=conflict,
        ).status_code
        == 409
    )
    ref_conflict = _attestation_payload()
    ref_conflict["evidenceRef"] = "review-evidence:substituted"
    assert (
        client.post(
            "/v1/evals/attestations",
            headers=_auth("reviewer-a"),
            json=ref_conflict,
        ).status_code
        == 409
    )
    forged = {**_attestation_payload(), "reviewerId": _OWNER_A}
    assert (
        client.post(
            "/v1/evals/attestations",
            headers=_auth("reviewer-a"),
            json=forged,
        ).status_code
        == 422
    )
    invalid_ref = _attestation_payload(idempotency_key="attestation:invalid-ref")
    invalid_ref["evidenceRef"] = "inline evidence"
    assert (
        client.post(
            "/v1/evals/attestations",
            headers=_auth("reviewer-a"),
            json=invalid_ref,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/evals/attestations",
            headers=_auth("staff-a"),
            json=_attestation_payload(idempotency_key="attestation:staff"),
        ).status_code
        == 403
    )
    tenant_b = client.post(
        "/v1/evals/attestations",
        headers=_auth("owner-b"),
        json=_attestation_payload(),
    )
    assert tenant_b.status_code == 201
    assert tenant_b.json()["item"]["id"] != item["id"]
    assert tenant_b.json()["item"]["reviewer_id"] == _OWNER_B

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B).apply(conn)
        rows = conn.execute("SELECT id::text FROM eval_candidate_attestations").fetchall()
        assert rows == [(tenant_b.json()["item"]["id"],)]
    with pytest.raises(InsufficientPrivilege, match="append-only"):
        pg_admin.execute(
            "UPDATE eval_candidate_attestations SET evidence_digest=%s WHERE id=%s",
            ("a" * 64, item["id"]),
        )
    with pytest.raises(InsufficientPrivilege, match="append-only"):
        pg_admin.execute("DELETE FROM eval_candidate_attestations WHERE id=%s", (item["id"],))


def test_runtime_feedback_is_store_bound_append_only_and_idempotent(
    client, app_conn_factory, pg_admin
):
    identity = _create_feedback_run(app_conn_factory)
    payload = {
        "storeId": DB_STORE_A,
        "sourceRunId": identity.run_id,
        "traceId": identity.trace_id,
        "kind": "corrected",
        "feedbackSource": "explicit",
        "feedbackKey": "user_correction",
        "evidenceRef": "feedback:correction-1",
        "idempotencyKey": "feedback:correction-1",
    }
    created = client.post("/v1/evals/feedback-events", headers=_auth("owner-a"), json=payload)
    assert created.status_code == 201
    item = created.json()["item"]
    assert created.json()["status"] == "created"
    assert item["actor_id"] == _OWNER_A
    assert item["store_id"] == DB_STORE_A
    assert item["source_run_id"] == identity.run_id
    assert item["candidate_version"] is None

    replay = client.post("/v1/evals/feedback-events", headers=_auth("owner-a"), json=payload)
    assert replay.status_code == 201
    assert replay.json()["status"] == "replayed"
    assert replay.json()["item"]["id"] == item["id"]
    conflict = {**payload, "kind": "accepted"}
    assert (
        client.post(
            "/v1/evals/feedback-events",
            headers=_auth("owner-a"),
            json=conflict,
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/v1/evals/feedback-events",
            headers=_auth("owner-b"),
            json=payload,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/v1/evals/feedback-events",
            headers=_auth("stale-a"),
            json=payload,
        ).status_code
        == 403
    )

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B).apply(conn)
        assert conn.execute("SELECT id FROM runtime_feedback_events").fetchall() == []
    with pytest.raises(InsufficientPrivilege, match="append-only"):
        pg_admin.execute(
            "UPDATE runtime_feedback_events SET kind='accepted' WHERE id=%s",
            (item["id"],),
        )
    with pytest.raises(InsufficientPrivilege, match="append-only"):
        pg_admin.execute("DELETE FROM runtime_feedback_events WHERE id=%s", (item["id"],))


def test_eval_dataset_gate_lifecycle_and_tenant_rls(client, app_conn_factory, pg_admin):
    rejected = {
        "capability": "mon03",
        "tag": "untrusted-client-gates",
        "asOf": "2026-07-13T00:00:00Z",
        "snapshotBase64": base64.b64encode(_DATASET_SNAPSHOT).decode(),
        "candidates": [
            {
                "traceId": "trace:untrusted",
                "inputsRef": "object://eval/input",
                "expectedRef": "object://eval/expected",
                "smeApproved": True,
                "redactionApplied": True,
                "assertionEvalPassed": True,
            }
        ],
    }
    assert (
        client.post("/v1/evals/datasets", headers=_auth("owner-a"), json=rejected).status_code
        == 422
    )
    attestation = _create_attestation(client)
    assert (
        client.post(
            "/v1/evals/datasets",
            headers=_auth("staff-a"),
            json=_dataset_payload(str(attestation["id"])),
        ).status_code
        == 403
    )

    dataset = client.post(
        "/v1/evals/datasets",
        headers=_auth("owner-a"),
        json=_dataset_payload(str(attestation["id"])),
    )
    assert dataset.status_code == 201
    dataset_id = dataset.json()["item"]["id"]
    assert dataset.json()["item"]["attestation_ref"] == attestation["id"]
    mismatched = _dataset_payload(str(attestation["id"]))
    mismatched["tag"] = "snapshot-substitution"
    mismatched["snapshotBase64"] = base64.b64encode(b"different snapshot").decode()
    assert (
        client.post(
            "/v1/evals/datasets",
            headers=_auth("owner-a"),
            json=mismatched,
        ).status_code
        == 422
    )
    cross_tenant = _dataset_payload(str(attestation["id"]))
    cross_tenant["tag"] = "cross-tenant-attestation"
    assert (
        client.post(
            "/v1/evals/datasets",
            headers=_auth("owner-b"),
            json=cross_tenant,
        ).status_code
        == 404
    )
    with pytest.raises(InsufficientPrivilege, match="immutable fields"):
        pg_admin.execute(
            "UPDATE eval_datasets SET attestation_id=NULL WHERE tenant_id=%s AND id=%s",
            (DB_TENANT_A, dataset_id),
        )
    with app_conn_factory() as conn:
        with pytest.raises(CheckViolation, match="attestation is required"), conn.transaction():
            GucTenantScope(DB_TENANT_A, actor_id=_OWNER_A, actor_role="owner").apply(conn)
            conn.execute(
                "INSERT INTO eval_datasets("
                "id,tenant_id,capability,version,sha256,as_of,redacted) "
                "VALUES (%s,%s,'mon03','unattested',%s,now(),true)",
                (str(uuid4()), DB_TENANT_A, "a" * 64),
            )
    listed = client.get("/v1/evals/datasets", headers=_auth("owner-a"))
    assert listed.status_code == 200
    assert listed.json()["items"][0]["sha256"]
    assert "snapshot" not in listed.json()["items"][0]
    assert "candidates" not in listed.json()["items"][0]
    assert client.get("/v1/evals/datasets", headers=_auth("owner-b")).json()["items"] == []
    assert (
        client.post(
            f"/v1/evals/datasets/{dataset_id}/tombstone",
            headers=_auth("owner-b"),
            json={"reason": "다른 테넌트"},
        ).status_code
        == 404
    )

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B).apply(conn)
        assert conn.execute("SELECT id FROM eval_datasets").fetchall() == []
        assert conn.execute("SELECT id FROM promotion_proposals").fetchall() == []

    tombstoned = client.post(
        f"/v1/evals/datasets/{dataset_id}/tombstone",
        headers=_auth("owner-a"),
        json={"reason": "consent withdrawal"},
    )
    assert tombstoned.status_code == 200
    assert tombstoned.json()["item"]["tombstoned_at"] is not None


def test_server_below_threshold_eval_never_creates_a_pending_promotion(client, pg_admin):
    assert (
        client.post(
            "/v1/evals/model-versions",
            headers=_auth("owner-a"),
            json=_model_payload("known-good-v1", "known_good", "known"),
        ).status_code
        == 201
    )
    candidate_bundle = _bundle("candidate")
    assert (
        client.post(
            "/v1/evals/model-versions",
            headers=_auth("owner-a"),
            json={
                "capability": "mon03",
                "version": "candidate-v1",
                "modelName": "model:candidate",
                "status": "candidate",
                "bundle": candidate_bundle,
            },
        ).status_code
        == 201
    )
    dataset = _create_dataset(client)
    eval_run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO eval_runs("
        "id,tenant_id,capability,candidate_version,dataset_id,passed,total,"
        "lower_bound,verdict,evaluator_version,promotion_metrics) VALUES "
        "(%s,%s,'mon03','candidate-v1',%s,40,50,0.67,'no_go','evaluator-v1',%s)",
        (
            eval_run_id,
            DB_TENANT_A,
            dataset.json()["item"]["id"],
            Jsonb(_stored_metrics(successes=40)),
        ),
    )
    proposal = client.post(
        "/v1/evals/promotions",
        headers=_auth("owner-a"),
        json={"evalRunId": eval_run_id, **_promotion_context(candidate_bundle)},
    )
    assert proposal.status_code == 200
    assert proposal.json()["status"] == "not_eligible"
    assert proposal.json()["item"] is None
    assert (
        pg_admin.execute("SELECT count(*) AS count FROM promotion_proposals").fetchone()["count"]
        == 0
    )


def test_approval_fails_closed_when_pinned_candidate_is_unavailable(client, pg_admin):
    proposal_id, _ = _create_eligible_proposal(client, pg_admin)
    pg_admin.execute(
        "UPDATE model_versions SET status='rolled_back' "
        "WHERE tenant_id=%s AND capability='mon03' AND version='candidate-v1'",
        (DB_TENANT_A,),
    )
    unavailable = client.post(
        f"/v1/evals/promotions/{proposal_id}/decision",
        headers=_auth("reviewer-a"),
        json={"decision": "approve", "reason": "must fail closed"},
    )
    assert unavailable.status_code == 409
    assert unavailable.json()["detail"] == "version_unavailable"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM autonomy_state "
            "WHERE tenant_id=%s AND capability='mon03'",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 0
    )


def test_database_status_cannot_promote_bundle_absent_from_deployment_manifest(client, pg_admin):
    proposal_id, _ = _create_eligible_proposal(client, pg_admin)
    pg_admin.execute(
        "UPDATE model_versions SET version_bundle="
        "jsonb_set(version_bundle,'{graph_version}',to_jsonb('rogue-graph'::text)) "
        "WHERE tenant_id=%s AND capability='mon03' AND version='candidate-v1'",
        (DB_TENANT_A,),
    )
    pg_admin.execute(
        "UPDATE promotion_proposals SET candidate_bundle="
        "jsonb_set(candidate_bundle,'{graph_version}',to_jsonb('rogue-graph'::text)) "
        "WHERE tenant_id=%s AND id=%s",
        (DB_TENANT_A, proposal_id),
    )

    response = client.post(
        f"/v1/evals/promotions/{proposal_id}/decision",
        headers=_auth("reviewer-a"),
        json={"decision": "approve", "reason": "DB status is not an artifact"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "version_unavailable"
    rows = pg_admin.execute(
        "SELECT status,traffic_percent FROM model_versions WHERE tenant_id=%s "
        "AND capability='mon03' ORDER BY version",
        (DB_TENANT_A,),
    ).fetchall()
    assert rows == [
        {"status": "candidate", "traffic_percent": 0},
        {"status": "known_good", "traffic_percent": 100},
    ]
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM promotion_decisions WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 0
    )


# --- frozen-artifact 결속 게이트 (진단 #21 위생 항목) ---------------------------------
# `propose`는 runtime_identity·policy_snapshot이 **실제로 평가된 candidate 번들**과
# 일치하는지 세 갈래로 검사한다. 이 값들은 전부 클라이언트가 body로 보낸다. 그런데 세
# 분기 모두 네거티브 테스트가 없어, 결속 블록을 통째로 지우거나 _BUNDLE_FIELDS에서 필드
# 하나를 떨어뜨려도 스위트가 green이었다 — 평가되지 않은 아티팩트로의 승격이 조용히 열린다.


@pytest.mark.parametrize(
    "field",
    [
        "graphVersion",
        "executableDigest",
        "promptVersion",
        "agentVersion",
        "toolRegistryVersion",
        "modelPolicyVersion",
        "policyVersion",
        "okfCommitSha",
        "rulesetVersion",
    ],
)
def test_promotion_rejects_a_runtime_bundle_that_diverges_from_the_evaluated_candidate(
    client, pg_admin, field
):
    """번들 필드가 하나라도 어긋나면 거부한다 — 평가된 것과 다른 것을 승격할 수 없다."""
    eval_run_id, candidate_bundle, _ = _seed_eligible_run(client, pg_admin)
    context = _promotion_context(candidate_bundle)
    runtime = dict(context["runtime"])  # type: ignore[arg-type]
    runtime[field] = runtime[field] + ":tampered"
    context["runtime"] = runtime

    response = client.post(
        "/v1/evals/promotions",
        headers=_auth("owner-a"),
        json={"evalRunId": eval_run_id, **context},
    )

    assert response.status_code == 422, f"{field} 불일치가 통과했다"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM promotion_proposals WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 0
    )


def test_promotion_rejects_a_runtime_model_that_diverges_from_the_evaluated_candidate(
    client, pg_admin
):
    """번들이 같아도 모델 경로가 다르면 거부한다 — 평가 결과가 그 모델의 것이 아니다."""
    eval_run_id, candidate_bundle, _ = _seed_eligible_run(client, pg_admin)
    context = _promotion_context(candidate_bundle)
    runtime = dict(context["runtime"])  # type: ignore[arg-type]
    runtime["modelName"] = "model:something-else"
    context["runtime"] = runtime

    response = client.post(
        "/v1/evals/promotions",
        headers=_auth("owner-a"),
        json={"evalRunId": eval_run_id, **context},
    )

    assert response.status_code == 422
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM promotion_proposals WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 0
    )


@pytest.mark.parametrize("field", ["policyVersion", "toolRegistryVersion", "modelPolicyVersion"])
def test_promotion_rejects_a_policy_snapshot_that_diverges_from_the_evaluated_candidate(
    client, pg_admin, field
):
    """정책 스냅샷이 평가 시점과 다르면 거부한다 — 다른 정책 아래의 평가 결과다."""
    eval_run_id, candidate_bundle, _ = _seed_eligible_run(client, pg_admin)
    context = _promotion_context(candidate_bundle)
    snapshot = dict(context["policySnapshot"])  # type: ignore[arg-type]
    snapshot[field] = str(snapshot[field]) + ":tampered"
    context["policySnapshot"] = snapshot

    response = client.post(
        "/v1/evals/promotions",
        headers=_auth("owner-a"),
        json={"evalRunId": eval_run_id, **context},
    )

    assert response.status_code == 422, f"policySnapshot.{field} 불일치가 통과했다"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM promotion_proposals WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 0
    )
