"""PLAN_40 F01-P1 briefing projection on the real RLS State Plane."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER = "manager-owner"
_STAFF = "manager-staff"
_OTHER = "manager-other"
_RUN = "41000000-0000-0000-0000-000000000001"
_RUN_PROGRESS = "41000000-0000-0000-0000-000000000002"
_RUN_DISPATCHED = "41000000-0000-0000-0000-000000000003"
_RUN_OTHER = "42000000-0000-0000-0000-000000000001"
_APPROVAL = "43000000-0000-0000-0000-000000000001"
_APPROVAL_DISPATCHED = "43000000-0000-0000-0000-000000000002"


@pytest.fixture
def _seed(pg_admin):
    now = datetime.now(UTC)
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES "
        "(%s,%s,'A store'),(%s,%s,'B store')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, actor, store_id, role in (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_B, _OTHER, DB_STORE_B, "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor, store_id, role),
        )
    for run_id, tenant_id, store_id, status, capability in (
        (_RUN, DB_TENANT_A, DB_STORE_A, "waiting_approval", "mon03"),
        (_RUN_PROGRESS, DB_TENANT_A, DB_STORE_A, "running", "peo02"),
        (_RUN_DISPATCHED, DB_TENANT_A, DB_STORE_A, "completed", "mon03"),
        (_RUN_OTHER, DB_TENANT_B, DB_STORE_B, "waiting_approval", "mon03"),
    ):
        pg_admin.execute(
            "INSERT INTO graph_runs(run_id,tenant_id,store_id,status,capability,updated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (run_id, tenant_id, store_id, status, capability, now),
        )
    pg_admin.execute(
        "INSERT INTO approval_requests("
        "id,tenant_id,store_id,run_id,tool_call_id,requester_actor_id,required_role,"
        "action_risk_tier,target_kind,target_id,action_hash,preview_hash,idempotency_key,status) "
        "VALUES (%s,%s,%s,%s,%s,%s,'store_mgr','R3','secret-target','secret-id',"
        "'secret-action',%s,'approval-key','pending')",
        (
            _APPROVAL,
            DB_TENANT_A,
            DB_STORE_A,
            _RUN,
            str(uuid4()),
            str(uuid4()),
            "a" * 64,
        ),
    )
    pg_admin.execute(
        "INSERT INTO approval_requests("
        "id,tenant_id,store_id,run_id,tool_call_id,requester_actor_id,required_role,"
        "action_risk_tier,target_kind,target_id,action_hash,preview_hash,idempotency_key,status) "
        "VALUES (%s,%s,%s,%s,%s,%s,'store_mgr','R3','secret-target','secret-id-2',"
        "'secret-action-2',%s,'approval-key-2','approved')",
        (
            _APPROVAL_DISPATCHED,
            DB_TENANT_A,
            DB_STORE_A,
            _RUN_DISPATCHED,
            str(uuid4()),
            str(uuid4()),
            "b" * 64,
        ),
    )
    pg_admin.execute(
        "INSERT INTO graph_resumes(id,tenant_id,run_id,approval_request_id,resume_nonce,"
        "consumed_at) VALUES (%s,%s,%s,%s,'nonce-dispatched',%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            _RUN_DISPATCHED,
            _APPROVAL_DISPATCHED,
            now,
        ),
    )
    pg_admin.execute(
        "INSERT INTO outbox(id,tenant_id,approval_request_id,idempotency_key,job_type,"
        "payload_ref,status) VALUES (%s,%s,%s,'outbox-key','secret-job',"
        "'payload://secret-never-return','pending')",
        (str(uuid4()), DB_TENANT_A, _APPROVAL),
    )
    dispatched_outbox = str(uuid4())
    pg_admin.execute(
        "INSERT INTO outbox(id,tenant_id,approval_request_id,idempotency_key,job_type,"
        "payload_ref,status) VALUES (%s,%s,%s,'outbox-key-2','secret-job',"
        "'payload://secret-never-return-2','dispatched')",
        (dispatched_outbox, DB_TENANT_A, _APPROVAL_DISPATCHED),
    )
    pg_admin.execute(
        "INSERT INTO driver_calls(tenant_id,outbox_id,idempotency_key,status,raw_response_ref,"
        "normalized_ref) VALUES (%s,%s,'outbox-key-2','ok','raw://http-200',NULL)",
        (DB_TENANT_A, dispatched_outbox),
    )
    for index in range(20):
        pg_admin.execute(
            "INSERT INTO store_metrics(id,tenant_id,store_id,metric,value,measured_at,"
            "source_ref) VALUES (%s,%s,%s,%s,%s,%s,'payload://metric-secret')",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                f"metric_{index:02d}",
                index,
                now,
            ),
        )


@pytest.fixture
def client_context(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "other": ProductIdentity(DB_TENANT_B, _OTHER, "owner", DB_STORE_B),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            manager_service=PostgresManagerService(app_conn_factory),
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_pending_approval_is_one_card_and_metrics_are_folded(client_context) -> None:
    response = client_context.get(
        "/v1/manager/briefings/today",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
    )
    assert response.status_code == 200
    briefing = response.json()
    assert [item["id"] for item in briefing["decision_items"]] == [
        f"approval:{_APPROVAL}"
    ]
    assert {item["id"] for item in briefing["in_progress_items"]} == {
        f"run:{_RUN_PROGRESS}",
        f"run:{_RUN_DISPATCHED}",
    }
    dispatched = next(
        item
        for item in briefing["in_progress_items"]
        if item["id"] == f"run:{_RUN_DISPATCHED}"
    )
    assert dispatched["execution_status"] == "dispatched_unconfirmed"
    assert dispatched["last_receipt_at"] is None
    assert briefing["normal_summary"]["metric_count"] == 20
    assert len(briefing["normal_summary"]["stores"]) == 1
    assert "secret" not in response.text
    assert "payload://" not in response.text


@pytest.mark.security
def test_manager_briefing_denies_non_manager_cross_store_and_revoked_membership(
    client_context, pg_admin
) -> None:
    assert (
        client_context.get(
            "/v1/manager/briefings/today", headers=_auth("staff")
        ).status_code
        == 403
    )
    assert (
        client_context.get(
            "/v1/manager/briefings/today",
            headers=_auth("other"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='inactive' WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, _OWNER),
    )
    assert (
        client_context.get(
            "/v1/manager/briefings/today", headers=_auth("owner")
        ).status_code
        == 403
    )
