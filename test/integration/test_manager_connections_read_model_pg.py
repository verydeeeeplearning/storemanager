"""연결 목록 읽기 모델 - 원장에 있는 사실만 더한다 (P71-F049, 실 PostgreSQL).

## 🔴 무엇을 더했나

`GET /v1/manager/connections` 는 연결 *기록*(공급자, 상태, 등록 시각)만 돌려줬다. 마지막으로
자료를 받은 시각과 품질 기준에 못 미쳐 집계에서 빠진 수신 건수는 `pos_webhook_events` 에 이미
있는 사실이다. 이 파일은 그 사실이 **연결 하나, 매장 하나, 테넌트 하나의 경계를 넘지 않고**
맞게 모이는지 잰다.

## 🔒 지어내지 않는 것

공급자 계정이 지금 연결되어 있는지(`credential_configured`)는 여전히 `None` 이다. 수신 기록이
없으면 `last_received_at` 은 `None` 이고 건수는 0 이며, 근거 수준은 *연결 기록뿐* 으로 남는다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)
_STORE_A2 = "00000000-0000-4000-8000-0000000000a2"
_CONN_A = "91000000-0000-4000-8000-00000000000a"
_CONN_A_OTHER = "91000000-0000-4000-8000-0000000000a2"
_CONN_A2 = "91000000-0000-4000-8000-0000000000a3"
_CONN_B = "91000000-0000-4000-8000-00000000000b"
_OWNER = "conn-owner"
_STORE_MANAGER_A = "conn-manager-a"
_STAFF = "conn-staff"
_OWNER_B = "conn-owner-b"


def _connection(pg: Any, conn_id: str, tenant: str, store: str, provider: str) -> None:
    pg.execute(
        "INSERT INTO pos_connections(id,tenant_id,store_id,provider,merchant_ref,"
        "credential_ref,consent_version,status,connected_at) "
        "VALUES (%s,%s,%s,%s,'merchant-secret','cred://secret/path','consent-v1','active',%s)",
        (conn_id, tenant, store, provider, _NOW - timedelta(days=30)),
    )


def _event(
    pg: Any,
    *,
    tenant: str,
    store: str,
    connection: str | None,
    provider: str,
    received_at: datetime,
    status: str = "ready",
    verified: bool = True,
) -> None:
    pg.execute(
        "INSERT INTO pos_webhook_events(id,tenant_id,store_id,connection_id,provider,"
        "provider_event_id,signature_verified,payload_ref,quality_score,row_count,"
        "downstream_status,received_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,0.9,1,%s,%s)",
        (
            str(uuid4()),
            tenant,
            store,
            connection,
            provider,
            f"evt-{uuid4()}",
            verified,
            f"payload://pos/{provider}/{uuid4()}",
            status,
            received_at,
        ),
    )


@pytest.fixture
def client(seed_tenants, app_conn_factory, pg_admin):
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')", (_STORE_A2, DB_TENANT_A)
    )
    for tenant, actor, store, role in (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _STORE_MANAGER_A, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_B, _OWNER_B, DB_STORE_B, "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant, actor, store, role),
        )
    _connection(pg_admin, _CONN_A, DB_TENANT_A, DB_STORE_A, "tossplace")
    _connection(pg_admin, _CONN_A_OTHER, DB_TENANT_A, DB_STORE_A, "codef")
    _connection(pg_admin, _CONN_A2, DB_TENANT_A, _STORE_A2, "tossplace")
    _connection(pg_admin, _CONN_B, DB_TENANT_B, DB_STORE_B, "tossplace")
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager-a": ProductIdentity(DB_TENANT_A, _STORE_MANAGER_A, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        manager_service=PostgresManagerService(app_conn_factory, now=lambda: _NOW),
    )
    return TestClient(app)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _items(client: TestClient, token: str) -> dict[str, dict[str, Any]]:
    response = client.get("/v1/manager/connections", headers=_auth(token))
    assert response.status_code == 200, response.text
    return {item["connection_id"]: item for item in response.json()["items"]}


def test_a_connection_without_events_reports_none_and_zero(client: TestClient) -> None:
    """수신 기록이 없으면 시각을 지어내지 않는다. 근거 수준도 연결 기록뿐이다."""
    item = _items(client, "owner")[_CONN_A]

    assert item["last_received_at"] is None
    assert item["received_event_count"] == 0
    assert item["quarantined_event_count"] == 0
    assert item["data_evidence"] == "connection_record_only"
    assert item["credential_configured"] is None


def test_last_received_at_and_counts_come_from_the_event_ledger(
    client: TestClient, pg_admin
) -> None:
    older = _NOW - timedelta(days=2)
    newest = _NOW - timedelta(hours=3)
    for received_at, status in (
        (older, "ready"),
        (newest, "user_input_required"),
        (_NOW - timedelta(days=1), "pending"),
        (_NOW - timedelta(days=4), "user_input_required"),
    ):
        _event(
            pg_admin,
            tenant=DB_TENANT_A,
            store=DB_STORE_A,
            connection=_CONN_A,
            provider="tossplace",
            received_at=received_at,
            status=status,
        )

    item = _items(client, "owner")[_CONN_A]

    assert item["last_received_at"] == newest.isoformat().replace("+00:00", "Z")
    assert item["received_event_count"] == 4
    assert item["quarantined_event_count"] == 2
    assert item["data_evidence"] == "webhook_event_ledger"
    # 이 읽기 모델이 새로 만든 것은 수신 사실이지 전달이나 효과가 아니다.
    assert (item["delivery_evidence"], item["effect_evidence"]) == ("none", "none")


def test_events_of_another_connection_never_count_here(client: TestClient, pg_admin) -> None:
    """같은 매장의 다른 공급자 연결, 같은 공급자의 다른 매장 연결은 섞이지 않는다."""
    _event(
        pg_admin,
        tenant=DB_TENANT_A,
        store=DB_STORE_A,
        connection=_CONN_A_OTHER,
        provider="codef",
        received_at=_NOW - timedelta(hours=1),
        status="user_input_required",
    )
    _event(
        pg_admin,
        tenant=DB_TENANT_A,
        store=_STORE_A2,
        connection=_CONN_A2,
        provider="tossplace",
        received_at=_NOW - timedelta(hours=2),
    )

    items = _items(client, "owner")

    assert items[_CONN_A]["received_event_count"] == 0
    assert items[_CONN_A]["last_received_at"] is None
    assert items[_CONN_A_OTHER]["received_event_count"] == 1
    assert items[_CONN_A_OTHER]["quarantined_event_count"] == 1
    assert items[_CONN_A2]["received_event_count"] == 1
    assert items[_CONN_A2]["quarantined_event_count"] == 0


def test_an_unattributed_or_unverified_event_is_not_counted(client: TestClient, pg_admin) -> None:
    """연결을 알 수 없는 수신과 서명 검증을 못 거친 행은 어느 연결의 사실도 아니다."""
    _event(
        pg_admin,
        tenant=DB_TENANT_A,
        store=DB_STORE_A,
        connection=None,
        provider="tossplace",
        received_at=_NOW - timedelta(hours=1),
    )
    _event(
        pg_admin,
        tenant=DB_TENANT_A,
        store=DB_STORE_A,
        connection=_CONN_A,
        provider="tossplace",
        received_at=_NOW - timedelta(hours=1),
        verified=False,
    )

    item = _items(client, "owner")[_CONN_A]

    assert item["received_event_count"] == 0
    assert item["last_received_at"] is None


def test_a_store_manager_sees_only_the_store_in_scope(client: TestClient, pg_admin) -> None:
    """매장 범위 인가 - 같은 테넌트의 다른 매장 연결과 수신 사실이 보이지 않는다."""
    _event(
        pg_admin,
        tenant=DB_TENANT_A,
        store=DB_STORE_A,
        connection=_CONN_A,
        provider="tossplace",
        received_at=_NOW - timedelta(hours=1),
    )
    _event(
        pg_admin,
        tenant=DB_TENANT_A,
        store=_STORE_A2,
        connection=_CONN_A2,
        provider="tossplace",
        received_at=_NOW - timedelta(hours=1),
    )

    scoped = _items(client, "manager-a")
    owner_view = _items(client, "owner")

    assert set(scoped) == {_CONN_A, _CONN_A_OTHER}
    assert scoped[_CONN_A]["received_event_count"] == 1
    assert _CONN_A2 not in scoped
    assert {_CONN_A, _CONN_A_OTHER, _CONN_A2} <= set(owner_view)


def test_another_tenant_sees_only_its_own_facts(client: TestClient, pg_admin) -> None:
    _event(
        pg_admin,
        tenant=DB_TENANT_A,
        store=DB_STORE_A,
        connection=_CONN_A,
        provider="tossplace",
        received_at=_NOW - timedelta(hours=1),
    )
    _event(
        pg_admin,
        tenant=DB_TENANT_B,
        store=DB_STORE_B,
        connection=_CONN_B,
        provider="tossplace",
        received_at=_NOW - timedelta(hours=5),
        status="user_input_required",
    )

    foreign = _items(client, "owner-b")

    assert set(foreign) == {_CONN_B}
    assert foreign[_CONN_B]["received_event_count"] == 1
    assert foreign[_CONN_B]["quarantined_event_count"] == 1
    assert _items(client, "owner")[_CONN_A]["received_event_count"] == 1


def test_staff_cannot_read_the_connection_list(client: TestClient) -> None:
    assert client.get("/v1/manager/connections", headers=_auth("staff")).status_code == 403


def test_the_response_never_carries_secret_material(client: TestClient, pg_admin) -> None:
    _event(
        pg_admin,
        tenant=DB_TENANT_A,
        store=DB_STORE_A,
        connection=_CONN_A,
        provider="tossplace",
        received_at=_NOW - timedelta(hours=1),
    )

    response = client.get("/v1/manager/connections", headers=_auth("owner"))

    assert "credential_ref" not in response.text
    assert "merchant-secret" not in response.text
    assert "payload://" not in response.text
    assert "cred://" not in response.text
