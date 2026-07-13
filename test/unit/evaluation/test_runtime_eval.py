from __future__ import annotations

from dataclasses import replace

from src.infrastructure.evaluation.runtime_eval import GoldenTrajectoryCase, grade_trajectory
from src.infrastructure.observability.runtime_trace import TrajectoryEventView


def _event(seq: int, name: str, payload_ref: str | None = None) -> TrajectoryEventView:
    return TrajectoryEventView(
        seq,
        name,
        f"span-{seq}",
        payload_ref,
        "cost:1" if name == "model.turn" else None,
        None,
        "g1",
        "p1",
        "a1",
        "z-ai/glm-5.2",
        "tr1",
        "mp1",
        "pv1",
    )


def test_server_grader_requires_complete_ordered_ref_only_trajectory() -> None:
    case = GoldenTrajectoryCase(
        "case-1",
        "grant-match",
        "store-1",
        "store:store-1:read",
        "input:1",
        "output:expected",
        ("privacy.policy_decision", "redaction.apply", "model.turn", "trace.persist"),
    )
    events = (
        _event(1, "privacy.policy_decision"),
        _event(2, "redaction.apply"),
        _event(3, "model.turn", "output:expected"),
        _event(4, "trace.persist"),
    )
    grade = grade_trajectory(case, "run-1", events)
    assert grade.passed and grade.trajectory_complete
    assert len(grade.trajectory_digest) == 64

    broken = grade_trajectory(
        case,
        "run-2",
        (events[0], replace(events[2], event_seq=2), replace(events[3], event_seq=4)),
    )
    assert not broken.passed
    assert "non_monotonic_sequence" in broken.failure_codes
    assert "missing_required_event" in broken.failure_codes
    assert not broken.trajectory_complete
