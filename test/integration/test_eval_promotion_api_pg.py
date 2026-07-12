"""PLAN_11 eval dataset, promotion approval, and canary loop on PostgreSQL."""

from __future__ import annotations

import base64
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.eval_promotion import PostgresEvalPromotionService
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER_A = "owner-a"
_STAFF_A = "staff-a"
_STALE_A = "stale-a"
_OWNER_B = "owner-b"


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
    identities = {
        "owner-a": ProductIdentity(DB_TENANT_A, _OWNER_A, "owner", DB_STORE_A),
        "staff-a": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_A),
        "stale-a": ProductIdentity(DB_TENANT_A, _STALE_A, "owner", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }

    def resolve(token: str) -> ProductIdentity:
        try:
            return identities[token]
        except KeyError as exc:
            raise jwt.InvalidTokenError("unknown test token") from exc

    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=resolve,
        eval_promotion_service=PostgresEvalPromotionService(app_conn_factory),
    )
    return TestClient(app)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _bundle(prefix: str) -> dict[str, str]:
    return {
        "graphVersion": f"{prefix}-graph",
        "promptVersion": f"{prefix}-prompt",
        "agentVersion": f"{prefix}-agent",
        "toolRegistryVersion": f"{prefix}-tools",
        "modelPolicyVersion": f"{prefix}-model-policy",
        "policyVersion": f"{prefix}-policy",
        "okfCommitSha": f"{prefix}-okf",
        "rulesetVersion": f"{prefix}-rules",
    }


def _model_payload(version: str, status: str, prefix: str) -> dict[str, object]:
    return {"capability": "MON-03", "version": version, "status": status, "bundle": _bundle(prefix)}


def _dataset_payload() -> dict[str, object]:
    return {
        "capability": "MON-03",
        "tag": "holdout-2026-07",
        "asOf": "2026-07-13T00:00:00Z",
        "snapshotBase64": base64.b64encode(b"redacted-curated-eval-snapshot").decode(),
        "candidates": [
            {
                "traceId": "trace:holdout-1",
                "inputsRef": "object://eval/inputs-1",
                "expectedRef": "object://eval/expected-1",
                "smeApproved": True,
                "redactionApplied": True,
                "assertionEvalPassed": True,
            }
        ],
    }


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
            "modelName": "model:test",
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
        },
    }


def _create_eligible_proposal(client: TestClient) -> tuple[str, str]:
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
                "capability": "MON-03",
                "version": "candidate-v1",
                "status": "candidate",
                "bundle": candidate_bundle,
            },
        ).status_code
        == 201
    )
    dataset = client.post("/v1/evals/datasets", headers=_auth("owner-a"), json=_dataset_payload())
    assert dataset.status_code == 201
    run = client.post(
        "/v1/evals/runs",
        headers=_auth("owner-a"),
        json={
            "datasetId": dataset.json()["item"]["id"],
            "candidateVersion": "candidate-v1",
            "evaluatorVersion": "evaluator-v1",
            "metrics": _metrics(),
        },
    )
    assert run.status_code == 201
    proposal = client.post(
        "/v1/evals/promotions",
        headers=_auth("owner-a"),
        json={"evalRunId": run.json()["item"]["id"], **_promotion_context(candidate_bundle)},
    )
    assert proposal.status_code == 201
    assert proposal.json()["status"] == "pending"
    return proposal.json()["item"]["id"], dataset.json()["item"]["id"]


