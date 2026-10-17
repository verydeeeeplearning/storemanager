"""Actual framework injection, closed authority and exact receipt quantities."""

import json
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from src.application.use_cases.manager_inventory import ManagerInventory
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import PermissionDenied
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.manager_tool_policy import (
    MANAGER_SERVICE_TOOLS,
    ManagerServiceToolMiddleware,
)
from src.infrastructure.agents.tools.manager_inventory import build_manager_inventory_tool
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message

NAME = "manager_apportion_received_stock"
ARGS = {"demand_id": str(uuid4()), "source_receipt_id": str(uuid4()), "quantity": "0.000000001"}


def invoke(*, args=None, store="store-001", current=None):
    calls = []
    ctx = make_run_context(capability="mgr01", store_id="store-001")
    repository = SimpleNamespace(
        apportion=lambda *values: calls.append(values) or {"outcome": "apportioned"}
    )
    service = ManagerInventory(repository, assert_current=current or (lambda _: None))
    tool = build_manager_inventory_tool(service, context=ctx)
    model = ScriptedChatModel(
        responses=[
            tool_call_message(NAME, args or ARGS, call_id="receipt-call"),
            final_message("끝"),
        ],
        calls=[],
    )
    graph = create_agent(model=model, tools=[tool], context_schema=StoreOsContext)
    result = graph.invoke(
        {"messages": [{"role": "user", "content": "기록된 여유 입고를 배정해"}]},
        context=StoreOsContext(store_id=StoreId(store)),
    )
    return calls, result, tool


def test_framework_injects_call_identity_and_preserves_nine_decimal_places():
    calls, result, tool = invoke()
    assert len(calls) == 1
    assert calls[0][1].quantity == Decimal("0.000000001")
    assert calls[0][2] == "receipt-call"
    assert json.loads(result["messages"][-2].content)["outcome"] == "apportioned"
    assert set(tool.tool_call_schema.model_json_schema()["properties"]) == set(ARGS)


@pytest.mark.parametrize(
    "key", ["tenant_id", "actor_id", "store_id", "run_id", "policy_refs", "unit"]
)
def test_model_cannot_supply_authority_or_override_receipt_unit(key):
    calls, result, _ = invoke(args={**ARGS, key: "forged"})
    assert calls == [] and result["messages"][-2].status == "error"


def test_wrong_store_and_stopped_run_cannot_write():
    with pytest.raises(PermissionDenied):
        invoke(store="another-store")

    def stopped(_):
        raise PermissionDenied("stopped")

    with pytest.raises(PermissionDenied, match="stopped"):
        invoke(current=stopped)


@pytest.mark.parametrize("quantity", ["0", "-1", "0.0000000001", "1000000000001", "NaN"])
def test_invalid_quantities_do_not_reach_the_repository(quantity):
    calls, _, _ = invoke(args={**ARGS, "quantity": quantity})
    assert calls == []


def test_native_tool_passes_the_existing_policy_and_audit_executor():
    assert NAME in MANAGER_SERVICE_TOOLS and NAME in MANAGER_AGENT_TOOL_NAMES
    ctx = make_run_context(
        capability="mgr01",
        store_id="store-001",
        auth_type="platform_service_account",
        actor_role="platform_service_account",
        caller_actor_id="owner",
        authority_context={
            "manager_stage": "agent",
            "acting_for_actor_id": "owner",
            "acting_for_role": "owner",
        },
        allowed_tools={NAME: TOOL_SPECS[NAME].action_risk_tier.value},
    )
    calls = []
    service = ManagerInventory(
        SimpleNamespace(
            apportion=lambda *values: calls.append(values) or {"outcome": "apportioned"}
        ),
        assert_current=lambda _: None,
    )
    graph = create_agent(
        model=ScriptedChatModel(
            responses=[tool_call_message(NAME, ARGS, call_id="policy-call"), final_message("끝")],
            calls=[],
        ),
        tools=[build_manager_inventory_tool(service, context=ctx)],
        context_schema=StoreOsContext,
        middleware=[
            ManagerServiceToolMiddleware(
                ctx=ctx, gateway=StaticToolPolicyGateway(audit_sink=InMemoryAuditSink())
            )
        ],
    )
    result = graph.invoke(
        {"messages": [{"role": "user", "content": "배정해"}]},
        context=StoreOsContext(store_id=StoreId("store-001")),
    )
    assert len(calls) == 1
    assert json.loads(result["messages"][-2].content)["outcome"] == "apportioned"


def test_every_canonical_business_tool_has_a_repetition_kind():
    from src.domain.entities.manager_agent_action_choice import (
        MANAGER_ACTION_KINDS,
        MANAGER_BUSINESS_TOOL_NAMES,
    )

    assert set(MANAGER_ACTION_KINDS) == MANAGER_BUSINESS_TOOL_NAMES
