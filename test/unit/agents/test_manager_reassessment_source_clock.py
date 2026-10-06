"""Source clock contract; no provider call after invalid freshness."""

from datetime import timedelta

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence

from test.unit.agents.test_manager_reassess_intelligence import (
    EVIDENCE,
    Registry,
    ScriptedGateway,
    context,
    final,
    reassess_input,
    tools_for,
)


@pytest.mark.parametrize("clock_case", ["expired", "future_basis", "string", "naive", "none"])
def test_reassessment_source_owner_clock_blocks_invalid_or_expired_input(clock_case):
    value = reassess_input()
    checked_at = {
        "expired": value.expires_at + timedelta(seconds=1),
        "future_basis": value.basis[0].observed_at - timedelta(seconds=1),
        "string": "not a canonical clock",
        "naive": value.now.replace(tzinfo=None),
        "none": None,
    }[clock_case]
    gateway = ScriptedGateway([("final", final())])
    checked = []

    def validate_source(candidate):
        assert candidate == value
        checked.append(checked_at)
        return checked_at

    model = GatewayManagerIntelligence(
        context(value), gateway, reassessment_validator=validate_source
    )
    with pytest.raises(InvalidValue):
        model.reassess(value, tools=(), middleware=None)
    assert checked == [checked_at]
    assert gateway.requests == []


def test_freshness_is_rechecked_before_the_provider_after_an_executed_tool():
    value = reassess_input()
    ctx = context(value)
    gateway = ScriptedGateway([("tool", EVIDENCE), ("final", final())])
    registry = Registry()
    tools, middleware = tools_for(registry)(ctx, object())
    checked = []

    def validate_source(candidate):
        assert candidate == value
        now = value.now if len(checked) < 2 else value.expires_at + timedelta(seconds=1)
        checked.append(now)
        return now

    model = GatewayManagerIntelligence(ctx, gateway, reassessment_validator=validate_source)
    with pytest.raises(InvalidValue):
        model.reassess(value, tools=tools, middleware=middleware)
    assert len(checked) == 3
    assert len(gateway.requests) == 1
    assert registry.executed == [EVIDENCE]
    assert [(call.tool_name, call.status) for call in middleware.calls] == [(EVIDENCE, "executed")]
