"""Native pending reallocation uses injected identity and exact observed quantities."""

import json
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from src.application.use_cases.manager_inventory import ManagerInventory
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import PermissionDenied
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.tools import manager_inventory

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message

NAME = "manager_reallocate_pending_stock"
ARGS = {
    "source_allocation_id": str(uuid4()),
    "target_demand_id": str(uuid4()),
    "expected_pending_quantity": "0.000000000000000000001",
}


def invoke(*, args=None, store="store-001", current=None):
    factory = getattr(manager_inventory, "build_manager_reallocation_tool", None)
    assert callable(factory), "pending reallocation has no native tool"
    calls = []
    ctx = make_run_context(capability="mgr01", store_id="store-001")
    service = ManagerInventory(
        SimpleNamespace(
            reallocate=lambda *values: calls.append(values) or {"outcome": "reallocated"}
        ),
        assert_current=current or (lambda _: None),
    )
    tool = factory(service, context=ctx)
    graph = create_agent(
        model=ScriptedChatModel(
            responses=[
                tool_call_message(NAME, args or ARGS, call_id="pending-call"),
                final_message("끝"),
            ],
            calls=[],
        ),
        tools=[tool],
        context_schema=StoreOsContext,
    )
    result = graph.invoke(
        {"messages": [{"role": "user", "content": "늦은 주문 잔량을 뒤 기간 수요로 옮겨"}]},
        context=StoreOsContext(store_id=StoreId(store)),
    )
    return calls, result, tool


def test_reallocation_injects_authority_and_keeps_canonical_precision():
    calls, result, tool = invoke()
    assert calls[0][1].expected_pending_quantity == Decimal(ARGS["expected_pending_quantity"])
    assert calls[0][2] == "pending-call"
    assert json.loads(result["messages"][-2].content)["outcome"] == "reallocated"
    assert set(tool.tool_call_schema.model_json_schema()["properties"]) == set(ARGS) | {
        "transfer_quantity"
    }
    assert "재이동은 지원하지 않습니다" not in tool.description
    assert "최신 납기가 현재 수요 마감보다 다시 늦어지면 재이동" in tool.description
    assert "현재 할당 ID" in tool.description
    assert "현재 할당" in tool.args["expected_pending_quantity"]["description"]


def test_partial_move_keeps_the_observed_balance_separate_from_its_share():
    calls, _, _ = invoke(args={**ARGS, "expected_pending_quantity": "5", "transfer_quantity": "3"})
    assert calls[0][1].expected_pending_quantity == Decimal(5)
    assert calls[0][1].transfer_quantity == Decimal(3)


@pytest.mark.parametrize("quantity", ["0", "-1", "NaN", "Infinity", "6", "1e-22"])
def test_invalid_partial_share_never_reaches_repository(quantity):
    calls, _, _ = invoke(
        args={**ARGS, "expected_pending_quantity": "5", "transfer_quantity": quantity}
    )
    assert calls == []


@pytest.mark.parametrize(
    "key", ["tenant_id", "store_id", "actor_id", "run_id", "policy_refs", "unit", "source_ref"]
)
def test_model_cannot_forge_reallocation_authority(key):
    calls, result, _ = invoke(args={**ARGS, key: "forged"})
    assert calls == [] and result["messages"][-2].status == "error"


@pytest.mark.parametrize("quantity", ["0", "-1", "NaN", "Infinity", "1000001", "1e-22"])
def test_invalid_pending_quantity_never_reaches_repository(quantity):
    calls, _, _ = invoke(args={**ARGS, "expected_pending_quantity": quantity})
    assert calls == []


def test_wrong_store_or_stopped_run_cannot_reallocate():
    with pytest.raises(PermissionDenied):
        invoke(store="other-store")

    def stopped(_):
        raise PermissionDenied("stopped")

    with pytest.raises(PermissionDenied, match="stopped"):
        invoke(current=stopped)
