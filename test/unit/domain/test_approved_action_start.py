"""Bounded domain prerequisite only; no PG, contact producer or dispatch proof."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from src.domain.errors import InvalidValue
from src.domain.value_objects import approval_saga as saga

GOLDEN = json.loads(
    (Path(__file__).parents[2] / "fixtures/approved-action-start-v1.json").read_text(
        encoding="utf-8"
    )
)

deadline = datetime(2026, 10, 7, 12, tzinfo=UTC)
start = deadline - timedelta(hours=2)
raw = dict(
    step_kind="notify",
    tool_name="schedule_staff_notify",
    tool_schema_hash="schema:synthetic",
    risk_tier="R3",
    target_ref="staff:synthetic",
    payload_ref="immutable:synthetic",
    idempotency_key="synthetic:followup",
)


def freeze(extra=None):
    return saga.canonicalize_aggregate_steps(
        run_id="00000000-0000-4000-8000-000000000001",
        approval_risk_tier="R3",
        execute_before=deadline,
        steps=[raw | (extra or {})],
    )


def test_approved_start_is_frozen_in_the_exact_step_envelope():
    steps = freeze({"not_before": start})
    payload = saga.aggregate_steps_payload(steps)
    assert payload[0]["not_before"] == "2026-10-07T10:00:00+00:00"
    assert steps[0].not_before == payload[0]["not_before"]
    assert saga.aggregate_payload_hash(steps) == saga.aggregate_payload_hash(payload)


def test_different_reviewed_start_requires_a_different_approval():
    one = freeze({"not_before": start})
    two = freeze({"not_before": start + timedelta(minutes=1)})
    assert saga.aggregate_payload_hash(one) != saga.aggregate_payload_hash(two)


def test_equivalent_instants_have_the_same_reviewed_start():
    utc = freeze({"not_before": "2026-10-07T10:00:00+00:00"})
    kst = freeze({"not_before": "2026-10-07T19:00:00+09:00"})
    assert saga.aggregate_steps_payload(utc) == saga.aggregate_steps_payload(kst)
    assert saga.aggregate_payload_hash(utc) == saga.aggregate_payload_hash(kst)


@pytest.mark.parametrize("extra", [{}, {"not_before": None}])
def test_old_frozen_payload_and_hash_are_byte_compatible(extra):
    new = freeze(extra)
    assert saga.aggregate_steps_payload(new) == GOLDEN["payload"]
    assert saga.aggregate_payload_hash(new) == GOLDEN["hash"]


@pytest.mark.parametrize(
    "invalid",
    [
        deadline,
        deadline + timedelta(seconds=1),
        deadline.isoformat(),
        "2026-10-07T10:00:00",
        "tomorrow",
        True,
        0,
    ],
)
def test_invalid_or_empty_execution_window_is_rejected(invalid):
    with pytest.raises(InvalidValue):
        freeze({"not_before": invalid})


def test_start_must_fit_the_child_deadline_as_well_as_the_bundle():
    with pytest.raises(InvalidValue):
        freeze({"not_before": start, "execute_before": start})
