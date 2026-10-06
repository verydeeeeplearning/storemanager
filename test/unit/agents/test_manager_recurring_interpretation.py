"""Real ToolStrategy must preserve finite reviewed recurrence, with no new authority."""

from datetime import timedelta

import pytest
from src.domain.agents.errors import GuardrailError
from src.domain.errors import InvalidValue
from src.infrastructure.agents.manager_intelligence import GatewayManagerIntelligence

from test.unit.agents.test_manager_intelligence import Gateway, classification, context, model_input

pytestmark = pytest.mark.security


def reviewed_schedule(value):
    return dict(
        starts_at=value.now.isoformat(),
        ends_at=(value.now + timedelta(days=7)).isoformat(),
        recurrence_seconds=86400,
        restart_mode="latest_only",
    )


def test_real_tool_strategy_keeps_the_explicit_responsibility_schedule():
    value = model_input()
    declared = reviewed_schedule(value)
    provider = Gateway(
        [classification(kind="responsibility", workload="staffing", schedule=declared)]
    )
    [item] = GatewayManagerIntelligence(context(value), provider).interpret(value)
    assert item.kind.value == "responsibility"
    assert item.schedule.starts_at == value.now
    assert item.schedule.ends_at == value.now + timedelta(days=7)
    assert item.schedule.recurrence_seconds == 86400
    assert item.schedule.restart_mode.value == "latest_only"
    assert len(provider.calls) == 1
    assert not hasattr(item, "acceptance_ref") and not hasattr(item, "wakeup_ref")


def test_a_multi_item_interpretation_keeps_one_off_and_recurring_intents_separate():
    value = model_input()
    output = classification()
    output["items"].append(
        classification(kind="responsibility", workload="grants", schedule=reviewed_schedule(value))[
            "items"
        ][0]
    )
    provider = Gateway([output])
    items = GatewayManagerIntelligence(context(value), provider).interpret(value)
    assert len(items) == 2
    assert items[0].kind.value == "task" and not hasattr(items[0], "schedule")
    assert items[1].kind.value == "responsibility"
    assert items[1].schedule.recurrence_seconds == 86400
    assert len(provider.calls) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"ends_at": None},
        {"ends_at": "2028-10-06T12:00:00Z"},
        {"starts_at": "2026-10-06T12:00:00"},
        {"recurrence_seconds": 299},
        {"restart_mode": "replay_all"},
    ],
)
def test_unbounded_or_unreviewed_recurring_terms_are_denied(change):
    value = model_input()
    terms = {**reviewed_schedule(value), **change}
    provider = Gateway([classification(kind="responsibility", workload="grants", schedule=terms)])
    with pytest.raises((InvalidValue, GuardrailError)):
        GatewayManagerIntelligence(context(value), provider).interpret(value)


def test_a_one_off_task_cannot_hide_a_recurring_authority_request():
    value = model_input()
    provider = Gateway([classification(kind="task", schedule=reviewed_schedule(value))])
    with pytest.raises((InvalidValue, GuardrailError)):
        GatewayManagerIntelligence(context(value), provider).interpret(value)
