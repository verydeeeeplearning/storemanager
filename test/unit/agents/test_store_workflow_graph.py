"""The persisted edges, including the selected branch, drive LangGraph execution."""

from copy import deepcopy

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.runtime.store_workflow_engine import compile_workflow

from test.unit.domain.test_store_workflow import margin_definition


def test_graph_executes_defined_nodes_in_order_without_a_model_loop():
    seen = []

    def step(node, state):
        seen.append(node["id"])
        return {"last": node["id"]}

    graph = compile_workflow(margin_definition(), step)
    assert graph.invoke({})["last"] == "n4"
    assert seen == ["n0", "n1", "n2", "n3", "n4"]


@pytest.mark.parametrize("selected", ["yes", "no"])
def test_graph_runs_only_the_selected_condition_path(selected):
    definition = margin_definition()
    definition["nodes"] += [
        {
            "id": "choice",
            "type": "condition",
            "label": "확인",
            "parameters": {"predicate": "data_complete"},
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
    seen = []

    def step(node, state):
        seen.append(node["id"])
        return {"branch": selected, "last": node["id"]}

    result = compile_workflow(definition, step).invoke({})
    assert result["last"] == ("n4" if selected == "yes" else "other_notify")
    assert ("other_verify" in seen) == (selected == "no")
    assert ("n3" in seen) == (selected == "yes")


def test_graph_refuses_invalid_definition_before_execution():
    definition = margin_definition()
    definition["edges"][2]["target"] = "n4"
    with pytest.raises(InvalidValue):
        compile_workflow(definition, lambda node, state: {})
