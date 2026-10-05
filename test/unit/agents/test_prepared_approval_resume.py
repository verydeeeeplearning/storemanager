"""Prepared F03 resumes its canonical decision without restaging or invoking a model.

This is DB-free seam evidence while the repository's full run remains frozen.
Actual queue and nonce atomicity will still need synthetic Postgres acceptance.
"""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.composition import build_agent_tick_driver
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.runtime.tick import DriveOutcome

from test.builders import make_run_context

_RUN = "22222222-2222-4222-8222-222222222222"
_SCOPE = SimpleNamespace(tenant_id="11111111-1111-4111-8111-111111111111")


def _driver(bridge):
    ctx = make_run_context(
        capability="peo01",
        run_id=_RUN,
        authority_context={
            "authority_kind": "product_preparation",
            "preparation_kind": "f03_schedule_approval",
            "preparation_id": "44444444-4444-4444-8444-444444444444",
            "aggregate_payload_hash": "a" * 64,
        },
    )
    stage = Mock(
        return_value=DriveOutcome(
            done=False,
            event_name="agent.prepared_staged",
            payload_ref="approval:canonical",
            termination_reason="waiting_approval",
        )
    )
    forbidden = Mock(side_effect=AssertionError("prepared F03 must not invoke a model or graph"))
    driver = build_agent_tick_driver(
        resolve_context=lambda *_a, **_kw: ctx,
        approvals=forbidden,
        gateway=forbidden,
        instruction_for=forbidden,
        prepared_decision_for=stage,
        checkpointer_for=forbidden,
        kernel_tools_for=forbidden,
        approval_resume=bridge,
    )
    return driver, stage, forbidden


def _claim(status="resuming"):
    return ClaimedRun(_RUN, 4, status, "prepared-resume-worker")


def test_approved_canonical_preparation_acknowledges_once_and_finishes_without_restaging():
    bridge = Mock()
    binding = SimpleNamespace(decision="yes", approval_request_id="canonical", outbox_id="job")
    bridge.prepare.return_value = binding
    driver, stage, forbidden = _driver(bridge)
    claim = _claim()
    outcome = driver(claim, _SCOPE)
    assert outcome.done is True and outcome.termination_reason == "completed"
    bridge.prepare.assert_called_once_with(claim, _SCOPE)
    bridge.acknowledge.assert_called_once_with(claim, _SCOPE, binding)
    stage.assert_not_called()
    forbidden.assert_not_called()


def test_new_preparation_without_decision_still_stages_one_waiting_request():
    bridge = Mock()
    bridge.prepare.return_value = None
    driver, stage, forbidden = _driver(bridge)
    outcome = driver(_claim("created"), _SCOPE)
    assert outcome.termination_reason == "waiting_approval" and not outcome.done
    stage.assert_called_once()
    bridge.acknowledge.assert_not_called()
    forbidden.assert_not_called()


def test_resuming_preparation_cannot_silently_park_again_without_a_canonical_decision():
    bridge = Mock()
    bridge.prepare.return_value = None
    driver, stage, forbidden = _driver(bridge)
    with pytest.raises(InvalidValue, match="decision"):
        driver(_claim(), _SCOPE)
    stage.assert_not_called()
    bridge.acknowledge.assert_not_called()
    forbidden.assert_not_called()


def test_prepared_resume_requires_the_existing_acknowledgement_boundary():
    driver, stage, forbidden = _driver(None)
    with pytest.raises(InvalidValue, match="acknowledgement"):
        driver(_claim(), _SCOPE)
    stage.assert_not_called()
    forbidden.assert_not_called()


def test_failed_acknowledgement_never_returns_a_completed_outcome_or_restages():
    bridge = Mock()
    bridge.prepare.return_value = SimpleNamespace(decision="yes")
    bridge.acknowledge.side_effect = InvalidValue("canonical acknowledgement failed")
    driver, stage, forbidden = _driver(bridge)
    with pytest.raises(InvalidValue, match="acknowledgement"):
        driver(_claim(), _SCOPE)
    stage.assert_not_called()
    forbidden.assert_not_called()
