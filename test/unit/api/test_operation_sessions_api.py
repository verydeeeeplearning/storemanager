from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.operation_sessions import create_operation_session_router


def _identity(_token: str) -> ProductIdentity:
    return ProductIdentity(
        "11111111-1111-1111-1111-111111111111",
        "owner",
        "owner",
        "aaaaaaaa-1111-1111-1111-111111111111",
    )


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(create_operation_session_router(identity_resolver=_identity, service=None))
    return app


def test_operation_session_routes_are_typed_and_fail_closed() -> None:
    app = _app()
    paths = app.openapi()["paths"]

    expected = {
        "/v1/operations/templates",
        "/v1/operations/templates/{operation_kind}/versions",
        "/v1/operations/sessions/{session_id}",
        "/v1/operations/sessions/{session_id}/items/{item_id}/evidence",
        "/v1/operations/sessions/{session_id}/items/{item_id}/evidence-decisions",
        "/v1/operations/sessions/{session_id}/items/{item_id}/waive",
        "/v1/operations/sessions/{session_id}/reassign",
        "/v1/operations/sessions/{session_id}/notification-previews",
    }
    assert expected <= set(paths)
    assert paths["/v1/operations/sessions/{session_id}"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"] == {"$ref": "#/components/schemas/OperationSessionFeatureEnvelopeDTO"}

    client = TestClient(app)
    session_id = "33333333-3333-4333-8333-333333333333"
    params = {"storeId": "aaaaaaaa-1111-1111-1111-111111111111"}
    assert client.get(f"/v1/operations/sessions/{session_id}", params=params).status_code == 503
    assert (
        client.get(
            f"/v1/operations/sessions/{session_id}",
            params=params,
            headers={"Authorization": "Bearer owner"},
        ).status_code
        == 503
    )


def test_operation_session_api_exposes_no_external_execution_route() -> None:
    paths = _app().openapi()["paths"]

    assert not any(
        word in path
        for path in paths
        for word in ("/send", "/dispatch", "/deliver", "/provider", "/outbox")
    )
    assert all(
        "notification-previews" not in path or "post" in methods for path, methods in paths.items()
    )
