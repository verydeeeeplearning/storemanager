"""A committed Case stop is distinct from an unproved cancellation."""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from src.infrastructure.composition.parts import _record_terminal_events
from src.infrastructure.observability.runtime_trace import (
    ACTIVE_TRACE_BASELINE,
    ACTIVE_TRACE_BASELINE_REF,
    ActiveRuntimeTracer,
    trajectory_coverage,
)

from test.builders import make_run_context

QUESTION = "manager-agent-case-question:11111111-1111-4111-8111-111111111111"
HANDOVER = "manager-agent-handover:22222222-2222-4222-8222-222222222222"
MODEL_AND_TOOL = (*ACTIVE_TRACE_BASELINE["model_no_action"][:-1], "tool.call", "trace.persist")


def test_the_default_writer_registers_a_new_baseline_revision():
    trajectory = Mock()
    trajectory.baseline_ref_for_run.return_value = None
    tracer = ActiveRuntimeTracer(
        publisher=Mock(),
        trajectory_store=trajectory,
        run_store=Mock(),
        conn_factory=Mock(),
    )
    context = make_run_context()
    tracer.record(context, "agent.run", "run:start")
    trajectory.register_baseline.assert_called_once_with(
        tenant_id=context.identity.tenant_id,
        capability=context.capability,
        baseline_ref="trace-baseline:runtime-v4",
        revision=4,
        required_events_by_path=ACTIVE_TRACE_BASELINE,
    )


def test_verified_producer_terminal_keeps_its_receipt_on_the_persisted_span():
    tracer = Mock(spec=ActiveRuntimeTracer)
    context = object()
    outcome = SimpleNamespace(
        done=True,
        event_name="manager.operational_terminal",
        payload_ref=QUESTION,
        termination_reason="cancelled",
    )
    _record_terminal_events(tracer, context, "run-1", outcome)
    tracer.record_guarded.assert_called_once_with(
        context,
        "trace.persist",
        "agent:run:run-1:persist",
        termination_reason="cancelled",
        payload_ref=QUESTION,
    )


@pytest.mark.parametrize("event", ["manager.output", "driver.done", "manager.failed"])
def test_other_producer_events_do_not_assert_a_committed_case_terminal(event):
    tracer = Mock(spec=ActiveRuntimeTracer)
    outcome = SimpleNamespace(
        done=True,
        event_name=event,
        payload_ref=QUESTION,
        termination_reason="cancelled",
    )
    _record_terminal_events(tracer, object(), "run-1", outcome)
    assert tracer.record_guarded.call_args.kwargs.get("payload_ref") is None


@pytest.mark.parametrize("receipt", [QUESTION, HANDOVER])
def test_an_intentional_case_stop_has_a_complete_tool_path(receipt):
    result = trajectory_coverage(
        MODEL_AND_TOOL,
        ACTIVE_TRACE_BASELINE,
        terminal_status="cancelled",
        terminal_payload_ref=receipt,
    )
    assert result.terminal_path == "case_terminal"
    assert result.complete


@pytest.mark.parametrize(
    "receipt",
    [
        None,
        "",
        "manager-agent-case-question:not-a-uuid",
        "manager-agent-case-question:11111111-1111-4111-8111-111111111111:extra",
        "manager-agent-completion:11111111-1111-4111-8111-111111111111",
        "wakeup:11111111-1111-4111-8111-111111111111",
    ],
)
def test_an_unproved_cancel_still_requires_the_failure_guardrail(receipt):
    result = trajectory_coverage(
        MODEL_AND_TOOL,
        ACTIVE_TRACE_BASELINE,
        terminal_status="cancelled",
        terminal_payload_ref=receipt,
    )
    assert result.terminal_path == "tool_failure"
    assert result.missing == ("guardrail.block",)


@pytest.mark.parametrize("status", ["failed", "timed_out", "no_progress", "stalled"])
def test_a_receipt_never_converts_a_failed_run_to_an_intentional_stop(status):
    result = trajectory_coverage(
        MODEL_AND_TOOL,
        ACTIVE_TRACE_BASELINE,
        terminal_status=status,
        terminal_payload_ref=QUESTION,
    )
    assert result.terminal_path == "tool_failure"
    assert result.missing == ("guardrail.block",)


def test_a_real_guardrail_is_not_hidden_by_a_later_terminal_receipt():
    result = trajectory_coverage(
        (*MODEL_AND_TOOL[:-1], "guardrail.block", "trace.persist"),
        ACTIVE_TRACE_BASELINE,
        terminal_status="cancelled",
        terminal_payload_ref=QUESTION,
    )
    assert result.terminal_path == "tool_failure"
    assert result.complete


def test_the_case_terminal_path_still_detects_a_missing_tool_span():
    result = trajectory_coverage(
        ACTIVE_TRACE_BASELINE["model_no_action"],
        ACTIVE_TRACE_BASELINE,
        terminal_status="cancelled",
        terminal_payload_ref=QUESTION,
    )
    assert result.terminal_path == "case_terminal"
    assert result.missing == ("tool.call",)


def test_a_frozen_legacy_baseline_is_neither_rewritten_nor_retroactively_passed():
    legacy = {
        name: events for name, events in ACTIVE_TRACE_BASELINE.items() if name != "case_terminal"
    }
    digest = hashlib.sha256(
        json.dumps(legacy, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    assert digest == "a57099fd95f0a5f079ebe1cfccac6431eff4bde3203f944078389a576b69a0f8"
    assert ACTIVE_TRACE_BASELINE_REF == "trace-baseline:runtime-v4"
    with pytest.raises(ValueError, match="frozen baseline"):
        trajectory_coverage(
            MODEL_AND_TOOL,
            legacy,
            terminal_status="cancelled",
            terminal_payload_ref=QUESTION,
        )
