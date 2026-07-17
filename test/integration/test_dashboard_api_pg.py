"""PLAN_23 redacted dashboard overview on real PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.dashboard import PostgresDashboardService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-5555-5555-5555-555555555555"
_OWNER = "dashboard-owner"
_HQ = "dashboard-hq"
_MANAGER = "dashboard-manager"
_AUDITOR = "dashboard-auditor"
_STAFF = "dashboard-staff"
_MANAGER_B = "dashboard-manager-b"
_RUN_A1 = "10000000-0000-0000-0000-000000000001"
_RUN_A2 = "10000000-0000-0000-0000-000000000002"
_RUN_A_OTHER = "10000000-0000-0000-0000-000000000003"
_RUN_A_TENANT = "10000000-0000-0000-0000-000000000004"
_RUN_B = "20000000-0000-0000-0000-000000000001"
_APPROVAL_A = "30000000-0000-0000-0000-000000000001"
_APPROVAL_A2 = "30000000-0000-0000-0000-000000000002"
_APPROVAL_B = "30000000-0000-0000-0000-000000000003"
_EXECUTABLE_DIGEST = "sha256:" + ("1" * 64)


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name, biz_type, region) VALUES "
        "(%s,%s,'A1','cafe','seoul'), (%s,%s,'A2','restaurant','seoul'), "
        "(%s,%s,'B1','cafe','busan')",
        (DB_STORE_A, DB_TENANT_A, _STORE_A2, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _HQ, None, "hq_admin"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_B, _MANAGER_B, DB_STORE_B, "store_manager"),
    )
    for tenant_id, actor_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )

    runs = (
        (_RUN_A1, DB_TENANT_A, DB_STORE_A, "completed", "MON-03", "customer@example.com"),
        (_RUN_A2, DB_TENANT_A, DB_STORE_A, "running", "PEO-02", None),
        (_RUN_A_OTHER, DB_TENANT_A, _STORE_A2, "interrupted", "EXE-01", "raw stack"),
        (_RUN_A_TENANT, DB_TENANT_A, None, "completed", "CONTROL", None),
        (_RUN_B, DB_TENANT_B, DB_STORE_B, "completed", "MON-03", None),
    )
    for index, (run_id, tenant_id, store_id, status, capability, reason) in enumerate(runs):
        pg_admin.execute(
            "INSERT INTO graph_runs("
            "run_id, tenant_id, store_id, status, capability, termination_reason, created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (
                run_id,
                tenant_id,
                store_id,
                status,
                capability,
                reason,
                datetime(2026, 7, 13, 9, index, tzinfo=UTC),
            ),
        )

    approvals = (
        (_APPROVAL_A, DB_TENANT_A, DB_STORE_A, _RUN_A1, "R3"),
        (_APPROVAL_A2, DB_TENANT_A, _STORE_A2, _RUN_A_OTHER, "R2"),
        (_APPROVAL_B, DB_TENANT_B, DB_STORE_B, _RUN_B, "R4"),
    )
    for approval_id, tenant_id, store_id, run_id, risk in approvals:
        pg_admin.execute(
            "INSERT INTO approval_requests("
            "id, tenant_id, store_id, run_id, tool_call_id, requester_actor_id, "
            "required_role, action_risk_tier, target_kind, target_id, action_hash, "
            "preview_hash, idempotency_key, status) "
            "VALUES (%s,%s,%s,%s,%s,%s,'tenant',%s,'tool',%s,%s,%s,%s,'pending')",
            (
                approval_id,
                tenant_id,
                store_id,
                run_id,
                str(uuid4()),
                str(uuid4()),
                risk,
                f"target:{approval_id}",
                f"action-secret:{approval_id}",
                f"preview-secret:{approval_id}",
                f"approval:{approval_id}",
            ),
        )
    for approval_id, tenant_id, status in (
        (_APPROVAL_A, DB_TENANT_A, "pending"),
        (_APPROVAL_A2, DB_TENANT_A, "dispatched"),
        (_APPROVAL_B, DB_TENANT_B, "failed"),
    ):
        pg_admin.execute(
            "INSERT INTO outbox("
            "id, tenant_id, approval_request_id, idempotency_key, job_type, payload_ref, status) "
            "VALUES (%s,%s,%s,%s,'secret-job','payload://raw/never-expose',%s)",
            (str(uuid4()), tenant_id, approval_id, f"outbox:{approval_id}", status),
        )

    for tenant_id, store_id, risk, key in (
        (DB_TENANT_A, DB_STORE_A, "R2", "proposal-a"),
        (DB_TENANT_A, _STORE_A2, "R3", "proposal-a2"),
        (DB_TENANT_B, DB_STORE_B, "R4", "proposal-b"),
    ):
        pg_admin.execute(
            "INSERT INTO pending_writes("
            "id, tenant_id, store_id, kind, target, diff, proposer, rationale, status, "
            "actor_id, risk_tier, idempotency_key, preview_hash) "
            "VALUES (%s,%s,%s,'product_proposal','dashboard',%s,'actor','safe','pending',"
            "'actor',%s,%s,'proposal-preview-secret')",
            (
                str(uuid4()),
                tenant_id,
                store_id,
                Jsonb({"raw_payload": "never expose"}),
                risk,
                key,
            ),
        )

    for tenant_id, store_id, metric, value, minute in (
        (DB_TENANT_A, DB_STORE_A, "sales_krw", 300000, 1),
        (DB_TENANT_A, DB_STORE_A, "claims", 1, 1),
        (DB_TENANT_A, _STORE_A2, "sales_krw", 200000, 2),
        (DB_TENANT_B, DB_STORE_B, "sales_krw", 999999, 3),
    ):
        pg_admin.execute(
            "INSERT INTO store_metrics("
            "id, tenant_id, store_id, metric, value, measured_at, source_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s,'payload://metric/raw')",
            (
                str(uuid4()),
                tenant_id,
                store_id,
                metric,
                value,
                datetime(2026, 7, 13, 10, minute, tzinfo=UTC),
            ),
        )

    dataset_a, dataset_b = str(uuid4()), str(uuid4())
    pg_admin.execute(
        "INSERT INTO eval_datasets("
        "id, tenant_id, capability, version, sha256, as_of, redacted) VALUES "
        "(%s,%s,'MON-03','dataset-a',%s,%s,true), "
        "(%s,%s,'MON-03','dataset-b',%s,%s,true)",
        (
            dataset_a,
            DB_TENANT_A,
            "a" * 64,
            datetime(2026, 7, 13, tzinfo=UTC),
            dataset_b,
            DB_TENANT_B,
            "b" * 64,
            datetime(2026, 7, 13, tzinfo=UTC),
        ),
    )
    for tenant_id, version, status, traffic in (
        (DB_TENANT_A, "v1", "known_good", 0),
        (DB_TENANT_A, "v2", "candidate", 0),
        (DB_TENANT_A, "v3", "canary", 10),
        (DB_TENANT_B, "b-v1", "canary", 20),
    ):
        pg_admin.execute(
            "INSERT INTO model_versions("
            "id, tenant_id, capability, version, model_name, status, traffic_percent, "
            "version_bundle) VALUES (%s,%s,'MON-03',%s,'model:test',%s,%s,%s)",
            (
                str(uuid4()),
                tenant_id,
                version,
                status,
                traffic,
                Jsonb(
                    {
                        "secret": "hidden",
                        "executable_digest": "sha256:" + ("1" * 64),
                    }
                ),
            ),
        )
    eval_a, eval_b, baseline_eval_a = str(uuid4()), str(uuid4()), str(uuid4())
    pg_admin.execute(
        "INSERT INTO eval_runs("
        "id, tenant_id, capability, candidate_version, dataset_id, passed, total, "
        "lower_bound, verdict, evaluator_version, promotion_metrics) VALUES "
        "(%s,%s,'MON-03','v2',%s,99,100,0.95,'go','eval-secret',%s), "
        "(%s,%s,'MON-03','b-v1',%s,1,10,0.1,'no_go','eval-b',%s)",
        (
            eval_a,
            DB_TENANT_A,
            dataset_a,
            Jsonb({"raw": "hidden"}),
            eval_b,
            DB_TENANT_B,
            dataset_b,
            Jsonb({"raw": "hidden-b"}),
        ),
    )
    pg_admin.execute(
        "INSERT INTO eval_runs("
        "id, tenant_id, capability, candidate_version, dataset_id, passed, total, "
        "lower_bound, verdict, evaluator_version, promotion_metrics, created_at) VALUES "
        "(%s,%s,'MON-03','v1',%s,98,100,0.93,'go','eval-secret',%s,%s)",
        (
            baseline_eval_a,
            DB_TENANT_A,
            dataset_a,
            Jsonb({"raw": "hidden-baseline"}),
            datetime(2026, 7, 12, tzinfo=UTC),
        ),
    )
    experiment_id, evidence_id = str(uuid4()), str(uuid4())
    experiment_ref = f"eval-experiment:{'c' * 64}"
    review_ref = f"eval-experiment-review:{'e' * 64}"
    evidence_ref = f"eval-experiment-evidence:{'d' * 64}"
    pg_admin.execute(
        "INSERT INTO eval_experiment_specs("
        "id,tenant_id,capability,experiment_ref,spec_digest,dataset_id,dataset_sha256,"
        "evaluator_version,baseline_version,candidate_version,eligible_population_ref,"
        "eligible_population_digest,"
        "observation_started_at,observation_ended_at,min_sample_size,primary_metric,"
        "minimum_effect,max_safety_violations,max_cost_per_run_krw,max_p95_latency_ms,"
        "rollback_criterion,decision_owner,architecture_reviewer) VALUES "
        "(%s,%s,'MON-03',%s,%s,%s,%s,'eval-secret','v1','v2','population:dashboard',"
        "%s,%s,%s,50,'trajectory_success_rate',0.01,0,1000,1000,'rollback on regression',"
        "'dashboard-owner','dashboard-reviewer')",
        (
            experiment_id,
            DB_TENANT_A,
            experiment_ref,
            "c" * 64,
            dataset_a,
            "a" * 64,
            "b" * 64,
            datetime(2026, 7, 1, tzinfo=UTC),
            datetime(2026, 7, 13, tzinfo=UTC),
        ),
    )
    pg_admin.execute(
        "INSERT INTO eval_experiment_reviews("
        "id,tenant_id,experiment_id,reviewer_id,decision,rationale,attestation_digest,review_ref) "
        "VALUES (%s,%s,%s,'dashboard-reviewer','approved','dashboard fixture',%s,%s)",
        (str(uuid4()), DB_TENANT_A, experiment_id, "e" * 64, review_ref),
    )
    pg_admin.execute(
        "INSERT INTO eval_experiment_evidence("
        "id,tenant_id,experiment_id,baseline_eval_run_id,candidate_eval_run_id,"
        "baseline_passed,baseline_total,candidate_passed,candidate_total,primary_effect,"
        "candidate_wilson_lower,baseline_safety_violations,candidate_safety_violations,"
        "candidate_max_cost_per_run_krw,candidate_p95_latency_ms,primary_pass,safety_pass,"
        "cost_pass,latency_pass,verdict,source_digest,evidence_ref,review_ref) VALUES "
        "(%s,%s,%s,%s,%s,98,100,99,100,0.01,0.95,0,0,10,100,true,true,true,true,'go',"
        "%s,%s,%s)",
        (
            evidence_id,
            DB_TENANT_A,
            experiment_id,
            baseline_eval_a,
            eval_a,
            "d" * 64,
            evidence_ref,
            review_ref,
        ),
    )
    pg_admin.execute(
        "INSERT INTO promotion_proposals("
        "id, tenant_id, capability, eval_run_id, proposal_key, from_level, to_level, "
        "mutability_tier, candidate_version, known_good_version, candidate_bundle, "
        "known_good_bundle, runtime_identity, policy_snapshot, proposed_by, "
        "experiment_evidence_ref) "
        "VALUES (%s,%s,'MON-03',%s,'promotion-a','L1','L2','T1','v2','v1',"
        "%s,%s,%s,%s,'owner',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            eval_a,
                Jsonb(
                    {
                        "secret": "candidate",
                        "executable_digest": _EXECUTABLE_DIGEST,
                    }
                ),
                Jsonb(
                    {
                        "secret": "known-good",
                        "executable_digest": _EXECUTABLE_DIGEST,
                    }
                ),
                Jsonb(
                    {
                        "trace_id": "never expose",
                        "executable_digest": _EXECUTABLE_DIGEST,
                    }
                ),
            Jsonb({"secret_ref": "cred://never-expose"}),
            evidence_ref,
        ),
    )

    pg_admin.execute(
        "INSERT INTO tenant_policies("
        "tenant_id, monthly_model_budget_krw, max_runs_per_day, allowed_models, "
        "allowed_tools, connector_secret_refs) VALUES (%s,100000,10,%s,%s,%s)",
        (
            DB_TENANT_A,
            Jsonb(["model-a", "model-b"]),
            Jsonb(["tool-a"]),
            Jsonb({"pos": "cred://tenant-secret"}),
        ),
    )
    for tenant_id, store_id, automation_id, run_id in (
        (DB_TENANT_A, DB_STORE_A, "auto-a", "auto-run-a"),
        (DB_TENANT_A, _STORE_A2, "auto-a2", "auto-run-a2"),
        (DB_TENANT_A, None, "auto-tenant", "auto-run-tenant"),
        (DB_TENANT_B, DB_STORE_B, "auto-b", "auto-run-b"),
    ):
        pg_admin.execute(
            "INSERT INTO automation_inbox("
            "id, tenant_id, store_id, automation_id, run_id, trigger_kind, summary_ref) "
            "VALUES (%s,%s,%s,%s,%s,'event','payload://summary/never-expose')",
            (str(uuid4()), tenant_id, store_id, automation_id, run_id),
        )


@pytest.fixture
def client_context(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "hq": ProductIdentity(DB_TENANT_A, _HQ, "hq_admin"),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _MANAGER_B, "store_manager", DB_STORE_B),
    }
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            dashboard_service=PostgresDashboardService(app_conn_factory),
        )
    )
    return client, app_conn_factory


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_manager_and_hq_overviews_are_store_scoped_and_redacted(client_context):
    client, _ = client_context
    response = client.get(
        "/v1/dashboard/overview",
        headers=_auth("manager"),
        params={"storeId": DB_STORE_A, "runLimit": 10},
    )
    assert response.status_code == 200
    overview = response.json()["overview"]
    assert overview["redacted"] is True
    assert [store["id"] for store in overview["accessible_stores"]] == [DB_STORE_A]
    assert {run["run_id"] for run in overview["recent_runs"]} == {_RUN_A1, _RUN_A2}
    assert overview["pending_approvals"] == {
        "runtime": 1,
        "proposals": 1,
        "by_risk": {"R2": 1, "R3": 1},
    }
    assert overview["outbox_state_counts"] == {"pending": 1}
    assert [item["store_id"] for item in overview["latest_store_metrics"]] == [DB_STORE_A]
    assert overview["eval_canary"]["latest_evals"][0]["candidate_version"] == "v2"
    assert {item["version"] for item in overview["eval_canary"]["model_states"]} == {"v1", "v3"}
    assert overview["eval_canary"]["pending_promotion_count"] == 1
    assert overview["tenant_policy_quota"]["allowed_model_count"] == 2
    assert overview["tenant_policy_quota"]["allowed_tool_count"] == 1
    assert overview["pending_automation"] == {
        "total": 1,
        "by_store": {DB_STORE_A: 1},
    }
    forbidden = (
        "customer@example.com",
        "raw stack",
        "payload://raw/never-expose",
        "preview-secret",
        "action-secret",
        "cred://tenant-secret",
        "never expose",
        "trace_id",
        "connector_secret_refs",
    )
    assert not any(value in response.text for value in forbidden)

    hq = client.get("/v1/dashboard/overview", headers=_auth("hq"))
    assert hq.status_code == 200
    hq_overview = hq.json()["overview"]
    assert {store["id"] for store in hq_overview["accessible_stores"]} == {
        DB_STORE_A,
        _STORE_A2,
    }
    assert {run["run_id"] for run in hq_overview["recent_runs"]} == {
        _RUN_A1,
        _RUN_A2,
        _RUN_A_OTHER,
        _RUN_A_TENANT,
    }
    assert hq_overview["pending_approvals"]["runtime"] == 2
    assert hq_overview["pending_approvals"]["proposals"] == 2
    assert hq_overview["outbox_state_counts"] == {"dispatched": 1, "pending": 1}
    assert hq_overview["pending_automation"]["total"] == 3

    auditor = client.get(
        "/v1/dashboard/overview",
        headers=_auth("auditor"),
        params={"storeId": DB_STORE_A},
    )
    assert auditor.status_code == 200


def test_dashboard_quota_uses_durable_kst_ledger_and_unlimited_has_no_remaining_cap(
    client_context, pg_admin
):
    client, _ = client_context
    pg_admin.execute(
        "INSERT INTO tenant_daily_run_usage(tenant_id, usage_date, runs_started) "
        "VALUES (%s, timezone('Asia/Seoul', now())::date, 7) "
        "ON CONFLICT (tenant_id, usage_date) DO UPDATE "
        "SET runs_started=EXCLUDED.runs_started",
        (DB_TENANT_A,),
    )

    capped = client.get("/v1/dashboard/overview", headers=_auth("owner"))
    assert capped.status_code == 200
    quota = capped.json()["overview"]["tenant_policy_quota"]
    assert quota["max_runs_per_day"] == 10
    assert quota["runs_today"] == 7
    assert quota["remaining_runs_today"] == 3

    pg_admin.execute(
        "UPDATE tenant_policies SET max_runs_per_day=0 WHERE tenant_id=%s",
        (DB_TENANT_A,),
    )
    unlimited = client.get("/v1/dashboard/overview", headers=_auth("owner"))
    assert unlimited.status_code == 200
    unlimited_quota = unlimited.json()["overview"]["tenant_policy_quota"]
    assert unlimited_quota["runs_today"] == 7
    assert unlimited_quota["remaining_runs_today"] is None


@pytest.mark.security
def test_dashboard_denies_staff_cross_store_cross_tenant_and_revoked_membership(
    client_context, pg_admin
):
    client, _ = client_context
    assert (
        client.get(
            "/v1/dashboard/overview",
            headers=_auth("staff"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/v1/dashboard/overview",
            headers=_auth("manager"),
            params={"storeId": _STORE_A2},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/v1/dashboard/overview",
            headers=_auth("tenant-b"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )

    pg_admin.execute(
        "UPDATE tenant_memberships SET status='inactive' "
        "WHERE tenant_id=%s AND user_id=%s AND role='store_manager'",
        (DB_TENANT_A, _MANAGER),
    )
    assert (
        client.get(
            "/v1/dashboard/overview",
            headers=_auth("manager"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )
