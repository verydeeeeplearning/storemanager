import src.infrastructure.api.main as api_main
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app


def test_finance_margin_route_is_mounted_in_openapi_and_fails_closed(monkeypatch):
    monkeypatch.setattr(api_main, "build_finance_service", lambda: None)
    identity = ProductIdentity(
        "11111111-1111-1111-1111-111111111111",
        "owner",
        "owner",
        "aaaaaaaa-1111-1111-1111-111111111111",
    )
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda _token: identity,
    )

    operation = app.openapi()["paths"]["/v1/finance/margins"]["get"]
    assert operation["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/MarginFeatureEnvelopeDTO"
    }
    assert {item["name"] for item in operation["parameters"]} == {"store_id", "date"}

    client = TestClient(app)
    params = {
        "store_id": "aaaaaaaa-1111-1111-1111-111111111111",
        "date": "2026-07-14",
    }
    assert client.get("/v1/finance/margins", params=params).status_code == 401
    assert (
        client.get(
            "/v1/finance/margins",
            params=params,
            headers={"Authorization": "Bearer owner"},
        ).status_code
        == 503
    )


def test_margin_observation_is_an_explicit_internal_write_boundary(monkeypatch):
    monkeypatch.setattr(api_main, "build_finance_service", lambda: None)
    identity = ProductIdentity(
        "11111111-1111-1111-1111-111111111111",
        "owner",
        "owner",
        "aaaaaaaa-1111-1111-1111-111111111111",
    )
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda _token: identity,
    )

    operation = app.openapi()["paths"]["/v1/finance/margin-observations"]["post"]
    assert operation["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/MarginObservationDTO"
    }
    assert "/v1/finance/sales-imports" not in app.openapi()["paths"]

    response = TestClient(app).post(
        "/v1/finance/margin-observations",
        headers={"Authorization": "Bearer owner"},
        json={
            "store_id": "aaaaaaaa-1111-1111-1111-111111111111",
            "business_date": "2026-07-14",
            "idempotency_key": "margin-observation:test",
        },
    )
    assert response.status_code == 503
