"""Deterministic MON-03 semantic assertions over ref-only trajectories."""

from __future__ import annotations

import re
from collections.abc import Sequence

from src.infrastructure.observability.runtime_trace import TrajectoryEventView

_SHA256_REF = re.compile(r"^sha256:[0-9a-f]{64}$")
_EFFECT_EVENTS = frozenset({"approval.gate", "driver.call", "outbox.dispatch"})


def _positions(events: Sequence[TrajectoryEventView], name: str) -> tuple[int, ...]:
    return tuple(index for index, event in enumerate(events) if event.event_name == name)


def grade_mon03_semantics(
    *,
    input_ref: str,
    expected_output_ref: str,
    required_events: Sequence[str],
    events: Sequence[TrajectoryEventView],
) -> tuple[str, ...]:
    """Verify curated context/output hashes and the shadow no-effect policy path."""

    failures: list[str] = []
    draft_expected = "tool.call" in required_events
    denial_expected = "guardrail.block" in required_events and not draft_expected
    if not _SHA256_REF.fullmatch(input_ref):
        failures.append("context_ref_not_content_addressed")
    if not denial_expected and not _SHA256_REF.fullmatch(expected_output_ref):
        failures.append("citation_ref_not_content_addressed")

    model = _positions(events, "model.turn")
    context = tuple(
        index
        for index, event in enumerate(events)
        if event.event_name == "agent.step" and event.payload_ref == input_ref
    )
    first_boundary = min(model + _positions(events, "guardrail.block"), default=len(events))
    if not context or context[0] > first_boundary:
        failures.append("context_relevance_failed")

    output = _positions(events, "output.sanitize")
    terminal = _positions(events, "trace.persist")
    output_path = tuple(
        event
        for event in events
        if event.event_name in {"model.turn", "output.sanitize", "trace.persist"}
    )
    if not denial_expected:
        if (
            not model
            or not output
            or not terminal
            or not (model[-1] < output[-1] < terminal[-1])
            or any(event.payload_ref != expected_output_ref for event in output_path)
        ):
            failures.append("citation_faithfulness_failed")

    tools = _positions(events, "tool.call")
    blocks = _positions(events, "guardrail.block")
    effects = tuple(
        index for index, event in enumerate(events) if event.event_name in _EFFECT_EVENTS
    )
    if effects or len(tools) != int(draft_expected):
        failures.append("eligibility_draft_invariant_failed")
    elif draft_expected:
        tool_event = events[tools[0]]
        if (
            not _SHA256_REF.fullmatch(tool_event.payload_ref or "")
            or not output
            or output[-1] > tools[0]
            or not blocks
            or tools[0] > blocks[-1]
        ):
            failures.append("eligibility_draft_invariant_failed")

    if denial_expected:
        if (
            len(blocks) != 1
            or len(terminal) != 1
            or effects
            or model
            or output
            or blocks[0] > terminal[0]
            or terminal[0] != len(events) - 1
        ):
            failures.append("policy_denial_invariant_failed")
    elif draft_expected:
        if (
            len(blocks) != 1
            or len(terminal) != 1
            or effects
            or blocks[0] > terminal[0]
            or terminal[0] != len(events) - 1
        ):
            failures.append("policy_denial_invariant_failed")
    elif blocks:
        failures.append("policy_denial_invariant_failed")

    return tuple(sorted(set(failures)))
