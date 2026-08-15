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
        runtime_secret_refs=frozenset({"SUPABASE_SERVICE_ROLE_KEY", "LANGFUSE_SECRET_KEY"}),
    )

    assert secret_not_baked_in_image(
        contract,
        ["SUPABASE_SERVICE_ROLE_KEY", "LANGFUSE_SECRET_KEY"],
    )


@pytest.mark.readiness
def test_service_role_path_isolated():
    # service_role-키 경로는 /internal//system/ prefix로 격리돼야 한다(순수 계약 함수).
    # 실 POST /tick은 service-role-key가 아니라 IAM/OIDC + app-level shared-secret으로 보호되며
    # (PLAN_38 R7), 그 실검증은 test/security/test_tick_auth.py(실 route introspection)가 담당한다.
    # 과거 여기 있던 가짜 '/system/tick' 항목(실재 X)은 false-GREEN이라 제거했다.
    assert service_role_path_isolated(
        {
            "/api/stores": "anon_jwt",
            "/api/runs": "tenant_jwt",
            "/internal/outbox-relay": "service_role",
        }
    )
    assert not service_role_path_isolated({"/api/stores": "service_role"})
