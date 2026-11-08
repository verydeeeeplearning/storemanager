"""워크스페이스 프로비저닝 조립 이음매 (PLAN_49 M1.1).

## 🔒 왜 조립을 따로 재는가

`build_*` 가 GREEN 이고 라우터가 GREEN 이어도 **`create_app` 이 둘을 안 이어주면**
엔드포인트는 영원히 503 이다. 그리고 그 503 은 "설정 누락"과 구분되지 않아 조용하다.
이 레포는 같은 실패를 이미 겪었다(PLAN_47 B5 — 유일한 생산자가 배선되지 않아 큐가 영구 공백).

그래서 여기서 **AST 로 인자 전달 자체**를 본다. 스텁으로 갈아끼운 호출자 테스트는
이음매를 재지 못한다 — 인자를 안 넘겨도 통과하기 때문이다.
"""

from __future__ import annotations

import ast
import traceback
from pathlib import Path

import pytest
from src.infrastructure.batch_env import ServiceConnFactory
from src.infrastructure.composition import (
    build_product_identity_resolver,
    build_user_scope_resolver,
    build_workspace_provisioning_service,
)

_APP_DSN = "postgresql://app@localhost/app"
_SERVICE_DSN = "postgresql://owner@localhost/app"
_WORKSPACE_DSN = "postgresql://workspace_bootstrap@localhost/app"
_URL = "https://project.supabase.co"
_ADMIN_KEY = "service-role-key"

