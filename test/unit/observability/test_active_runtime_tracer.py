from src.infrastructure.observability.runtime_trace import (
    ACTIVE_TRACE_BASELINE,
    ACTIVE_TRACE_BASELINE_REF,
    ActiveRuntimeTracer,
    TrajectoryAppendResult,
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
