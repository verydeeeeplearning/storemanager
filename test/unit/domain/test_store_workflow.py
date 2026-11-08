"""Workflow semantics are independent of presentation and reject unsafe paths."""

from copy import deepcopy

import pytest
from src.domain.entities.store_workflow import (
    WorkflowDefinition,
    validate_layout,
)
from src.domain.errors import InvalidValue


def margin_definition():
    kinds = ["start", "read", "calculate", "verify", "notify"]
    parameters = [
        {},
        {"source": "store_margin"},
        {"operation": "direct_cost_margin"},
        {"check": "source_reconciliation"},
        {"channel": "in_app"},
    ]
    return {
        "schema_version": 1,
        "title": "매일 마진 확인",
        "trigger": {"kind": "manual"},
        "nodes": [
            {"id": f"n{i}", "type": kind, "label": kind, "parameters": params}
            for i, (kind, params) in enumerate(zip(kinds, parameters, strict=True))
        ],
        "edges": [
            {"id": f"e{i}", "source": f"n{i}", "target": f"n{i + 1}", "branch": "next"}
            for i in range(4)
        ],
    }


def test_store_workflow_valid_and_semantic_hash_ignores_order_and_edge_ids():
    definition = margin_definition()
    first = WorkflowDefinition.from_dict(definition)
    assert first.validation()["valid"] is True
    definition["nodes"].reverse()
    definition["edges"].reverse()
    definition["edges"][0]["id"] = "different_connection_id"
    assert WorkflowDefinition.from_dict(definition).semantic_digest == first.semantic_digest
    definition["edges"][0]["branch"] = "yes"
    assert WorkflowDefinition.from_dict(definition).semantic_digest != first.semantic_digest


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d.update(actor_id="model_supplied"),
        lambda d: d["nodes"][1].update(type="payment"),
        lambda d: d["nodes"][1]["parameters"].update(sql="select secret"),
        lambda d: d["trigger"].update(kind="daily", time="25:00", timezone="Asia/Seoul"),
        lambda d: d["nodes"].append(deepcopy(d["nodes"][0])),
        lambda d: d["edges"][0].update(source=[]),
    ],
)
def test_store_workflow_rejects_untrusted_schema(mutation):
    definition = margin_definition()
    mutation(definition)
    with pytest.raises(InvalidValue):
        WorkflowDefinition.from_dict(definition)


def test_store_workflow_rejects_cycle_disconnection_and_bypass():
    definition = margin_definition()
    definition["edges"][2]["target"] = "n1"
    codes = {i["code"] for i in WorkflowDefinition.from_dict(definition).validation()["issues"]}
    assert {"cycle", "unreachable"} <= codes
    definition = margin_definition()
    definition["edges"][2]["target"] = "n4"
    issues = WorkflowDefinition.from_dict(definition).validation()["issues"]
    assert any(i["code"] == "missing_input" and "n4" in i["path"] for i in issues)


def test_store_workflow_requires_both_typed_branches():
    definition = margin_definition()
    definition["nodes"].insert(
        3,
        {
            "id": "choice",
            "type": "condition",
            "label": "기준 확인",
            "parameters": {"predicate": "amount_below", "threshold": 1000},
        },
    )
    definition["edges"][2]["target"] = "choice"
    definition["edges"].append(
        {"id": "branch", "source": "choice", "target": "n3", "branch": "yes"}
    )
    assert any(
        i["code"] == "branches"
        for i in WorkflowDefinition.from_dict(definition).validation()["issues"]
    )
    definition["edges"].append(
        {"id": "otherwise", "source": "choice", "target": "n3", "branch": "no"}
    )
    assert WorkflowDefinition.from_dict(definition).validation()["valid"] is True


def test_store_workflow_layout_only_references_current_nodes_and_finite_coordinates():
    definition = WorkflowDefinition.from_dict(margin_definition())
    assert validate_layout({"positions": [{"node_id": "n1", "x": 0, "y": -20}]}, definition)
    for position in [
        {"node_id": "gone", "x": 0, "y": 0},
        {"node_id": "n1", "x": float("nan"), "y": 0},
        {"node_id": [], "x": 0, "y": 0},
    ]:
        with pytest.raises(InvalidValue):
            validate_layout({"positions": [position]}, definition)


def test_store_workflow_daily_trigger_checks_timezone_and_calendar():
    definition = margin_definition()
    definition["trigger"] = {
        "kind": "daily",
        "time": "18:00",
        "timezone": "Asia/Seoul",
        "weekdays": [0, 1, 2, 3, 4],
        "friday_time": "17:00",
    }
    assert WorkflowDefinition.from_dict(definition).validation()["valid"] is True
    definition["trigger"]["timezone"] = "Invented/Zone"
    with pytest.raises(InvalidValue):
        WorkflowDefinition.from_dict(definition)
