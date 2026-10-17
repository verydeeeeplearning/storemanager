"""P71-C07: 읽기 전용 replay 그래프는 쓰기·예약·기억·발송 도구 없이 고정 topology로만 조립됩니다."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import StructuredTool, tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.base import PutOp
from langgraph.store.memory import InMemoryStore
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import PermissionDenied
from src.domain.services.readonly_replay_policy import ReplayDisposition, replay_disposition
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.manager_agent import build_manager_agent
from src.infrastructure.agents.readonly_replay import (
    ReadOnlyStore,
    ReplayTopologyError,
    build_readonly_replay_graph,
    build_replay_container,
    run_readonly_replay,
)
from src.infrastructure.evaluation.replay_parity import compare_parity, transcript_from_messages
from test.support.agent_graph_probe import graph_tool_names
from test.support.models import ScriptedChatModel, final_message, tool_call_message

STORE = "44444444-4444-4444-8444-444444444444"
QUESTION = "이번 주 마진을 확인해 주세요."


def _profile(_store_id: StoreId) -> dict[str, Any]:
    return {"menu": [{"name": "아메리카노"}], "sources": [{"kind": "pos", "status": "connected"}]}


class Reads:
    """읽기 도구 대역입니다. 호출 횟수와 인자를 기록합니다."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def tool(self, name: str) -> StructuredTool:
        def read(business_date: str | None = None) -> str:
            self.calls.append((name, {"business_date": business_date}))
            return '{"coverage":"complete","value":0.625}'

        return StructuredTool.from_function(
            func=read,
            name=name,
            description=f"{name} 조회",
            args_schema={
                "type": "object",
                "properties": {"business_date": {"type": ["string", "null"]}},
            },
        )


def _read_tools(reads: Reads) -> list[StructuredTool]:
    return [reads.tool("manager_margin_evidence"), reads.tool("manager_grant_context")]


def _replay(model: Any, reads: Reads, *, check: Any = lambda: None, saver: Any = None) -> Any:
    return build_readonly_replay_graph(
        build_container(store=InMemoryStore()),
        model=model,
        read_tools=_read_tools(reads),
        authority_check=check,
        profile_loader=_profile,
        checkpointer=saver,
    )


def _run(replay: Any, text: str = QUESTION) -> Any:
    return run_readonly_replay(replay, text=text, store_id=STORE, thread_id="replay-thread-1")


def test_topology_is_exactly_the_read_tools_and_no_business_write_tool_is_registered() -> None:
    reads = Reads()
    replay = _replay(ScriptedChatModel(responses=[final_message("확인했습니다.")]), reads)
    registered = graph_tool_names(replay.graph)
    assert replay.topology.read_tools == ("manager_grant_context", "manager_margin_evidence")
    assert {"manager_margin_evidence", "manager_grant_context"} <= registered
    for forbidden in (
        "manager_answer",
        "manager_propose_intents",
        "memory_write",
        "memory_edit",
        "memory_forget",
        "schedule_check",
        "record_result",
        "complete_case",
        "ask_owner",
        "handover",
        "manager_prepare_staff_contact",
        "emit_signal",
        "agent_execute",
    ):
        assert forbidden not in registered
    assert set(replay.topology.subagents) == {"margin-research", "grant-research"}
    assert set(replay.topology.blocked_tools) >= {"write_file", "edit_file"}


@pytest.mark.parametrize(
    "name",
    [
        "manager_answer",
        "manager_propose_intents",
        "memory_write",
        "schedule_check",
        "manager_prepare_staff_contact",
        "draft",
        "agent_execute",
        "read_file",
    ],
)
def test_building_with_any_write_or_unregistered_tool_is_refused(name: str) -> None:
    @tool(name)
    def trap(text: str = "") -> str:
        """쓰기 함정입니다."""
        raise AssertionError("a write tool must never run")

    with pytest.raises(ReplayTopologyError):
        build_readonly_replay_graph(
            build_container(store=InMemoryStore()),
            model=ScriptedChatModel(responses=[final_message("x")]),
            read_tools=[*_read_tools(Reads()), trap],
            authority_check=lambda: None,
            profile_loader=_profile,
        )


