"""The native manager is selected explicitly and exposes only its executable tool set."""

from src.domain.services.manager_workload_catalog import (
    MANAGER_AGENT_TOOL_NAMES,
    MANAGER_TOOL_NAMES,
)
from src.infrastructure.composition import parts


def test_agent_registry_binds_service_tools_only_when_new_runtime_is_selected(monkeypatch):
    monkeypatch.setenv("MANAGER_AGENT_ENABLED", "true")
    registry = parts.build_runtime_tool_registry(manager_sources=object())
    assert all(registry.resolve(name, "mgr01") is not None for name in MANAGER_AGENT_TOOL_NAMES)
    monkeypatch.setenv("MANAGER_AGENT_ENABLED", "false")
    legacy = parts.build_runtime_tool_registry(manager_sources=object())
    assert all(legacy.resolve(name, "mgr01") is not None for name in MANAGER_TOOL_NAMES)
    assert legacy.resolve("manager_propose_intents", "mgr01") is None
    assert legacy.resolve("memory_write", "mgr01") is None


def test_sources_missing_keeps_new_manager_tools_unbound(monkeypatch):
    monkeypatch.setenv("MANAGER_AGENT_ENABLED", "true")
    registry = parts.build_runtime_tool_registry(manager_sources=None)
    assert all(registry.resolve(name, "mgr01") is None for name in MANAGER_AGENT_TOOL_NAMES)


def test_new_flag_routes_to_native_runtime_before_old_decision_assembly(monkeypatch):
    from src.infrastructure.composition import manager_agent, runtime

    monkeypatch.setenv("MANAGER_AGENT_ENABLED", "true")
    result = object()
    calls = []

    def native(factory, **kwargs):
        calls.append((factory, kwargs))
        return result

    monkeypatch.setattr(manager_agent, "build_manager_agent_message_runtime", native)
    monkeypatch.setattr(parts, "build_manager_decision_repository", lambda **kwargs: None)
    factory, gateway, artifacts, tracer = object(), object(), object(), object()
    assert (
        runtime.build_manager_message_runtime(
            factory,
            artifacts=artifacts,
            mcp_runtime=None,
            gateway=gateway,
            worker_id="test-worker",
            tracer=tracer,
        )
        is result
    )
    assert calls == [
        (
            factory,
            {
                "artifacts": artifacts,
                "mcp_runtime": None,
                "gateway": gateway,
                "worker_id": "test-worker",
                "tracer": tracer,
            },
        )
    ]


def test_api_uses_the_same_native_intent_owners_without_building_old_decisions(monkeypatch):
    from types import SimpleNamespace

    from src.infrastructure.composition import manager_agent, runtime

    monkeypatch.setenv("MANAGER_AGENT_ENABLED", "true")
    monkeypatch.setattr(parts, "manager_message_worker_configured", lambda: True)
    service = object()
    calls = []

    def build(factory, **kwargs):
        calls.append((factory, kwargs))
        return SimpleNamespace(intents=service)

    def old(*args, **kwargs):
        raise AssertionError("native intent API assembled old manager decisions")

    monkeypatch.setattr(manager_agent, "build_manager_agent_services", build)
    monkeypatch.setattr(parts, "build_manager_message_processing_repository", old)
    factory, artifacts = object(), object()
    assert runtime.build_default_manager_intents_service(factory, artifacts=artifacts) is service
    assert calls == [(factory, {"artifacts": artifacts})]
