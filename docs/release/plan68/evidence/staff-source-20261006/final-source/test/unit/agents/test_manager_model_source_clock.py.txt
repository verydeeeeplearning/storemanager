"""Q03 source-clock validation; canonical time never waives freshness."""

from datetime import timedelta

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence

from test.unit.agents.test_manager_intelligence import (
    Gateway,
    classification,
    context,
    model_input,
)


@pytest.mark.parametrize("clock_case", ["expired", "future_basis"])
def test_source_owner_clock_checks_expiry_and_future_basis_before_a_model_call(clock_case):
    value = model_input()
    checked_at = (
        value.expires_at + timedelta(seconds=1)
        if clock_case == "expired"
        else value.basis[0].observed_at - timedelta(seconds=1)
    )
    provider = Gateway([classification()])
    checked = []

    def source_validator(candidate, stage):
        assert candidate == value and stage == "interpret"
        checked.append(checked_at)
        return checked_at

    interpreter = GatewayManagerIntelligence(
        context(value), provider, source_validator=source_validator
    )
    with pytest.raises(InvalidValue, match="fresh review"):
        interpreter.interpret(value)
    assert checked == [checked_at]
    assert provider.calls == []


@pytest.mark.parametrize("clock_case", ["string", "naive"])
def test_invalid_source_owner_clock_is_rejected_before_a_model_call(clock_case):
    value = model_input()
    checked_at = (
        "not a canonical time" if clock_case == "string" else value.now.replace(tzinfo=None)
    )
    provider = Gateway([classification()])
    interpreter = GatewayManagerIntelligence(
        context(value), provider, source_validator=lambda candidate, stage: checked_at
    )
    with pytest.raises(InvalidValue):
        interpreter.interpret(value)
    assert provider.calls == []
