"""Real-PG P71-F034/F032: 수기 주문·입고 기록의 서버 검증과 이동 중 수량 반영.

공급자에게는 아무것도 보내지 않는다. 점주가 밖에서 한 주문과 도착을 적는 기록 경로가
(1) 같은 준비본에 대한 중복 주문 기록을 막고, (2) 같은 키 재시도에 처음 결과를 다시 주며,
(3) 수량 합계가 맞지 않는 입고를 완료로 처리하지 않고, (4) 아직 오지 않은 수량을
다음 발주 계산에서 빼는지를 실제 행 수와 케이스 생애주기로 확인한다.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_OWNER_A = "f07i-owner-a"
_MANAGER_A = "f07i-manager-a"
_OWNER_B = "f07i-owner-b"
_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations/0206_p71_order_record_integrity.sql"
)


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A1'),(%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    # P71-F056: F07 서버 가드가 요구하는 정당한 유료 자격(구독 PAYMENT_ACTIVE).
    # 테넌트 B도 같은 품목 코드로 F07 쓰기를 하는 시험이 있으므로 두 테넌트 모두에 둔다.
    for tenant_id in (DB_TENANT_A, DB_TENANT_B):
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
            (str(uuid4()), tenant_id),
        )
    for tenant_id, actor_id, store_id, role in (
        (DB_TENANT_A, _OWNER_A, DB_STORE_A, "owner"),
        (DB_TENANT_A, _MANAGER_A, DB_STORE_A, "store_manager"),
        (DB_TENANT_B, _OWNER_B, DB_STORE_B, "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )


@pytest.fixture
def client(_seed, app_conn_factory) -> TestClient:
    identities = {
        "owner-a": ProductIdentity(DB_TENANT_A, _OWNER_A, "owner", DB_STORE_A),
        "manager-a": ProductIdentity(DB_TENANT_A, _MANAGER_A, "store_manager", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            internal_operations_service=PostgresInternalOperationsService(app_conn_factory),
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _prepare_proposal(
    client: TestClient, *, tag: str, quantity: int = 12, second_version: bool = True
) -> str:
    """정책, 스냅샷, 추천을 거쳐 수량 `quantity`(kg)의 준비본 2판을 만든다.

    `second_version=False`이면 추천이 만든 1판에서 멈춘다.
    """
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
            "idempotencyKey": f"{tag}:policy",
        },
    )
    assert policy.status_code == 200
    snapshot = client.post(
        "/v1/inventory/snapshots",
        headers=_auth("manager-a"),
        json={
            "storeId": DB_STORE_A,
            "observedAt": "2026-07-14T09:00:00+09:00",
            "sourceMode": "USER_INPUT",
            "sourceWatermark": f"{tag}:snapshot",
            "idempotencyKey": f"{tag}:snapshot",
            "lines": [
                {
                    "sku": "beans",
                    "quantity": 4,
                    "unit": "kg",
                    "dailyUsageUnits": 5,
                    "unitCostKrw": 1000,
                    "confidence": 0.9,
                }
            ],
        },
    )
    assert snapshot.status_code == 201
    created = client.post(
        "/v1/ops/order-recommendations",
        headers=_auth("manager-a"),
        json={
            "storeId": DB_STORE_A,
            "sku": "beans",
            "name": "원두",
            "onHandUnits": 4,
            "dailyUsageUnits": 5,
            "unitCostKrw": 1000,
            "leadTimeDays": 2,
            "targetCoverDays": 3,
            "asOf": "2026-07-14",
            "idempotencyKey": f"{tag}:proposal",
        },
    )
    assert created.status_code == 201
    proposal_id = created.json()["item"]["proposal_id"]
    if not second_version:
        return proposal_id
    version = _second_version(client, proposal_id, tag=tag, quantity=quantity)
    assert version.status_code == 201
    return proposal_id


def _second_version(client: TestClient, proposal_id: str, *, tag: str, quantity: int = 12):
    return client.post(
        f"/v1/order-proposals/{proposal_id}/versions",
        headers=_auth("owner-a"),
        json={
            "expectedVersion": 1,
            "idempotencyKey": f"{tag}:proposal:v2",
            "itemLines": [
                {"sku": "beans", "unit": "kg", "quantity": quantity, "unitCostKrw": 1000}
            ],
        },
    )


def _attest(
    client: TestClient,
    proposal_id: str,
    *,
    key: str,
    reference: str = "phone-order-42",
    ordered_at: str = "2026-07-14T10:00:00+09:00",
    edited_lines: list[dict] | None = None,
    token: str = "owner-a",
):
    return client.post(
        f"/v1/order-proposals/{proposal_id}/manual-order-attestations",
        headers=_auth(token),
        json={
            "proposalVersion": 2,
            "orderedAt": ordered_at,
            "reference": reference,
            "expectedArrival": "2026-07-16T12:00:00+09:00",
            "editedLines": edited_lines or [],
            "idempotencyKey": key,
        },
    )


def _arrive(
    client: TestClient,
    proposal_id: str,
    *,
    key: str,
    event_type: str,
    quantity: int,
    arrived_at: str = "2026-07-16T11:00:00+09:00",
    evidence: str = "manual:delivery-note",
):
    return client.post(
        f"/v1/order-proposals/{proposal_id}/arrival-events",
        headers=_auth("manager-a"),
        json={
            "proposalVersion": 2,
            "arrivedAt": arrived_at,
            "eventType": event_type,
            "evidenceRef": f"{evidence}:{key}",
            "receivedLines": [{"sku": "beans", "unit": "kg", "quantity": quantity}],
            "idempotencyKey": key,
        },
    )


def _count(pg_admin, table: str, proposal_id: str) -> int:
    return pg_admin.execute(
        f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s AND proposal_id=%s",
        (DB_TENANT_A, proposal_id),
    ).fetchone()["n"]


def _lifecycle(pg_admin, proposal_id: str) -> str:
    return pg_admin.execute(
        "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
        (DB_TENANT_A, f"order-proposal:{proposal_id}"),
    ).fetchone()["lifecycle"]


# --- F034: 중복 주문 기록과 재시도 -------------------------------------------------


def test_second_order_record_with_a_new_key_for_the_same_version_is_rejected(
    client, pg_admin
) -> None:
    proposal_id = _prepare_proposal(client, tag="dup")
    first = _attest(client, proposal_id, key="dup:order:1")
    assert first.status_code == 201

    second = _attest(client, proposal_id, key="dup:order:2", reference="phone-order-43")

    assert second.status_code == 409
    assert _count(pg_admin, "manual_order_attestations", proposal_id) == 1
    assert _lifecycle(pg_admin, proposal_id) == "executing"


def test_same_key_retry_replays_the_original_order_record(client, pg_admin) -> None:
    proposal_id = _prepare_proposal(client, tag="replay")
    first = _attest(client, proposal_id, key="replay:order:1")
    assert first.status_code == 201

    retried = _attest(client, proposal_id, key="replay:order:1")

    assert retried.status_code == 201
    assert retried.json()["item"]["attestation_id"] == first.json()["item"]["attestation_id"]
    assert retried.json()["item"]["reference"] == "phone-order-42"
    assert _count(pg_admin, "manual_order_attestations", proposal_id) == 1


def test_same_key_with_a_different_command_is_a_conflict_not_a_replay(client, pg_admin) -> None:
    proposal_id = _prepare_proposal(client, tag="bound")
    assert _attest(client, proposal_id, key="bound:order:1").status_code == 201

    other_reference = _attest(client, proposal_id, key="bound:order:1", reference="phone-order-99")
    other_actor = _attest(client, proposal_id, key="bound:order:1", token="manager-a")

    assert other_reference.status_code == 409
    assert other_actor.status_code == 409
    assert _count(pg_admin, "manual_order_attestations", proposal_id) == 1


# --- F034: 도착 기록의 서버 검증 ---------------------------------------------------


def test_arrival_before_any_order_record_is_rejected_without_a_row(client, pg_admin) -> None:
    proposal_id = _prepare_proposal(client, tag="noorder")

    arrival = _arrive(
        client, proposal_id, key="noorder:arrival:1", event_type="partial", quantity=4
    )

    assert arrival.status_code == 409
    assert _count(pg_admin, "order_arrival_events", proposal_id) == 0
    assert _lifecycle(pg_admin, proposal_id) != "resolved"


def test_arrival_earlier_than_the_order_is_rejected_without_a_row(client, pg_admin) -> None:
    proposal_id = _prepare_proposal(client, tag="early")
    assert _attest(client, proposal_id, key="early:order:1").status_code == 201

    arrival = _arrive(
        client,
        proposal_id,
        key="early:arrival:1",
        event_type="partial",
        quantity=4,
        arrived_at="2026-07-14T09:00:00+09:00",
    )

    assert arrival.status_code == 422
    assert _count(pg_admin, "order_arrival_events", proposal_id) == 0


def test_received_event_with_a_short_total_is_recorded_but_never_resolves(client, pg_admin) -> None:
    proposal_id = _prepare_proposal(client, tag="short")
    assert _attest(client, proposal_id, key="short:order:1").status_code == 201

    short = _arrive(client, proposal_id, key="short:arrival:1", event_type="received", quantity=8)

    assert short.status_code == 201
    assert short.json()["item"]["quantity_status"] == "short"
    assert _count(pg_admin, "order_arrival_events", proposal_id) == 1
    assert _lifecycle(pg_admin, proposal_id) == "needs_takeover"

    rest = _arrive(
        client,
        proposal_id,
        key="short:arrival:2",
        event_type="received",
        quantity=4,
        arrived_at="2026-07-16T12:00:00+09:00",
    )

    assert rest.status_code == 201
    assert rest.json()["item"]["quantity_status"] == "complete"
    assert _lifecycle(pg_admin, proposal_id) == "resolved"


def test_received_event_above_the_ordered_total_never_resolves(client, pg_admin) -> None:
    proposal_id = _prepare_proposal(client, tag="excess")
    assert _attest(client, proposal_id, key="excess:order:1").status_code == 201

    excess = _arrive(
        client, proposal_id, key="excess:arrival:1", event_type="received", quantity=16
    )

    assert excess.status_code == 201
    assert excess.json()["item"]["quantity_status"] == "excess"
    assert _lifecycle(pg_admin, proposal_id) == "needs_takeover"


def test_ordered_total_follows_the_quantities_the_owner_actually_ordered(client, pg_admin) -> None:
    proposal_id = _prepare_proposal(client, tag="edited")
    ordered = _attest(
        client,
        proposal_id,
        key="edited:order:1",
        edited_lines=[{"sku": "beans", "unit": "kg", "quantity": 8, "unitCostKrw": 1000}],
    )
    assert ordered.status_code == 201

    arrival = _arrive(
        client, proposal_id, key="edited:arrival:1", event_type="received", quantity=8
    )

    assert arrival.json()["item"]["quantity_status"] == "complete"
    assert _lifecycle(pg_admin, proposal_id) == "resolved"


def test_same_key_arrival_retry_replays_without_reopening_the_case(client, pg_admin) -> None:
    proposal_id = _prepare_proposal(client, tag="arrreplay")
    assert _attest(client, proposal_id, key="arrreplay:order:1").status_code == 201
    first = _arrive(
        client, proposal_id, key="arrreplay:arrival:1", event_type="partial", quantity=8
    )
    assert first.status_code == 201
    done = _arrive(
        client,
        proposal_id,
        key="arrreplay:arrival:2",
        event_type="received",
        quantity=4,
        arrived_at="2026-07-16T12:00:00+09:00",
    )
    assert done.status_code == 201
    assert _lifecycle(pg_admin, proposal_id) == "resolved"

    retried = _arrive(
        client, proposal_id, key="arrreplay:arrival:1", event_type="partial", quantity=8
    )

    assert retried.status_code == 201
    assert retried.json()["item"]["event_id"] == first.json()["item"]["event_id"]
    assert retried.json()["item"]["quantity_status"] == first.json()["item"]["quantity_status"]
    assert _count(pg_admin, "order_arrival_events", proposal_id) == 2
    assert _lifecycle(pg_admin, proposal_id) == "resolved"

    different = _arrive(
        client, proposal_id, key="arrreplay:arrival:1", event_type="partial", quantity=9
    )
    assert different.status_code == 409


# --- F032: 이동 중 수량이 다음 발주 계산에 들어간다 --------------------------------


def _confirmed_inbound_of_latest_proposal(pg_admin, tag: str) -> int:
    row = pg_admin.execute(
        "SELECT v.item_lines->0->'formula_inputs'->>'confirmed_inbound' AS inbound "
        "FROM order_proposal_versions v WHERE v.tenant_id=%s AND v.version=1 "
        "AND v.idempotency_key=%s",
        (DB_TENANT_A, f"proposal-version:{tag}:next"),
    ).fetchone()
    return int(row["inbound"])


def _recommend_again(client: TestClient, tag: str):
    return client.post(
        "/v1/ops/order-recommendations",
        headers=_auth("manager-a"),
        json={
            "storeId": DB_STORE_A,
            "sku": "beans",
            "name": "원두",
            "onHandUnits": 4,
            "dailyUsageUnits": 5,
            "unitCostKrw": 1000,
            "leadTimeDays": 2,
            "targetCoverDays": 3,
            "asOf": "2026-07-15",
            "idempotencyKey": f"{tag}:next",
        },
    )


def test_confirmed_order_quantity_in_transit_reduces_the_next_recommendation(
    client, pg_admin
) -> None:
    proposal_id = _prepare_proposal(client, tag="transit")
    # 주문 기록 전에는 이동 중 수량이 없다. 필요량 22를 4kg 묶음으로 올린 24가 나온다.
    before = _recommend_again(client, "transit-before")
    assert before.status_code == 201
    assert before.json()["item"]["quantity"] == 24
    assert _confirmed_inbound_of_latest_proposal(pg_admin, "transit-before") == 0

    assert _attest(client, proposal_id, key="transit:order:1").status_code == 201
    after_order = _recommend_again(client, "transit-order")
    assert after_order.status_code == 201
    assert _confirmed_inbound_of_latest_proposal(pg_admin, "transit-order") == 12
    assert after_order.json()["item"]["quantity"] == 12  # 22 - 12 = 10, 최소 6, 4kg 묶음 12

    assert (
        _arrive(
            client, proposal_id, key="transit:arrival:1", event_type="partial", quantity=8
        ).status_code
        == 201
    )
    after_partial = _recommend_again(client, "transit-partial")
    assert _confirmed_inbound_of_latest_proposal(pg_admin, "transit-partial") == 4

    assert (
        _arrive(
            client,
            proposal_id,
            key="transit:arrival:2",
            event_type="received",
            quantity=4,
            arrived_at="2026-07-16T12:00:00+09:00",
        ).status_code
        == 201
    )
    after_all = _recommend_again(client, "transit-all")
    assert after_all.status_code == 201
    assert _confirmed_inbound_of_latest_proposal(pg_admin, "transit-all") == 0
    assert after_partial.status_code == 201


def test_discrepancy_keeps_the_untrusted_remainder_occupied(client, pg_admin) -> None:
    proposal_id = _prepare_proposal(client, tag="disc")
    assert _attest(client, proposal_id, key="disc:order:1").status_code == 201
    ordered_only = _recommend_again(client, "disc-before")
    assert ordered_only.status_code == 201
    assert _confirmed_inbound_of_latest_proposal(pg_admin, "disc-before") == 12
    assert (
        _arrive(
            client, proposal_id, key="disc:arrival:1", event_type="discrepancy", quantity=6
        ).status_code
        == 201
    )

    again = _recommend_again(client, "disc-after")

    assert again.status_code == 201
    assert _confirmed_inbound_of_latest_proposal(pg_admin, "disc-after") == 6


def test_inventory_status_counts_only_what_the_snapshot_has_not_seen(client) -> None:
    proposal_id = _prepare_proposal(client, tag="status")
    assert _attest(client, proposal_id, key="status:order:1").status_code == 201
    # 실사 뒤의 8kg은 이동 원장에 들어가 현재 재고가 12kg이다. 아직 오지 않은 4kg만
    # 입고 예정량이다. 같은 8kg을 현재 재고와 입고 예정량 양쪽에 세지 않는다.
    assert (
        _arrive(
            client, proposal_id, key="status:arrival:1", event_type="partial", quantity=8
        ).status_code
        == 201
    )

    status = client.get(
        "/v1/inventory/status", headers=_auth("owner-a"), params={"store_id": DB_STORE_A}
    )

    assert status.status_code == 200
    item = status.json()["items"][0]
    assert item["available_quantity"] == "12"
    assert item["formula_inputs"]["usable_on_hand"] == 12
    assert item["formula_inputs"]["confirmed_inbound"] == 4


def test_inventory_status_ignores_inbound_in_another_tenant(client) -> None:
    proposal_id = _prepare_proposal(client, tag="tenant")
    assert _attest(client, proposal_id, key="tenant:order:1").status_code == 201
    own = client.get(
        "/v1/inventory/status", headers=_auth("owner-a"), params={"store_id": DB_STORE_A}
    )
    assert own.json()["items"][0]["formula_inputs"]["confirmed_inbound"] == 12
    # 다른 테넌트가 같은 품목 코드로 정책과 스냅샷을 가진다. A의 주문 12kg이 섞이면 안 된다.
    assert (
        client.put(
            "/v1/inventory/policies/beans",
            headers=_auth("owner-b"),
            json={
                "storeId": DB_STORE_B,
                "expectedVersion": 0,
                "unit": "kg",
                "targetCoverDays": 3,
                "safetyStockUnits": 1,
                "leadTimeDays": 2,
                "packSize": 4,
                "minOrderQty": 6,
                "supplierId": "supplier-b",
                "idempotencyKey": "tenant:b:policy",
            },
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/v1/inventory/snapshots",
            headers=_auth("owner-b"),
            json={
                "storeId": DB_STORE_B,
                "observedAt": "2026-07-14T09:00:00+09:00",
                "sourceMode": "USER_INPUT",
                "sourceWatermark": "tenant:b:snapshot",
                "idempotencyKey": "tenant:b:snapshot",
                "lines": [
                    {
                        "sku": "beans",
                        "quantity": 4,
                        "unit": "kg",
                        "dailyUsageUnits": 5,
                        "unitCostKrw": 1000,
                        "confidence": 0.9,
                    }
                ],
            },
        ).status_code
        == 201
    )

    other = client.get(
        "/v1/inventory/status", headers=_auth("owner-b"), params={"store_id": DB_STORE_B}
    )

    assert other.status_code == 200
    assert other.json()["items"][0]["formula_inputs"]["confirmed_inbound"] == 0


# --- migration: 기존 중복 행을 깨뜨리지 않고 새 중복만 막는다 -----------------------


def test_unique_guard_tolerates_legacy_duplicates_and_blocks_new_ones(client, pg_admin) -> None:
    proposal_id = _prepare_proposal(client, tag="legacy")
    pg_admin.execute("DROP INDEX IF EXISTS manual_order_attestations_one_per_version")
    for index in (1, 2):
        pg_admin.execute(
            "INSERT INTO manual_order_attestations("
            "id,tenant_id,store_id,proposal_id,proposal_version,ordered_at,reference,"
            "edited_lines,idempotency_key,created_by,created_at) "
            "VALUES (%s,%s,%s,%s,2,now(),%s,'[]'::jsonb,%s,'legacy-actor',"
            "now() - interval '30 days')",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                proposal_id,
                f"legacy-{index}",
                f"legacy:order:{index}",
            ),
        )

    pg_admin.execute(_MIGRATION.read_text(encoding="utf-8"))
    pg_admin.execute(_MIGRATION.read_text(encoding="utf-8"))  # 다시 실행해도 안전하다

    assert _count(pg_admin, "manual_order_attestations", proposal_id) == 2
    pg_admin.execute(
        "INSERT INTO manual_order_attestations("
        "id,tenant_id,store_id,proposal_id,proposal_version,ordered_at,reference,"
        "edited_lines,idempotency_key,created_by) "
        "VALUES (%s,%s,%s,%s,2,now(),'new-1','[]'::jsonb,'legacy:order:new1','actor')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, proposal_id),
    )
    with pytest.raises(Exception, match="manual_order_attestations_one_per_version"):
        pg_admin.execute(
            "INSERT INTO manual_order_attestations("
            "id,tenant_id,store_id,proposal_id,proposal_version,ordered_at,reference,"
            "edited_lines,idempotency_key,created_by) "
            "VALUES (%s,%s,%s,%s,2,now(),'new-2','[]'::jsonb,'legacy:order:new2','actor')",
            (str(uuid4()), DB_TENANT_A, DB_STORE_A, proposal_id),
        )
    assert _count(pg_admin, "manual_order_attestations", proposal_id) == 3


# --- RM-06: 원장 저장과 Case 전이는 한 트랜잭션이다 --------------------------------
#
# 원장 행을 확정한 뒤 별도 호출로 Case를 바꾸면, 그 사이에 작업자가 죽거나 연결이 끊길 때
# 원장만 앞서간다. 같은 키로 다시 보내도 '이미 저장됨'으로 끝나서 Case는 영구히 어긋난다.
# 아래 시험은 Case 반영이 실패하는 상황을 만들어 원장 행이 남지 않는지, 같은 키 재시도가
# 끝까지 가는지를 실제 행 수와 생애주기로 확인한다. 구현 방식(분리 호출인지 같은 트랜잭션인지)을
# 가리지 않도록 projector의 네 진입점을 모두 막는다.

_PROJECTOR_ENTRYPOINTS = (
    "project",
    "project_in_transaction",
    "transition",
    "transition_in_transaction",
)


class _ProjectorFailure:
    def __init__(self) -> None:
        self.armed = False

    def arm(self) -> None:
        self.armed = True

    def disarm(self) -> None:
        self.armed = False


@pytest.fixture
def projector_failure(monkeypatch) -> _ProjectorFailure:
    switch = _ProjectorFailure()
    for name in _PROJECTOR_ENTRYPOINTS:
        original = getattr(PostgresFeatureCaseProjector, name)

        def guarded(self, *args, _original=original, **kwargs):
            if switch.armed:
                raise RuntimeError("injected projector failure")
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(PostgresFeatureCaseProjector, name, guarded)
    return switch


def _rows_with(pg_admin, table: str, column: str, value: str) -> int:
    return pg_admin.execute(
        f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s AND {column}=%s",
        (DB_TENANT_A, value),
    ).fetchone()["n"]


def _export(client: TestClient, proposal_id: str, *, key: str):
    return client.post(
        f"/v1/order-proposals/{proposal_id}/export",
        headers=_auth("owner-a"),
        json={"proposalVersion": 2, "format": "csv", "idempotencyKey": key},
    )


def test_recommendation_leaves_no_proposal_when_the_case_projection_fails(
    client, pg_admin, projector_failure
) -> None:
    key = "atomic-rec:next"
    version_key = f"proposal-version:{key}"
    projector_failure.arm()
    with pytest.raises(RuntimeError, match="injected projector failure"):
        _recommend_again(client, "atomic-rec")

    assert _rows_with(pg_admin, "orders", "idempotency_key", key) == 0
    assert _rows_with(pg_admin, "order_proposal_versions", "idempotency_key", version_key) == 0

    projector_failure.disarm()
    retried = _recommend_again(client, "atomic-rec")
    assert retried.status_code == 201
    assert _rows_with(pg_admin, "orders", "idempotency_key", key) == 1
    assert _lifecycle(pg_admin, retried.json()["item"]["proposal_id"]) == "detected"


def test_new_version_leaves_no_row_when_the_case_transition_fails(
    client, pg_admin, projector_failure
) -> None:
    proposal_id = _prepare_proposal(client, tag="atomic-ver", second_version=False)
    assert _lifecycle(pg_admin, proposal_id) == "detected"

    projector_failure.arm()
    with pytest.raises(RuntimeError, match="injected projector failure"):
        _second_version(client, proposal_id, tag="atomic-ver")

    assert _count(pg_admin, "order_proposal_versions", proposal_id) == 1
    assert _lifecycle(pg_admin, proposal_id) == "detected"

    projector_failure.disarm()
    retried = _second_version(client, proposal_id, tag="atomic-ver")
    assert retried.status_code == 201
    assert _count(pg_admin, "order_proposal_versions", proposal_id) == 2
    assert _lifecycle(pg_admin, proposal_id) == "assessing"


def test_export_leaves_no_row_when_the_case_transition_fails(
    client, pg_admin, projector_failure
) -> None:
    proposal_id = _prepare_proposal(client, tag="atomic-exp")
    assert _lifecycle(pg_admin, proposal_id) == "assessing"

    projector_failure.arm()
    with pytest.raises(RuntimeError, match="injected projector failure"):
        _export(client, proposal_id, key="atomic-exp:export")

    assert _count(pg_admin, "order_proposal_exports", proposal_id) == 0
    assert _lifecycle(pg_admin, proposal_id) == "assessing"

    projector_failure.disarm()
    retried = _export(client, proposal_id, key="atomic-exp:export")
    assert retried.status_code == 201
    assert _count(pg_admin, "order_proposal_exports", proposal_id) == 1
    assert _lifecycle(pg_admin, proposal_id) == "executing"


def test_order_record_leaves_no_row_when_the_case_transition_fails(
    client, pg_admin, projector_failure
) -> None:
    proposal_id = _prepare_proposal(client, tag="atomic-att")

    projector_failure.arm()
    with pytest.raises(RuntimeError, match="injected projector failure"):
        _attest(client, proposal_id, key="atomic-att:order")

    assert _count(pg_admin, "manual_order_attestations", proposal_id) == 0
    assert _lifecycle(pg_admin, proposal_id) == "assessing"

    projector_failure.disarm()
    retried = _attest(client, proposal_id, key="atomic-att:order")
    assert retried.status_code == 201
    assert _count(pg_admin, "manual_order_attestations", proposal_id) == 1
    assert _lifecycle(pg_admin, proposal_id) == "executing"


@pytest.mark.parametrize(
    ("event_type", "quantity", "expected_lifecycle"),
    [("partial", 8, "needs_takeover"), ("received", 12, "resolved")],
)
def test_arrival_leaves_no_row_when_the_case_transition_fails(
    client, pg_admin, projector_failure, event_type, quantity, expected_lifecycle
) -> None:
    tag = f"atomic-arr-{event_type}"
    proposal_id = _prepare_proposal(client, tag=tag)
    assert _attest(client, proposal_id, key=f"{tag}:order").status_code == 201
    assert _lifecycle(pg_admin, proposal_id) == "executing"

    projector_failure.arm()
    with pytest.raises(RuntimeError, match="injected projector failure"):
        _arrive(client, proposal_id, key=f"{tag}:arrival", event_type=event_type, quantity=quantity)

    assert _count(pg_admin, "order_arrival_events", proposal_id) == 0
    assert _lifecycle(pg_admin, proposal_id) == "executing"

    projector_failure.disarm()
    retried = _arrive(
        client, proposal_id, key=f"{tag}:arrival", event_type=event_type, quantity=quantity
    )
    assert retried.status_code == 201
    assert _count(pg_admin, "order_arrival_events", proposal_id) == 1
    assert _lifecycle(pg_admin, proposal_id) == expected_lifecycle
