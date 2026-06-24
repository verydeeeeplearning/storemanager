"""Autonomy guardrails by action."""

from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.release_gates import autonomy_guardrail


def test_autonomy_guardrails_by_action():
    assert autonomy_guardrail(risk_tier=ActionRiskTier.R1)["decision"] == "allow"
    assert autonomy_guardrail(
        risk_tier=ActionRiskTier.R1,
        amount_krw=101,
        amount_cap_krw=100,
    ) == {"decision": "block", "reason": "amount_cap"}
    assert autonomy_guardrail(risk_tier=ActionRiskTier.R1, hour=23) == {
        "decision": "block",
        "reason": "night_send",
    }
    assert autonomy_guardrail(risk_tier=ActionRiskTier.R3) == {
        "decision": "await_approval",
        "reason": "high_risk",
    }
    assert autonomy_guardrail(risk_tier=ActionRiskTier.R1, kill_switch=True) == {
        "decision": "block",
        "reason": "kill_switch",
    }
