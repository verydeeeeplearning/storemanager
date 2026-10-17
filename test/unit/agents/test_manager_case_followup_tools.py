from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from langchain.tools import ToolRuntime
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import PermissionDenied
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_CASE_TOOL_NAMES
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.tools.manager_case_followups import build_manager_case_tools

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message


def setup():
    case_id = str(uuid4())
    context = make_run_context(
        capability="mgr01", store_id="store-001", authority_context={"manager_case_id": case_id}
    )
    calls = []

    def method(name):
        def perform(*args, **kwargs):
            calls.append((name, args, kwargs))
            return SimpleNamespace(
                version=2,
                lifecycle=SimpleNamespace(value="monitoring"),
                commitment_id="server-commitment",
                due_at=datetime(2026, 10, 10, tzinfo=UTC),
            )

        return perform

    service = SimpleNamespace(**{name: method(name) for name in MANAGER_AGENT_CASE_TOOL_NAMES})
    return context, case_id, calls, build_manager_case_tools(service, context=context)


def test_framework_injects_the_call_identity_and_all_mutations_use_the_server_case():
    context, case_id, calls, tools = setup()
    arguments = (
        {"due_at": "2026-10-10T00:00:00+00:00"},
        {"summary": "확인 결과"},
        {},
        {"question": "어느 조건으로 확인할까요?", "conflicting_instructions": True},
        {"reason_code": "source_unavailable"},
    )
    responses = [
        tool_call_message(name, body, f"actual-call-{index}")
        for index, (name, body) in enumerate(
            zip(MANAGER_AGENT_CASE_TOOL_NAMES, arguments, strict=True)
        )
    ]
    model = ScriptedChatModel(responses=[*responses, final_message("기록했습니다")], calls=[])
    create_agent(model=model, tools=list(tools), context_schema=StoreOsContext).invoke(
        {"messages": [{"role": "system", "content": "실제 접수 업무를 확인합니다."}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    assert len(calls) == 5
    for index, (_, args, _) in enumerate(calls):
        assert args[:2] == (context, case_id)
        assert args[-1] == f"actual-call-{index}"
    assert calls[3][2] == {"conflicting_instructions": True}
    for tool in tools:
        properties = tool.tool_call_schema.model_json_schema()["properties"]
        assert not {
            "case_id",
            "actor_id",
            "store_id",
            "facts",
            "attestation_ref",
            "tool_call_id",
        } & set(properties)


@pytest.mark.security
def test_another_runtime_store_cannot_mutate_the_frozen_case():
    _, _, calls, tools = setup()
    runtime = ToolRuntime(
        state={},
        context=StoreOsContext(StoreId("store-002")),
        config={},
        stream_writer=lambda value: None,
        tool_call_id="bound-call",
        store=None,
    )
    with pytest.raises(PermissionDenied):
        next(tool for tool in tools if tool.name == "complete_case").func(runtime=runtime)
    assert calls == []


def test_a_stopped_followup_loop_is_a_clean_handover_answer_not_a_tool_failure():
    """후속 확인 고리를 끊은 `schedule_check` 는 예외가 아니라 인계 결과를 모델에 돌려준다.

    인계는 이미 커밋됐고 다음 모델 호출 전에 그래프가 끝난다. 예외로 새면 도구 오류로 읽혀
    모델이 같은 호출을 다시 시도할 수 있다.
    """
    import json

    from src.domain.errors import FollowupLoopStopped

    context, case_id, _, _ = setup()

    def stopped(*_args, **_kwargs):
        raise FollowupLoopStopped("repeated_followup", 7)

    methods = {name: (lambda *a, **k: None) for name in MANAGER_AGENT_CASE_TOOL_NAMES}
    service = SimpleNamespace(**{**methods, "schedule_check": stopped})
    tools = build_manager_case_tools(service, context=context)
    runtime = ToolRuntime(
        state={},
        context=StoreOsContext(StoreId("store-001")),
        config={},
        stream_writer=lambda value: None,
        tool_call_id="loop-call",
        store=None,
    )

    result = next(tool for tool in tools if tool.name == "schedule_check").func(
        due_at="2026-10-10T00:00:00+00:00", runtime=runtime
    )

    assert json.loads(result) == {
        "status": "needs_takeover",
        "reason": "repeated_followup",
        "case_version": 7,
    }
