"""R3-B: dated forecasts, complete observations, corrections and current access."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import CheckViolation, InsufficientPrivilege
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_internal_operations_api_pg import _seed as _seed

pytestmark = pytest.mark.integration


@pytest.fixture
def forecast_client(_seed, app_conn_factory):
    now = [datetime(2026, 10, 10, 9, tzinfo=UTC)]
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, "ops-owner", "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, "ops-staff", "staff", DB_STORE_A),
        "other": ProductIdentity(DB_TENANT_B, "ops-manager-b", "store_manager", DB_STORE_B),
    }
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            internal_operations_service=PostgresInternalOperationsService(
                app_conn_factory, clock=lambda: now[0]
            ),
        )
    )
    return client, now


def create_forecast(client, **changes):
    body = {
        "storeId": DB_STORE_A,
        "orderDays": 2,
        "horizon": "2d",
        "trainingCutoff": "2026-10-10",
        "targetStart": "2026-10-11",
        "posSamples": [
            {"slot": "daily", "units": 10, "qualityScore": 0.9, "observedOn": "2026-10-09"}
        ],
    }
    return client.post(
        "/v1/ops/demand-forecasts", headers={"Authorization": "Bearer owner"}, json=body | changes
    )


def actual_body(key="actuals-1", units=5):
    return {
        "sourceRef": "manual:daily-sales:v1",
        "idempotencyKey": key,
        "actuals": [{"day": "2026-10-11", "units": units}, {"day": "2026-10-12", "units": units}],
    }


def test_error_is_unknown_until_complete_actuals_and_corrections_are_append_only(
    forecast_client, pg_admin
):
    client, now = forecast_client
    created = create_forecast(client)
    assert created.status_code == 201, created.text
    item = created.json()["item"]
    assert item["order_units"] == 20 and item["forecast_error"] is None
    assert item["target_end"] == "2026-10-12" and item["date_coverage"] == "all"
    assert item["evaluation_mode"] == "prospective"
    path = f"/v1/ops/demand-forecasts/{item['forecast_id']}/actuals"
    headers = {"Authorization": "Bearer owner"}
    assert client.post(path, headers=headers, json=actual_body()).status_code == 422
    now[0] = datetime(2026, 10, 13, 9, tzinfo=UTC)
    incomplete = actual_body() | {"actuals": actual_body()["actuals"][:1]}
    assert client.post(path, headers=headers, json=incomplete).status_code == 422
    result = client.post(path, headers=headers, json=actual_body())
    assert result.status_code == 201, result.text
    assert result.json()["item"]["relative_error"] == 1.0
    replay = client.post(path, headers=headers, json=actual_body())
    assert replay.json()["item"]["id"] == result.json()["item"]["id"]
    assert client.post(path, headers=headers, json=actual_body(units=10)).status_code == 409
    correction = client.post(path, headers=headers, json=actual_body("actuals-2", 10))
    assert correction.json()["item"]["revision"] == 2
    assert correction.json()["item"]["relative_error"] == 0
    rows = client.get(
        "/v1/ops/demand-forecasts", headers=headers, params={"storeId": DB_STORE_A}
    ).json()["items"]
    assert rows[0]["payload"]["forecast_error"] == 0
    assert rows[0]["payload"]["data_quality"] == 0.9
    assert pg_admin.execute("SELECT count(*) FROM forecast_evaluations").fetchone()["count"] == 2


@pytest.mark.parametrize(
    "changes",
    [
        {"horizon": "7d"},
        {"trainingCutoff": "2026-10-11"},
        {
            "posSamples": [
                {"slot": "daily", "units": 10, "qualityScore": 1, "observedOn": "2026-10-11"}
            ]
        },
    ],
)
def test_conflicting_period_and_future_training_are_rejected(forecast_client, changes):
    client, _ = forecast_client
    assert create_forecast(client, **changes).status_code == 422


def test_other_store_and_staff_cannot_publish_actuals(forecast_client):
    client, now = forecast_client
    item = create_forecast(client).json()["item"]
    now[0] = datetime(2026, 10, 13, 9, tzinfo=UTC)
    path = f"/v1/ops/demand-forecasts/{item['forecast_id']}/actuals"
    for token in ("staff", "other"):
        assert (
            client.post(
                path, headers={"Authorization": f"Bearer {token}"}, json=actual_body()
            ).status_code
            == 403
        )
    assert (
        client.post(
            f"/v1/ops/demand-forecasts/{uuid4()}/actuals",
            headers={"Authorization": "Bearer owner"},
            json=actual_body(),
        ).status_code
        == 403
    )


def test_database_checks_actual_totals_and_preserves_prior_evaluations(forecast_client, pg_admin):
    client, now = forecast_client
    item = create_forecast(client).json()["item"]
    with pytest.raises(CheckViolation, match="each target day"), pg_admin.transaction():
        pg_admin.execute(
            "INSERT INTO forecast_evaluations(id,tenant_id,store_id,forecast_id,revision,"
            "predicted_units,actual_units,actuals,source_ref,content_hash,"
            "idempotency_key,created_by) "
            "VALUES (%s,%s,%s,%s,1,20,999,%s,'manual:test',%s,'bad-total','ops-owner')",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                item["forecast_id"],
                Jsonb(actual_body()["actuals"]),
                "0" * 64,
            ),
        )
    now[0] = datetime(2026, 10, 13, 9, tzinfo=UTC)
    result = client.post(
        f"/v1/ops/demand-forecasts/{item['forecast_id']}/actuals",
        headers={"Authorization": "Bearer owner"},
        json=actual_body(),
    )
    assert result.status_code == 201
    with pytest.raises(InsufficientPrivilege, match="append-only"), pg_admin.transaction():
        pg_admin.execute(
            "UPDATE forecast_evaluations SET source_ref='changed' WHERE id=%s",
            (result.json()["item"]["id"],),
        )
