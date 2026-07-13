from src.infrastructure.observability.runtime_trace import (
    ACTIVE_TRACE_BASELINE,
    ACTIVE_TRACE_BASELINE_REF,
    ActiveRuntimeTracer,
    TrajectoryAppendResult,
    trajectory_coverage,
)

from test.builders import make_run_context


class _Trajectory:
    def __init__(self) -> None:
        self.baselines = []

    def register_baseline(self, **values):
        self.baselines.append(values)


class _Publisher:
    def __init__(self) -> None:
        self.envelopes = []

    def publish_next(self, envelope, *_args, **_kwargs):
        self.envelopes.append(envelope)
        return TrajectoryAppendResult("event:1", True)


def test_active_runtime_tracer_is_deterministic_and_ref_only() -> None:
    trajectory, publisher = _Trajectory(), _Publisher()
    tracer = ActiveRuntimeTracer(
        publisher=publisher,
        trajectory_store=trajectory,
        run_store=object(),
        conn_factory=lambda: None,
    )
    ctx = make_run_context(run_id="run-trace")

    tracer.record(ctx, "agent.step", "step:sense", payload_ref="owner@example.com")
    tracer.record(ctx, "agent.step", "step:sense", payload_ref="owner@example.com")

    first, retry = publisher.envelopes
    assert first.span_id == retry.span_id
    assert first.payload_ref.startswith("sha256:")
    assert "owner@example.com" not in repr(first)
    assert len(trajectory.baselines) == 1
    assert trajectory.baselines[0]["baseline_ref"] == ACTIVE_TRACE_BASELINE_REF
    assert trajectory.baselines[0]["required_events_by_path"] == ACTIVE_TRACE_BASELINE


def test_terminal_coverage_requires_ordered_path_not_trace_persist_only() -> None:
    coverage = trajectory_coverage(
        ("trace.persist",),
        ACTIVE_TRACE_BASELINE,
        terminal_status="completed",
    )

    assert coverage.terminal_path == "no_action"
    assert not coverage.complete
    assert coverage.missing == ("agent.run", "agent.step")

    model_coverage = trajectory_coverage(
        ACTIVE_TRACE_BASELINE["model_no_action"],
        ACTIVE_TRACE_BASELINE,
        terminal_status="completed",
    )
    assert model_coverage.terminal_path == "model_no_action"
    assert model_coverage.complete

    admission_block = trajectory_coverage(
        ACTIVE_TRACE_BASELINE["model_no_cost_block"],
        ACTIVE_TRACE_BASELINE,
        terminal_status="model_blocked",
    )
    assert admission_block.terminal_path == "model_no_cost_block"
    assert admission_block.complete

    outbox_failure = trajectory_coverage(
        ACTIVE_TRACE_BASELINE["outbox_failure"],
        ACTIVE_TRACE_BASELINE,
        terminal_status="failed",
    )
    assert outbox_failure.terminal_path == "outbox_failure"
    assert outbox_failure.complete


def test_failure_coverage_uses_the_deepest_observed_runtime_stage() -> None:
    pre_model = trajectory_coverage(
        ACTIVE_TRACE_BASELINE["sync_failure"],
        ACTIVE_TRACE_BASELINE,
        terminal_status="failed",
    )
    model = trajectory_coverage(
        ACTIVE_TRACE_BASELINE["model_failure"],
        ACTIVE_TRACE_BASELINE,
        terminal_status="failed",
    )
    tool = trajectory_coverage(
        ACTIVE_TRACE_BASELINE["tool_failure"],
        ACTIVE_TRACE_BASELINE,
        terminal_status="failed",
    )
    outbox = trajectory_coverage(
        ACTIVE_TRACE_BASELINE["outbox_failure"],
        ACTIVE_TRACE_BASELINE,
        terminal_status="failed",
    )

    assert (pre_model.terminal_path, model.terminal_path) == (
        "sync_failure",
        "model_failure",
    )
    assert (tool.terminal_path, outbox.terminal_path) == (
        "tool_failure",
        "outbox_failure",
    )
    assert all(result.complete for result in (pre_model, model, tool, outbox))

    missing_model_span = trajectory_coverage(
        tuple(
            event
            for event in ACTIVE_TRACE_BASELINE["model_failure"]
            if event != "redaction.apply"
        ),
        ACTIVE_TRACE_BASELINE,
        terminal_status="failed",
    )
    missing_tool_span = trajectory_coverage(
        tuple(
            event
            for event in ACTIVE_TRACE_BASELINE["tool_failure"]
            if event != "model.turn"
        ),
        ACTIVE_TRACE_BASELINE,
        terminal_status="failed",
    )

    assert missing_model_span.terminal_path == "model_failure"
    assert missing_model_span.missing == ("redaction.apply",)
    assert missing_tool_span.terminal_path == "tool_failure"
    assert missing_tool_span.missing == ("model.turn",)
