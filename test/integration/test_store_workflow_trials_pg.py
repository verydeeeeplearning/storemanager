"""Synthetic trials run native LangGraph and durable app-role PG without live effects."""

import json
from copy import deepcopy
from uuid import uuid4

import pytest
from src.domain.entities.store_workflow import WorkflowConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.store_workflow_trials import PostgresStoreWorkflowTrials

from test.integration.test_store_workflow_pg import workflow_env as workflow_env
from test.unit.domain.test_store_workflow import margin_definition

pytestmark = pytest.mark.integration


def prepare(workflow_env, definition=None):
    env, identity, store, service = workflow_env
    workflow = service.create(
        identity, store, command_id=str(uuid4()), definition=definition or margin_definition()
    )
    return env, identity, store, service, workflow, PostgresStoreWorkflowTrials(env["app"])


def trial(parts, **changes):
    _, identity, store, _, workflow, trials = parts
    args = {
        "command_id": str(uuid4()),
        "draft_revision": 1,
        "synthetic_inputs": {"sales_krw": 100000, "direct_cost_krw": 30000},
        "business_date": "2026-10-24",
    }
    args.update(changes)
    return trials.submit(identity, store, workflow["workflow_id"], **args)


def test_trial_persists_native_graph_without_live_run_or_grounding(workflow_env):
    parts = prepare(workflow_env)
    env, identity, store, _, workflow, _ = parts
    tables = (
        "store_workflow_runs",
        "agent_conversation_messages",
        "outbox",
        "graph_runs",
        "menu_costs",
        "sales",
        "model_budget_reservations",
        "tenant_monthly_model_budget_reservations",
    )
    before = {
        t: env["admin"].execute(f"SELECT count(*) n FROM {t}").fetchone()["n"] for t in tables
    }
    command = str(uuid4())
    first = trial(parts, command_id=command)
    assert first["status"] == "completed" and first["simulation_only"] is True
    assert first["simulation_result"]["simulated_verified"] is True
    assert first["simulation_result"]["margin"]["total_direct_cost_margin_krw"] == 70000
    assert [s["node_type"] for s in first["steps"]] == [
        "start",
        "read",
        "calculate",
        "verify",
        "notify",
    ]
    serialized = json.dumps(first)
    assert '"verified"' not in serialized and "answer_claims" not in serialized
    assert first["runtime"] == "langgraph" and first["runtime_version"]
    assert trial(parts, command_id=command) == first
    assert PostgresStoreWorkflowTrials(env["app"]).list(
        identity, store, workflow["workflow_id"]
    ) == [first]
    assert {
        t: env["admin"].execute(f"SELECT count(*) n FROM {t}").fetchone()["n"] for t in tables
    } == before
    with pytest.raises(WorkflowConflict):
        trial(
            parts, command_id=command, synthetic_inputs={"sales_krw": 200, "direct_cost_krw": 100}
        )


@pytest.mark.parametrize(
    "toggle,reason", [("stale", "stale_evidence"), ("incomplete", "incomplete_evidence")]
)
def test_trial_exercises_withheld_data_paths(workflow_env, toggle, reason):
    result = trial(
        prepare(workflow_env),
        synthetic_inputs={"sales_krw": 100, "direct_cost_krw": 50, toggle: True},
    )
    assert result["simulation_result"]["status"] == "withheld"
    assert result["simulation_result"]["simulated_verified"] is False
    assert reason in result["simulation_result"]["reason_codes"]


@pytest.mark.parametrize(
    "inputs",
    [
        {},
        {"sales_krw": True, "direct_cost_krw": 0},
        {"sales_krw": 10**12 + 1, "direct_cost_krw": 0},
        {"sales_krw": 1, "direct_cost_krw": -1},
        {"sales_krw": 1, "direct_cost_krw": 0, "stale": "yes"},
    ],
)
def test_trial_validates_synthetic_inputs(workflow_env, inputs):
    with pytest.raises(InvalidValue):
        trial(prepare(workflow_env), synthetic_inputs=inputs)


def test_trial_invalid_graph_records_failure_not_compile_success(workflow_env):
    definition = margin_definition()
    definition["edges"][2]["target"] = "n4"
    result = trial(prepare(workflow_env, definition))
    assert result["status"] == "failed" and result["error_code"] == "InvalidValue"
    assert result["steps"] == []


@pytest.mark.parametrize("amount,expected", [(100, "yes"), (200000, "no")])
def test_trial_executes_only_real_condition_path(workflow_env, amount, expected):
    definition = margin_definition()
    definition["nodes"] += [
        {
            "id": "choice",
            "type": "condition",
            "label": "금액 확인",
            "parameters": {"predicate": "amount_below", "threshold": 1000},
        },
        {**deepcopy(definition["nodes"][3]), "id": "other_verify"},
        {**deepcopy(definition["nodes"][4]), "id": "other_notify"},
    ]
    definition["edges"][2]["target"] = "choice"
    definition["edges"] += [
        {"id": "yes", "source": "choice", "target": "n3", "branch": "yes"},
        {"id": "no", "source": "choice", "target": "other_verify", "branch": "no"},
        {"id": "other", "source": "other_verify", "target": "other_notify", "branch": "next"},
    ]
    result = trial(
        prepare(workflow_env, definition),
        synthetic_inputs={"sales_krw": amount, "direct_cost_krw": 0},
    )
    choices = [s for s in result["steps"] if s["node_id"] == "choice"]
    assert choices[0]["output"]["branch"] == expected
    assert ("other_notify" in [s["node_id"] for s in result["steps"]]) == (expected == "no")


def test_trial_rechecks_revision_membership_and_message_guard(workflow_env):
    parts = prepare(workflow_env)
    env, identity, store, service, workflow, trials = parts
    changed = margin_definition()
    changed["title"] = "GUI에서 바꾼 업무"
    service.save_draft(
        identity,
        store,
        workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=1,
        definition=changed,
    )
    with pytest.raises(WorkflowConflict):
        trial(parts)

    def revoked(cur):
        raise PermissionDenied("message withdrawn")

    with pytest.raises(PermissionDenied):
        trial(parts, draft_revision=2, assert_current=revoked)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (identity.tenant_id, identity.actor_id),
    )
    with pytest.raises(PermissionDenied):
        trials.list(identity, store, workflow["workflow_id"])
