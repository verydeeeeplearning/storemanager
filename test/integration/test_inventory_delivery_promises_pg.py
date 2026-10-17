"""Delivery date evidence changes timing without confirming or releasing supplier quantity."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation, InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.governance.store import PostgresGovernanceService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A
from test.integration.test_f07_inventory_proposal_api_pg import _seed as _seed
from test.integration.test_f07_inventory_proposal_api_pg import client as client
from test.integration.test_inventory_demands_pg import AUTH, prepared_order, supplier_event

pytestmark = pytest.mark.integration


def current(client):
    return client.get(
        "/v1/inventory/demands", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]


def body(key, expected, *, occurred=None):
    return {
        "expectedArrival": expected.isoformat() if expected else None,
        "occurredAt": (occurred or datetime.now(UTC)).isoformat(),
        "sourceRef": f"synthetic:delivery-message:{key}",
        "idempotencyKey": f"promise:{key}",
    }


def url(item):
    return f"/v1/inventory/allocations/{item['allocations'][0]['allocation_id']}/delivery-promises"


def test_changed_delivery_is_not_quantity_acceptance_or_cancellation(client, pg_admin):
    prepared_order(client)
    original = current(client)
    before = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()
    later = datetime.now(UTC) + timedelta(days=10)
    update = body("later", later)
    saved = client.post(url(original), headers=AUTH, json=update)
    assert saved.status_code == 201, saved.text
    assert saved.json()["item"]["quantity_acceptance"] is False
    assert saved.json()["item"]["provider_receipt"] is False
    after = saved.json()["demand"]
    assert after["received_quantity"] == "0"
    assert after["confirmed_pending_quantity"] == "0"
    assert after["potential_pending_quantity"] == "7"
    assert after["occupied_quantity"] == "7" and after["effective_room_quantity"] == "0"
    order = after["allocations"][0]["order"]
    assert order["expected_arrival"] == original["allocations"][0]["order"]["expected_arrival"]
    assert datetime.fromisoformat(order["current_delivery_promise"]["expected_arrival"]) == later
    stock = client.get("/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}).json()
    assert before["state_ref"] != stock["state_ref"]
    assert stock["items"][0]["supply_timing"]["scheduled_after_period_quantity"] == "7"
    assert stock["items"][0]["recommended_quantity"] == 0
    replay = client.post(url(original), headers=AUTH, json=update)
    assert replay.status_code == 201 and replay.json()["item"]["id"] == saved.json()["item"]["id"]
    conflict = client.post(
        url(original),
        headers=AUTH,
        json={**update, "expectedArrival": (later + timedelta(days=1)).isoformat()},
    )
    assert conflict.status_code == 409, conflict.text
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_delivery_promises").fetchone()["count"]
        == 1
    )


def test_explicit_unknown_and_late_recorded_older_promise_keep_the_current_basis(client):
    prepared_order(client, late=True)
    original = current(client)
    allocation = original["allocations"][0]["allocation_id"]
    ack = client.post(
        f"/v1/inventory/allocations/{allocation}/supplier-events",
        headers=AUTH,
        json=supplier_event("accepted", "promise-quantity-ack"),
    )
    assert ack.status_code == 201, ack.text
    now = datetime.now(UTC)
    unknown = client.post(
        url(original),
        headers=AUTH,
        json=body("unknown", None, occurred=now - timedelta(minutes=30)),
    )
    assert unknown.status_code == 201, unknown.text
    historical = client.post(
        url(original),
        headers=AUTH,
        json=body("historical", now + timedelta(days=1), occurred=now - timedelta(hours=1)),
    )
    assert historical.status_code == 201, historical.text
    after = historical.json()["demand"]
    assert after["allocations"][0]["order"]["current_delivery_promise"]["expected_arrival"] is None
    assert after["confirmed_pending_quantity"] == "7"
    assert after["occupied_quantity"] == "7"
    stock = client.get(
        "/v1/inventory/status", headers=AUTH, params={"store_id": DB_STORE_A}
    ).json()["items"][0]
    assert stock["supply_timing"]["arrival_unknown_quantity"] == "7"
    assert stock["supply_timing"]["confirmed_in_period_quantity"] == "0"
    assert stock["supply_timing"]["uncovered_within_period_quantity"] == "7"
    assert stock["recommended_quantity"] == 0


def test_promise_needs_an_actual_order_and_cannot_forge_authority_or_future_observation(client):
    early = []
    prepared_order(
        client,
        before_order=lambda: early.append(
            client.post(
                url(current(client)),
                headers=AUTH,
                json=body("unplaced", datetime.now(UTC) + timedelta(days=1)),
            )
        ),
    )
    assert early[0].status_code == 409, early[0].text
    item = current(client)
    future = client.post(
        url(item),
        headers=AUTH,
        json=body(
            "future-observation",
            datetime.now(UTC) + timedelta(days=2),
            occurred=datetime.now(UTC) + timedelta(days=1),
        ),
    )
    assert future.status_code == 422, future.text
    forged = client.post(
        url(item), headers=AUTH, json={**body("forged", None), "actorId": "other-owner"}
    )
    assert forged.status_code == 422, forged.text


def test_concurrent_replay_has_one_fact_and_the_same_receipt(client, pg_admin):
    prepared_order(client)
    item = current(client)
    update = body("concurrent", None)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(lambda _: client.post(url(item), headers=AUTH, json=update), range(2))
        )
    assert [r.status_code for r in responses] == [201, 201]
    assert len({r.json()["item"]["id"] for r in responses}) == 1
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_delivery_promises").fetchone()["count"]
        == 1
    )


@pytest.mark.parametrize("forgery", ["actor", "store", "future", "nonmember", "auditor"])
def test_direct_sql_cannot_bypass_delivery_source_authority_and_chronology(
    client, pg_admin, forgery
):
    prepared_order(client)
    item = current(client)
    if forgery == "auditor":
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES(%s,%s,'inventory-auditor',%s,'auditor','active')",
            (uuid4(), DB_TENANT_A, DB_STORE_A),
        )
    error = CheckViolation if forgery == "future" else InsufficientPrivilege
    with pytest.raises(error):
        with pg_admin.transaction():
            current_actor = (
                "inventory-auditor"
                if forgery == "auditor"
                else "not-a-member"
                if forgery == "nonmember"
                else "f07-owner-a"
            )
            GucTenantScope(
                DB_TENANT_A, current_actor, "auditor" if forgery == "auditor" else "owner"
            ).apply(pg_admin)
            if forgery == "auditor":
                rights = pg_admin.execute(
                    "SELECT app.inventory_member_read(%s,%s) AS readable,"
                    "app.manager_conversation_member(%s,%s) AS writable",
                    (DB_TENANT_A, DB_STORE_A, DB_TENANT_A, DB_STORE_A),
                ).fetchone()
                assert rights["readable"] and not rights["writable"]
            pg_admin.execute(
                "INSERT INTO inventory_delivery_promises(id,tenant_id,store_id,demand_id,"
                "allocation_id,expected_arrival,occurred_at,source_ref,idempotency_key,"
                "content_hash,created_by) VALUES(%s,%s,%s,%s,%s,NULL,%s,%s,%s,%s,%s)",
                (
                    uuid4(),
                    DB_TENANT_A,
                    DB_STORE_B if forgery == "store" else DB_STORE_A,
                    item["demand_id"],
                    item["allocations"][0]["allocation_id"],
                    datetime.now(UTC) + timedelta(days=1)
                    if forgery == "future"
                    else datetime.now(UTC),
                    "synthetic:sql-promise",
                    f"sql:promise:{forgery}",
                    "a" * 64,
                    "not-current-owner" if forgery == "actor" else current_actor,
                ),
            )
    assert (
        pg_admin.execute("SELECT count(*) FROM inventory_delivery_promises").fetchone()["count"]
        == 0
    )


def test_delivery_history_is_returned_and_offboarding_blocks_new_facts(
    client, app_conn_factory, admin_conn_factory
):
    prepared_order(client)
    item = current(client)
    update = body("return", None)
    saved = client.post(url(item), headers=AUTH, json=update)
    assert saved.status_code == 201, saved.text
    service = PostgresGovernanceService(app_conn_factory, admin_conn_factory)
    identity = ProductIdentity(DB_TENANT_A, "f07-owner-a", "owner", DB_STORE_A)
    cutoff = datetime.now(UTC)
    requested = service.request_store_offboarding(
        identity,
        store_id=DB_STORE_A,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=["inventory"],
        authority_ref="synthetic://delivery-promise-return",
    )
    service.approve_store_offboarding(identity, requested["requestId"])
    service.activate_store_offboarding(identity, requested["requestId"])
    artifact = service.prepare_return_artifact(
        identity, requested["requestId"], idempotency_key="promise-return"
    )
    content = service.download_return_artifact(
        identity, requested["requestId"], artifact["artifactId"]
    )
    rows = json.loads(content)["resources"]["inventory"]["rows"]
    promises = [row for row in rows if row["sourceTable"] == "inventory_delivery_promises"]
    assert len(promises) == 1 and promises[0]["id"] == saved.json()["item"]["id"]
    denied = client.post(url(item), headers=AUTH, json=body("after-offboard", None))
    assert denied.status_code != 201, denied.text


def test_recorded_delivery_evidence_cannot_be_overwritten(client, pg_admin):
    prepared_order(client)
    saved = client.post(url(current(client)), headers=AUTH, json=body("immutable", None))
    assert saved.status_code == 201, saved.text
    with pytest.raises(InsufficientPrivilege, match="append-only"):
        with pg_admin.transaction():
            GucTenantScope(DB_TENANT_A, "f07-owner-a", "owner").apply(pg_admin)
            pg_admin.execute(
                "UPDATE inventory_delivery_promises SET expected_arrival=clock_timestamp() "
                "WHERE id=%s",
                (saved.json()["item"]["id"],),
            )
    assert (
        current(client)["allocations"][0]["order"]["current_delivery_promise"]["expected_arrival"]
        is None
    )


@pytest.mark.parametrize("known", [False, True])
def test_native_delivery_observation_fits_the_existing_model_privacy_boundary(
    client, app_conn_factory, known
):
    from src.infrastructure.model.gateway import (
        _contains_unredactable_person_identity,
        _has_unstructured_payload_pii,
    )

    from test.integration.test_inventory_demands_pg import native_demand_reader

    demand_id, _ = prepared_order(client)
    expected = datetime.now(UTC) + timedelta(days=1) if known else None
    saved = client.post(url(current(client)), headers=AUTH, json=body("native", expected))
    assert saved.status_code == 201, saved.text
    observation = {
        "data": {"demand_ledger": native_demand_reader(app_conn_factory, demand_id=demand_id)}
    }
    payload = {"messages": [{"role": "tool", "content": json.dumps(observation)}]}
    assert not _contains_unredactable_person_identity(payload, trusted_candidate_tools=None)
    assert not _has_unstructured_payload_pii(payload, (), trusted_candidate_tools=None)
    allocation = observation["data"]["demand_ledger"]["items"][0]["allocations"][0]
    promise = allocation["current_delivery_promise"]
    assert promise["id"] == saved.json()["item"]["id"]
    assert (promise["expected_arrival"] is None) is (not known)
    assert "current_delivery_promise" not in allocation["order"]
