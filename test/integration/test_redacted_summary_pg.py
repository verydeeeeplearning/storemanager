"""PLAN_50 Phase 1 — 정제 요약 저장·격리 (실 Postgres).

여기가 이 계획의 요점을 증명하는 자리다: **텍스트가 실제로 남고, 참조로 되찾을 수 있고,
다른 테넌트·다른 매장에서는 보이지 않는다.**
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.redacted_summaries import PostgresRedactedSummaryService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER = "summary-owner"
_STAFF = "summary-staff"
_AUDITOR = "summary-auditor"
_MANAGER_B = "summary-manager-b"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A1'),(%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, actor, store_id, role in (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_B, _MANAGER_B, DB_STORE_B, "store_manager"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor, store_id, role),
        )


@pytest.fixture
def client(_seed, app_conn_factory) -> TestClient:
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "manager-b": ProductIdentity(DB_TENANT_B, _MANAGER_B, "store_manager", DB_STORE_B),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            redacted_summary_service=PostgresRedactedSummaryService(app_conn_factory),
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _post(client: TestClient, token: str, **overrides: object):
    body = {
        "storeId": DB_STORE_A,
        "purpose": "incident_summary",
        "body": "3번 냉장고에서 물이 새고 있습니다. 바닥에 물이 고였습니다.",
        "idempotencyKey": f"intake-{uuid4()}",
        **overrides,
    }
    return client.post("/v1/redacted-summaries", json=body, headers=_auth(token))


def test_staff_summary_is_stored_and_readable_by_ref(client, pg_admin) -> None:
    response = _post(client, "staff")
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["ref"] == f"redacted:{payload['id']}"

    row = pg_admin.execute(
        "SELECT body,purpose,author_id,author_role,store_id::text AS store_id,"
        "retention_until>created_at AS bounded FROM redacted_summaries WHERE id=%s",
        (payload["id"],),
    ).fetchone()
    # 🔒 이 단언이 계획 전체의 요점이다 — **텍스트가 실제로 남는다.**
    assert row["body"] == "3번 냉장고에서 물이 새고 있습니다. 바닥에 물이 고였습니다."
    assert row["purpose"] == "incident_summary"
    assert row["author_id"] == _STAFF
    assert row["author_role"] == "staff"
    assert row["store_id"] == DB_STORE_A
    assert row["bounded"] is True


def test_same_key_and_content_returns_the_same_ref(client) -> None:
    key = f"intake-{uuid4()}"
    first = _post(client, "staff", idempotencyKey=key)
    second = _post(client, "staff", idempotencyKey=key)
    assert first.status_code == 201
    assert second.status_code == 201
    # 🔒 재시도가 요약을 두 벌 만들면, 사고에 붙은 참조와 실제로 쓴 글이 서로 다른 행을
    #    가리키게 된다. 그때 어느 쪽이 "그 사람이 쓴 글" 인지 알 수 없다.
    assert first.json()["id"] == second.json()["id"]


def test_same_key_with_different_content_is_refused(client) -> None:
    key = f"intake-{uuid4()}"
    assert _post(client, "staff", idempotencyKey=key).status_code == 201
    changed = _post(client, "staff", idempotencyKey=key, body="사실은 정전입니다.")
    # 통과시키면 먼저 저장된 요약을 가리키는 참조가 **조용히 다른 뜻**이 된다.
    assert changed.status_code == 422


def test_same_key_with_a_different_purpose_is_refused(client) -> None:
    # 🔒 본문 해시만 비교하면 여기서 통과한다. 멱등키는 **테넌트 안에서만** 유일하므로
    #    같은 문장을 다른 용도(또는 다른 매장)에 같은 키로 올리면 두 번째 요청이
    #    첫 번째 요약을 가리키게 된다 — RLS 는 테넌트만 보므로 잡지 못한다.
    key = f"intake-{uuid4()}"
    assert _post(client, "staff", idempotencyKey=key).status_code == 201
    reused = _post(client, "staff", idempotencyKey=key, purpose="customer_case_body")
    assert reused.status_code == 422


def test_pii_is_not_written_at_all(client, pg_admin) -> None:
    response = _post(client, "staff", body="고객 연락처는 010-1234-5678 입니다.")
    assert response.status_code == 422
    # 🔒 "거부했다"가 아니라 **"쓰이지 않았다"** 를 확인한다. 롤백에 기대면 부분 쓰기가
    #    남는 경로가 생겼을 때 조용히 통과한다.
    assert pg_admin.execute("SELECT count(*) AS n FROM redacted_summaries").fetchone()["n"] == 0


def test_auditor_may_not_author(client, pg_admin) -> None:
    assert _post(client, "auditor").status_code == 403
    assert pg_admin.execute("SELECT count(*) AS n FROM redacted_summaries").fetchone()["n"] == 0


def test_other_tenant_store_is_refused(client) -> None:
    # B 테넌트 매니저가 A 매장에 요약을 남기려 한다.
    assert _post(client, "manager-b").status_code == 403


def test_staff_cannot_write_outside_the_verified_store(client) -> None:
    assert _post(client, "staff", storeId=DB_STORE_B).status_code == 403
