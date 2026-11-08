import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from langchain.tools import ToolRuntime
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import FollowupScheduleRejected, PermissionDenied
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
                evidence_refs=("source:original", f"manager-agent-case-result:{case_id}"),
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
    result = create_agent(model=model, tools=list(tools), context_schema=StoreOsContext).invoke(
        {"messages": [{"role": "system", "content": "실제 접수 업무를 확인합니다."}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    assert len(calls) == 5
    for index, (_, args, _) in enumerate(calls):
        assert args[:2] == (context, case_id)
        assert args[-1] == f"actual-call-{index}"
    assert calls[3][2] == {"conflicting_instructions": True}
    recorded = [message for message in result["messages"] if message.type == "tool"]
    assert json.loads(recorded[1].content) == {
        "case_version": 2,
        "lifecycle": "monitoring",
        "artifact_ref": f"manager-agent-case-result:{case_id}",
    }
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


def test_rejected_retention_returns_a_window_and_the_same_graph_can_correct_it():
    import json

    context, case_id, _, _ = setup()
    now = datetime(2026, 10, 17, 4, 28, tzinfo=UTC)
    calls = []

    def schedule(*args):
        calls.append(args)
        if len(calls) == 1:
            raise FollowupScheduleRejected(
                "next check is outside current operational retention",
                reason_code="outside_operational_retention",
                earliest_due_at=now + timedelta(minutes=5),
                retention_expires_at=now + timedelta(days=7),
            )
        return SimpleNamespace(commitment_id="saved-check", due_at=args[2])

    tools = build_manager_case_tools(SimpleNamespace(schedule_check=schedule), context=context)
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "schedule_check", {"due_at": "2026-10-28T21:00:00+09:00"}, "invalid-date"
            ),
            tool_call_message(
                "schedule_check", {"due_at": "2026-10-17T04:38:00+00:00"}, "corrected-date"
            ),
            final_message("저장된 다음 확인 시각을 알립니다."),
        ],
        calls=[],
    )
    result = create_agent(model=model, tools=list(tools), context_schema=StoreOsContext).invoke(
        {"messages": [{"role": "user", "content": "10분 뒤 다시 확인해"}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    messages = [json.loads(m.content) for m in result["messages"] if m.type == "tool"]
    assert messages[0] == {
        "status": "refused",
        "reason": "outside_operational_retention",
        "schedule_saved": False,
        "earliest_due_at": "2026-10-17T04:33:00+00:00",
        "retention_expires_at": "2026-10-24T04:28:00+00:00",
        "can_reschedule": True,
    }
    assert messages[1]["commitment_id"] == "saved-check"
    assert [c[:2] for c in calls] == [(context, case_id), (context, case_id)]
    assert calls[1][-1] == "corrected-date"


@pytest.mark.parametrize("date", ["nonsense", "2026-10-17T04:38:00"])
def test_bad_dates_are_correctable_without_a_repository_write(date):
    import json

    _, _, calls, tools = setup()
    model = ScriptedChatModel(
        responses=[
            tool_call_message("schedule_check", {"due_at": date}),
            final_message("시각을 다시 확인합니다"),
        ],
        calls=[],
    )
    result = create_agent(model=model, tools=list(tools), context_schema=StoreOsContext).invoke(
        {"messages": [{"role": "user", "content": "확인 예약"}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    message = next(m for m in result["messages"] if m.type == "tool")
    assert json.loads(message.content) == {
        "status": "refused",
        "reason": "invalid_check_time",
        "schedule_saved": False,
    }
    assert calls == []


@pytest.mark.security
def test_bad_date_recovery_does_not_hide_a_wrong_runtime_store():
    _, _, calls, tools = setup()
    runtime = ToolRuntime(
        state={},
        context=StoreOsContext(StoreId("store-002")),
        config={},
        stream_writer=lambda value: None,
        tool_call_id="wrong-store-date",
        store=None,
    )
    with pytest.raises(PermissionDenied):
        next(t for t in tools if t.name == "schedule_check").func(
            due_at="nonsense", runtime=runtime
        )
    assert calls == []


@pytest.mark.security
def test_schedule_recovery_does_not_convert_revoked_authority_into_a_time_hint():
    context, _, _, _ = setup()

    def revoked(*_):
        raise PermissionDenied("current execution authority was revoked")

    tools = build_manager_case_tools(SimpleNamespace(schedule_check=revoked), context=context)
    runtime = ToolRuntime(
        state={},
        context=StoreOsContext(StoreId("store-001")),
        config={},
        stream_writer=lambda value: None,
        tool_call_id="revoked-date",
        store=None,
    )
    with pytest.raises(PermissionDenied, match="revoked"):
        next(t for t in tools if t.name == "schedule_check").func(
            due_at="2026-10-17T04:38:00+00:00", runtime=runtime
        )
