"""Operational execution status must survive the actual manager privacy boundaries."""

import json

import pytest
from langchain_core.messages import ToolMessage
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.interfaces.ports import ModelDecision, TokenBudget
from src.domain.services.safe_model_data import contains_sensitive_identity_data
from src.infrastructure.agents.middleware.manager_privacy import sanitize_manager_messages

from test.builders import make_model_request, make_policy
from test.security.test_model_gateway_privacy import _gateway, _privacy
from test.unit.api.test_store_workflow_api import OWNER, STORE, WORKFLOW, Repository

pytestmark = pytest.mark.security
_BUDGET = TokenBudget(max_input_tokens=20_000, max_output_tokens=1000, max_cost_krw=1000)


def _request(content):
    return make_model_request(
        data_class="confidential",
        raw_payload={"messages": [{"role": "tool", "tool_call_id": "read", "content": content}]},
        privacy_decision=_privacy(allowed_transfer=False, data_class="confidential"),
    )


@pytest.mark.parametrize("status", ["running", "busy", "stale", "stopped"])
def test_workflow_capabilities_survive_manager_sanitizer_and_residual_model_gate(status):
    health = {
        "status": status,
        "workflow_ids": [WORKFLOW],
        "last_error": None,
        "last_poll_at": "2026-10-25T00:45:00+00:00",
        "last_success_at": None,
    }
    service = StoreWorkflowService(
        Repository(), scheduling_configured=True, worker_status=lambda identity, store: health
    )
    receipt = {
        "outcome": "read",
        "workflow": service.get(OWNER, STORE, WORKFLOW),
        "items": [],
        "capabilities": service.capabilities(OWNER, STORE),
        "trials": [],
    }
    raw = json.dumps(receipt, ensure_ascii=False)
    [sanitized] = sanitize_manager_messages(
        [ToolMessage(content=raw, name="manager_workflow", tool_call_id="read")]
    )
    assert sanitized.content == raw
    assert json.loads(sanitized.content)["capabilities"]["execution_worker"] == health
    assert not contains_sensitive_identity_data(sanitized.content)
    gateway, seen = _gateway()
    result = gateway.complete(_request(sanitized.content), make_policy(), _BUDGET)
    assert result.decision is ModelDecision.REDACT_AND_EXECUTE
    assert len(seen) == 1


@pytest.mark.parametrize(
    "identity",
    [
        {"worker": {"name": "Jane Doe"}},
        {"worker_id": 42},
        {"execution_worker": {"worker": {"id": 42}}},
    ],
)
def test_real_worker_identity_is_still_rejected_before_provider(identity):
    raw = json.dumps(identity)
    assert contains_sensitive_identity_data(raw)
    [sanitized] = sanitize_manager_messages(
        [ToolMessage(content=raw, name="manager_workflow", tool_call_id="read")]
    )
    assert sanitized.content != raw
    gateway, seen = _gateway()
    result = gateway.complete(_request(raw), make_policy(), _BUDGET)
    assert result.decision is ModelDecision.BLOCK
    assert seen == []
