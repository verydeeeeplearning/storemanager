"""Only a witnessed internal inventory result can wait from executing."""

from datetime import timedelta
from uuid import uuid4

import pytest
from src.domain.entities.manager_agent_followup import plan_manager_agent_next_check
from src.domain.errors import IllegalTransition
from src.domain.value_objects.manager import CaseLifecycle, EffectCapability

from test.unit.domain.test_manager_agent_followup import _NOW, _STORE, _TENANT, case


def wait(*, recorded=True, **changes):
    current = case(
        **{
            "lifecycle": CaseLifecycle.EXECUTING,
            "effect_capability": EffectCapability.INTERNAL_WRITE,
            "feature_id": "F07",
            "primary_capability_id": "mgr01",
            "source_type": "manager_derived_task",
            **changes,
        }
    )
    return current, plan_manager_agent_next_check(
        case=current,
        tenant_id=_TENANT,
        store_id=_STORE,
        due_at=_NOW + timedelta(hours=1),
        now=_NOW,
        run_ref="manager-run:inventory",
        evidence_ref="manager-agent-tool:wait",
        event_id=str(uuid4()),
        idempotency_key="wait",
        internal_inventory_result_recorded=recorded,
    )


@pytest.mark.parametrize("source", ["manager_derived_task", "manager_intent"])
def test_inventory_wait_has_one_transition_and_keeps_the_received_goal_open(source):
    before, result = wait(source_type=source)
    assert result.case.lifecycle is CaseLifecycle.MONITORING
    assert result.case.next_check_at == _NOW + timedelta(hours=1)
    assert result.case.version == before.version + 1
    assert result.case.resolved_at is None
    assert "manager-run:inventory" in result.case.run_refs
    assert result.event.event_type == "case.inventory_supply_awaited"


@pytest.mark.parametrize(
    "changes",
    [
        {"recorded": False},
        {"recorded": 1},
        {"feature_id": "F05"},
        {"effect_capability": EffectCapability.READ_ONLY},
        {"source_type": "other_source"},
    ],
)
def test_an_unwitnessed_or_other_domain_execution_cannot_become_inventory_wait(changes):
    with pytest.raises(IllegalTransition):
        wait(**changes)