def test_eval_promotion_approval_and_canary_rollback_are_durable(client, pg_admin):
    proposal_id, _ = _create_eligible_proposal(client)

    assert (
        client.post(
            f"/v1/evals/promotions/{proposal_id}/decision",
            headers=_auth("staff-a"),
            json={"decision": "approve", "reason": "권한 없음"},
        ).status_code
        == 403
    )
    approved = client.post(
        f"/v1/evals/promotions/{proposal_id}/decision",
        headers=_auth("owner-a"),
        json={"decision": "approve", "reason": "offline eval 통과"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert (
        pg_admin.execute(
            "SELECT level FROM autonomy_state WHERE tenant_id=%s AND capability='MON-03'",
            (DB_TENANT_A,),
        ).fetchone()["level"]
        == 2
    )

    hold = client.post(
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
    assert hold.status_code == 200
    assert hold.json()["status"] == "hold"

    promoted = client.post(
        f"/v1/evals/promotions/{proposal_id}/canary",
        headers=_auth("owner-a"),
        json={
            "metrics": {"samples": 100, "successes": 98, "errors": 1, "averageCostKrw": 100},
            "policy": {
                "minSamples": 30,
                "minSuccessRate": 0.9,
                "maxErrorRate": 0.05,
                "maxAverageCostKrw": 5000,
                "rolloutStepPercent": 25,
            },
        },
    )
    assert promoted.status_code == 200
    assert promoted.json()["status"] == "promote"
    assert promoted.json()["rollout_percent"] == 25

    rolled_back = client.post(
        f"/v1/evals/promotions/{proposal_id}/canary",
        headers=_auth("owner-a"),
        json={
            "metrics": {"samples": 100, "successes": 70, "errors": 20, "averageCostKrw": 100},
            "policy": {
                "minSamples": 30,
                "minSuccessRate": 0.9,
                "maxErrorRate": 0.05,
                "maxAverageCostKrw": 5000,
                "rolloutStepPercent": 25,
            },
        },
    )
    assert rolled_back.status_code == 200
    assert rolled_back.json()["status"] == "rollback"
    versions = {
        row["version"]: (row["status"], row["traffic_percent"])
        for row in pg_admin.execute(
            "SELECT version, status, traffic_percent FROM model_versions "
            "WHERE tenant_id=%s AND capability='MON-03'",
            (DB_TENANT_A,),
        )
    }
    assert versions == {
        "candidate-v1": ("rolled_back", 0),
        "known-good-v1": ("known_good", 100),
    }
    assert (
        pg_admin.execute(
            "SELECT level FROM autonomy_state WHERE tenant_id=%s AND capability='MON-03'",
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


def test_eval_dataset_gate_lifecycle_and_tenant_rls(client, app_conn_factory):
    rejected = _dataset_payload()
    rejected["candidates"] = [
        {**rejected["candidates"][0], "redactionApplied": False}  # type: ignore[index]
    ]
    assert (
        client.post("/v1/evals/datasets", headers=_auth("owner-a"), json=rejected).status_code
        == 422
    )
    assert (
        client.post(
            "/v1/evals/datasets", headers=_auth("staff-a"), json=_dataset_payload()
        ).status_code
        == 403
    )

    dataset = client.post("/v1/evals/datasets", headers=_auth("owner-a"), json=_dataset_payload())
    assert dataset.status_code == 201
    dataset_id = dataset.json()["item"]["id"]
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


def test_below_threshold_eval_never_creates_a_pending_promotion(client, pg_admin):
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
                "capability": "MON-03",
                "version": "candidate-v1",
                "status": "candidate",
                "bundle": candidate_bundle,
            },
        ).status_code
        == 201
    )
    dataset = client.post("/v1/evals/datasets", headers=_auth("owner-a"), json=_dataset_payload())
    weak_metrics = _metrics() | {"adoptionSuccesses": 40}
    run = client.post(
        "/v1/evals/runs",
        headers=_auth("owner-a"),
        json={
            "datasetId": dataset.json()["item"]["id"],
            "candidateVersion": "candidate-v1",
            "evaluatorVersion": "evaluator-v1",
            "metrics": weak_metrics,
        },
    )
    assert run.status_code == 201
    proposal = client.post(
        "/v1/evals/promotions",
        headers=_auth("owner-a"),
        json={"evalRunId": run.json()["item"]["id"], **_promotion_context(candidate_bundle)},
    )
    assert proposal.status_code == 200
    assert proposal.json()["status"] == "not_eligible"
    assert proposal.json()["item"] is None
    assert (
        pg_admin.execute("SELECT count(*) AS count FROM promotion_proposals").fetchone()["count"]
        == 0
    )


def test_approval_fails_closed_when_pinned_candidate_is_unavailable(client, pg_admin):
    proposal_id, _ = _create_eligible_proposal(client)
    pg_admin.execute(
        "UPDATE model_versions SET status='rolled_back' "
        "WHERE tenant_id=%s AND capability='MON-03' AND version='candidate-v1'",
        (DB_TENANT_A,),
    )
    unavailable = client.post(
        f"/v1/evals/promotions/{proposal_id}/decision",
        headers=_auth("owner-a"),
        json={"decision": "approve", "reason": "must fail closed"},
    )
    assert unavailable.status_code == 409
    assert unavailable.json()["detail"] == "version_unavailable"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM autonomy_state "
            "WHERE tenant_id=%s AND capability='MON-03'",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 0
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM promotion_decisions WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 0
    )
