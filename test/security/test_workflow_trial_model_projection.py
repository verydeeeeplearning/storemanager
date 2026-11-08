"""Replay the entire failed next-call input through the real gateway privacy checks."""

import json
from pathlib import Path

import pytest
from langchain_core.messages import ToolMessage
from src.domain.interfaces.ports import ModelDecision, TokenBudget
from src.infrastructure.agents.middleware.manager_privacy import sanitize_manager_messages
from src.infrastructure.model.gateway import _contains_unredactable_person_identity
from src.infrastructure.persistence.manager_workflow_commands import trial_model_receipt

from test.builders import make_model_request, make_policy
from test.security.test_model_gateway_privacy import _gateway, _privacy
from test.unit.agents.test_workflow_margin_grounding import fixture as executed_workflow

pytestmark = pytest.mark.security
_FIXTURE = Path(__file__).with_name("fixtures") / "workflow_trial_next_call.json"
_BUDGET = TokenBudget(max_input_tokens=100_000, max_output_tokens=1000, max_cost_krw=1000)


def _messages():
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))["input_messages"]


def _next_call(messages):
    gateway, seen = _gateway()
    request = make_model_request(
        data_class="confidential",
        raw_payload={"messages": messages},
        privacy_decision=_privacy(allowed_transfer=False, data_class="confidential"),
    )
    return gateway.complete(request, make_policy(), _BUDGET), seen


def test_actual_trial_next_call_first_diverges_only_in_the_combined_depth():
    messages = _messages()
    assert all(
        not _contains_unredactable_person_identity(m, trusted_candidate_tools=None)
        for m in messages
    )
    assert not _contains_unredactable_person_identity(
        {"messages": messages[:-1]}, trusted_candidate_tools=None
    )
    result, seen = _next_call(messages)
    assert result.decision is ModelDecision.BLOCK
    assert result.reason == "confidential message content contains unstructured PII"
    assert seen == []


@pytest.mark.parametrize("action", ["trial", "read", "status"])
def test_explicit_trial_projection_survives_the_actual_next_call_gate(action):
    messages = _messages()
    original = json.loads(messages[-1]["content"])
    trial = original["trial"]
    projected = trial_model_receipt(trial)
    assert trial["steps"][1]["output"]["source"]["source_evidence"]
    assert projected["simulation_only"] is True
    assert '"verified"' not in json.dumps(projected) and "answer_claims" not in projected
    assert projected["simulation_result"]["margin"]["total_direct_cost_margin_krw"] == 70000
    if action == "trial":
        output = {**original, "trial": projected}
    else:
        output = json.loads(messages[3]["content"])
        output.pop("trials", None)
        output["latest_trial"] = projected
    raw = json.dumps(output, ensure_ascii=False)
    [sanitized] = sanitize_manager_messages(
        [
            ToolMessage(
                content=raw, name="manager_workflow", tool_call_id=messages[-1]["tool_call_id"]
            )
        ]
    )
    assert sanitized.content == raw
    messages[-1]["content"] = sanitized.content
    result, seen = _next_call(messages)
    assert result.decision is ModelDecision.REDACT_AND_EXECUTE
    assert len(seen) == 1
    assert "definition" not in projected
    assert all(set(step) == {"node_id", "node_type", "ordinal"} for step in projected["steps"])
    assert json.loads(_messages()[-1]["content"]) == original


def test_live_execute_receipt_without_step_outputs_keeps_its_grounding_fields():
    messages = _messages()
    _, receipt = executed_workflow()
    receipt["result"].update(
        answer_text="Stored margin result",
        answer_claims=[
            {
                "claim_key": "direct_cost_margin_krw",
                "value": 70000,
                "evidence_ref": "margin-day:2026-10-24",
            }
        ],
    )
    messages[-1]["content"] = json.dumps(receipt)
    result, seen = _next_call(messages)
    assert result.decision is ModelDecision.REDACT_AND_EXECUTE
    assert len(seen) == 1
    transferred = json.loads(seen[0]["messages"][-1]["content"])
    assert transferred["result"]["answer_text"] == receipt["result"]["answer_text"]
    assert transferred["result"]["answer_claims"] == receipt["result"]["answer_claims"]
