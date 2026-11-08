"""A business selection is recorded only inside actual authorized tool execution."""

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_agent import build_manager_agent, manager_agent_initial_input
from src.infrastructure.agents.middleware.manager_operational_terminal import (
    OperationalTerminalMiddleware,
)
from src.infrastructure.agents.middleware.manager_tool_policy import ManagerServiceToolMiddleware
from src.infrastructure.agents.tools.manager_case_followups import build_manager_case_tools
from src.infrastructure.agents.tools.manager_reads import build_manager_read_tools

from test.support.models import ScriptedChatModel, final_message, tool_call_message
from test.unit.agents.test_manager_read_tools import STORE, _parts
from test.unit.agents.test_manager_tool_policy import request, setup


@pytest.mark.parametrize("asynchronous", [False, True])
def test_third_authorized_choice_skips_handler_and_reaches_actual_durable_end(asynchronous):
    ctx, gateway, _, _ = setup(name="record_result")
    ctx = replace(
        ctx,
        identity=replace(
            ctx.identity,
            authority_context={**ctx.identity.authority_context, "manager_case_id": str(uuid4())},
        ),
    )
    observed, handlers, artifacts = [], [], []
    terminal = []

    def choose(name, arguments, selection_id, call_id):
        observed.append((name, dict(arguments), selection_id, call_id))
        if len(observed) == 3:
            terminal.append(SimpleNamespace(result_ref="ref:actual-committed-handover"))
            return {"status": "needs_takeover", "case_version": 4}
        return None

    def record_result(*args):
        handlers.append(args)
        artifact = f"manager-agent-case-result:{uuid4()}"
        artifacts.append(artifact)
        return SimpleNamespace(
            version=len(handlers) + 1,
            lifecycle=SimpleNamespace(value="monitoring"),
            evidence_refs=("source:original", artifact),
        )

    tools = build_manager_case_tools(
        SimpleNamespace(record_result=record_result),
        context=ctx,
    )
    tool = next(item for item in tools if item.name == "record_result")
    model = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                id=f"saved-choice-{index}",
                tool_calls=[
                    {
                        "name": "record_result",
                        "args": {"summary": f"보고 {index}"},
                        "id": f"call-{index}",
                    }
                ],
            )
            for index in range(3)
        ]
        + [final_message("추가 호출 금지")],
    )
    saver = InMemorySaver()
    graph = create_agent(
        model=model,
        tools=[tool],
        context_schema=StoreOsContext,
        middleware=[
            OperationalTerminalMiddleware(lambda: terminal[-1] if terminal else None),
            ManagerServiceToolMiddleware(ctx=ctx, gateway=gateway, authorized_choice=choose),
        ],
        checkpointer=saver,
    )
    config = {"configurable": {"thread_id": "authorized-action-choice"}}
    initial = {"messages": [SystemMessage("실제 접수된 업무 확인")]}
    context = StoreOsContext(StoreId("store-001"))
    if asynchronous:
        result = asyncio.run(graph.ainvoke(initial, config, context=context))
    else:
        result = graph.invoke(initial, config, context=context)
    assert len(model.calls) == 3 and len(handlers) == 2
    assert [item[2:] for item in observed] == [(f"saved-choice-{i}", f"call-{i}") for i in range(3)]
    state = graph.get_state(config)
    assert state.created_at and not state.next and not state.tasks
    assert len(gateway.audit) == 6
    recorded = [
        json.loads(message.content) for message in result["messages"] if message.type == "tool"
    ]
    assert [message["artifact_ref"] for message in recorded[:2]] == artifacts
    assert recorded[2] == {"status": "needs_takeover", "case_version": 4}


@pytest.mark.parametrize("denial", ["schema", "allowlist", "quota", "identity"])
def test_denied_service_never_reaches_the_choice_witness(denial):
    ctx, gateway, _, _ = setup(
        name="record_result",
        allowed=denial != "allowlist",
        quota=SimpleNamespace(admit=lambda *_args, **_kwargs: False) if denial == "quota" else None,
    )
    observed = []
    middleware = ManagerServiceToolMiddleware(
        ctx=ctx, gateway=gateway, authorized_choice=lambda *args: observed.append(args)
    )
    call = request("record_result", {"summary": 42 if denial == "schema" else "확인 결과"})
    if denial == "identity":
        call = call.override(tool_call={**call.tool_call, "id": "forged-call"})
    with pytest.raises(PermissionDenied):
        middleware.wrap_tool_call(call, lambda _: pytest.fail("denied handler"))
    assert not observed


