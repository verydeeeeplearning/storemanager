"""모든 R0~R4 tool call은 ToolCallEnvelope로 ToolPolicyGateway를 통과해야 한다.

PLAN: PLAN_27 Task 2 · SPEC §5. in-memory(DB 불요).
"""
import pytest
from src.domain.interfaces.ports import ActionRiskTier, ToolDecision, ToolResult
from src.infrastructure.kernel.policy_hook import (
    StaticToolPolicyGateway,
    ToolPolicyViolation,
)

from test.builders import make_policy, make_tool_call

pytestmark = [pytest.mark.security]

# tool → (category, risk tier)
_TOOLS = {
    "okf_search": ("context", ActionRiskTier.R1),
    "okf_view": ("context", ActionRiskTier.R1),
    "state_query": ("read", ActionRiskTier.R0),
    "session_search": ("read", ActionRiskTier.R1),
    "grant_api_fetch": ("driver", ActionRiskTier.R1),
    "schedule_draft_generate": ("propose", ActionRiskTier.R2),
    "notify_attendance": ("notify", ActionRiskTier.R2),
    "notify_send": ("notify", ActionRiskTier.R3),
}
_ARGS = {
    "okf_search": {"query": "grant"},
    "notify_attendance": {"session_id": "session-1"},
    "notify_send": {"target_id": "staff-1", "channel": "app", "message_type": "notice"},
    "notify_send_staff": {
        "target_id": "staff-1",
        "channel": "app",
        "message_type": "notice",
    },
}


@pytest.mark.parametrize("tool_name", list(_TOOLS))
def test_every_tool_call_passes_policy_gateway(tool_name):
    category, tier = _TOOLS[tool_name]
    gw = StaticToolPolicyGateway()
    policy = make_policy(allowed_tools={t: _TOOLS[t][1].value for t in _TOOLS})
    call = make_tool_call(
        tool_name, category=category, tier=tier, arguments=_ARGS.get(tool_name, {})
    )
    decision = gw.authorize(call, policy)
    assert decision.kind != "DENY"
    assert decision.audit_ref and decision.rate_limit_key  # 증거 노출


@pytest.mark.parametrize("tool_name", list(_TOOLS))
def test_bypass_unregistered_tool_is_denied(tool_name):
    category, tier = _TOOLS[tool_name]
    gw = StaticToolPolicyGateway()
    policy = make_policy(allowed_tools={})  # allowlist 비어있음 = 우회
    call = make_tool_call(tool_name, category=category, tier=tier)
    assert gw.authorize(call, policy).kind == "DENY"


def test_missing_schema_is_denied():
    gw = StaticToolPolicyGateway()
    policy = make_policy(allowed_tools={"state_query": "R0"})
    call = make_tool_call("state_query", category="read", tier=ActionRiskTier.R0,
                          args_schema_ref="")
    assert gw.authorize(call, policy).kind == "DENY"


@pytest.mark.readiness
def test_notify_r3_requires_approval_outbox():
    gw = StaticToolPolicyGateway()
    policy = make_policy(allowed_tools={"notify_send": "R3"})
    call = make_tool_call(
        "notify_send",
        category="notify",
        tier=ActionRiskTier.R3,
        arguments=_ARGS["notify_send"],
    )
    decision = gw.authorize(call, policy)
    assert decision.kind == "ENQUEUE_OUTBOX_AFTER_APPROVAL"
    assert decision.required_approval_role == "tenant"


def test_in_app_attendance_notification_is_server_owned_r2_sync():
    gw = StaticToolPolicyGateway()
    policy = make_policy(allowed_tools={"notify_attendance": "R2"})
    call = make_tool_call(
        "notify_attendance",
        category="notify",
        tier=ActionRiskTier.R2,
        arguments=_ARGS["notify_attendance"],
    )
    assert gw.authorize(call, policy).kind == "EXECUTE_SYNC"

    downgraded = make_tool_call(
        "notify_attendance",
        category="notify",
        tier=ActionRiskTier.R1,
        arguments=_ARGS["notify_attendance"],
    )
    assert gw.authorize(downgraded, policy).kind == "DENY"