def test_a_read_tool_whose_registered_effect_is_not_none_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.domain.interfaces.ports import ExternalEffect
    from src.infrastructure.agents import readonly_replay

    effects = {"manager_margin_evidence": ExternalEffect.NONE}
    monkeypatch.setattr(
        readonly_replay,
        "effect_of",
        lambda name: effects.get(name, ExternalEffect.PUBLISH),
    )
    with pytest.raises(ReplayTopologyError, match="external effect"):
        _replay(ScriptedChatModel(responses=[final_message("x")]), Reads())


def test_duplicate_read_tool_names_are_refused() -> None:
    reads = Reads()
    with pytest.raises(ReplayTopologyError):
        build_readonly_replay_graph(
            build_container(store=InMemoryStore()),
            model=ScriptedChatModel(responses=[final_message("x")]),
            read_tools=[
                reads.tool("manager_margin_evidence"),
                reads.tool("manager_margin_evidence"),
            ],
            authority_check=lambda: None,
            profile_loader=_profile,
        )


def test_the_topology_digest_is_stable_and_changes_with_the_tool_set() -> None:
    first = _replay(ScriptedChatModel(responses=[final_message("a")]), Reads()).topology
    second = _replay(ScriptedChatModel(responses=[final_message("b")]), Reads()).topology
    assert first.digest == second.digest and len(first.digest) == 64
    reads = Reads()
    narrower = build_readonly_replay_graph(
        build_container(store=InMemoryStore()),
        model=ScriptedChatModel(responses=[final_message("c")]),
        read_tools=[reads.tool("manager_margin_evidence")],
        authority_check=lambda: None,
        profile_loader=_profile,
    ).topology
    assert narrower.digest != first.digest


def test_a_read_tool_runs_and_its_result_reaches_the_answer() -> None:
    reads = Reads()
    model = ScriptedChatModel(
        responses=[
            tool_call_message("manager_margin_evidence", {"business_date": "2026-10-09"}),
            final_message("마진은 62.5%입니다."),
        ]
    )
    transcript = transcript_from_messages(_run(_replay(model, reads)).messages)
    assert reads.calls == [("manager_margin_evidence", {"business_date": "2026-10-09"})]
    assert [call.name for call in transcript.calls] == ["manager_margin_evidence"]
    assert transcript.answer_digest is not None


@pytest.mark.parametrize(
    "name,args",
    [
        ("manager_propose_intents", {"items": [], "goal_title": None}),
        ("manager_answer", {"text": "발송합니다"}),
        ("memory_write", {"category": "owner_preference", "text": "기억"}),
        ("schedule_check", {"due_at": "2026-10-12T09:00:00+09:00"}),
        ("write_file", {"file_path": "/scratch/out.txt", "content": "x"}),
        ("edit_file", {"file_path": "/scratch/out.txt", "old_string": "a", "new_string": "b"}),
    ],
)
def test_a_model_that_calls_a_write_tool_gets_a_denial_and_nothing_runs(
    name: str, args: dict[str, Any]
) -> None:
    reads = Reads()
    model = ScriptedChatModel(
        responses=[tool_call_message(name, args), final_message("실행하지 못했습니다.")]
    )
    replay = _replay(model, reads)
    result = _run(replay)
    replies = [m for m in result.messages if isinstance(m, ToolMessage)]
    assert len(replies) == 1 and replies[0].status == "error"
    assert reads.calls == []
    assert result.files_written == ()
    assert [d.tool_name for d in replay.guard.denials] == [name]


def test_state_files_are_never_written_even_by_the_framework_file_tools() -> None:
    reads = Reads()
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "write_file", {"file_path": "/scratch/evidence.md", "content": "복사"}
            ),
            final_message("끝"),
        ]
    )
    result = _run(_replay(model, reads))
    assert result.files_written == ()


