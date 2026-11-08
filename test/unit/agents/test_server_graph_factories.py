"""PLAN76 P1: 서버의 신원과 신뢰된 조립만으로 기존 graph를 만듭니다."""

from __future__ import annotations

import asyncio
import importlib
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from agents.shared.factory import (
    AgentScope,
    GraphServerNotConfigured,
    configure_graph_provider,
)
from langgraph.store.memory import InMemoryStore
from src.domain.errors import PermissionDenied

from test.support.plan76_graphs import SCOPE

KINDS = ("manager", "patrol", "concierge", "dossier", "replay")


def runtime(*, scope: AgentScope = SCOPE, execute: bool = True, **context: Any) -> Any:
    user = SimpleNamespace(identity=scope.actor_id, **vars_scope(scope))
    execution = (
        SimpleNamespace(context={"store_id": scope.store_id, **context}) if execute else None
    )
    return SimpleNamespace(
        user=user,
        ensure_user=lambda: user,
        execution_runtime=execution,
        access_context="threads.create_run" if execute else "assistants.read",
        store=InMemoryStore(),
    )


def vars_scope(scope: AgentScope) -> dict[str, str]:
    return {name: getattr(scope, name) for name in ("tenant_id", "store_id", "actor_id")}


def make(kind: str, rt: Any = None, config: Any = None) -> Any:
    module = importlib.import_module(f"agents.{kind}.graph")
    return asyncio.run(
        module.make_graph(config or {"configurable": {"thread_id": "thread-1"}}, rt or runtime())
    )


@pytest.fixture(autouse=True)
def reset_provider() -> Any:
    configure_graph_provider(None)
    yield
    configure_graph_provider(None)


@pytest.mark.parametrize("kind", KINDS)
def test_no_implicit_provider_or_default_graph(kind: str) -> None:
    with pytest.raises(GraphServerNotConfigured):
        make(kind)


@pytest.mark.parametrize("field", ("tenant_id", "store_id", "actor_id"))
def test_a_provider_for_another_scope_is_refused_before_build(field: str) -> None:
    from agents.patrol.graph import PatrolBindings
    from src.infrastructure.agents.config.container import build_container

    from test.support.models import ScriptedChatModel, final_message

    binding = PatrolBindings(
        scope=replace(SCOPE, **{field: "other"}),
        assert_current=lambda: None,
        container=build_container(store=InMemoryStore()),
        model=ScriptedChatModel(responses=[final_message()]),
    )
    configure_graph_provider(lambda request: binding)
    with pytest.raises(PermissionDenied, match="scope"):
        make("patrol")
    assert binding.model.calls == []


@pytest.mark.parametrize("field", ("tenant_id", "store_id", "actor_id"))
def test_run_context_cannot_replace_authenticated_scope(field: str) -> None:
    configure_graph_provider(lambda request: pytest.fail("must reject before resolving"))
    with pytest.raises(PermissionDenied, match="context"):
        make("patrol", runtime(**{field: "other"}))


def test_request_configuration_cannot_install_a_provider_or_select_imports() -> None:
    with pytest.raises(GraphServerNotConfigured):
        make("manager", config={"configurable": {"provider": "os:system", "model": "paid"}})


def test_missing_authentication_is_refused() -> None:
    rt = runtime()
    rt.ensure_user = lambda: None
    configure_graph_provider(lambda request: pytest.fail("missing identity must fail first"))
    with pytest.raises(PermissionDenied):
        make("patrol", rt)


def test_wrong_graph_binding_is_refused() -> None:
    from agents.patrol.graph import PatrolBindings
    from src.infrastructure.agents.config.container import build_container

    from test.support.models import ScriptedChatModel, final_message

    binding = PatrolBindings(
        scope=SCOPE,
        assert_current=lambda: None,
        container=build_container(store=InMemoryStore()),
        model=ScriptedChatModel(responses=[final_message()]),
    )
    configure_graph_provider(lambda request: binding)
    with pytest.raises(GraphServerNotConfigured, match="binding"):
        make("manager")


@pytest.mark.parametrize("kind", ("manager", "patrol", "concierge"))
def test_existing_assembly_contract_is_preserved(kind: str, monkeypatch: Any) -> None:
    from src.infrastructure.agents import apps, manager_agent

    from test.support.plan76_graphs import bindings

    binding = bindings(kind)
    seen: list[Any] = []

    def capture(**kwargs: Any) -> Any:
        seen.append(kwargs)
        return kwargs

    monkeypatch.setattr(apps, "assemble_deep_agent", capture)
    monkeypatch.setattr(manager_agent, "assemble_deep_agent", capture)
    if kind == "manager":
        manager_agent.build_manager_agent(
            binding.container,
            model=binding.model,
            tools=binding.tools,
            profile_loader=binding.profile_loader,
            checkpointer=None,
            assert_runnable=binding.assert_current,
        )
    elif kind == "patrol":
        apps.build_patrol_agent(binding.container, model=binding.model, checkpointer=None)
    else:
        apps.build_concierge_agent(
            binding.container, model=binding.model, executor=binding.executor, checkpointer=None
        )
    configure_graph_provider(lambda request: binding)
    make(kind)
    old, new = seen
    from test.support.plan76_manifests import assembly_manifest, record_comparison

    assert assembly_manifest(old) == assembly_manifest(new)
    record_comparison(kind, assembly_manifest(old), assembly_manifest(new))
    for key in ("model", "backend", "store"):
        assert old[key] is new[key]
    assert old["checkpointer"] is new["checkpointer"] is None


