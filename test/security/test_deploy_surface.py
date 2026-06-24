import pytest
from src.infrastructure.deploy.contracts import (
    ImageBuildContract,
    secret_not_baked_in_image,
    service_role_path_isolated,
)


@pytest.mark.readiness
def test_secret_runtime_injected_not_in_image():
    contract = ImageBuildContract(
        runtime_user="app",
        uv_lock_frozen=True,
        baked_environment={"APP_ENV": "prod"},
        runtime_secret_refs=frozenset({"SUPABASE_SERVICE_ROLE_KEY", "LANGSMITH_API_KEY"}),
    )

    assert secret_not_baked_in_image(
        contract,
        ["SUPABASE_SERVICE_ROLE_KEY", "LANGSMITH_API_KEY"],
    )


@pytest.mark.readiness
def test_service_role_path_isolated():
    assert service_role_path_isolated(
        {
            "/api/stores": "anon_jwt",
            "/api/runs": "tenant_jwt",
            "/internal/outbox-relay": "service_role",
            "/system/tick": "service_role",
        }
    )
    assert not service_role_path_isolated({"/api/stores": "service_role"})
