"""매니저 매장 조회 도구: 모델은 종류·매장·날짜만 정하고 범위는 서버가 정한다 (P71-Q87)."""

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from src.application.use_cases.manager_store_query import ManagerStoreQuery
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.assistant import QueryScope
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_workload_catalog import (
    MANAGER_AGENT_STORE_QUERY_TOOL_NAMES,
    MANAGER_AGENT_TOOL_NAMES,
)
from src.domain.services.safe_model_data import (
    contains_person_name_field,
    contains_sensitive_identity_data,
)
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.manager_tool_policy import (
    MANAGER_SERVICE_TOOLS,
    ManagerServiceToolMiddleware,
)
from src.infrastructure.agents.tools.manager_store_query import build_manager_store_query_tool
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message
from test.unit.application.test_answer_store_query import _SCOPE, FakeReader

NAME = "manager_store_query"
TENANT, ACTOR = str(uuid4()), str(uuid4())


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


def access(role="owner"):
    return ConversationAccess(TENANT, ACTOR, frozenset({str(uuid4())}), role=role)


def tool_for(reader=None, role="owner"):
    reader = reader or FakeReader()
    return (
        build_manager_store_query_tool(
            ManagerStoreQuery(reader, lambda: _SCOPE), context=context(), access=access(role)
        ),
        reader,
    )


def test_the_tool_is_part_of_the_declared_service_set_and_has_an_internal_read_spec():
    spec = TOOL_SPECS[NAME]
    assert NAME in MANAGER_AGENT_STORE_QUERY_TOOL_NAMES
    assert NAME in MANAGER_AGENT_TOOL_NAMES and NAME in MANAGER_SERVICE_TOOLS
    assert spec.external_effect.value == "none" and spec.allowed_capabilities == ("mgr01",)
    assert set(spec.arguments_schema["properties"]) == {"kind", "store_ids", "business_date"}
    assert tuple(spec.arguments_schema["required"]) == ("kind",)


def test_model_schema_has_no_tenant_actor_or_scope_field_and_lists_only_the_five_kinds():
    tool, _ = tool_for()
    schema = tool.tool_call_schema.model_json_schema()
    assert set(schema["properties"]) == {"kind", "store_ids", "business_date"}
    assert set(schema["properties"]["kind"]["enum"]) == {
        "store_list",
        "store_margin",
        "margin_ranking",
        "margin_cause",
        "open_cases",
    }
    assert schema["required"] == ["kind"]
    assert not {"tenant_id", "actor_id", "role", "scope", "sql"} & set(schema["properties"])


@pytest.mark.parametrize("role", ["staff", "auditor"])
def test_roles_outside_the_manager_roles_cannot_even_build_the_tool(role):
    with pytest.raises(PermissionDenied):
        tool_for(role=role)


def run_script(tool, calls, *, store="store-001"):
    ctx = context()
    sink = InMemoryAuditSink()
    gateway = StaticToolPolicyGateway(audit_sink=sink)
    model = ScriptedChatModel(
        responses=[*calls, final_message("끝")],
        calls=[],
    )
    graph = create_agent(
        model=model,
        tools=[tool],
        middleware=[ManagerServiceToolMiddleware(ctx=ctx, gateway=gateway)],
        context_schema=StoreOsContext,
    )
    result = graph.invoke(
        {"messages": [{"role": "user", "content": "매장 현황 알려줘"}]},
        context=StoreOsContext(StoreId(store)),
    )
    return result, gateway


def payload_of(result):
    return json.loads(
        next(m for m in result["messages"] if getattr(m, "name", None) == NAME).content
    )


def test_scripted_agent_gets_the_computed_answer_through_the_policy():
    tool, reader = tool_for()
    result, gateway = run_script(
        tool,
        [
            tool_call_message(
                NAME,
                {"kind": "store_margin", "store_ids": ["s-chilgok"], "business_date": "2026-08-24"},
                "call-one",
            )
        ],
    )
    payload = payload_of(result)
    assert payload["answer_kind"] == "answer" and "28.2%" in payload["text"]
    assert payload["evidence"]["method"] and payload["evidence"]["table"]["rows"]
    assert dict(reader.calls)["margin_rates"] == _SCOPE.store_ids
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]