def test_dossier_keeps_frozen_assembly_and_rejects_changed_http_input(monkeypatch: Any) -> None:
    import langchain.agents
    from langchain_core.messages import HumanMessage
    from src.domain.errors import InvalidValue
    from src.infrastructure.agents.dossier_draft_seam import _projection_input

    from test.support.plan76_graphs import bindings
    from test.support.plan76_manifests import assembly_manifest, record_comparison

    binding = bindings("dossier")
    captured: list[Any] = []
    monkeypatch.setattr(
        langchain.agents, "create_agent", lambda **kwargs: captured.append(kwargs) or kwargs
    )
    binding.graphs(binding.job)
    configure_graph_provider(lambda request: binding)
    make("dossier")
    old, new = captured
    guard, *remaining = new["middleware"]
    assert type(guard).__name__ == "DossierProjectionGuard"
    assert assembly_manifest(old) == assembly_manifest({**new, "middleware": remaining})
    record_comparison(
        "dossier", assembly_manifest(old), assembly_manifest({**new, "middleware": remaining})
    )
    expected = _projection_input(binding.job)["messages"][0]["content"]
    guard.before_agent({"messages": [HumanMessage(content=expected)]}, None)
    with pytest.raises(InvalidValue, match="frozen"):
        guard.before_agent({"messages": [HumanMessage(content="forged facts")]}, None)


@pytest.mark.parametrize("kind", ("manager", "patrol", "concierge"))
def test_each_model_and_tool_boundary_still_checks_stop(kind: str) -> None:
    from src.infrastructure.agents.context import StoreOsContext

    from test.support.models import tool_call_message
    from test.support.plan76_graphs import bindings

    binding = bindings(kind, responses=[tool_call_message("retrieve_criteria", {})])
    configure_graph_provider(lambda request: binding)
    graph = make(kind)
    authority = binding.assert_current.__self__
    authority.stopped = True
    with pytest.raises(PermissionDenied, match="stopped"):
        graph.invoke(
            {"messages": [{"role": "user", "content": "synthetic"}]},
            context=StoreOsContext(store_id=SCOPE.store_id),
        )
    assert binding.model.calls == []


def test_a_server_injected_saver_does_not_silently_acquire_the_legacy_serializer() -> None:
    from langgraph.checkpoint.memory import InMemorySaver
    from src.infrastructure.agents.middleware.manager_privacy import ManagerCheckpointSerializer

    from test.support.plan76_graphs import bindings

    binding = bindings("manager")
    configure_graph_provider(lambda request: binding)
    graph = make("manager")
    assert graph.checkpointer is None
    server_saver = InMemorySaver()
    graph = graph.copy(update={"checkpointer": server_saver})
    assert graph.checkpointer is server_saver
    assert not isinstance(server_saver.serde, ManagerCheckpointSerializer)


def test_replay_uses_existing_authorizer_and_server_identity_not_config(monkeypatch: Any) -> None:
    from src.infrastructure.evaluation import agent_server

    from test.support.plan76_graphs import bindings

    binding = bindings("replay")
    seen: list[Any] = []
    monkeypatch.setattr(agent_server, "_provider", lambda config: seen.append(config) or "graph")
    configure_graph_provider(lambda request: binding)
    assert (
        make(
            "replay",
            config={
                "configurable": {
                    "thread_id": "t",
                    "langgraph_auth_user": {"identity": "forged"},
                    "__is_for_execution__": False,
                },
            },
        )
        == "graph"
    )
    settings = seen[0]["configurable"]
    assert settings["langgraph_auth_user"].actor_id == SCOPE.actor_id
    assert settings["__is_for_execution__"] is True


