"""Three-node, model-free graph measuring supersteps and checkpoint overhead."""

import os
import time
from datetime import UTC, datetime
from itertools import pairwise
from typing import Annotated, Any, Literal, TypedDict

from langgraph.channels import EphemeralValue
from langgraph.graph import END, START, StateGraph


class ProbeInput(TypedDict, total=False):
    synthetic: Annotated[Any, EphemeralValue(Any)]
    steps: Annotated[Any, EphemeralValue(Any)]


class ProbeOutput(TypedDict):
    report: dict[str, Any]


class ProbeState(ProbeInput, total=False):
    target_steps: int
    completed: int
    timestamps: list[float]
    started_at: str
    report: dict[str, Any]


def guard(state: ProbeState) -> dict[str, Any]:
    if state.get("synthetic") is not True:
        raise ValueError("synthetic must be true for every P0 run")
    steps = state.get("steps")
    if type(steps) is not int or not 1 <= steps <= 50:
        raise ValueError("steps must be an integer between 1 and 50")
    return {
        "target_steps": steps,
        "completed": 0,
        "timestamps": [time.perf_counter()],
        "started_at": datetime.now(UTC).isoformat(),
        "report": {},
    }


def step(state: ProbeState) -> dict[str, Any]:
    return {
        "completed": state["completed"] + 1,
        "timestamps": [*state["timestamps"], time.perf_counter()],
    }


def route(state: ProbeState) -> Literal["step", "report"]:
    return "step" if state["completed"] < state["target_steps"] else "report"


def report(state: ProbeState) -> dict[str, Any]:
    times = state["timestamps"]
    return {
        "report": {
            "steps": state["completed"],
            "durations_ms": [(end - start) * 1000 for start, end in pairwise(times)],
            "started_at": state["started_at"],
            "finished_at": datetime.now(UTC).isoformat(),
            "revision_id": os.environ.get("LANGSMITH_HOST_REVISION_ID")
            or os.environ.get("LANGGRAPH_REVISION_ID")
            or os.environ.get("LANGSMITH_REVISION_ID"),
        }
    }


def build_graph() -> StateGraph:
    builder = StateGraph(ProbeState, input_schema=ProbeInput, output_schema=ProbeOutput)
    builder.add_node("guard", guard)
    builder.add_node("step", step)
    builder.add_node("report", report)
    builder.add_edge(START, "guard")
    builder.add_edge("guard", "step")
    builder.add_conditional_edges("step", route)
    builder.add_edge("report", END)
    return builder


# Agent Server injects its own checkpointer. Tests inject InMemorySaver explicitly.
graph = build_graph().compile()
