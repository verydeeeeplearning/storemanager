"""The model chooses mode/quote; source, target and call identity stay server-bound."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_interaction import MessageTaskInteractionResult, TaskInteraction
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.operating_instruction import QuoteNotInSource
from src.domain.errors import InvalidValue, ToolPolicyDenied
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.manager_tool_policy import (
    MANAGER_SERVICE_TOOLS,
    ManagerServiceToolMiddleware,
)
from src.infrastructure.agents.tools.manager_task_interaction import (
    build_manager_task_interaction_tool,
)
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message

NAME = "manager_change_task_interaction"
TENANT, STORE, CASE, OWNER = (str(uuid4()) for _ in range(4))
ARGS = {"mode": "autonomous", "source_quote": "이 업무는 알아서 진행해 주세요."}


def context():
    return make_run_context(
        capability="mgr01",
        store_id=STORE,
        auth_type="platform_service_account",
        actor_role="platform_service_account",
        caller_actor_id=OWNER,
        authority_context={
            "manager_stage": "agent",
            "acting_for_actor_id": OWNER,
            "acting_for_role": "owner",
        },
        allowed_tools={NAME: TOOL_SPECS[NAME].action_risk_tier.value},
    )


class Commands:
    def __init__(self, error=None):
        self.error, self.calls = error, []

    def context(self, ctx):
        return "selected Task"

    def change(self, ctx, **kwargs):
        self.calls.append((ctx, kwargs))
        if self.error:
            raise self.error
        now = datetime.now(UTC)
        saved = TaskInteraction(
            TENANT, STORE, CASE, OWNER, "autonomous", "task", 2, now, now + timedelta(hours=1)
        )
        current = TaskInteraction(
            TENANT, STORE, CASE, OWNER, "collaborative", "task", 3, now, now + timedelta(hours=1)
        )
        return MessageTaskInteractionResult(saved, current, True)


def test_model_and_policy_schemas_exclude_target_and_actor_fields():
    tool = build_manager_task_interaction_tool(Commands(), context=context())
    assert NAME in MANAGER_AGENT_TOOL_NAMES and NAME in MANAGER_SERVICE_TOOLS
    assert TOOL_SPECS[NAME].external_effect.value == "none"
    schema = tool.tool_call_schema.model_json_schema()
    assert set(schema["properties"]) == set(ARGS)
    assert tool.args_schema.model_config["extra"] == "forbid"
    assert set(TOOL_SPECS[NAME].arguments_schema["properties"]) == set(ARGS)


def run_script(commands, arguments):
    ctx = context()
    tool = build_manager_task_interaction_tool(commands, context=ctx)
    model = ScriptedChatModel(
        responses=[tool_call_message(NAME, arguments, "mode-call"), final_message("끝")], calls=[]
    )
    graph = create_agent(
        model=model,
        tools=[tool],
        context_schema=StoreOsContext,
        middleware=[
            ManagerServiceToolMiddleware(
                ctx=ctx, gateway=StaticToolPolicyGateway(audit_sink=InMemoryAuditSink())
            )
        ],
    )
    result = graph.invoke(
        {"messages": [{"role": "user", "content": ARGS["source_quote"]}]},
        context=StoreOsContext(StoreId(STORE)),
    )
    return json.loads(
        next(m.content for m in result["messages"] if getattr(m, "name", None) == NAME)
    )


@pytest.mark.parametrize(
    "error,reason",
    [
        (None, None),
        (QuoteNotInSource("no"), "unquoted_instruction"),
        (ManagerContractConflict("stale"), "task_changed"),
        (InvalidValue("no target"), "invalid_task_instruction"),
    ],
)
def test_scripted_framework_call_reports_recorded_and_current_or_explicit_refusal(error, reason):
    commands = Commands(error)
    payload = run_script(commands, ARGS)
    assert commands.calls[0][1] == {**ARGS, "tool_call_id": "mode-call"}
    if reason:
        assert payload == {"status": "refused", "reason": reason}
    else:
        assert payload["status"] == "already_recorded"
        assert payload["saved_mode"] == "autonomous" and payload["current_mode"] == "collaborative"


def test_a_model_cannot_supply_a_different_task_to_the_handler():
    commands = Commands()
    with pytest.raises(ToolPolicyDenied):
        run_script(commands, {**ARGS, "case_id": str(uuid4())})
    assert commands.calls == []
