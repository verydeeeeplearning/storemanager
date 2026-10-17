"""Inventory demand uses the shared allocation ledger instead of a second counter."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_f07_inventory_proposal_api_pg import _seed as _seed
from test.integration.test_f07_inventory_proposal_api_pg import client as client
from test.integration.test_inventory_movements_pg import count_body

pytestmark = pytest.mark.integration
AUTH = {"Authorization": "Bearer owner-a"}


def demand_body():
    start = datetime.now(UTC) + timedelta(days=1)
    return {
        "storeId": DB_STORE_A,
        "sku": "beans",
        "unit": "kg",
        "quantity": "10",
        "neededFrom": start.isoformat(),
        "neededUntil": (start + timedelta(hours=6)).isoformat(),
        "sourceRef": "manual:synthetic-weekend-demand",
        "allowedSurplus": "0",
        "substitutions": [{"sku": "decaf", "unit": "g", "equivalentUnits": "0.0009"}],
    }


def test_inventory_demand_is_idempotent_and_cannot_silently_change_its_unit_or_quantity(client):
    body = demand_body()
    created = client.post("/v1/inventory/demands", headers=AUTH, json=body)
    assert created.status_code == 201, created.text
    item = created.json()["item"]
    assert item["sku"] == "beans" and item["quantity"] == "10"
    assert item["unallocated_quantity"] == "10" and item["fulfilled"] is False
    replay = client.post("/v1/inventory/demands", headers=AUTH, json=body)
    assert replay.status_code == 201 and replay.json()["item"]["demand_id"] == item["demand_id"]
    changed = client.post("/v1/inventory/demands", headers=AUTH, json={**body, "unit": "g"})
    assert changed.status_code == 409, changed.text
    listed = client.get("/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A})
    assert listed.status_code == 200 and len(listed.json()["items"]) == 1


def proposal(client, key, cover, policy_version):
    saved = client.put(
        "/v1/inventory/policies/beans",
        headers=AUTH,
        json={
            "storeId": DB_STORE_A,
            "expectedVersion": policy_version,
            "unit": "kg",
            "targetCoverDays": cover,
            "safetyStockUnits": 0,
            "leadTimeDays": 0,
            "packSize": 1,
            "minOrderQty": 1,
            "supplierId": f"supplier-{key}",
            "idempotencyKey": f"policy:{key}",
        },
    )
    assert saved.status_code == 200, saved.text
    result = client.post(
        "/v1/ops/order-recommendations",
        headers=AUTH,
        json={
            "storeId": DB_STORE_A,
            "sku": "beans",
            "name": "원두",
            "onHandUnits": 0,
            "dailyUsageUnits": 1,
            "unitCostKrw": 1000,
            "leadTimeDays": 0,
            "targetCoverDays": cover,
            "asOf": datetime.now(UTC).date().isoformat(),
            "idempotencyKey": f"proposal:{key}",
        },
    )
    assert result.status_code == 201, result.text
    assert result.json()["item"]["quantity"] == cover
    return result.json()["item"]["proposal_id"]


def test_potential_supplier_supply_occupies_the_same_demand_and_not_another_period(client):
    body = demand_body()
    identifier = client.post("/v1/inventory/demands", headers=AUTH, json=body).json()["item"][
        "demand_id"
    ]
    a, b, c = (
        proposal(client, key, quantity, version)
        for key, quantity, version in (("a", 7, 0), ("b", 7, 1), ("c", 3, 2))
    )

    def attach(demand_id, proposal_id, available_at=body["neededFrom"]):
        return client.post(
            f"/v1/inventory/demands/{demand_id}/order-lines",
            headers=AUTH,
            json={
                "proposalId": proposal_id,
                "proposalVersion": 1,
                "sku": "beans",
                "availableAt": available_at,
            },
        )

    first = attach(identifier, a)
    assert first.status_code == 201, first.text
    assert first.json()["item"]["potential_pending_quantity"] == "7"
    assert attach(identifier, a).json()["item"]["occupied_quantity"] == "7"
    assert attach(identifier, b).status_code == 409
    filled = attach(identifier, c)
    assert filled.status_code == 201, filled.text
    assert filled.json()["item"]["unallocated_quantity"] == "0"
    assert filled.json()["item"]["fulfilled"] is False
    later = {
        **body,
        "sourceRef": "manual:later-demand",
        "neededFrom": (datetime.fromisoformat(body["neededFrom"]) + timedelta(days=2)).isoformat(),
        "neededUntil": (
            datetime.fromisoformat(body["neededUntil"]) + timedelta(days=2)
        ).isoformat(),
    }
    next_id = client.post("/v1/inventory/demands", headers=AUTH, json=later).json()["item"][
        "demand_id"
    ]
    assert (
        attach(next_id, a, later["neededFrom"]).status_code == 409
    )  # same physical line cannot fill two demands.
    assert attach(next_id, b, later["neededFrom"]).status_code == 201


def prepared_order(
    client,
    *,
    late=False,
    actual_quantity=None,
    before_order=None,
    arrival_expected=True,
    arrival_delay_days=0,
):
    body = {**demand_body(), "quantity": "7"}
    if late:
        body.update(
            neededFrom=(datetime.now(UTC) - timedelta(hours=2)).isoformat(),
            neededUntil=(datetime.now(UTC) - timedelta(hours=1)).isoformat(),
        )
    demand = client.post("/v1/inventory/demands", headers=AUTH, json=body).json()["item"]
    proposal_id = proposal(client, "receipt", 7, 0)
    result = client.post(
        f"/v1/inventory/demands/{demand['demand_id']}/order-lines",
        headers=AUTH,
        json={
            "proposalId": proposal_id,
            "proposalVersion": 1,
            "sku": "beans",
            "availableAt": body["neededFrom"],
        },
    )
    assert result.status_code == 201, result.text
    counted = client.post(
        "/v1/inventory/snapshots",
        headers=AUTH,
        json=count_body(
            "demand-count", 0, snapshotBasis="physical_count", expectedLedgerRevision=0
        ),
    )
    assert counted.status_code == 201, counted.text
    if before_order is not None:
        before_order()
    ordered = client.post(
        f"/v1/order-proposals/{proposal_id}/manual-order-attestations",
        headers=AUTH,
        json={
            "proposalVersion": 1,
            "orderedAt": (
                datetime.now(UTC) - timedelta(hours=3) if late else datetime.now(UTC)
            ).isoformat(),
            "reference": "synthetic-phone-order",
            "expectedArrival": (
                datetime.fromisoformat(body["neededFrom"]) + timedelta(days=arrival_delay_days)
            ).isoformat()
            if arrival_expected
            else None,
            "editedLines": []
            if actual_quantity is None
            else [
                {"sku": "beans", "unit": "kg", "quantity": actual_quantity, "unitCostKrw": 1000},
            ],
            "idempotencyKey": "manual-order:receipt",
        },
    )
    assert ordered.status_code == 201, ordered.text
    return demand["demand_id"], proposal_id


def test_partial_arrival_updates_the_shared_demand_and_stock_once(client, pg_admin):
    demand_id, proposal_id = prepared_order(client)
    body = {
        "proposalVersion": 1,
        "arrivedAt": datetime.now(UTC).isoformat(),
        "eventType": "partial",
        "evidenceRef": "manual:synthetic-receipt",
        "receivedLines": [{"sku": "beans", "unit": "kg", "quantity": "2"}],
        "idempotencyKey": "arrival:demand-partial",
    }
    url = f"/v1/order-proposals/{proposal_id}/arrival-events"
    received = client.post(url, headers=AUTH, json=body)
    assert received.status_code == 201, received.text
    latest = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert latest["demand_id"] == demand_id and latest["received_quantity"] == "2"
    assert (
        latest["potential_pending_quantity"] == "5" and latest["confirmed_pending_quantity"] == "0"
    )
    assert latest["fulfilled"] is False and latest["occupied_quantity"] == "7"
    assert (
        client.post(url, headers=AUTH, json=body).json()["item"]["event_id"]
        == received.json()["item"]["event_id"]
    )
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_supply_receipts").fetchone()["count"] == 1
    )
    stock = client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}).json()
    assert stock["items"][0]["available_quantity"] == "2"
    assert latest["supply_receipts"][0]["source_ref"] == body["evidenceRef"]


def arrival_body(key="one"):
    return {
        "proposalVersion": 1,
        "arrivedAt": datetime.now(UTC).isoformat(),
        "eventType": "partial",
        "evidenceRef": f"manual:receipt:{key}",
        "receivedLines": [{"sku": "beans", "unit": "kg", "quantity": "2"}],
        "idempotencyKey": f"demand-arrival:{key}",
    }


def test_late_arrival_remains_physical_stock_without_fulfilling_the_expired_period(client):
    _, proposal_id = prepared_order(client, late=True)
    received = client.post(
        f"/v1/order-proposals/{proposal_id}/arrival-events", headers=AUTH, json=arrival_body("late")
    )
    assert received.status_code == 201, received.text
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert item["received_quantity"] == "0" and item["occupied_quantity"] == "0"
    assert item["unallocated_quantity"] == "7" and item["fulfilled"] is False
    assert item["supply_receipts"][0]["surplus_quantity"] == "2"
    assert item["supply_receipts"][0]["released_quantity"] == "7"
    stock = client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}).json()
    assert stock["items"][0]["available_quantity"] == "2"


def test_case_projection_failure_rolls_back_demand_receipt_and_stock(client, pg_admin):
    from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector

    _, proposal_id = prepared_order(client)
    with patch.object(
        PostgresFeatureCaseProjector,
        "transition_in_transaction",
        side_effect=RuntimeError("projection failed"),
    ):
        with pytest.raises(RuntimeError, match="projection failed"):
            client.post(
                f"/v1/order-proposals/{proposal_id}/arrival-events",
                headers=AUTH,
                json=arrival_body("rollback"),
            )
    item = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert item["received_quantity"] == "0" and item["potential_pending_quantity"] == "7"
    for table in ("order_arrival_events", "inventory_movements", "inventory_supply_receipts"):
        assert pg_admin.execute(f"SELECT count(*) FROM {table}").fetchone()["count"] == 0


def test_bound_inventory_counters_cannot_change_without_the_source_journal(client, pg_admin):
    prepared_order(client)
    with pytest.raises(CheckViolation, match="source journal"):
        with pg_admin.transaction():
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(pg_admin)
            pg_admin.execute("UPDATE manager_demand_allocations SET received=1")


def supplier_event(kind, key, **changes):
    return {
        "kind": kind,
        "occurredAt": datetime.now(UTC).isoformat(),
        "sourceRef": f"manual:supplier-call:{key}",
        "idempotencyKey": f"supplier-event:{key}",
    } | changes


def test_supplier_acceptance_and_cancellation_keep_partial_receipts_and_late_goods_distinct(client):
    _, proposal_id = prepared_order(client)
    received = client.post(
        f"/v1/order-proposals/{proposal_id}/arrival-events",
        headers=AUTH,
        json=arrival_body("before-ack"),
    )
    assert received.status_code == 201, received.text
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    allocation_id = demand["allocations"][0]["allocation_id"]
    url = f"/v1/inventory/allocations/{allocation_id}/supplier-events"
    accepted = client.post(url, headers=AUTH, json=supplier_event("accepted", "ack"))
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["demand"]["confirmed_pending_quantity"] == "5"
    assert accepted.json()["item"]["provider_receipt"] is False
    cancelled_body = supplier_event("cancelled", "cancel-rest")
    cancelled = client.post(url, headers=AUTH, json=cancelled_body)
    assert cancelled.status_code == 201, cancelled.text
    assert cancelled.json()["demand"]["occupied_quantity"] == "2"
    assert (
        client.post(url, headers=AUTH, json=cancelled_body).json()["item"]["id"]
        == cancelled.json()["item"]["id"]
    )
    body = arrival_body("after-cancellation")
    body["receivedLines"][0]["quantity"] = "5"
    assert (
        client.post(
            f"/v1/order-proposals/{proposal_id}/arrival-events", headers=AUTH, json=body
        ).status_code
        == 201
    )
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert demand["received_quantity"] == "2" and demand["fulfilled"] is False
    assert demand["supply_receipts"][0]["surplus_quantity"] == "5"
    assert demand["unallocated_supply_quantity"] == "5" and demand["effective_room_quantity"] == "0"


def test_late_acceptance_is_kept_and_blocks_an_alternative_of_the_same_need(client):
    alternatives = []
    demand_id, _ = prepared_order(
        client, before_order=lambda: alternatives.append(proposal(client, "alternative", 7, 1))
    )
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    allocation_id = demand["allocations"][0]["allocation_id"]
    url = f"/v1/inventory/allocations/{allocation_id}/supplier-events"
    cancelled = client.post(url, headers=AUTH, json=supplier_event("cancelled", "early-cancel"))
    assert cancelled.status_code == 201, cancelled.text
    accepted = client.post(url, headers=AUTH, json=supplier_event("accepted", "late-ack"))
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["demand"]["occupied_quantity"] == "0"
    assert accepted.json()["demand"]["unallocated_supply_quantity"] == "7"
    other = alternatives[0]
    alternative = client.post(
        f"/v1/inventory/demands/{demand_id}/order-lines",
        headers=AUTH,
        json={
            "proposalId": other,
            "proposalVersion": 1,
            "sku": "beans",
            "availableAt": demand["needed_from"],
        },
    )
    assert alternative.status_code == 409, alternative.text


def test_same_timestamp_late_acceptance_still_exposes_released_supply(client):
    prepared_order(client)
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    url = f"/v1/inventory/allocations/{demand['allocations'][0]['allocation_id']}/supplier-events"
    occurred = datetime.now(UTC).isoformat()
    assert (
        client.post(
            url,
            headers=AUTH,
            json=supplier_event("cancelled", "same-second-cancel", occurredAt=occurred),
        ).status_code
        == 201
    )
    ack = client.post(
        url, headers=AUTH, json=supplier_event("accepted", "same-second-ack", occurredAt=occurred)
    )
    assert ack.status_code == 201, ack.text
    assert ack.json()["demand"]["unallocated_supply_quantity"] == "7"


def test_supplier_partial_cancel_replay_conflict_and_current_membership(client):
    prepared_order(client)
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    url = f"/v1/inventory/allocations/{demand['allocations'][0]['allocation_id']}/supplier-events"
    body = supplier_event("cancelled", "partial-cancel", quantity="2", unit="kg")
    for token in ("staff-a", "owner-b"):
        assert (
            client.post(url, headers={"Authorization": f"Bearer {token}"}, json=body).status_code
            == 403
        )
    cancelled = client.post(url, headers=AUTH, json=body)
    assert cancelled.status_code == 201, cancelled.text
    assert cancelled.json()["demand"]["potential_pending_quantity"] == "5"
    assert client.post(url, headers=AUTH, json={**body, "quantity": "3"}).status_code == 409
    assert (
        client.post(
            url,
            headers=AUTH,
            json=supplier_event("cancelled", "too-much", quantity="6", unit="kg"),
        ).status_code
        == 409
    )
    partial = client.post(
        url,
        headers=AUTH,
        json=supplier_event("accepted", "partial-acceptance", quantity="2", unit="kg"),
    )
    assert partial.status_code == 201, partial.text
    assert partial.json()["demand"]["confirmed_pending_quantity"] == "2"
    assert partial.json()["demand"]["potential_pending_quantity"] == "3"
    assert partial.json()["demand"]["occupied_quantity"] == "5"


def test_confirmed_pending_cannot_be_forged_without_supplier_source(client, pg_admin):
    prepared_order(client)
    with pytest.raises(CheckViolation, match="explicit supplier acceptance"):
        with pg_admin.transaction():
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(pg_admin)
            pg_admin.execute("UPDATE manager_demand_allocations SET state='confirmed'")


@pytest.mark.parametrize("actual,remaining,risk", [(3, "3", "0"), (9, "7", "2")])
def test_actual_manual_order_quantity_reconciles_the_shared_demand(client, actual, remaining, risk):
    prepared_order(client, actual_quantity=actual)
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert demand["potential_pending_quantity"] == remaining
    assert demand["unallocated_supply_quantity"] == risk
    assert demand["allocations"][0]["order"]["quantity"] == str(actual)
    assert demand["allocations"][0]["order"]["proposal_quantity"] == "7"
    assert demand["allocations"][0]["order"]["quantity_basis"] == "manual_order"
    allocation_id = demand["allocations"][0]["allocation_id"]
    accepted = client.post(
        f"/v1/inventory/allocations/{allocation_id}/supplier-events",
        headers=AUTH,
        json=supplier_event("accepted", "actual-order-ack"),
    )
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["item"]["accepted_quantity"] == str(actual)
    assert accepted.json()["demand"]["confirmed_pending_quantity"] == remaining
    assert accepted.json()["demand"]["unallocated_supply_quantity"] == risk


def test_cancelled_supply_leaves_the_stock_calculation_and_changes_its_read_basis(client):
    prepared_order(client)
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    before = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()
    allocation_id = demand["allocations"][0]["allocation_id"]
    cancelled = client.post(
        f"/v1/inventory/allocations/{allocation_id}/supplier-events",
        headers=AUTH,
        json=supplier_event("cancelled", "stock-inbound", quantity="2", unit="kg"),
    )
    assert cancelled.status_code == 201, cancelled.text
    after = client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}).json()
    assert before["items"][0]["formula_inputs"]["confirmed_inbound"] == 7
    assert after["items"][0]["formula_inputs"]["confirmed_inbound"] == 5
    assert before["state_ref"] != after["state_ref"]


def test_linking_a_previously_received_order_reconciles_its_existing_source_once(client):
    body = {**demand_body(), "quantity": "7"}
    demand_id = client.post("/v1/inventory/demands", headers=AUTH, json=body).json()["item"][
        "demand_id"
    ]
    proposal_id = proposal(client, "historical", 7, 0)
    ordered = client.post(
        f"/v1/order-proposals/{proposal_id}/manual-order-attestations",
        headers=AUTH,
        json={
            "proposalVersion": 1,
            "orderedAt": datetime.now(UTC).isoformat(),
            "reference": "synthetic-historical-order",
            "editedLines": [],
            "idempotencyKey": "historical-order",
        },
    )
    assert ordered.status_code == 201, ordered.text
    arrival = client.post(
        f"/v1/order-proposals/{proposal_id}/arrival-events",
        headers=AUTH,
        json=arrival_body("before-binding"),
    )
    assert arrival.status_code == 201, arrival.text
    url = f"/v1/inventory/demands/{demand_id}/order-lines"
    link = {
        "proposalId": proposal_id,
        "proposalVersion": 1,
        "sku": "beans",
        "availableAt": body["neededFrom"],
    }
    for _ in range(2):
        linked = client.post(url, headers=AUTH, json=link)
        assert linked.status_code == 201, linked.text
        assert linked.json()["item"]["received_quantity"] == "2"
        assert linked.json()["item"]["potential_pending_quantity"] == "5"
        assert len(linked.json()["item"]["supply_receipts"]) == 1


def test_native_manager_reads_the_real_demand_and_supplier_facts_without_writing(
    client,
    app_conn_factory,
    pg_admin,
):
    from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

    from test.builders import make_identity

    demand_id, _ = prepared_order(client)
    reader = PostgresManagerWorkSources(app_conn_factory, expected_grant_sources=("bizinfo",))
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        store_id=DB_STORE_A,
        actor_id="f07-owner-a",
        caller_actor_id="f07-owner-a",
        actor_role="owner",
        auth_type="on_behalf_of",
        authority_context={"manager_feature_id": "F07", "manager_inventory_view": "demands"},
    )
    data = reader.read(identity, GucTenantScope(DB_TENANT_A))["data"]["demand_ledger"]
    assert data["total_count"] == 1 and data["items"][0]["demand_id"] == demand_id
    assert data["items"][0]["potential_pending_quantity"] == "7"
    assert data["items"][0]["received_quantity"] == "0"
    assert data["items"][0]["fulfilled"] is False
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_supplier_events").fetchone()["count"] == 0
    )


def native_demand_reader(app_conn_factory, **selectors):
    from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

    from test.builders import make_identity

    reader = PostgresManagerWorkSources(app_conn_factory, expected_grant_sources=("bizinfo",))
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        store_id=DB_STORE_A,
        actor_id="f07-owner-a",
        caller_actor_id="f07-owner-a",
        actor_role="owner",
        auth_type="on_behalf_of",
        authority_context={
            "manager_feature_id": "F07",
            "manager_inventory_view": "demands",
            **{f"manager_inventory_{key}": value for key, value in selectors.items()},
        },
    )
    return reader.read(identity, GucTenantScope(DB_TENANT_A))["data"]["demand_ledger"]


def test_native_demand_pages_share_their_basis_and_reject_new_source_writes(
    client, app_conn_factory
):
    for number in range(4):
        created = client.post(
            "/v1/inventory/demands",
            headers=AUTH,
            json={
                **demand_body(),
                "sourceRef": f"synthetic:page:{number}",
            },
        )
        assert created.status_code == 201, created.text
    first = native_demand_reader(app_conn_factory)
    assert first["total_count"] == 4 and first["truncated"] is True
    second = native_demand_reader(
        app_conn_factory,
        after_demand_id=first["next_after_demand_id"],
        expected_state_ref=first["state_ref"],
    )
    assert second["truncated"] is False and second["state_ref"] == first["state_ref"]
    ids = [item["demand_id"] for page in (first, second) for item in page["items"]]
    assert len(ids) == len(set(ids)) == 4
    assert (
        client.post(
            "/v1/inventory/demands",
            headers=AUTH,
            json={
                **demand_body(),
                "sourceRef": "synthetic:changed-page",
            },
        ).status_code
        == 201
    )
    changed = native_demand_reader(
        app_conn_factory,
        after_demand_id=first["next_after_demand_id"],
        expected_state_ref=first["state_ref"],
    )
    assert changed["request_status"] == "source_changed" and changed["restart_required"] is True
    assert changed["items"] == [] and changed["restart_query"] == {"view": "demands"}
    restarted = native_demand_reader(app_conn_factory)
    assert restarted["total_count"] == 5 and restarted["state_ref"] == changed["state_ref"]


def test_native_demand_read_stays_coherent_when_a_supplier_fact_arrives_mid_read(
    client, app_conn_factory
):
    from src.infrastructure.persistence import inventory_demand_projection as projection

    demand_id, _ = prepared_order(client)
    allocation_id = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]["allocations"][0]["allocation_id"]
    original_load = projection.load
    changed = False

    def change_after_basis(cur, writer, identifier):
        nonlocal changed
        if not changed:
            changed = True
            result = client.post(
                f"/v1/inventory/allocations/{allocation_id}/supplier-events",
                headers=AUTH,
                json=supplier_event("cancelled", "during-native-read", quantity="2", unit="kg"),
            )
            assert result.status_code == 201, result.text
        return original_load(cur, writer, identifier)

    with patch.object(projection, "load", side_effect=change_after_basis):
        before = native_demand_reader(app_conn_factory, demand_id=demand_id)
    after = native_demand_reader(app_conn_factory, demand_id=demand_id)
    assert before["items"][0]["potential_pending_quantity"] == "7"
    assert after["items"][0]["potential_pending_quantity"] == "5"
    assert before["state_ref"] != after["state_ref"]
    assert before["items"][0]["supplier_events"] == []
    assert after["items"][0]["supplier_events"][0]["cancelled_quantity"] == "2"


def test_native_late_success_is_an_unallocated_balance_not_confirmed_pending(
    client, app_conn_factory
):
    from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

    from test.builders import make_identity

    demand_id, _ = prepared_order(client)
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    allocation_id = demand["allocations"][0]["allocation_id"]
    for kind in ("cancelled", "accepted"):
        result = client.post(
            f"/v1/inventory/allocations/{allocation_id}/supplier-events",
            headers=AUTH,
            json=supplier_event(kind, f"native-semantic-{kind}"),
        )
        assert result.status_code == 201, result.text
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        store_id=DB_STORE_A,
        actor_id="f07-owner-a",
        caller_actor_id="f07-owner-a",
        actor_role="owner",
        auth_type="on_behalf_of",
        authority_context={"manager_feature_id": "F07", "manager_inventory_sku": "beans"},
    )
    stock = PostgresManagerWorkSources(app_conn_factory, expected_grant_sources=("bizinfo",)).read(
        identity, GucTenantScope(DB_TENANT_A)
    )
    formula = stock["data"]["inventory"]["items"][0]["order_calculation"]
    assert formula["recorded_order_balance_quantity"] == 7
    assert "confirmed_not_arrived_quantity" not in formula
    ledger = native_demand_reader(app_conn_factory, demand_id=demand_id)["items"][0]
    assert (
        ledger["confirmed_pending_quantity"] == "0" and ledger["unallocated_supply_quantity"] == "7"
    )
    assert ledger["allocations"][0]["supply_state"] == "settled"
    assert ledger["allocations"][0]["pending_quantity"] == "0"


def surplus_receipt(client):
    demand_id, proposal_id = prepared_order(client)
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    allocation_id = demand["allocations"][0]["allocation_id"]
    assert (
        client.post(
            f"/v1/inventory/allocations/{allocation_id}/supplier-events",
            headers=AUTH,
            json=supplier_event("cancelled", "before-surplus"),
        ).status_code
        == 201
    )
    arrival = client.post(
        f"/v1/order-proposals/{proposal_id}/arrival-events",
        headers=AUTH,
        json=arrival_body("surplus"),
    )
    assert arrival.status_code == 201, arrival.text
    demand = client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    return demand_id, allocation_id, demand["supply_receipts"][0]["id"]


def test_surplus_arrival_fulfills_a_new_allocation_without_resurrecting_the_released_one(
    client, pg_admin
):
    demand_id, original, receipt_id = surplus_receipt(client)
    before = pg_admin.execute("SELECT count(*) FROM inventory_movements").fetchone()["count"]
    body = {
        "sourceReceiptId": receipt_id,
        "quantity": "2",
        "unit": "kg",
        "idempotencyKey": "surplus-assignment:one",
    }
    url = f"/v1/inventory/demands/{demand_id}/received-stock"
    assigned = client.post(url, headers=AUTH, json=body)
    assert assigned.status_code == 201, assigned.text
    item = assigned.json()["demand"]
    assert item["received_quantity"] == "2" and item["unallocated_supply_quantity"] == "0"
    old = next(a for a in item["allocations"] if a["allocation_id"] == original)
    assert old["received"] == "0" and old["released"] == "7"
    assert (
        client.post(url, headers=AUTH, json=body).json()["item"]["id"]
        == assigned.json()["item"]["id"]
    )
    assert client.post(url, headers=AUTH, json={**body, "quantity": "1"}).status_code == 409
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_movements").fetchone()["count"] == before
    )


def test_the_same_surplus_cannot_fill_two_different_demands(client):
    demand_id, _, receipt_id = surplus_receipt(client)
    body = {
        "sourceReceiptId": receipt_id,
        "quantity": "2",
        "unit": "kg",
        "idempotencyKey": "surplus-assignment:first",
    }
    first = client.post(
        f"/v1/inventory/demands/{demand_id}/received-stock", headers=AUTH, json=body
    )
    assert first.status_code == 201, first.text
    other = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={**demand_body(), "sourceRef": "synthetic:other-surplus-need"},
    ).json()["item"]["demand_id"]
    duplicate = client.post(
        f"/v1/inventory/demands/{other}/received-stock",
        headers=AUTH,
        json={**body, "idempotencyKey": "surplus-assignment:other"},
    )
    assert duplicate.status_code == 409, duplicate.text


def test_surplus_source_list_and_native_basis_follow_cross_demand_assignment(
    client, app_conn_factory
):
    original_id, _, receipt_id = surplus_receipt(client)
    before = native_demand_reader(app_conn_factory, demand_id=original_id)
    original_receipt = next(
        r for r in before["items"][0]["supply_receipts"] if r["id"] == receipt_id
    )
    assert original_receipt["unassigned_receipt_quantity_limit"] == "2"
    sources = client.get(
        "/v1/inventory/received-surplus", headers=AUTH, params={"store_id": DB_STORE_A}
    )
    assert sources.status_code == 200, sources.text
    assert sources.json()["items"][0]["id"] == receipt_id
    assert sources.json()["items"][0]["assignable_quantity"] == "2"
    target_id = client.post(
        "/v1/inventory/demands",
        headers=AUTH,
        json={**demand_body(), "sourceRef": "synthetic:cross-demand-assignment"},
    ).json()["item"]["demand_id"]
    assigned = client.post(
        f"/v1/inventory/demands/{target_id}/received-stock",
        headers=AUTH,
        json={
            "sourceReceiptId": receipt_id,
            "quantity": "2",
            "unit": "kg",
            "idempotencyKey": "cross-demand-stock",
        },
    )
    assert assigned.status_code == 201, assigned.text
    assert (
        client.get(
            "/v1/inventory/received-surplus", headers=AUTH, params={"store_id": DB_STORE_A}
        ).json()["items"]
        == []
    )
    after = native_demand_reader(app_conn_factory, demand_id=original_id)
    receipt_after = next(r for r in after["items"][0]["supply_receipts"] if r["id"] == receipt_id)
    assert receipt_after["surplus_quantity"] == "2"
    assert receipt_after["unassigned_receipt_quantity_limit"] == "0"
    assert before["state_ref"] != after["state_ref"]
    assert after["items"][0]["unallocated_supply_quantity"] == "0"
    target = native_demand_reader(app_conn_factory, demand_id=target_id)["items"][0]
    assert target["stock_apportionments"][0]["source_receipt_ref"].endswith(receipt_id)
    assert (
        target["stock_apportionments"][0].get("reservation_ref")
        == assigned.json()["item"]["reservation_ref"]
    )
    assert (
        target["received_quantity"] == "2"
        and target["stock_apportionments"][0]["stock_movement_created"] is False
    )


def test_concurrent_assignments_share_one_physical_surplus(client, pg_admin):
    demand_id, _, receipt_id = surplus_receipt(client)

    def assign(number):
        return client.post(
            f"/v1/inventory/demands/{demand_id}/received-stock",
            headers=AUTH,
            json={
                "sourceReceiptId": receipt_id,
                "quantity": "2",
                "unit": "kg",
                "idempotencyKey": f"racing-surplus:{number}",
            },
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(assign, (1, 2))) == [201, 409]
    assert (
        pg_admin.execute(
            "SELECT sum(quantity) AS assigned FROM inventory_supply_apportionments"
        ).fetchone()["assigned"]
        == 2
    )


def test_apportionment_source_journal_cannot_commit_without_the_received_counter(client, pg_admin):
    from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter
    from src.infrastructure.persistence.stock_reservations import create_reservation

    demand_id, _, receipt_id = surplus_receipt(client)
    source = pg_admin.execute(
        "SELECT * FROM inventory_supply_receipts WHERE id=%s", (receipt_id,)
    ).fetchone()
    identifier = str(uuid4())
    with pytest.raises(CheckViolation, match="exact received allocation"):
        with pg_admin.transaction(), pg_admin.cursor() as cur:
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(pg_admin)
            deadline = cur.execute(
                "SELECT needed_until FROM manager_demands WHERE demand_id=%s", (demand_id,)
            ).fetchone()["needed_until"]
            hold = create_reservation(
                cur,
                tenant_id=DB_TENANT_A,
                store_id=DB_STORE_A,
                actor_id="f07-owner-a",
                sku=source["sku"],
                quantity=Decimal(2),
                unit="kg",
                expires_at=deadline,
                source_ref=f"inventory-apportion:{identifier}",
                idempotency_key=f"counter-hold:{identifier}",
                now=datetime.now(UTC),
            )
            allocation = DemandLedgerSql.allocate(
                cur,
                LedgerWriter(DB_TENANT_A, DB_STORE_A, "f07-owner-a"),
                demand_id,
                source_ref=f"inventory-stock:{identifier}",
                quantity=Decimal(2),
                available_at=source["arrived_at"],
            ).allocation
            assert allocation is not None
            cur.execute(
                "INSERT INTO inventory_supply_apportionments(id,tenant_id,store_id,demand_id,"
                "allocation_id,source_receipt_id,quantity,unit,canonical_quantity,"
                "idempotency_key,content_hash,created_by,received_quantity_before,reservation_id) "
                "VALUES(%s,%s,%s,%s,%s,%s,2,'kg',2,'direct-unreceived',%s,'f07-owner-a',"
                "(SELECT coalesce(sum(received),0) FROM manager_demand_allocations "
                "WHERE tenant_id=%s AND demand_id=%s),%s)",
                (
                    identifier,
                    DB_TENANT_A,
                    DB_STORE_A,
                    demand_id,
                    allocation.allocation_id,
                    receipt_id,
                    "a" * 64,
                    DB_TENANT_A,
                    demand_id,
                    hold.reservation_id,
                ),
            )


def test_sql_cannot_assign_the_same_physical_surplus_twice(client, pg_admin):
    from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter

    demand_id, _, receipt_id = surplus_receipt(client)
    first = client.post(
        f"/v1/inventory/demands/{demand_id}/received-stock",
        headers=AUTH,
        json={
            "sourceReceiptId": receipt_id,
            "quantity": "2",
            "unit": "kg",
            "idempotencyKey": "sql-capacity-first",
        },
    )
    assert first.status_code == 201, first.text
    source = pg_admin.execute(
        "SELECT * FROM inventory_supply_receipts WHERE id=%s", (receipt_id,)
    ).fetchone()
    identifier = str(uuid4())
    with pytest.raises(CheckViolation, match="surplus is already apportioned"):
        with pg_admin.transaction(), pg_admin.cursor() as cur:
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(pg_admin)
            writer = LedgerWriter(DB_TENANT_A, DB_STORE_A, "f07-owner-a")
            allocation = DemandLedgerSql.allocate(
                cur,
                writer,
                demand_id,
                source_ref=f"inventory-stock:{identifier}",
                quantity=Decimal(2),
                available_at=source["arrived_at"],
            ).allocation
            assert allocation is not None
            cur.execute(
                "INSERT INTO inventory_supply_apportionments(id,tenant_id,store_id,demand_id,"
                "allocation_id,source_receipt_id,quantity,unit,canonical_quantity,"
                "idempotency_key,content_hash,created_by,received_quantity_before) "
                "VALUES(%s,%s,%s,%s,%s,%s,2,'kg',2,'direct-over-capacity',%s,'f07-owner-a',"
                "(SELECT coalesce(sum(received),0) FROM manager_demand_allocations "
                "WHERE tenant_id=%s AND demand_id=%s))",
                (
                    identifier,
                    DB_TENANT_A,
                    DB_STORE_A,
                    demand_id,
                    allocation.allocation_id,
                    receipt_id,
                    "a" * 64,
                    DB_TENANT_A,
                    demand_id,
                ),
            )
            DemandLedgerSql.receive(cur, writer, demand_id, allocation.allocation_id, Decimal(2))
