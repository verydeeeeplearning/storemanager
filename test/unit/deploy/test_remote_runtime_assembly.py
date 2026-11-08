"""The real API/CLI assembly stays closed until its required configuration exists."""

from types import SimpleNamespace

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.composition.remote_execution_runtime import (
    RemoteExecutionRuntime,
    build_remote_execution_runtime,
)


def test_disabled_runtime_never_loads_connections_or_models():
    assert build_remote_execution_runtime(flags=Plan40FeatureFlags.from_env({}), env={}) is None


def test_enabled_runtime_reports_missing_configuration_without_a_fake_owner():
    with pytest.raises(RuntimeError, match="remote execution requires"):
        build_remote_execution_runtime(
            flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_EXECUTION": "1"}), env={}
        )


@pytest.mark.parametrize("dependent", ["AGENT_REMOTE_PORTS", "AGENT_REMOTE_DISPATCH"])
def test_dependent_features_require_the_execution_boundary(dependent):
    with pytest.raises(RuntimeError, match="execution flag"):
        build_remote_execution_runtime(flags=Plan40FeatureFlags.from_env({dependent: "1"}), env={})


def test_dispatch_cannot_start_without_the_actual_seoul_runtime_ports():
    with pytest.raises(RuntimeError, match="Seoul ports"):
        build_remote_execution_runtime(
            flags=Plan40FeatureFlags.from_env(
                {"AGENT_REMOTE_EXECUTION": "1", "AGENT_REMOTE_DISPATCH": "1"}
            ),
            env={},
        )


def test_execution_flag_does_not_implicitly_enable_store_memory():
    runtime = RemoteExecutionRuntime(
        SimpleNamespace(), Plan40FeatureFlags.from_env({"AGENT_REMOTE_EXECUTION": "1"})
    )
    with pytest.raises(PermissionDenied, match="remote store is disabled"):
        runtime.store_for(None)


def remote_env():
    return {
        "AGENT_REMOTE_EXECUTION": "1",
        "AGENT_REMOTE_PORTS": "1",
        "DATABASE_URL": "postgresql://app@127.0.0.1:9/unavailable",
        "AGENT_SERVER_URL": "https://qualification.invalid",
        "STOREOS_AGENT_EXECUTION_SIGNING_KEY": "synthetic-key-32-bytes-long-only!!",
        "STOREOS_AGENT_INTERNAL_TOKEN": "synthetic-token-32-bytes-long-only",
    }


def test_public_api_cannot_receive_the_tenant_enumeration_service_dsn():
    env = remote_env()
    env["STOREOS_SERVICE_DSN"] = "postgresql://service@127.0.0.1:9/unavailable"
    with pytest.raises(RuntimeError, match="public API must not receive"):
        build_remote_execution_runtime(env=env)


def test_dispatcher_requires_its_separate_tenant_enumeration_dsn():
    env = remote_env()
    env["AGENT_REMOTE_DISPATCH"] = "1"
    with pytest.raises(RuntimeError, match="tenant enumeration service DSN"):
        build_remote_execution_runtime(env=env, purpose="dispatcher")


def test_public_api_does_not_construct_a_tenant_enumeration_pool(monkeypatch):
    from src.infrastructure.composition import config, parts

    pools = []
    monkeypatch.setattr(config, "_conn_factory", lambda dsn: pools.append(dsn) or object())
    monkeypatch.setattr(parts, "build_runtime_artifact_resolver", lambda: None)
    with pytest.raises(RuntimeError, match="real runtime artifact manifest"):
        build_remote_execution_runtime(env=remote_env())
    assert pools == [remote_env()["DATABASE_URL"]]


def test_dispatcher_does_not_construct_or_require_a_model_provider(monkeypatch):
    from types import SimpleNamespace

    from src.infrastructure.composition import config, manager_agent, parts, runtime

    env = remote_env()
    env.update(AGENT_REMOTE_DISPATCH="1", STOREOS_SERVICE_DSN="synthetic-service-dsn")
    monkeypatch.setattr(config, "_conn_factory", lambda dsn: object())
    monkeypatch.setattr(config, "_list_tenant_ids", lambda _: ("synthetic-tenant",))
    monkeypatch.setattr(
        parts,
        "build_runtime_artifact_resolver",
        lambda: SimpleNamespace(identity_available=lambda *_: True),
    )
    monkeypatch.setattr(parts, "build_storage_adapter", lambda: object())
    monkeypatch.setattr(parts, "build_product_identity_resolver", lambda: lambda _: None)
    monkeypatch.setattr(manager_agent, "build_manager_agent_services", lambda *a, **kw: None)
    monkeypatch.setattr(
        runtime,
        "build_runtime_model_gateway",
        lambda *_: pytest.fail("worker opened model provider"),
    )
    built = build_remote_execution_runtime(env=env, purpose="dispatcher")
    assert built.deps.ports_for is None
    assert built.deps.tenant_ids() == ("synthetic-tenant",)