def test_replay_assembly_uses_the_existing_readonly_builder(monkeypatch: Any) -> None:
    from langchain_core.tools import StructuredTool
    from src.infrastructure.agents import manager_agent, readonly_replay
    from src.infrastructure.evaluation import agent_server

    from test.support.plan76_graphs import bindings, profile
    from test.support.plan76_manifests import assembly_manifest, record_comparison

    base = bindings("manager")
    read = StructuredTool.from_function(
        func=lambda: "synthetic", name="manager_margin_evidence", description="합성 마진"
    )
    captured = []
    original = manager_agent.assemble_deep_agent

    def capture(**kwargs: Any) -> Any:
        captured.append(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(manager_agent, "assemble_deep_agent", capture)

    def build(config: Any = None) -> Any:
        return readonly_replay.build_readonly_replay_graph(
            base.container,
            model=base.model,
            read_tools=[read],
            authority_check=base.assert_current,
            profile_loader=profile,
        ).graph

    build()
    monkeypatch.setattr(agent_server, "_provider", build)
    configure_graph_provider(lambda request: bindings("replay"))
    make("replay")
    old, new = map(assembly_manifest, captured)
    assert old == new
    record_comparison("replay", old, new)


@pytest.mark.parametrize("kind", ("manager", "patrol", "concierge"))
def test_only_named_subagents_are_available(kind: str) -> None:
    from test.support.agent_graph_probe import subagent_names
    from test.support.plan76_graphs import bindings

    binding = bindings(kind)
    configure_graph_provider(lambda request: binding)
    names = subagent_names(make(kind))
    assert "general-purpose" not in names
    assert names == ({"margin-research", "grant-research"} if kind == "manager" else set())


def test_a_schema_read_does_not_require_execution_context() -> None:
    from test.support.plan76_graphs import bindings

    binding = bindings("manager")
    configure_graph_provider(lambda request: binding)
    assert make("manager", runtime(execute=False)).checkpointer is None


def test_an_execution_without_a_thread_is_refused() -> None:
    configure_graph_provider(lambda request: pytest.fail("must reject before resolving"))
    with pytest.raises(PermissionDenied, match="thread"):
        make("patrol", config={"configurable": {"thread_id": None}})


def test_dossier_cannot_use_a_parent_from_another_store() -> None:
    from test.support.plan76_graphs import bindings

    binding = bindings("dossier")
    original = binding.graphs.resolve_context("parent", binding.graphs.scope)
    graphs = replace(
        binding.graphs,
        resolve_context=lambda *args: replace(
            original, identity=replace(original.identity, store_id="another-store")
        ),
    )
    configure_graph_provider(lambda request: replace(binding, graphs=graphs))
    with pytest.raises(PermissionDenied, match="parent scope"):
        make("dossier")


def test_an_existing_run_guard_is_not_replaced_by_a_different_authority() -> None:
    from agents.shared.factory import guarded_container

    from test.support.plan76_graphs import bindings

    with pytest.raises(GraphServerNotConfigured, match="different run authority"):
        guarded_container(bindings("manager").container, lambda: None)


@pytest.mark.parametrize("name", ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING"))
def test_unprojected_automatic_tracing_cannot_be_enabled(name: str, monkeypatch: Any) -> None:
    monkeypatch.setenv(name, "true")
    with pytest.raises(GraphServerNotConfigured, match="automatic tracing"):
        configure_graph_provider(lambda request: None)


def test_the_default_server_has_no_permissive_authentication() -> None:
    from agents.shared.access import authenticate
    from langgraph_sdk import Auth

    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        asyncio.run(authenticate())
    assert caught.value.status_code == 401


@pytest.mark.parametrize("kind", ("job_tenant", "parent_scope"))
def test_dossier_accepts_uuid_objects_from_existing_persistence_ports(kind: str) -> None:
    from uuid import UUID

    from test.support.plan76_graphs import bindings

    binding = bindings("dossier")
    if kind == "job_tenant":
        binding = replace(binding, job={**binding.job, "tenant_id": UUID(SCOPE.tenant_id)})
    else:
        ctx = binding.graphs.resolve_context("parent", binding.graphs.scope)
        ctx = replace(
            ctx,
            identity=replace(
                ctx.identity,
                tenant_id=UUID(SCOPE.tenant_id),
                store_id=UUID(SCOPE.store_id),
                actor_id=UUID(SCOPE.actor_id),
            ),
        )
        binding = replace(
            binding,
            graphs=replace(
                binding.graphs,
                resolve_context=lambda *args: ctx,
            ),
        )
    configure_graph_provider(lambda request: binding)
    assert make("dossier").checkpointer is None


def test_default_server_startup_refuses_a_missing_trusted_provider() -> None:
    from agents.shared.lifecycle import lifespan

    async def start() -> None:
        async with lifespan(None):
            pytest.fail("startup without a provider must not reach ready")

    with pytest.raises(GraphServerNotConfigured, match="provider"):
        asyncio.run(start())


def test_configured_server_startup_keeps_the_provider(monkeypatch: Any) -> None:
    from agents.shared.lifecycle import lifespan

    from test.support.plan76_graphs import bindings

    binding = bindings("manager")
    # P1 owns graph-provider startup. P2 separately qualifies storage/crypto startup.
    monkeypatch.setattr("agents.shared.lifecycle.validate_storage_startup", lambda: None)
    configure_graph_provider(lambda request: binding)

    async def start() -> None:
        async with lifespan(None):
            module = importlib.import_module("agents.manager.graph")
            graph = await module.make_graph({}, runtime(execute=False))
            assert graph.checkpointer is None

    asyncio.run(start())