@pytest.mark.parametrize("tool_name", ["schedule_confirm", "notify_send_staff"])
def test_store_scoped_execution_requires_store_manager_approval(tool_name: str):
    gw = StaticToolPolicyGateway()
    category = "commit" if tool_name == "schedule_confirm" else "notify"
    policy = make_policy(allowed_tools={tool_name: "R3"})
    call = make_tool_call(
        tool_name,
        category=category,
        tier=ActionRiskTier.R3,
        arguments=_ARGS.get(tool_name, {}),
    )
    decision = gw.authorize(call, policy)
    assert decision.kind == "ENQUEUE_OUTBOX_AFTER_APPROVAL"
    assert decision.required_approval_role == "store_mgr"


def test_gateway_records_result_for_read_tool():
    gw = StaticToolPolicyGateway()
    policy = make_policy(allowed_tools={"state_query": "R0"})
    call = make_tool_call("state_query", category="read", tier=ActionRiskTier.R0)
    decision = gw.authorize(call, policy)
    gw.record_result(
        call, decision, ToolResult(tool_call_id=call.tool_call_id, success=True)
    )
    assert any(a["event"] == "record_result" for a in gw.audit)


def test_registry_tier_mismatch_is_denied():
    gw = StaticToolPolicyGateway()
    policy = make_policy(allowed_tools={"propose_manual": "R2"})
    downgraded = make_tool_call(
        "propose_manual", category="propose", tier=ActionRiskTier.R1
    )
    assert gw.authorize(downgraded, policy).kind == "DENY"


def test_high_risk_tool_cannot_self_downgrade_to_read():
    gw = StaticToolPolicyGateway()
    policy = make_policy(allowed_tools={"propose_manual": "R2"})
    downgraded = make_tool_call(
        "propose_manual", category="read", tier=ActionRiskTier.R2
    )
    decision = gw.authorize(downgraded, policy)
    assert decision.kind == "DENY"
    assert "category mismatch" in decision.reason


def test_invalid_policy_registry_tier_is_denied():
    gw = StaticToolPolicyGateway()
    policy = make_policy(allowed_tools={"state_query": "v1"})
    call = make_tool_call("state_query", category="read", tier=ActionRiskTier.R0)
    assert gw.authorize(call, policy).kind == "DENY"


def test_allowed_unknown_tool_cannot_self_classify_as_domain_sync():
    gw = StaticToolPolicyGateway()
    policy = make_policy(allowed_tools={"custom_tool": "R2"})
    call = make_tool_call("custom_tool", category="domain", tier=ActionRiskTier.R2)
    decision = gw.authorize(call, policy)
    assert decision.kind == "DENY"
    assert "no registered category" in decision.reason


def test_record_result_without_authorize_is_rejected():
    gw = StaticToolPolicyGateway()
    call = make_tool_call("state_query", category="read", tier=ActionRiskTier.R0)
    with pytest.raises(ToolPolicyViolation):
        gw.record_result(
            call,
            ToolDecision(kind="EXECUTE_SYNC", reason="forged"),
            ToolResult(tool_call_id=call.tool_call_id, success=True),
        )


def test_async_receipt_preflight_binds_call_and_frozen_policy_before_effect():
    gw = StaticToolPolicyGateway(receipt_key=b"s" * 32)
    policy = make_policy(allowed_tools={"sandbox_execute": "R3"})
    call = make_tool_call(
        "sandbox_execute",
        category="commit",
        tier=ActionRiskTier.R3,
        arguments={
            "profile": "python-readonly",
            "argv": ["python", "-I", "job.py"],
            "input_refs": [],
        },
    )
    decision = gw.authorize(call, policy)

    gw.verify_authorization(call, decision, policy)
    with pytest.raises(ToolPolicyViolation):
        gw.verify_authorization(
            call,
            ToolDecision(**{**decision.__dict__, "audit_ref": f"{decision.audit_ref}0"}),
            policy,
        )
    with pytest.raises(ToolPolicyViolation):
        gw.verify_authorization(call, decision, make_policy(allowed_tools={}))