def test_store_list_returns_ids_so_later_calls_can_name_a_store():
    tool, _ = tool_for()
    result, _ = run_script(tool, [tool_call_message(NAME, {"kind": "store_list"}, "call-one")])
    payload = payload_of(result)
    assert {s["store_id"] for s in payload["stores"]} == set(_SCOPE.store_ids)
    assert payload["stores"][0]["store_name"]


@pytest.mark.parametrize(
    "arguments",
    [
        {"kind": "store_list"},
        {"kind": "store_margin", "store_ids": ["s-chilgok"], "business_date": "2026-08-24"},
        {"kind": "margin_ranking", "business_date": "2026-08-24"},
        {"kind": "margin_cause", "store_ids": ["s-chilgok"], "business_date": "2026-08-24"},
        {"kind": "open_cases"},
    ],
)
def test_every_payload_passes_the_model_transfer_identity_checks(arguments):
    """일반 `name` 키는 모델 전송 경계가 사람 이름 필드로 보고 호출 전체를 막는다(실측)."""
    tool, _ = tool_for()
    result, _ = run_script(tool, [tool_call_message(NAME, arguments, "call-one")])
    payload = payload_of(result)
    assert not contains_person_name_field(payload)
    assert not contains_sensitive_identity_data(payload)


def test_a_foreign_store_argument_is_refused_and_leaks_nothing():
    tool, reader = tool_for()
    result, _ = run_script(
        tool,
        [
            tool_call_message(
                NAME,
                {
                    "kind": "store_margin",
                    "store_ids": ["s-secret-competitor"],
                    "business_date": "2026-08-24",
                },
                "call-one",
            )
        ],
    )
    payload = payload_of(result)
    assert payload["answer_kind"] == "refusal" and payload["refusal_reason"] == "foreign_store"
    assert payload["evidence"] is None and payload.get("stores") in (None, [])
    assert "s-secret-competitor" not in json.dumps(payload, ensure_ascii=False)
    assert [name for name, _ in reader.calls if name != "list_stores"] == []


@pytest.mark.parametrize(
    "arguments",
    [
        {"kind": "run_sql"},
        {"kind": "store_list", "tenant_id": TENANT},
        {"kind": "open_cases", "store_ids": "s-chilgok"},
    ],
)
def test_an_unlisted_kind_or_extra_argument_never_reaches_the_reader(arguments):
    """스키마 밖 인자는 정책 검증이나 도구 인자 검증에서 막히고 읽기 포트는 호출되지 않는다."""
    tool, reader = tool_for()
    try:
        result, _ = run_script(tool, [tool_call_message(NAME, arguments, "call-one")])
    except PermissionDenied:
        pass
    else:
        message = next(m for m in result["messages"] if getattr(m, "name", None) == NAME)
        assert message.status == "error"
    assert reader.calls == []


def test_a_runtime_for_another_store_is_refused_before_any_read():
    tool, reader = tool_for()
    with pytest.raises(PermissionDenied):
        run_script(
            tool, [tool_call_message(NAME, {"kind": "store_list"}, "call-one")], store="store-002"
        )
    assert reader.calls == []


def test_a_malformed_business_date_is_an_invalid_value_not_a_guess():
    tool, reader = tool_for()
    runtime = SimpleNamespace(
        tool_call_id="c1", context=StoreOsContext(StoreId("store-001")), state={}
    )
    for bad in ("2026-8-24", "내일", "2026-02-30", "20260824"):
        with pytest.raises(InvalidValue):
            tool.func(  # type: ignore[attr-defined]
                kind="store_margin", store_ids=["s-chilgok"], business_date=bad, runtime=runtime
            )
    assert reader.calls == []


def test_scope_supplier_error_surfaces_instead_of_returning_an_empty_answer():
    def revoked() -> QueryScope:
        raise PermissionDenied("active tenant membership is required")

    tool = build_manager_store_query_tool(
        ManagerStoreQuery(FakeReader(), revoked), context=context(), access=access()
    )
    runtime = SimpleNamespace(
        tool_call_id="c1", context=StoreOsContext(StoreId("store-001")), state={}
    )
    with pytest.raises(PermissionDenied):
        tool.func(kind="store_list", runtime=runtime)  # type: ignore[attr-defined]
