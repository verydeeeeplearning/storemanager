"""Current declaration is a typed, feature-gated read of the installed F02 API."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.infrastructure.api.feature_flags import Plan40FeatureFlags, required_plan40_flag
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operation_sessions import create_operation_session_router

PATH = "/v1/operations/declarations/effective"


def test_effective_declaration_is_typed_and_uses_existing_fail_closed_feature_gate():
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        plan40_feature_flags=Plan40FeatureFlags({}),
    )
    schema = app.openapi()
    response = schema["paths"][PATH]["get"]["responses"]
    assert response["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/OperationEffectiveDeclarationFeatureEnvelopeDTO"
    )
    assert response["409"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/OperationDeclarationConflictDTO"
    )
    assert required_plan40_flag("GET", PATH) == "F02_OPERATION_SESSIONS"
    blocked = TestClient(app).get(
        PATH, params={"storeId": "aaaaaaaa-1111-1111-1111-111111111111", "operationKind": "open"}
    )
    assert blocked.status_code == 503
    assert blocked.json() == {"detail": "feature_disabled", "featureFlag": "F02_OPERATION_SESSIONS"}


def test_effective_declaration_fails_closed_without_service():
    app = FastAPI()
    app.include_router(create_operation_session_router(identity_resolver=None, service=None))
    response = TestClient(app).get(
        PATH, params={"storeId": "aaaaaaaa-1111-1111-1111-111111111111", "operationKind": "open"}
    )
    assert response.status_code == 503
