"""Current-effective declaration selection is independent of notification targets."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from src.domain.entities.work_plan import WorkGate
from src.domain.value_objects.manager import EffectCapability

from test.conftest import DB_STORE_A, DB_STORE_B
from test.integration.test_operation_session_declaration_pg import (
    NOW,
    STORE_2,
    auth,
    payload,
    plan,
)
from test.integration.test_operation_session_declaration_pg import (
    hq_sessions as hq_sessions,
)

pytestmark = pytest.mark.integration
PATH = "/v1/operations/declarations/effective"


def read(client, actor="hq", store=DB_STORE_A, kind="open"):
    return client.get(PATH, headers=auth(actor), params={"storeId": store, "operationKind": kind})


def capture(name, response):
    if location := os.environ.get("STOREOS_HQ03_HTTP_SAMPLE_DIR"):
        target = Path(location)
        target.mkdir(parents=True, exist_ok=True)
        (target / f"{name}.json").write_text(
            json.dumps(response.json(), ensure_ascii=False, indent=2), encoding="utf-8"
        )


@pytest.mark.parametrize("kind", ["open", "close"])
def test_effective_brand_inherits_without_any_notification_target(hq_sessions, pg_admin, kind):
    client, plant = hq_sessions
    declaration = plant(plan(operation_kind=kind))
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_distributions").fetchone()["n"] == 0
    )
    for store, actor in ((DB_STORE_A, "manager"), (STORE_2, "hq")):
        response = read(client, actor=actor, store=store, kind=kind)
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["storeId"] == store
        assert data["operationKind"] == kind
        assert data["layer"] == "brand" and data["overridden"] is False
        assert data["schedulingAvailability"] == "available"
        assert data["declaration"]["contentSha256"] == declaration.content_sha256
        assert data["declaration"]["declarationRef"] == f"template:{declaration.template_id}@1"
        assert [i["itemId"] for i in data["declaration"]["items"]] == ["prepare", "finish"]
        assert data["declaration"]["items"][0]["standardText"] == declaration.items[0].standard_text
        assert data["declaration"]["leadDays"] == [2, 1]
        assert response.json()["effect_capability"] == EffectCapability.READ_ONLY
        capture(f"effective-brand-{kind}", response)


def test_store_layer_is_an_override_only_when_brand_exists(hq_sessions):
    client, plant = hq_sessions
    local = plant(plan(store_id=DB_STORE_A))
    response = read(client)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["layer"] == "store"
    assert response.json()["data"]["overridden"] is False
    plant(plan())
    response = read(client)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["overridden"] is True
    assert data["declaration"]["contentSha256"] == local.content_sha256
    capture("effective-store-override", response)


def test_no_current_declaration_and_future_only_are_explicit(hq_sessions):
    client, plant = hq_sessions
    for seed_future in (False, True):
        if seed_future:
            plant(plan(effective_from=NOW + timedelta(days=1)))
        response = read(client)
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["layer"] == "none"
        assert data["schedulingAvailability"] == "no_effective_declaration"
        assert data["declaration"] is None and data["effectiveFrom"] is None
        assert data["overridden"] is False
        capture("effective-none", response)


def test_future_version_never_replaces_current_selection(hq_sessions):
    client, plant = hq_sessions
    current = plant(plan())
    plant(replace(current, version=2, effective_from=NOW + timedelta(days=1)))
    response = read(client)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["declaration"]["contentSha256"] == current.content_sha256


def test_gate_is_visible_without_claiming_evaluation(hq_sessions, pg_admin):
    client, plant = hq_sessions
    declaration = plant(plan(gates=(WorkGate("law", "requires-reviewed-evaluation", "block"),)))
    response = read(client, actor="manager")
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["schedulingAvailability"] == "gate_evaluation_unavailable"
    assert data["declaration"]["contentSha256"] == declaration.content_sha256
    assert data["declaration"]["gates"] == [
        {"gateId": "law", "condition": "requires-reviewed-evaluation", "onViolation": "block"}
    ]
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_sessions").fetchone()["n"] == 0
    capture("effective-gate-unevaluated", response)


@pytest.mark.parametrize(
    "actor,store",
    [
        ("manager", STORE_2),
        ("hq", DB_STORE_B),
        ("foreign", DB_STORE_A),
        ("staff-a", DB_STORE_A),
        ("auditor", DB_STORE_A),
    ],
)
def test_current_selection_does_not_expand_authority(hq_sessions, actor, store):
    client, plant = hq_sessions
    plant(plan())
    response = read(client, actor=actor, store=store)
    assert response.status_code == 403, response.text


def test_revocation_and_missing_auth_block_effective_read(hq_sessions, pg_admin):
    client, plant = hq_sessions
    plant(plan())
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id='manager'")
    assert read(client, actor="manager").status_code == 403
    assert (
        client.get(PATH, params={"storeId": DB_STORE_A, "operationKind": "open"}).status_code == 401
    )


def test_saved_digest_mismatch_is_conflict_not_an_available_declaration(hq_sessions, pg_admin):
    from test.integration.test_operation_session_declaration_pg import append_child

    client, plant = hq_sessions
    declaration = plant(plan())
    append_child(pg_admin, declaration, "item")
    response = read(client)
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "operation_session_conflict"
    capture("effective-conflict", response)


def test_get_then_changed_standard_cannot_schedule_stale_pin(hq_sessions):
    client, plant = hq_sessions
    initial = plant(plan())
    before = read(client)
    assert before.status_code == 200, before.text
    plant(replace(initial, version=2, effective_from=NOW))
    stale = client.post("/v1/operations/sessions", headers=auth(), json=payload(initial))
    assert stale.status_code == 409, stale.text
    selected = read(client).json()["data"]["declaration"]
    body = payload(
        initial,
        templateVersion=2,
        declarationRef=selected["declarationRef"],
        expectedContentSha256=selected["contentSha256"],
    )
    created = client.post("/v1/operations/sessions", headers=auth(), json=body)
    assert created.status_code == 201, created.text
    capture("session-created-from-effective", created)
    detail = client.get(
        f"/v1/operations/sessions/{created.json()['data']['sessionId']}",
        headers=auth("staff-a"),
        params={"storeId": DB_STORE_A},
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["declaration"]["contentSha256"] == selected["contentSha256"]
    capture("session-pinned-detail", detail)


def test_invalid_kind_and_store_are_input_errors(hq_sessions):
    client, _ = hq_sessions
    assert read(client, kind="rollout").status_code == 422
    assert read(client, store="not-a-uuid").status_code == 422
