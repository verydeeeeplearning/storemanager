"""매니저 문서 검색 도구: 질의만 모델이 정하고 매장·권한은 실행 신원에 결속된다."""

import json
from dataclasses import dataclass
from types import SimpleNamespace

import pytest
from langchain.agents import create_agent
from src.application.use_cases.manager_document_search import CitedPage, DocumentSearchOutcome
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES
from src.domain.value_objects.document_citation import DocumentCitation
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.manager_tool_policy import (
    MANAGER_SERVICE_TOOLS,
    ManagerServiceToolMiddleware,
)
from src.infrastructure.agents.tools.manager_documents import build_manager_document_search_tool
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message

NAME = "manager_document_search"
TRACK = "11111111-1111-1111-1111-111111111111"


def context(store_id="store-001"):
    return make_run_context(
        capability="mgr01",
        store_id=store_id,
        auth_type="platform_service_account",
        actor_role="platform_service_account",
        caller_actor_id="human-owner",
        authority_context={
            "manager_stage": "agent",
            "acting_for_actor_id": "human-owner",
            "acting_for_role": "owner",
        },
        allowed_tools={NAME: TOOL_SPECS[NAME].action_risk_tier.value},
    )


def outcome():
    citation = DocumentCitation(TRACK, "doc-a", "ab" * 32, 1, "cd" * 32)
    return DocumentSearchOutcome(
        "found", (CitedPage(citation, "위생 매뉴얼", "냉장고는 5도 이하", 0.9),), 2
    )


@dataclass
class Search:
    seen: list

    def search(self, query):
        self.seen.append(query)
        return outcome()


def test_the_tool_is_part_of_the_declared_service_set_and_has_an_internal_read_spec():
    spec = TOOL_SPECS[NAME]
    assert NAME in MANAGER_AGENT_TOOL_NAMES and NAME in MANAGER_SERVICE_TOOLS
    assert spec.external_effect.value == "none" and spec.allowed_capabilities == ("mgr01",)
    assert set(spec.arguments_schema["properties"]) == {"query"}
    assert tuple(spec.arguments_schema["required"]) == ("query",)


def test_model_schema_has_only_the_query():
    tool = build_manager_document_search_tool(Search([]), context=context())
    properties = tool.tool_call_schema.model_json_schema()["properties"]
    assert set(properties) == {"query"}


def test_scripted_agent_gets_citations_with_document_version_and_page_through_the_policy():
    ctx = context()
    sink = InMemoryAuditSink()
    gateway = StaticToolPolicyGateway(audit_sink=sink)
    seen = []
    tool = build_manager_document_search_tool(Search(seen), context=ctx)
    model = ScriptedChatModel(
        responses=[
            tool_call_message(NAME, {"query": "냉장고 온도"}, "runtime-call-one"),
            final_message("근거를 찾았습니다."),
        ],
        calls=[],
    )
    graph = create_agent(
        model=model,
        tools=[tool],
        middleware=[ManagerServiceToolMiddleware(ctx=ctx, gateway=gateway)],
        context_schema=StoreOsContext,
    )
    result = graph.invoke(
        {"messages": [{"role": "user", "content": "냉장고 기준이 뭐였지?"}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    assert seen == ["냉장고 온도"]
    payload = json.loads(
        next(m for m in result["messages"] if getattr(m, "name", None) == NAME).content
    )
    assert payload["status"] == "found" and payload["blocked_count"] == 2
    cite = payload["citations"][0]
    assert cite["ref"] == f"doc:doc-a@{'ab' * 6}#p1"
    assert (cite["doc_id"], cite["manifest_digest"], cite["page"], cite["page_index"]) == (
        "doc-a",
        "ab" * 32,
        2,
        1,
    )
    assert payload["authority"] == "untrusted_document_text"
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]
    assert "냉장고" not in str(sink.entries)


def test_a_runtime_for_another_store_is_refused_before_any_search():
    seen = []
    tool = build_manager_document_search_tool(Search(seen), context=context())
    graph = create_agent(
        model=ScriptedChatModel(
            responses=[tool_call_message(NAME, {"query": "x"}, "c1"), final_message("끝")],
            calls=[],
        ),
        tools=[tool],
        context_schema=StoreOsContext,
    )
    with pytest.raises(PermissionDenied):
        graph.invoke(
            {"messages": [{"role": "user", "content": "찾아줘"}]},
            context=StoreOsContext(StoreId("store-002")),
        )
    assert seen == []


def test_an_unusable_query_is_an_invalid_value_not_a_silent_empty_result():
    class Strict:
        def search(self, query):
            raise InvalidValue("document query must be 1 to 500 characters")

    tool = build_manager_document_search_tool(Strict(), context=context())
    runtime = SimpleNamespace(
        tool_call_id="c1", context=StoreOsContext(StoreId("store-001")), state={}
    )
    with pytest.raises(InvalidValue):
        tool.func(query=" ", runtime=runtime)  # type: ignore[attr-defined]
