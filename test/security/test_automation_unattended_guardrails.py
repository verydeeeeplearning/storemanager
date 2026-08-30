import pytest
from src.application.automations.run_rule_policy import unattended_guardrails_enforced
from src.domain.interfaces.ports import TriggerKind

pytestmark = [pytest.mark.security]


@pytest.mark.readiness
def test_unattended_cron_and_event_runs_require_all_guardrails():
    guardrails = {
        "amount_cap": True,
        "night_send_block": True,
        "rate_limit": True,
        "kill_switch": True,
    }

    assert unattended_guardrails_enforced(
        trigger_kind=TriggerKind.SCHEDULE,
        guardrails=guardrails,
    )
    assert unattended_guardrails_enforced(
        trigger_kind=TriggerKind.EVENT,
        guardrails=guardrails,
    )

    missing_kill_switch = {**guardrails, "kill_switch": False}
    assert not unattended_guardrails_enforced(
        trigger_kind=TriggerKind.SCHEDULE,
        guardrails=missing_kill_switch,
    )


def test_goal_trigger_is_not_unattended_guardrail_surface():
    assert unattended_guardrails_enforced(trigger_kind=TriggerKind.GOAL, guardrails={})