_MAIN = Path(__file__).resolve().parents[2] / "src" / "infrastructure" / "api" / "main.py"


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for key in (
        "DATABASE_URL",
        "STOREOS_APP_DSN",
        "STOREOS_SERVICE_DSN",
        "STOREOS_MIGRATION_DSN",
        "STOREOS_WORKSPACE_PROVISIONING_DSN",
        "SUPABASE_URL",
        "SUPABASE_SERVICE_ROLE_KEY",
        "SUPABASE_PUBLISHABLE_KEY",
        "SUPABASE_ANON_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("APP_ENV", "dev")
    return monkeypatch


def _fully_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STOREOS_APP_DSN", _APP_DSN)
    monkeypatch.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
    monkeypatch.setenv("SUPABASE_URL", _URL)
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", _ADMIN_KEY)


class TestDevDegradesQuietly:
    def test_no_service_dsn_means_no_provisioning(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("SUPABASE_URL", _URL)
        clean_env.setenv("SUPABASE_SERVICE_ROLE_KEY", _ADMIN_KEY)
        assert build_workspace_provisioning_service() is None

    def test_no_admin_key_means_no_provisioning(self, clean_env: pytest.MonkeyPatch) -> None:
        """🔒 키 없이 세우면 테넌트는 생기는데 토큰이 그것을 모르는 계정이 남는다."""
        clean_env.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
        clean_env.setenv("SUPABASE_URL", _URL)
        assert build_workspace_provisioning_service() is None

    def test_no_supabase_url_means_no_provisioning(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
        clean_env.setenv("SUPABASE_SERVICE_ROLE_KEY", _ADMIN_KEY)
        assert build_workspace_provisioning_service() is None


class TestProductionFailsLoudly:
    def test_prod_without_a_service_dsn_refuses_to_start(
        self, clean_env: pytest.MonkeyPatch
    ) -> None:
        clean_env.setenv("APP_ENV", "prod")
        clean_env.setenv("SUPABASE_URL", _URL)
        clean_env.setenv("SUPABASE_SERVICE_ROLE_KEY", _ADMIN_KEY)
        with pytest.raises(RuntimeError, match="STOREOS_WORKSPACE_PROVISIONING_DSN"):
            build_workspace_provisioning_service()

    def test_prod_without_an_admin_key_refuses_to_start(
        self, clean_env: pytest.MonkeyPatch
    ) -> None:
        clean_env.setenv("APP_ENV", "prod")
        clean_env.setenv("STOREOS_SERVICE_DSN", _SERVICE_DSN)
        clean_env.setenv("STOREOS_WORKSPACE_PROVISIONING_DSN", _WORKSPACE_DSN)
        clean_env.setenv("SUPABASE_URL", _URL)
        with pytest.raises(RuntimeError, match="SUPABASE_SERVICE_ROLE_KEY"):
            build_workspace_provisioning_service()

    def test_cloud_api_uses_dedicated_connection_without_admin_dsn(self, clean_env):
        clean_env.setenv("APP_ENV", "prod")
        clean_env.setenv("STOREOS_WORKSPACE_PROVISIONING_DSN", _WORKSPACE_DSN)
        clean_env.setenv("SUPABASE_URL", _URL)
        clean_env.setenv("SUPABASE_SERVICE_ROLE_KEY", _ADMIN_KEY)
        service = build_workspace_provisioning_service()
        assert service is not None and service._conn.dsn == _WORKSPACE_DSN

    def test_production_cannot_fall_back_to_general_admin_connection(self, clean_env):
        _fully_configured(clean_env)
        clean_env.setenv("APP_ENV", "prod")
        with pytest.raises(RuntimeError, match="STOREOS_WORKSPACE_PROVISIONING_DSN"):
            build_workspace_provisioning_service()

    @pytest.mark.parametrize("dsn", [_APP_DSN, _SERVICE_DSN])
    def test_dedicated_connection_rejects_a_different_db_identity(self, clean_env, dsn):
        _fully_configured(clean_env)
        clean_env.setenv("STOREOS_WORKSPACE_PROVISIONING_DSN", dsn)
        with pytest.raises(RuntimeError, match="workspace_bootstrap"):
            build_workspace_provisioning_service()

    def test_invalid_connection_traceback_does_not_echo_the_credential(self, clean_env):
        _fully_configured(clean_env)
        credential = "private-credential-must-not-appear"
        clean_env.setenv("STOREOS_WORKSPACE_PROVISIONING_DSN", credential)
        with pytest.raises(RuntimeError) as caught:
            build_workspace_provisioning_service()
        assert credential not in "".join(traceback.format_exception(caught.value))


class TestFullyConfigured:
    def test_it_assembles_in_dev(self, clean_env: pytest.MonkeyPatch) -> None:
        """공허한 통과 방지 — 항상 None 을 돌려주는 구현도 위 테스트를 전부 통과한다."""
        _fully_configured(clean_env)
        assert build_workspace_provisioning_service() is not None

    def test_provisioning_writes_use_the_service_dsn_not_the_app_dsn(
        self, clean_env: pytest.MonkeyPatch
    ) -> None:
        """🔒 `tenants` 는 FORCE RLS 다 — app 롤이면 조립은 되고 런타임에 막힌다."""
        _fully_configured(clean_env)
        service = build_workspace_provisioning_service()
        factory = service._conn  # type: ignore[union-attr]
        assert isinstance(factory, ServiceConnFactory)
        assert factory.dsn == _SERVICE_DSN
        assert factory.dsn != _APP_DSN


class TestUserScopeResolver:
    def test_it_is_absent_without_supabase_settings(self, clean_env: pytest.MonkeyPatch) -> None:
        assert build_user_scope_resolver() is None

    def test_it_binds_the_relaxed_verifier(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("SUPABASE_URL", _URL)
        clean_env.setenv("SUPABASE_PUBLISHABLE_KEY", "publishable")
        resolver = build_user_scope_resolver()
        assert resolver is not None
        assert resolver.__name__ == "verify_user_scope"

    def test_both_resolvers_share_one_verifier_class(self, clean_env: pytest.MonkeyPatch) -> None:
        """🔒 URL·키가 두 출처가 되면 한쪽만 갱신됐을 때 한 경로만 조용히 죽는다."""
        clean_env.setenv("SUPABASE_URL", _URL)
        clean_env.setenv("SUPABASE_PUBLISHABLE_KEY", "publishable")
        product = build_product_identity_resolver()
        user_scope = build_user_scope_resolver()
        assert product is not None and user_scope is not None
        assert type(product.__self__) is type(user_scope.__self__)  # type: ignore[union-attr]
        assert product.__self__.project_url == user_scope.__self__.project_url  # type: ignore[union-attr]


# -- 이음매: create_app 이 실제로 인자를 넘기는가 --------------------------------


def _onboarding_router_kwargs(source: str) -> set[str]:
    """`create_onboarding_router(...)` 호출에 실린 키워드 이름들."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            target = node.func
            name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", "")
            if name == "create_onboarding_router":
                return {kw.arg for kw in node.keywords if kw.arg}
    return set()


def test_create_app_passes_the_user_scope_seam_to_the_router():
    kwargs = _onboarding_router_kwargs(_MAIN.read_text(encoding="utf-8"))

    # 공허한 통과 방지 — 호출을 못 찾으면 아래 비교가 무의미하다.
    assert "identity_resolver" in kwargs, f"create_onboarding_router 호출을 찾지 못했다: {kwargs}"
    assert {"user_scope_resolver", "provisioning"} <= kwargs, (
        f"조립이 user-scope 이음매를 넘기지 않는다 — 엔드포인트가 영구 503 이다: {kwargs}"
    )


def test_router_kwarg_scanner_detects_a_missing_argument():
    """양성 대조 — 스캐너가 인자 누락을 실제로 구분한다."""
    without = "app.include_router(create_onboarding_router(identity_resolver=r, service=s))"
    assert _onboarding_router_kwargs(without) == {"identity_resolver", "service"}
    assert not {"user_scope_resolver", "provisioning"} <= _onboarding_router_kwargs(without)
