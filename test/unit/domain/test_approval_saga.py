from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects.approval_saga import (
    aggregate_payload_hash,
    aggregate_steps_payload,
    canonicalize_aggregate_steps,
)


def _step(index: int, **overrides):
    value = {
        "step_kind": "external_effect",
        "tool_name": f"notify_{index}",
        "tool_schema_hash": f"schema:{index}",
        "risk_tier": "R3",
        "target_ref": f"target:{index}",
        "payload_ref": f"payload:{index}",
        "idempotency_key": f"step:{index}",
    }
    value.update(overrides)
    return value


def test_aggregate_steps_are_ordered_hash_bound_and_default_to_prior_step():
    deadline = datetime.now(UTC) + timedelta(hours=1)
    steps = canonicalize_aggregate_steps(
        run_id="11111111-1111-1111-1111-111111111111",
        approval_risk_tier="R3",
        execute_before=deadline,
        steps=[_step(0), _step(1)],
    )

    payload = aggregate_steps_payload(steps)
    assert steps[1].precondition_step_ids == (steps[0].step_id,)
    assert payload[1]["precondition_step_ids"] == [steps[0].step_id]
    assert aggregate_payload_hash(steps) == aggregate_payload_hash(payload)


def test_aggregate_approval_rejects_risk_widening_and_future_step_dependency():
    deadline = datetime.now(UTC) + timedelta(hours=1)
    with pytest.raises(InvalidValue, match="risk tiers"):
        canonicalize_aggregate_steps(
            run_id="11111111-1111-1111-1111-111111111111",
            approval_risk_tier="R3",
            execute_before=deadline,
            steps=[_step(0, risk_tier="R4")],
        )
    with pytest.raises(InvalidValue, match="earlier steps"):
        canonicalize_aggregate_steps(
            run_id="11111111-1111-1111-1111-111111111111",
            approval_risk_tier="R3",
            execute_before=deadline,
            steps=[_step(0, precondition_step_ids=["22222222-2222-2222-2222-222222222222"])],
        )
