"""Framework arguments preserve server authority and use the existing policy/trace wrapper."""

import json
from types import SimpleNamespace

from langchain_core.messages import ToolMessage
from src.infrastructure.agents.tools.manager_workflow import build_manager_workflow_tool

from test.unit.agents.test_manager_tool_policy import request, setup


def test_workflow_tool_has_no_model_supplied_store_actor_or_workflow_target():
    ctx, _, _, _ = setup("manager_workflow")
    tool = build_manager_workflow_tool(None, context=ctx, assert_runnable=lambda: None)
    schema = tool.tool_call_schema.model_json_schema()
    assert set(schema["properties"]) == {
        "action",
        "source_quote",
        "definition",
        "operations",
        "change_id",
        "synthetic_inputs",
        "business_date",
        "control_action",
    }
    # PLAN_72: every draft, active and control version is chosen by the server.
    assert not any("revision" in name or "version" in name for name in schema["properties"])
    assert "update" not in schema["properties"]["action"]["enum"]
    assert {"edit", "undo", "cancel"} <= set(schema["properties"]["action"]["enum"])


def test_workflow_tool_asks_the_model_to_relay_check_warnings_and_activation_notices():
    # PLAN_72 Phase 8: the receipt carries the notice; the description names where it is.
    ctx, _, _, _ = setup("manager_workflow")
    tool = build_manager_workflow_tool(None, context=ctx, assert_runnable=lambda: None)
    assert "warnings" in tool.description
    assert "notices" in tool.description
    assert "decision_not_available" in tool.description


def test_existing_policy_executes_workflow_tool_and_audits_it():
    ctx, _, sink, middleware = setup("manager_workflow")
    observed = []
    commands = SimpleNamespace(
        command=lambda *args, **kwargs: observed.append(kwargs) or {"outcome": "saved"}
    )
    tool = build_manager_workflow_tool(commands, context=ctx, assert_runnable=lambda: None)
    call = request("manager_workflow", {"action": "read"})
    result = middleware.wrap_tool_call(
        call,
        lambda value: ToolMessage(
            content=tool.invoke(
                {
                    "action": "read",
                    "runtime": value.runtime,
                }
            ),
            tool_call_id=value.runtime.tool_call_id,
        ),
    )
    assert json.loads(result.content) == {"outcome": "saved"}
    assert observed[0]["tool_call_id"] == "runtime-call-one"
    assert sink.entries
