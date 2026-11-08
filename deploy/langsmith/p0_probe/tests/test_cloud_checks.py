"""A received trace must agree with the actual run result before acceptance."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from cloud_checks import review_trace


def sample():
    report = {"steps": 2, "revision_id": "synthetic-revision", "durations_ms": [1, 2]}
    trace = {
        "id": "synthetic-run",
        "trace_id": "synthetic-run",
        "parent_run_id": None,
        "inputs": {"synthetic": True, "steps": 2},
        "outputs": {"report": report},
        "error": None,
        "end_time": "synthetic-finished",
        "extra": {"metadata": {}},
        "child_runs": [
            {
                "id": str(i),
                "name": name,
                "parent_run_id": "synthetic-run",
                "trace_id": "synthetic-run",
                "error": None,
                "end_time": "synthetic-finished",
            }
            for i, name in enumerate(("guard", "step", "step", "report"))
        ],
    }
    return trace, report


def test_accepts_received_complete_trace_and_matching_output():
    trace, report = sample()
    assert review_trace(trace, report)["matched"] is True


@pytest.mark.parametrize(
    "defect",
    ["input", "output", "error", "missing_step", "parent", "unfinished", "actor_id", "revision"],
)
def test_rejects_incomplete_or_inconsistent_trace(defect):
    trace, expected = sample()
    trace = deepcopy(trace)
    if defect == "input":
        trace["inputs"]["synthetic"] = False
    elif defect == "output":
        trace["outputs"] = {"report": {"steps": 0}}
    elif defect == "error":
        trace["child_runs"][1]["error"] = "synthetic error"
    elif defect == "missing_step":
        trace["child_runs"].pop(1)
    elif defect == "parent":
        trace["child_runs"][1]["parent_run_id"] = "unrelated"
    elif defect == "unfinished":
        trace["end_time"] = None
    elif defect == "actor_id":
        trace["extra"]["metadata"]["actor_id"] = "synthetic-forbidden-field"
    elif defect == "revision":
        expected = {**expected, "revision_id": None}
    with pytest.raises(ValueError):
        review_trace(trace, expected)


def test_ttl_failure_preserves_identity_and_does_not_create_a_replacement(monkeypatch, tmp_path):
    import cloud_checks

    created = []

    def create(**kwargs):
        created.append(kwargs)
        return {"thread_id": "synthetic-thread", "created_at": "synthetic-time"}

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic observation failure")

    client = SimpleNamespace(
        threads=SimpleNamespace(create=create), runs=SimpleNamespace(wait=fail)
    )
    monkeypatch.setattr(cloud_checks, "sdk", lambda _: client)
    path = tmp_path / "ttl.json"
    with pytest.raises(RuntimeError):
        cloud_checks.start_ttl("http://127.0.0.1:1", path)
    assert json.loads(path.read_text())["threads"][0]["thread_id"] == "synthetic-thread"
    assert created == [
        {
            "metadata": {"synthetic": True, "p0_ttl_minutes": 1},
            "ttl": {"strategy": "delete", "ttl": 1},
        }
    ]
    with pytest.raises(FileExistsError):
        cloud_checks.start_ttl("http://127.0.0.1:1", path)
    assert len(created) == 1
