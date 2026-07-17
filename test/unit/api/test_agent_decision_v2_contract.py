import pytest
from src.domain.errors import InvalidValue
from src.domain.services.agent_decision import parse_agent_decision


def _decision(**overrides):
    value = {
        "action": "NO_ACTION",
        "tool_name": None,
        "arguments": {},
        "evidence_refs": ["fact:1"],
        "reason": "No action is warranted by the cited fact.",
        "uncertainty": "low",
    }
    value.update(overrides)
    return value


def test_agent_decision_v2_requires_typed_uncertainty_and_exact_fields():
    decision = parse_agent_decision(_decision())

    assert decision.uncertainty == "low"
    with pytest.raises(InvalidValue, match="agent-decision.v2"):
        parse_agent_decision(
            {key: value for key, value in _decision().items() if key != "uncertainty"}
        )
    with pytest.raises(InvalidValue, match="uncertainty"):
        parse_agent_decision(_decision(uncertainty="maybe"))
    with pytest.raises(InvalidValue, match="agent-decision.v2"):
        parse_agent_decision(_decision(risk_tier="R0"))


def test_legacy_v1_is_admitted_only_for_explicit_replay_migration():
    legacy = {key: value for key, value in _decision().items() if key != "uncertainty"}

    with pytest.raises(InvalidValue):
        parse_agent_decision(legacy)
    assert parse_agent_decision(legacy, allow_legacy_v1=True).uncertainty == "unknown"
