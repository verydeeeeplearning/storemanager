"""Real-PG PLAN_40 WP6-B proposal/export/manual tracking vertical."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.manager_case_decisions import is_manual_attestation_ref
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER_A = "f07-owner-a"
_MANAGER_A = "f07-manager-a"
_STAFF_A = "f07-staff-a"
_OWNER_B = "f07-owner-b"

# Future-relative so it can never expire, and far enough from wall clock (2h ≫ test
# runtime) that an exact-equality assertion discriminates injected clock from wall clock.
_FROZEN_CLOCK = (datetime.now(UTC) + timedelta(hours=2)).replace(microsecond=0)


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
    for tenant_id, actor_id, store_id, role in (
        (DB_TENANT_A, _OWNER_A, DB_STORE_A, "owner"),
        (DB_TENANT_A, _MANAGER_A, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _STAFF_A, DB_STORE_A, "staff"),
        (DB_TENANT_B, _OWNER_B, DB_STORE_B, "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )


def _make_client(app_conn_factory, *, clock: Callable[[], datetime] | None = None) -> TestClient:
    identities = {
        "owner-a": ProductIdentity(DB_TENANT_A, _OWNER_A, "owner", DB_STORE_A),
        "manager-a": ProductIdentity(DB_TENANT_A, _MANAGER_A, "store_manager", DB_STORE_A),
        "staff-a": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            internal_operations_service=PostgresInternalOperationsService(
                app_conn_factory, clock=clock
            ),
        )
    )


@pytest.fixture
def client(_seed, app_conn_factory):
    return _make_client(app_conn_factory)


@pytest.fixture
def frozen_clock_client(_seed, app_conn_factory):
    return _make_client(app_conn_factory, clock=lambda: _FROZEN_CLOCK)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_inventory_to_manual_arrival_loop_never_claims_supplier_execution(client, pg_admin) -> None:
    policy = client.put(
        "/v1/inventory/policies/beans",
        headers=_auth("owner-a"),
        json={
            "storeId": DB_STORE_A,
            "expectedVersion": 0,
            "unit": "kg",
            "targetCoverDays": 3,
            "safetyStockUnits": 1,
            "leadTimeDays": 2,
            "packSize": 4,
            "minOrderQty": 6,
            "supplierId": "supplier-a",
            "idempotencyKey": "f07:policy:beans:v1",
        },
    )
    assert policy.status_code == 200
    assert policy.json()["item"]["version"] == 1

    snapshot = client.post(
        "/v1/inventory/snapshots",
        headers=_auth("manager-a"),
        json={
            "storeId": DB_STORE_A,
            "observedAt": "2026-07-14T09:00:00+09:00",
            "sourceMode": "USER_INPUT",
            "sourceWatermark": "manual:2026-07-14:opening",
            "idempotencyKey": "f07:snapshot:opening",
            "lines": [
                {
                    "sku": "beans",
                    "quantity": 4,
                    "unit": "kg",
                    "dailyUsageUnits": 2,
                    "unitCostKrw": 1000,
                    "confidence": 0.9,
                }
            ],
        },
    )
    assert snapshot.status_code == 201

    status = client.get(
        "/v1/inventory/status",
        headers=_auth("owner-a"),
        params={"store_id": DB_STORE_A},
    )
    assert status.status_code == 200
    assert status.json()["items"][0]["recommended_quantity"] == 8
    assert status.json()["effect_capability"] == "PROPOSAL_ONLY"

    created = client.post(
        "/v1/ops/order-recommendations",
        headers=_auth("manager-a"),
        json={
            "storeId": DB_STORE_A,
            "sku": "beans",
            "name": "원두",
            "onHandUnits": 4,
            "dailyUsageUnits": 2,
            "unitCostKrw": 1000,
            "leadTimeDays": 2,
            "targetCoverDays": 3,
            "asOf": "2026-07-14",
            "idempotencyKey": "f07:proposal:beans",
        },
    )
    assert created.status_code == 201
    proposal_id = created.json()["item"]["proposal_id"]
    assert created.json()["item"]["quantity"] == 8
    assert created.json()["item"]["actual_order_contract"] == "A2"
    manager_case = pg_admin.execute(
        "SELECT feature_id,lifecycle,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
        (DB_TENANT_A, f"order-proposal:{proposal_id}"),
    ).fetchone()
    assert manager_case is not None
    assert manager_case["feature_id"] == "F07"
    assert manager_case["lifecycle"] == "detected"
    assert manager_case["approval_refs"] == []
    assert manager_case["outbox_refs"] == []
    assert manager_case["receipt_refs"] == []

    version = client.post(
        f"/v1/order-proposals/{proposal_id}/versions",
        headers=_auth("owner-a"),
        json={
            "expectedVersion": 1,
            "idempotencyKey": "f07:proposal:beans:v2",
            "itemLines": [
                {
                    "sku": "beans",
                    "unit": "kg",
                    "quantity": 12,
                    "unitCostKrw": 1000,
                }
            ],
        },
    )
    assert version.status_code == 201
    assert version.json()["item"]["version"] == 2
    assert version.json()["item"]["expected_cost_krw"] == 12_000

    export = client.post(
        f"/v1/order-proposals/{proposal_id}/export",
        headers=_auth("owner-a"),
        json={
            "proposalVersion": 2,
            "format": "csv",
            "idempotencyKey": "f07:proposal:beans:export:v2",
        },
    )
    assert export.status_code == 201
    assert export.json()["item"]["external_order_performed"] is False

    attestation = client.post(
        f"/v1/order-proposals/{proposal_id}/manual-order-attestations",
        headers=_auth("owner-a"),
        json={
            "proposalVersion": 2,
            "orderedAt": "2026-07-14T10:00:00+09:00",
            "reference": "phone-order-42",
            "expectedArrival": "2026-07-16T12:00:00+09:00",
            "editedLines": [],
            "idempotencyKey": "f07:manual-order:42",
        },
    )
    assert attestation.status_code == 201
    assert attestation.json()["item"]["status_basis"] == "manual_attestation"
    assert attestation.json()["item"]["provider_receipt"] is False

    # 진단 #21 A등급: 수기 이행확인서 ref가 매니저 케이스에 실제로 도달해야 한다. export가
    # 케이스를 이미 EXECUTING으로 올려둔 뒤 attest가 다시 EXECUTING을 목표로 하면
    # _transition_path가 ()를 반환해 증거 병합 루프가 돌지 않고 확인서 ref가 조용히 버려진다.
    # 그 결과 project_case_execution이 NOT_EXECUTED를 반환해 매니저 표면이 "실행 안 됨"으로 뜬다.
    case_after_attest = pg_admin.execute(
        "SELECT evidence_refs FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
        (DB_TENANT_A, f"order-proposal:{proposal_id}"),
    ).fetchone()
    assert case_after_attest is not None
    assert any(is_manual_attestation_ref(ref) for ref in case_after_attest["evidence_refs"]), (
        "수기확인서 evidence ref가 케이스에 도달하지 않았다 — 매니저 표면이 '실행 안 됨'으로 뜬다: "
        f"{case_after_attest['evidence_refs']}"
    )

    arrival = client.post(
        f"/v1/order-proposals/{proposal_id}/arrival-events",
        headers=_auth("manager-a"),
        json={
            "proposalVersion": 2,
            "arrivedAt": "2026-07-16T11:00:00+09:00",
            "eventType": "partial",
            "evidenceRef": "manual:delivery-note:42",
            "receivedLines": [{"sku": "beans", "unit": "kg", "quantity": 8}],
            "idempotencyKey": "f07:arrival:42:1",
        },
    )
    assert arrival.status_code == 201
    assert arrival.json()["item"]["provider_receipt"] is False
    assert (
        pg_admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
            (DB_TENANT_A, f"order-proposal:{proposal_id}"),
        ).fetchone()["lifecycle"]
        == "needs_takeover"
    )

    completed_arrival = client.post(
        f"/v1/order-proposals/{proposal_id}/arrival-events",
        headers=_auth("manager-a"),
        json={
            "proposalVersion": 2,
            "arrivedAt": "2026-07-16T12:00:00+09:00",
            "eventType": "received",
            "evidenceRef": "manual:delivery-note:42-complete",
            "receivedLines": [{"sku": "beans", "unit": "kg", "quantity": 4}],
            "idempotencyKey": "f07:arrival:42:2",
        },
    )
    assert completed_arrival.status_code == 201
    assert (
        pg_admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
            (DB_TENANT_A, f"order-proposal:{proposal_id}"),
        ).fetchone()["lifecycle"]
        == "resolved"
    )

    detail = client.get(f"/v1/order-proposals/{proposal_id}", headers=_auth("owner-a"))
    assert detail.status_code == 200
    body = detail.json()["item"]
    assert len(body["versions"]) == 2
    assert len(body["exports"]) == 1
    assert len(body["manual_order_attestations"]) == 1
    assert len(body["arrival_events"]) == 2
    assert body["effect_capability"] == "PROPOSAL_ONLY"
    assert body["execution_status"] == "manual_tracking"
    assert body["status_basis"] == "manual_attestation"


def test_case_projection_timestamps_use_injected_clock(frozen_clock_client, pg_admin) -> None:
    """Every case-projection timestamp must flow from the service's injected clock.

    Guards against wall-clock leaks (datetime.now) inside the clock-injected
    PostgresInternalOperationsService: with the clock frozen 2h in the future,
    exact equality is only possible when the injected clock is used.
    """
    client = frozen_clock_client
    policy = client.put(
        "/v1/inventory/policies/beans",
        headers=_auth("owner-a"),
        json={
            "storeId": DB_STORE_A,
            "expectedVersion": 0,
            "unit": "kg",
            "targetCoverDays": 3,
            "safetyStockUnits": 1,
            "leadTimeDays": 2,
            "packSize": 4,
            "minOrderQty": 6,
            "supplierId": "supplier-a",
            "idempotencyKey": "f07:clock:policy",
        },
    )
    assert policy.status_code == 200
    created = client.post(
        "/v1/ops/order-recommendations",
        headers=_auth("manager-a"),
        json={
            "storeId": DB_STORE_A,
            "sku": "beans",
            "name": "원두",
            "onHandUnits": 4,
            "dailyUsageUnits": 2,
            "unitCostKrw": 1000,
            "leadTimeDays": 2,
            "targetCoverDays": 3,
            "asOf": "2026-07-14",
            "idempotencyKey": "f07:clock:proposal",
        },
    )
    assert created.status_code == 201
    proposal_id = created.json()["item"]["proposal_id"]

    case = pg_admin.execute(
        "SELECT case_id,next_check_at FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
        (DB_TENANT_A, f"order-proposal:{proposal_id}"),
    ).fetchone()
    assert case is not None
    assert case["next_check_at"] == _FROZEN_CLOCK + timedelta(days=1)

    version = client.post(
        f"/v1/order-proposals/{proposal_id}/versions",
        headers=_auth("owner-a"),
        json={
            "expectedVersion": 1,
            "idempotencyKey": "f07:clock:proposal:v2",
            "itemLines": [{"sku": "beans", "unit": "kg", "quantity": 12, "unitCostKrw": 1000}],
        },
    )
    assert version.status_code == 201
    export = client.post(
        f"/v1/order-proposals/{proposal_id}/export",
        headers=_auth("owner-a"),
        json={
            "proposalVersion": 2,
            "format": "csv",
            "idempotencyKey": "f07:clock:proposal:export",
        },
    )
    assert export.status_code == 201

    events = pg_admin.execute(
        "SELECT event_type,occurred_at FROM manager_case_events "
        "WHERE tenant_id=%s AND case_id=%s ORDER BY occurred_at,event_id",
        (DB_TENANT_A, case["case_id"]),
    ).fetchall()
    assert {row["event_type"] for row in events} >= {"case.opened"}
    off_clock = [
        (row["event_type"], row["occurred_at"])
        for row in events
        if row["occurred_at"] != _FROZEN_CLOCK
    ]
    assert off_clock == []


def test_f07_write_routes_enforce_role_and_store_scope(client) -> None:
    denied = client.post(
        "/v1/inventory/snapshots",
        headers=_auth("staff-a"),
        json={
            "storeId": DB_STORE_A,
            "observedAt": "2026-07-14T09:00:00+09:00",
            "sourceMode": "USER_INPUT",
            "sourceWatermark": "manual:denied",
            "idempotencyKey": "f07:snapshot:denied",
            "lines": [
                {
                    "sku": "beans",
                    "quantity": 1,
                    "unit": "kg",
                    "dailyUsageUnits": 1,
                    "unitCostKrw": 1,
                    "confidence": 1,
                }
            ],
        },
    )
    assert denied.status_code == 403
    cross_tenant = client.get(
        "/v1/inventory/status",
        headers=_auth("owner-b"),
        params={"store_id": DB_STORE_A},
    )
    assert cross_tenant.status_code == 403
