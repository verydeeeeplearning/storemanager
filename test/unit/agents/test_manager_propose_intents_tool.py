"""Model declarations have closed schemas and runtime-owned proposal identities."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import HumanMessage
from langgraph.store.memory import InMemoryStore
from pydantic import ValidationError
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.autonomous_manager_intents import AutonomousIntentKind
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_agent import build_manager_agent, manager_agent_initial_input
from src.infrastructure.agents.tools.manager_propose_intents import (
    build_manager_propose_intents_tool,
)

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message
from test.unit.domain.test_manager_intent_contracts import draft as make_draft


class Service:
    def __init__(self, drafts: tuple[Any, ...] = ()) -> None:
        self.calls: list[Any] = []
        self.drafts = drafts

    def propose(self, context: Any, **kwargs: Any) -> Any:
        self.calls.append((context, kwargs))
        return SimpleNamespace(goal_id=None, title=None, drafts=self.drafts)


def _run(arguments: dict[str, Any], *, drafts: tuple[Any, ...] = ()) -> tuple[Service, Any, Any]:
    context = make_run_context(capability="mgr01", store_id="store-1")
    service = Service(drafts)
    tool = build_manager_propose_intents_tool(service, context=context)
    model = ScriptedChatModel(
        responses=[
            tool_call_message("manager_propose_intents", arguments, "actual-call"),
            final_message("검토할 초안입니다."),
        ]
    )
    graph = build_manager_agent(
        build_container(store=InMemoryStore()),
        model=model,
        tools=[tool],
        profile_loader=lambda _: {},
        checkpointer=None,
    )
    result = graph.invoke(
        manager_agent_initial_input({"messages": [HumanMessage(content="지원사업 준비")]}),
        context=StoreOsContext(StoreId(context.identity.store_id)),
    )
    return service, context, result


def test_actual_graph_injects_call_id_and_binds_original_context_with_masked_declarations() -> None:
    service, context, result = _run(
        {"items": [{"kind": "task", "feature_id": "F06", "work_summary": "지원 123-45-67890"}]}
    )
    bound, arguments = service.calls[0]
    assert bound is context and arguments["tool_call_id"] == "actual-call"
    declaration = arguments["declarations"][0]
    assert declaration.kind is AutonomousIntentKind.TASK
    assert "123-45-67890" not in declaration.work_summary
    assert arguments["goal_title"] is None
    payload = json.loads(result["messages"][-2].content)
    assert payload["status"] == "draft" and "case_id" not in payload


def test_model_receives_only_review_summary_and_hash_without_private_authority_or_source() -> None:
    draft = make_draft()
    draft = replace(
        draft,
        payload=replace(
            draft.payload,
            tool_arguments={
                "source_projection_json": "private-canonical-source",
                "source_hash": "a" * 64,
            },
        ),
    )
    reviewed_hash = intent_preview_hash(draft)
    _, _, result = _run(
        {"items": [{"kind": "task", "feature_id": "F06", "work_summary": "지원 검토"}]},
        drafts=(draft,),
    )
    payload = json.loads(result["messages"][-2].content)
    item = payload["items"][0]
    assert set(item) == {
        "intent_id",
        "draft_version",
        "preview_hash",
        "kind",
        "feature_id",
        "work_summary",
        "due_at",
        "schedule",
        "expires_at",
    }
    assert item["preview_hash"] == reviewed_hash == intent_preview_hash(draft)
    assert item["draft_version"] == draft.version
    assert item["work_summary"] == draft.payload.work_summary
    rendered = json.dumps(payload)
    for private in (
        "owner_actor_id",
        "tenant_id",
        "producer_run_id",
        "compiled_authorization_digest",
        "source_projection_json",
        "policy",
        "completion_contract",
        "basis",
        "target_refs",
        draft.owner_actor_id,
        draft.payload.scope.tenant_id,
        "private-canonical-source",
    ):
        assert private not in rendered


def test_recurring_and_check_keep_explicit_finite_schedule_and_aware_check_time() -> None:
    service, _, _ = _run(
        {
            "goal_title": "지원 일정 확인",
            "items": [
                {
                    "kind": "responsibility",
                    "feature_id": "F06",
                    "work_summary": "매일 확인",
                    "schedule": {
                        "starts_at": "2026-10-10T09:00:00+09:00",
                        "ends_at": "2026-10-17T09:00:00+09:00",
                        "recurrence_seconds": 86400,
                        "restart_mode": "latest_only",
                    },
                },
                {
                    "kind": "check",
                    "feature_id": "F06",
                    "work_summary": "응답 확인",
                    "due_at": "2026-10-10T12:00:00+09:00",
                },
            ],
        }
    )
    declarations = service.calls[0][1]["declarations"]
    assert declarations[0].schedule.recurrence_seconds == 86400
    assert declarations[1].due_at == datetime.fromisoformat("2026-10-10T12:00:00+09:00")


@pytest.mark.parametrize("field", ["tenant_id", "store_id", "producer_run_id", "source_hash"])
def test_nested_declaration_cannot_mint_scope_source_or_run_authority(field: str) -> None:
    tool = build_manager_propose_intents_tool(
        Service(), context=make_run_context(capability="mgr01")
    )
    with pytest.raises(ValidationError):
        tool.tool_call_schema.model_validate(
            {
                "items": [
                    {"kind": "task", "feature_id": "F06", "work_summary": "업무", field: "forged"}
                ]
            }
        )


def test_top_level_scope_is_closed_and_naive_check_time_never_reaches_storage() -> None:
    service = Service()
    tool = build_manager_propose_intents_tool(service, context=make_run_context(capability="mgr01"))
    with pytest.raises(ValidationError):
        tool.tool_call_schema.model_validate({"items": [], "store_id": "forged"})
    with pytest.raises(ValidationError):
        tool.tool_call_schema.model_validate(
            {
                "items": [
                    {
                        "kind": "check",
                        "feature_id": "F06",
                        "work_summary": "확인",
                        "due_at": "2026-10-10T12:00:00",
                    }
                ]
            }
        )
    assert not service.calls


def test_real_graph_rejects_top_level_authority_with_otherwise_valid_declarations() -> None:
    service, _, result = _run(
        {
            "items": [{"kind": "task", "feature_id": "F06", "work_summary": "지원 검토"}],
            "tenant_id": "forged-tenant",
        }
    )
    assert not service.calls
    assert result["messages"][-2].status == "error"


def test_missing_runtime_call_or_different_runtime_store_is_denied_before_storage() -> None:
    service = Service()
    context = make_run_context(capability="mgr01")
    tool = build_manager_propose_intents_tool(service, context=context)
    args = [{"kind": "task", "feature_id": "F06", "work_summary": "업무"}]
    with pytest.raises(InvalidValue):
        tool.func(items=args, runtime=SimpleNamespace(tool_call_id=None))
    with pytest.raises(PermissionDenied):
        tool.func(
            items=args,
            runtime=SimpleNamespace(
                tool_call_id="actual-call", context=StoreOsContext(StoreId("different-store"))
            ),
        )
    assert not service.calls