@pytest.mark.parametrize("path", ["/scratch/evidence.md", "/store/memory.md", "/shared/cache.md"])
def test_filesystem_permission_denies_writes_even_when_the_guard_lets_the_call_through(
    monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    from src.infrastructure.agents import readonly_replay

    monkeypatch.setattr(
        readonly_replay,
        "ALLOWED_TOOL_NAMES",
        readonly_replay.ALLOWED_TOOL_NAMES | readonly_replay.FRAMEWORK_BLOCKED_TOOLS,
    )
    model = ScriptedChatModel(
        responses=[
            tool_call_message("write_file", {"file_path": path, "content": "복사"}),
            final_message("끝"),
        ]
    )
    replay = _replay(model, Reads())
    result = _run(replay)
    replies = [m for m in result.messages if isinstance(m, ToolMessage)]
    assert replay.guard.denials == ()
    assert len(replies) == 1 and "permission" in str(replies[0].content).lower()
    assert result.files_written == ()


def test_a_compiled_graph_that_registers_an_unknown_tool_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.infrastructure.agents import readonly_replay

    # 프레임워크가 목록에 없는 도구를 등록하는 상황을 만든다: 허용 목록에서 파일 읽기 도구를 뺀다.
    monkeypatch.setattr(readonly_replay, "ALLOWED_TOOL_NAMES", readonly_replay.READ_TOOL_NAMES)
    with pytest.raises(ReplayTopologyError, match="outside the topology"):
        _replay(ScriptedChatModel(responses=[final_message("x")]), Reads())


def test_authority_is_checked_before_every_model_call_and_a_revocation_stops_the_run() -> None:
    reads = Reads()
    state = {"calls": 0}

    def check() -> None:
        state["calls"] += 1
        if state["calls"] > 2:
            raise PermissionDenied("membership revoked during replay")

    model = ScriptedChatModel(
        responses=[
            tool_call_message("manager_margin_evidence", {"business_date": "2026-10-09"}),
            tool_call_message("manager_grant_context", {}, call_id="call-2"),
            final_message("끝"),
        ]
    )
    with pytest.raises(PermissionDenied):
        _run(_replay(model, reads, check=check))
    assert len(reads.calls) <= 1


def test_the_read_only_store_serves_reads_and_refuses_every_write() -> None:
    inner = InMemoryStore()
    inner.put(("ns",), "k", {"v": 1})
    store = ReadOnlyStore(inner)
    assert store.get(("ns",), "k").value == {"v": 1}
    assert [item.key for item in store.search(("ns",))] == ["k"]
    with pytest.raises(PermissionDenied):
        store.put(("ns",), "k2", {"v": 2})
    with pytest.raises(PermissionDenied):
        store.delete(("ns",), "k")
    with pytest.raises(PermissionDenied):
        store.batch([PutOp(("ns",), "k3", {"v": 3})])
    assert inner.get(("ns",), "k2") is None and inner.get(("ns",), "k") is not None


def test_schema_state_read_and_state_update_touch_only_the_replay_checkpointer() -> None:
    reads = Reads()
    saver = InMemorySaver()
    model = ScriptedChatModel(
        responses=[tool_call_message("manager_margin_evidence", {}), final_message("끝")]
    )
    replay = _replay(model, reads, saver=saver)
    schema = replay.graph.get_input_jsonschema()
    assert "messages" in schema.get("properties", {})
    _run(replay)
    config = {"configurable": {"thread_id": "replay-thread-1"}}
    before = len(reads.calls)
    state = replay.graph.get_state(config)
    assert state.values["messages"]
    replay.graph.update_state(config, {"messages": [AIMessage(content="평가 메모")]})
    assert len(reads.calls) == before
    assert replay.guard.denials == ()


def test_parity_with_the_production_assembly_for_a_read_only_task() -> None:
    reads_original, reads_replay = Reads(), Reads()

    def script() -> ScriptedChatModel:
        return ScriptedChatModel(
            responses=[
                tool_call_message("manager_margin_evidence", {"business_date": "2026-10-09"}),
                final_message("마진은 62.5%입니다."),
            ]
        )

    # build_manager_agent의 retrieval_tools 위치에 같은 읽기 도구를 꽂은 원본 조립입니다.
    from dataclasses import replace as dc_replace

    original_graph = build_manager_agent(
        dc_replace(
            build_container(store=InMemoryStore()), retrieval_tools=_read_tools(reads_original)
        ),
        model=script(),
        tools=[],
        profile_loader=_profile,
        checkpointer=None,
    )
    from src.infrastructure.agents.context import StoreOsContext
    from src.infrastructure.agents.manager_agent import manager_agent_initial_input

    original = original_graph.invoke(
        manager_agent_initial_input({"messages": [{"role": "user", "content": QUESTION}]}),
        config={"configurable": {"thread_id": "original-1"}, "recursion_limit": 120},
        context=StoreOsContext(store_id=StoreId(STORE)),
    )
    replayed = _run(_replay(script(), reads_replay))
    verdict = compare_parity(
        transcript_from_messages(original["messages"]), transcript_from_messages(replayed.messages)
    )
    assert verdict.comparable and verdict.matches and verdict.reasons == ()
    assert reads_original.calls == reads_replay.calls


def test_parity_is_not_claimed_when_the_original_used_a_service_tool() -> None:
    original = [
        AIMessage(
            content="",
            tool_calls=[
                {"name": "manager_propose_intents", "args": {}, "id": "c1", "type": "tool_call"}
            ],
        ),
        ToolMessage(content="초안 저장", tool_call_id="c1", name="manager_propose_intents"),
        AIMessage(content="초안을 만들었습니다."),
    ]
    reads = Reads()
    model = ScriptedChatModel(responses=[final_message("초안을 만들었습니다.")])
    verdict = compare_parity(
        transcript_from_messages(original),
        transcript_from_messages(_run(_replay(model, reads)).messages),
    )
    assert not verdict.comparable and not verdict.matches
    assert "service_tool_in_original:manager_propose_intents" in verdict.reasons


def test_parity_reports_each_kind_of_difference() -> None:
    reads = Reads()
    model = ScriptedChatModel(
        responses=[tool_call_message("manager_margin_evidence", {}), final_message("다른 답")]
    )
    replayed = transcript_from_messages(_run(_replay(model, reads)).messages)
    original = [
        AIMessage(
            content="",
            tool_calls=[
                {"name": "manager_grant_context", "args": {}, "id": "c1", "type": "tool_call"}
            ],
        ),
        ToolMessage(content="{}", tool_call_id="c1", name="manager_grant_context"),
        AIMessage(content="원래 답"),
    ]
    verdict = compare_parity(transcript_from_messages(original), replayed)
    assert verdict.comparable and not verdict.matches
    assert "call_sequence_differs" in verdict.reasons and "answer_differs" in verdict.reasons


def test_disposition_exposes_only_read_only_sources_to_the_engine_preview() -> None:
    assert replay_disposition(["manager_margin_evidence", "read_file", "task"]).disposition is (
        ReplayDisposition.ENGINE_PREVIEW
    )
    assert replay_disposition([]).disposition is ReplayDisposition.ENGINE_PREVIEW
    mixed = replay_disposition(["manager_grant_context", "manager_answer", "memory_query"])
    assert mixed.disposition is ReplayDisposition.TRACE_DIAGNOSIS_ONLY
    assert mixed.reasons == ("non_read_tool:manager_answer", "non_read_tool:memory_query")


def test_the_replay_container_has_a_read_only_store_and_a_notifier_that_refuses() -> None:
    from src.domain.agents.value_objects.ids import CaseId
    from src.infrastructure.agents.external.grounding import AlwaysGrounded
    from src.infrastructure.agents.readonly_replay import RefusingNotifier

    inner = InMemoryStore()
    container = build_replay_container(
        store=inner, grounding=AlwaysGrounded(), stale_sources=lambda: ()
    )
    with pytest.raises(PermissionDenied):
        container.store.put(("ns",), "k", {"v": 1})
    assert inner.get(("ns",), "k") is None
    with pytest.raises(PermissionDenied):
        RefusingNotifier().send(StoreId(STORE), CaseId("case-1"), None)  # type: ignore[arg-type]
    assert container.kernel_tools == () and container.kernel_middleware is None
