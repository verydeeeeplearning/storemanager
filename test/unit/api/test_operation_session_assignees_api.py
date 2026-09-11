from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.infrastructure.api.feature_flags import Plan40FeatureFlags, required_plan40_flag
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operation_sessions import create_operation_session_router

PATH = "/v1/operations/assignable-members"


def test_f02_assignees_get_has_a_typed_contract_and_is_feature_gated():
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        plan40_feature_flags=Plan40FeatureFlags({}),
    )
    schema = app.openapi()
    success = schema["paths"][PATH]["get"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ]
    assert success["$ref"].endswith("/OperationAssignableMembersDTO")
    row = schema["components"]["schemas"]["OperationAssignableMemberDTO"]
    assert set(row["properties"]) == {"assignee_id", "name", "role", "is_self"}
    assert set(row["properties"]["role"]["enum"]) == {"owner", "hq_admin", "store_manager", "staff"}
    assert required_plan40_flag("GET", PATH) == "F02_OPERATION_SESSIONS"
    response = TestClient(app).get(PATH, params={"storeId": "cccccccc-3333-4333-8333-333333333333"})
    assert response.status_code == 503 and response.json()["detail"] == "feature_disabled"


def test_f02_assignees_get_fails_closed_without_its_service():
    app = FastAPI()
    app.include_router(create_operation_session_router(identity_resolver=None, service=None))
    response = TestClient(app).get(PATH, params={"storeId": "cccccccc-3333-4333-8333-333333333333"})
    assert response.status_code == 503
