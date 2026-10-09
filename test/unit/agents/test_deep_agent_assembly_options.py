"""The shared assembly passes the manager prompt and skill source contract."""

from typing import Any

from langgraph.store.memory import InMemoryStore
from src.infrastructure.agents import deep_agent_assembly
from src.infrastructure.agents.apps import online_middleware, patrol_tools
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext

from test.support.models import ScriptedChatModel, final_message


def test_single_assembly_passes_manager_prompt_and_skill_sources(monkeypatch: Any) -> None:
    captured: dict[str, Any] = {}
    original = deep_agent_assembly.create_deep_agent

    def capture(**kwargs: Any) -> Any:
        captured.update(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(deep_agent_assembly, "create_deep_agent", capture)
    container = build_container(store=InMemoryStore())
    deep_agent_assembly.assemble_deep_agent(
        model=ScriptedChatModel(responses=[final_message()], calls=[]),
        tools=patrol_tools(container),
        subagents=[],
        middleware=online_middleware(container),
        backend=container.backend,
        permissions=container.permissions,
        context_schema=StoreOsContext,
        store=container.store,
        checkpointer=None,
        system_prompt="매니저 시스템 지침",
        skills=["/manager-skills/"],
    )
    assert captured["system_prompt"] == "매니저 시스템 지침"
    assert captured["skills"] == ["/manager-skills/"]
