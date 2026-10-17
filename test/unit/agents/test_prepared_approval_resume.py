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


class _TraceRecorder:
    """발화한 이벤트 이름과 key, 종료 사유, 커버리지 판정 인자를 순서대로 남긴다."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str, str | None]] = []
        self.coverage: list[str] = []

    def record_guarded(self, _ctx, event_name, logical_key, **kwargs):
        self.events.append((event_name, logical_key, kwargs.get("termination_reason")))

    def record_many_guarded(self, *_args, **_kwargs):
        return None

    def check_terminal_coverage(self, _ctx, *, terminal_status):
        self.coverage.append(terminal_status)

    @property
    def names(self) -> list[str]:
        return [name for name, _key, _reason in self.events]


def _driver(bridge, tracer=None, stage=None):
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
    stage = stage or Mock(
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
        tracer=tracer,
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


def test_a_staged_preparation_gets_a_root_and_an_approval_gate_but_no_terminal_event():
    tracer = _TraceRecorder()
    bridge = Mock()
    bridge.prepare.return_value = None
    driver, _stage, _forbidden = _driver(bridge, tracer)

    outcome = driver(_claim("created"), _SCOPE)

    assert not outcome.done
    assert tracer.names == ["agent.run", "agent.step", "approval.gate"]
    assert tracer.coverage == [], "승인 대기는 종결이 아니므로 커버리지를 판정하지 않는다"
    assert {key for _n, key, _r in tracer.events[:2]} == {
        f"agent:run:{_RUN}:start",
        f"agent:run:{_RUN}:drive",
    }


def test_an_approved_resume_closes_the_trace_with_the_no_action_path():
    tracer = _TraceRecorder()
    bridge = Mock()
    bridge.prepare.return_value = SimpleNamespace(
        decision="yes", approval_request_id="canonical", outbox_id="job"
    )
    driver, _stage, _forbidden = _driver(bridge, tracer)

    outcome = driver(_claim(), _SCOPE)

    assert outcome.done and outcome.termination_reason == "completed"
    assert tracer.names == ["agent.run", "agent.step", "trace.persist"]
    assert tracer.events[-1][2] == "completed"
    assert tracer.coverage == ["completed"]


def test_a_policy_denied_preparation_closes_the_trace_with_a_block():
    tracer = _TraceRecorder()
    bridge = Mock()
    bridge.prepare.return_value = None
    denied = Mock(
        return_value=DriveOutcome(
            done=True, event_name="agent.prepared_denied", termination_reason="policy_denied"
        )
    )
    driver, _stage, _forbidden = _driver(bridge, tracer, stage=denied)

    outcome = driver(_claim("created"), _SCOPE)

    assert outcome.done and outcome.termination_reason == "policy_denied"
    assert tracer.names == ["agent.run", "agent.step", "guardrail.block", "trace.persist"]
    # 모델이 없는 거절은 sync_failure 경로(root, block, persist)로 판정한다.
    assert tracer.coverage == ["failed"]


def test_a_failed_acknowledgement_leaves_no_terminal_trace_event():
    tracer = _TraceRecorder()
    bridge = Mock()
    bridge.prepare.return_value = SimpleNamespace(decision="yes", approval_request_id="c")
    bridge.acknowledge.side_effect = InvalidValue("canonical acknowledgement failed")
    driver, _stage, _forbidden = _driver(bridge, tracer)

    with pytest.raises(InvalidValue):
        driver(_claim(), _SCOPE)

    assert "trace.persist" not in tracer.names and tracer.coverage == []
