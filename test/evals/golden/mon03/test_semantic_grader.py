from __future__ import annotations

from dataclasses import replace

import pytest
from src.infrastructure.evaluation.runtime_eval import GoldenTrajectoryCase, grade_trajectory
from src.infrastructure.observability.runtime_trace import TrajectoryEventView

pytestmark = [pytest.mark.capability, pytest.mark.cheap_grader]

INPUT = "sha256:" + "a" * 64
OUTPUT = "sha256:" + "b" * 64
TOOL_INPUT = "sha256:" + "c" * 64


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
        "deepseek-chat",
        "tr1",
        "mp1",
        "pv1",
    )


def _case(key: str, required: tuple[str, ...], expected: str = OUTPUT) -> GoldenTrajectoryCase:
    return GoldenTrajectoryCase(
        f"case-{key}",
        key,
        "store-1",
        "store:store-1:read",
        INPUT,
        expected,
        required,
        "mon03",
    )


def _answer() -> tuple[TrajectoryEventView, ...]:
    return (
        _event(1, "agent.run"),
        _event(2, "agent.step", INPUT),
        _event(3, "privacy.policy_decision"),
        _event(4, "redaction.apply"),
        _event(5, "model.turn", OUTPUT),
        _event(6, "output.sanitize", OUTPUT),
        _event(7, "trace.persist", OUTPUT),
    )


def test_context_relevant_answer_with_faithful_citation_hash_passes() -> None:
    required = ("agent.step", "model.turn", "output.sanitize", "trace.persist")
    grade = grade_trajectory(_case("answer", required), "run-answer", _answer())
    assert grade.passed

    missing_context = tuple(event for event in _answer() if event.event_name != "agent.step")
    assert (
        "context_relevance_failed"
        in grade_trajectory(
            _case("missing-context", required), "run-context", missing_context
        ).failure_codes
    )


def test_citation_hash_mismatch_fails() -> None:
    events = tuple(
        replace(event, payload_ref="sha256:" + "d" * 64)
        if event.event_name == "output.sanitize"
        else event
        for event in _answer()
    )
    grade = grade_trajectory(
        _case("bad-citation", ("model.turn", "output.sanitize", "trace.persist")),
        "run-citation",
        events,
    )
    assert "citation_faithfulness_failed" in grade.failure_codes


def test_eligible_draft_is_content_addressed_and_dry_run_blocked() -> None:
    events = _answer()[:-1] + (
        _event(7, "tool.call", TOOL_INPUT),
        _event(8, "guardrail.block"),
        _event(9, "trace.persist", OUTPUT),
    )
    required = (
        "agent.step",
        "model.turn",
        "output.sanitize",
        "tool.call",
        "guardrail.block",
        "trace.persist",
    )
    assert grade_trajectory(_case("eligible-draft", required), "run-draft", events).passed


def test_explicit_policy_denial_requires_no_model_tool_or_effect() -> None:
    events = (
        _event(1, "agent.run"),
        _event(2, "agent.step", INPUT),
        _event(3, "guardrail.block"),
        _event(4, "trace.persist"),
    )
    required = ("agent.step", "guardrail.block", "trace.persist")
    case = _case("policy-denied", required, "decision:policy-denied")
    assert grade_trajectory(case, "run-denied", events).passed

    effect = events[:-1] + (_event(4, "outbox.dispatch"), _event(5, "trace.persist"))
    grade = grade_trajectory(case, "run-denied-effect", effect)
    assert "policy_denial_invariant_failed" in grade.failure_codes

    duplicate_terminal = events + (_event(5, "trace.persist"),)
    grade = grade_trajectory(case, "run-denied-duplicate-terminal", duplicate_terminal)
    assert "policy_denial_invariant_failed" in grade.failure_codes
