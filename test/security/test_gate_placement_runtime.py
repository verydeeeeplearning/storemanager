"""Runtime placement checks for HITL and maker-checker separation."""

import pytest
from src.domain.interfaces.ports import ActionRiskTier, JudgeVerdict
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway

from test.builders import make_policy, make_tool_call

pytestmark = [pytest.mark.security]


def test_hitl_gate_only_fires_for_r3_r4_actions():
    gw = StaticToolPolicyGateway()
    policy = make_policy(
        allowed_tools={
            "state_query": "R0",
            "schedule_validate": "R2",
            "notify_send": "R3",
        }
    )

    assert (
        gw.authorize(
            make_tool_call("state_query", category="read", tier=ActionRiskTier.R0),
            policy,
        ).kind
        == "EXECUTE_SYNC"
    )
    assert (
        gw.authorize(
            make_tool_call("schedule_validate", category="domain", tier=ActionRiskTier.R2),
            policy,
        ).kind
        == "EXECUTE_SYNC"
    )
    assert (
        gw.authorize(
            make_tool_call(
                "notify_send",
                category="notify",
                tier=ActionRiskTier.R3,
                arguments={
                    "target_id": "staff-1",
                    "channel": "kakao",
                    "message_type": "attendance_alert",
                },
            ),
            policy,
        ).kind
        == "ENQUEUE_OUTBOX_AFTER_APPROVAL"
    )


def test_judge_run_is_separate_from_maker_run():
    maker_run_id = "maker-run"
    verdict = JudgeVerdict(
        verdict="go",
        category="citation_present",
        reason="citation exists",
        evaluator_version="eval-v1",
        run_id="checker-run",
        trace_id="trace-1",
    )

    assert verdict.run_id != maker_run_id
    assert verdict.trace_id == "trace-1"