def test_an_authorized_call_without_its_saved_selection_cannot_create_a_witness():
    ctx, gateway, _, _ = setup(name="record_result")
    observed = []
    middleware = ManagerServiceToolMiddleware(
        ctx=ctx, gateway=gateway, authorized_choice=lambda *args: observed.append(args)
    )
    with pytest.raises(InvalidValue, match="selection"):
        middleware.wrap_tool_call(
            request("record_result", {"summary": "확인 결과"}),
            lambda _: pytest.fail("unsaved selection handler"),
        )
    assert not observed


@pytest.mark.parametrize("business_date", ["2026-10-09", "2026-02-30"])
def test_real_read_tool_chooses_after_policy_and_date_validation(business_date):
    parts, observed = _parts(), []

    def choose(name, arguments, selection_id, call_id):
        observed.append((name, dict(arguments), selection_id, call_id))
        return {"status": "needs_takeover", "case_version": 5}

    tools = build_manager_read_tools(**parts, authorized_choice=choose)
    model = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                id="saved-read-choice",
                tool_calls=[
                    {
                        "name": "manager_margin_evidence",
                        "args": {"business_date": business_date},
                        "id": "read-call",
                    }
                ],
            ),
            final_message("종료"),
        ]
    )
    graph = create_agent(model=model, tools=list(tools), context_schema=StoreOsContext)
    if business_date == "2026-02-30":
        with pytest.raises(InvalidValue):
            graph.invoke(
                {"messages": [SystemMessage("조사")]}, context=StoreOsContext(StoreId(STORE))
            )
        assert not observed
    else:
        result = graph.invoke(
            {"messages": [SystemMessage("조사")]}, context=StoreOsContext(StoreId(STORE))
        )
        assert observed == [
            (
                "manager_margin_evidence",
                {"business_date": business_date},
                "saved-read-choice",
                "read-call",
            )
        ]
        assert json.loads(result["messages"][-2].content)["status"] == "needs_takeover"
    assert not parts["sources"].identities


@pytest.mark.parametrize("research", ["margin-research", "grant-research"])
def test_actual_research_observations_do_not_become_parent_business_choices(research):
    parts, observed = _parts(), []
    parent_tools = build_manager_read_tools(
        **parts, authorized_choice=lambda *args: observed.append(args)
    )
    child_tools = build_manager_read_tools(**parts)
    name = "manager_margin_evidence" if research == "margin-research" else "manager_grant_context"
    arguments = {"business_date": "2026-10-09"} if research == "margin-research" else {}
    model = ScriptedChatModel(
        responses=[
            tool_call_message(name, arguments, "parent-choice"),
            tool_call_message(
                "task", {"description": "실제 근거 조사", "subagent_type": research}, "delegation"
            ),
            tool_call_message(name, arguments, "child-observation"),
            final_message("조사한 근거입니다."),
            final_message("보고했습니다."),
        ]
    )
    graph = build_manager_agent(
        build_container(store=InMemoryStore()),
        model=model,
        tools=parent_tools,
        profile_loader=lambda _: {},
        checkpointer=None,
        subagent_tools={
            "margin-research": [
                item for item in child_tools if item.name == "manager_margin_evidence"
            ],
            "grant-research": [
                item for item in child_tools if item.name == "manager_grant_context"
            ],
        },
    )
    graph.invoke(
        manager_agent_initial_input({"messages": [SystemMessage("실제 접수 업무의 조사")]}),
        context=StoreOsContext(StoreId(STORE)),
        config={"recursion_limit": 120},
    )
    assert len(observed) == 1 and observed[0][0] == name and observed[0][-1] == "parent-choice"
    assert len(parts["sources"].identities) == 2
    assert len(parts["gateway"].audit) == 4


def test_injected_runtime_cannot_hide_an_invalid_saved_model_argument_from_the_witness():
    parts, observed = _parts(), []
    tools = build_manager_read_tools(**parts, authorized_choice=lambda *args: observed.append(args))
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "manager_grant_context", {"runtime": {"context": "forged"}}, "bad-hidden-argument"
            ),
            final_message("종료"),
        ]
    )
    graph = create_agent(model=model, tools=list(tools), context_schema=StoreOsContext)
    with pytest.raises(InvalidValue, match="selection"):
        graph.invoke(
            {"messages": [SystemMessage("실제 접수 업무의 원천 조회")]},
            context=StoreOsContext(StoreId(STORE)),
        )
    assert not observed and not parts["sources"].identities
