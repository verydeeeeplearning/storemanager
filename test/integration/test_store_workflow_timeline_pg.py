"""Real runs and trials keep a step timeline: start/finish time, status, reasons and sources."""

import json
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from src.infrastructure.persistence.store_workflow_trials import PostgresStoreWorkflowTrials
from src.infrastructure.runtime.store_workflow_engine import PostgresStoreWorkflowEngine

from test.integration.test_store_workflow_engine_pg import context, source, submit
from test.integration.test_store_workflow_engine_pg import engine_env as engine_env
from test.integration.test_store_workflow_pg import workflow_env as workflow_env
from test.unit.domain.test_store_workflow import margin_definition

pytestmark = pytest.mark.integration


def stored_steps(item):
    [run] = PostgresStoreWorkflowEngine(item.env["app"]).runs(
        item.identity, item.store, item.workflow["workflow_id"]
    )
    json.dumps(run)  # The API returns this DTO as JSON without custom encoders.
    return run, run["steps"]


def test_completed_run_records_an_ordered_timeline_with_sources(engine_env):
    item = engine_env
    receipt = submit(item)
    source(item, receipt)
    item.engine.execute(context(item, receipt), receipt["run_id"], assert_runnable=lambda: None)
    run, steps = stored_steps(item)
    assert [step["status"] for step in steps] == ["completed"] * 5
    starts = [datetime.fromisoformat(step["started_at"]) for step in steps]
    finishes = [datetime.fromisoformat(step["finished_at"]) for step in steps]
    assert all(start <= finish for start, finish in zip(starts, finishes, strict=True))
    assert starts == sorted(starts)
    assert all(step["duration_ms"] >= 0 for step in steps)
    read = next(step for step in steps if step["node_type"] == "read")
    assert read["source_refs"] and read["reason_codes"] == []
    notify = steps[-1]
    assert notify["source_refs"] == run["result"]["source_refs"]


def test_stale_data_marks_the_read_and_result_steps_withheld(engine_env):
    item = engine_env
    receipt = submit(item)
    source(item, receipt)
    item.time["now"] += timedelta(days=2)
    item.engine.execute(context(item, receipt), receipt["run_id"], assert_runnable=lambda: None)
    _, steps = stored_steps(item)
    by_type = {step["node_type"]: step for step in steps}
    assert by_type["read"]["status"] == "withheld"
    assert "stale_evidence" in by_type["read"]["reason_codes"]
    assert by_type["notify"]["status"] == "withheld"


def test_resumed_run_reuses_recorded_steps_and_their_times(engine_env):
    item = engine_env
    receipt = submit(item)
    source(item, receipt)
    ctx = context(item, receipt)
    item.engine.execute(ctx, receipt["run_id"], assert_runnable=lambda: None)
    _, first = stored_steps(item)
    item.engine.execute(ctx, receipt["run_id"], assert_runnable=lambda: None)
    _, second = stored_steps(item)
    assert first == second


def test_trial_steps_carry_the_same_timeline_fields(workflow_env):
    env, identity, store, service = workflow_env
    workflow = service.create(
        identity,
        store,
        command_id=str(uuid4()),
        definition=margin_definition(),
    )
    trial = PostgresStoreWorkflowTrials(env["app"]).submit(
        identity,
        store,
        workflow["workflow_id"],
        command_id=str(uuid4()),
        draft_revision=1,
        synthetic_inputs={"sales_krw": 1000, "direct_cost_krw": 400, "stale": True},
        business_date="2026-10-24",
    )
    by_type = {step["node_type"]: step for step in trial["steps"]}
    assert by_type["read"]["status"] == "withheld"
    assert by_type["read"]["reason_codes"] == ["stale_evidence"]
    assert by_type["read"]["source_refs"] == ["synthetic:workflow-trial"]
    for step in trial["steps"]:
        assert datetime.fromisoformat(step["started_at"]) <= datetime.fromisoformat(
            step["finished_at"]
        )
