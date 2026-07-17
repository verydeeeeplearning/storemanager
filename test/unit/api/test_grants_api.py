"""F06 grant read-model API contract and prohibited submission surface."""

import src.infrastructure.api.main as api_main
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app


def _identity() -> ProductIdentity:
    return ProductIdentity(
        "11111111-1111-1111-1111-111111111111",
        "grant-owner",
        "owner",
        "aaaaaaaa-1111-1111-1111-111111111111",
    )


def test_grant_read_routes_are_mounted_and_fail_closed(monkeypatch):
    monkeypatch.setattr(api_main, "build_grant_service", lambda: None)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda _token: _identity(),
    )

    paths = app.openapi()["paths"]
    assert paths["/v1/grants/matches"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"] == {"$ref": "#/components/schemas/GrantMatchFeatureEnvelopeDTO"}
    assert paths["/v1/grants/opportunities/{opportunity_id}"]["get"]["responses"][
        "200"
    ]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/GrantOpportunityFeatureEnvelopeDTO"
    }
    for path, method, response_code in (
        ("/v1/grants/{opportunity_id}/dossiers", "post", "201"),
        ("/v1/grants/dossiers/{case_id}", "get", "200"),
        ("/v1/grants/dossiers/{case_id}/answers", "post", "200"),
        (
            "/v1/grants/dossiers/{case_id}/documents/{document_ref}/select",
            "post",
            "200",
        ),
        ("/v1/grants/dossiers/{case_id}/cancel", "post", "200"),
        ("/v1/grants/dossiers/{case_id}/review", "post", "200"),
        ("/v1/grants/dossiers/{case_id}/manual-submission", "post", "200"),
        ("/v1/grants/dossiers/{case_id}/supplements", "post", "200"),
    ):
        assert paths[path][method]["responses"][response_code]["content"][
            "application/json"
        ]["schema"] == {
            "$ref": "#/components/schemas/GrantDossierFeatureEnvelopeDTO"
        }

    client = TestClient(app)
    params = {"store_id": "aaaaaaaa-1111-1111-1111-111111111111"}
    assert client.get("/v1/grants/matches", params=params).status_code == 401
    assert (
        client.get(
            "/v1/grants/matches",
            params=params,
            headers={"Authorization": "Bearer owner"},
        ).status_code
        == 503
    )


def test_grant_api_has_no_external_submit_route(monkeypatch):
    monkeypatch.setattr(api_main, "build_grant_service", lambda: None)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda _token: _identity(),
    )

    paths = app.openapi()["paths"]
    assert "/v1/grants/{id}/submit" not in paths
    assert all("auto-submit" not in path for path in paths)
    assert all(
        not path.endswith("/submit") and "provider-submit" not in path for path in paths
    )
