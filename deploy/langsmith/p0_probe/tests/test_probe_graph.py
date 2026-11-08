"""Exercise the real compiled LangGraph, its checkpointing, and input boundary."""

from datetime import datetime
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from probe_graph import build_graph


@pytest.fixture
def compiled():
    return build_graph().compile(checkpointer=InMemorySaver())


def config():
    return {"configurable": {"thread_id": str(uuid4())}, "recursion_limit": 60}


@pytest.mark.parametrize("flag", [None, False, 1, "true"])
def test_non_synthetic_input_is_rejected(compiled, flag):
    value = {"steps": 2}
    if flag is not None:
        value["synthetic"] = flag
    with pytest.raises(ValueError, match="synthetic"):
        compiled.invoke(value, config())


@pytest.mark.parametrize("steps", [None, 0, 51, -1, True, 1.5, "5"])
def test_invalid_step_count_is_rejected(compiled, steps):
    with pytest.raises(ValueError, match="steps"):
        compiled.invoke({"synthetic": True, "steps": steps}, config())


@pytest.mark.parametrize("steps", [1, 5, 50])
def test_report_matches_actual_supersteps(compiled, steps):
    current = config()
    result = compiled.invoke({"synthetic": True, "steps": steps}, current)
    report = result["report"]
    assert report["steps"] == steps
    assert len(report["durations_ms"]) == steps
    assert all(value >= 0 for value in report["durations_ms"])
    assert datetime.fromisoformat(report["finished_at"]) >= datetime.fromisoformat(
        report["started_at"]
    )
    assert "revision_id" in report
    history = list(compiled.get_state_history(current))
    assert len(history) >= steps + 2


def test_repeated_run_has_fresh_timing_and_requires_new_synthetic_flag(compiled):
    current = config()
    first = compiled.invoke({"synthetic": True, "steps": 5}, current)["report"]
    second = compiled.invoke({"synthetic": True, "steps": 2}, current)["report"]
    assert len(second["durations_ms"]) == 2
    assert datetime.fromisoformat(second["started_at"]) >= datetime.fromisoformat(
        first["finished_at"]
    )
    with pytest.raises(ValueError, match="synthetic"):
        compiled.invoke({"steps": 2}, current)


def test_failed_run_does_not_reuse_its_synthetic_flag(compiled):
    current = config()
    with pytest.raises(ValueError, match="steps"):
        compiled.invoke({"synthetic": True, "steps": 0}, current)
    with pytest.raises(ValueError, match="synthetic"):
        compiled.invoke({"steps": 2}, current)


def test_uses_server_provided_revision_for_the_report(compiled, monkeypatch):
    monkeypatch.setenv("LANGSMITH_HOST_REVISION_ID", "synthetic-revision")
    result = compiled.invoke({"synthetic": True, "steps": 1}, config())
    assert result["report"]["revision_id"] == "synthetic-revision"
