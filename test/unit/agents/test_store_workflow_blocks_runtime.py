"""PLAN_72 Phase 6: inventory and Decision node semantics shared by checks, trials and runs."""

from datetime import date

import pytest
from src.domain.entities.store_workflow import WorkflowDefinition, withheld_notice
from src.domain.errors import InvalidValue
from src.domain.services.store_workflow_checks import assess_standard_cases, standard_cases
from src.infrastructure.persistence.store_workflow_trials import _inputs
from src.infrastructure.runtime.store_workflow_engine import evaluate_workflow_node
from src.infrastructure.runtime.store_workflow_evaluator import (
    SyntheticWorkflowEvaluator,
    synthetic_inventory_source,
)

from test.unit.domain.test_store_workflow_blocks import (
    QUESTION,
    decision_flow,
    inventory_flow,
)

DAY = date(2026, 10, 25)


def evaluate(definition, **inputs):
    return SyntheticWorkflowEvaluator().evaluate(
        definition,
        synthetic_inputs={"shortage_count": 1, **inputs},
        business_date=DAY,
    )


def test_inventory_flow_counts_shortages_and_withholds_bad_stock_data():
    assert evaluate(inventory_flow(), shortage_count=3) == {
        "status": "completed",
        "branches": {"many": "yes"},
        "error_code": None,
    }
    assert evaluate(inventory_flow(), shortage_count=2)["branches"] == {"many": "no"}
    assert evaluate(inventory_flow(), incomplete=True)["status"] == "withheld"
    assert evaluate(inventory_flow(), stale=True)["status"] == "withheld"


@pytest.mark.parametrize(
    ("decision", "status", "branch"),
    [("yes", "completed", "yes"), ("no", "completed", "no"), ("unavailable", "withheld", "no")],
)
def test_decision_flow_follows_the_synthetic_answer(decision, status, branch):
    result = evaluate(decision_flow(), decision=decision)
    assert result == {"status": status, "branches": {"ask": branch}, "error_code": None}


def test_standard_checks_pass_for_inventory_and_decision_flows():
    evaluator = SyntheticWorkflowEvaluator()
    for payload in (inventory_flow(), decision_flow()):
        definition = WorkflowDefinition.from_dict(payload)
        cases = standard_cases(definition)
        outcomes = {}
        for case in cases:
            from src.domain.services.store_workflow_checks import CaseOutcome

            raw = evaluator.evaluate(
                payload, synthetic_inputs=dict(case.synthetic_inputs), business_date=DAY
            )
            outcomes[case.case_id] = CaseOutcome(raw["status"], raw["branches"])
        report = assess_standard_cases(definition, cases, outcomes, decision_available=True)
        assert report["status"] == "passed", report


def state_after_verify(**inputs):
    source = synthetic_inventory_source({"incomplete": False, "stale": False, **inputs}, DAY)
    state = {"source": source, "source_kind": "inventory", "reason_codes": []}
    state |= evaluate_workflow_node(
        {"id": "short", "type": "calculate", "parameters": {"operation": "inventory_shortage"}},
        state,
        DAY,
        lambda kind: source,
    )
    return state, source


def ask(state, decider):
    node = {"id": "ask", "type": "decide", "parameters": dict(QUESTION)}
    return evaluate_workflow_node(node, state, DAY, lambda kind: {}, decider)


@pytest.mark.parametrize(
    ("probability", "branch", "reasons"),
    [
        (0.8, "yes", []),
        (0.7, "yes", []),
        (0.3, "no", []),
        (0.5, "no", ["decision_uncertain"]),
        (None, "no", ["decision_unavailable"]),
    ],
)
def test_decision_probability_maps_to_a_branch_or_a_withholding_reason(
    probability, branch, reasons
):
    state, _ = state_after_verify(shortage_count=2)
    output = ask(state, lambda node, current: probability)
    assert output["branch"] == branch
    assert output["reason_codes"] == reasons
    assert output["decision"]["probability"] == probability


def test_decision_is_not_asked_when_the_data_is_already_withheld():
    state, _ = state_after_verify(shortage_count=2, stale=True)
    state["reason_codes"] = ["stale_evidence"]
    calls = []
    output = ask(state, lambda node, current: calls.append(node) or 0.9)
    assert calls == []
    assert output["branch"] == "no"
    assert output["decision"]["status"] == "skipped"
    assert output["reason_codes"] == ["stale_evidence"]


def test_decision_failure_never_raises_into_the_run():
    state, _ = state_after_verify(shortage_count=2)

    def broken(node, current):
        raise RuntimeError("provider down")

    output = ask(state, broken)
    assert output["reason_codes"] == ["decision_unavailable"]


def test_inventory_verify_detects_a_changed_stock_state():
    state, source = state_after_verify(shortage_count=2)
    changed = {**source, "state_ref": "f" * 64}
    output = evaluate_workflow_node(
        {"id": "check", "type": "verify", "parameters": {"check": "source_reconciliation"}},
        state,
        DAY,
        lambda kind: changed,
    )
    assert output == {"verified": False, "reason_codes": ["source_changed"]}


def notify(state):
    node = {"id": "tell", "type": "notify", "parameters": {"channel": "in_app"}}
    return evaluate_workflow_node(node, state, DAY, lambda kind: {})["result"]


def test_inventory_result_reports_shortages_without_margin_claims_or_external_effects():
    state, _ = state_after_verify(shortage_count=2)
    result = notify({**state, "verified": True})
    assert result["result_kind"] == "inventory_shortage"
    assert result["status"] == "completed"
    assert result["shortage"]["count"] == 2
    assert result["margin"] is None
    assert result["answer_claims"] == []
    assert result["external_effect_count"] == 0
    assert result["source_refs"]
    assert "2" in result["answer_text"]


def test_withheld_inventory_and_decision_results_use_the_shared_notice():
    state, _ = state_after_verify(shortage_count=2)
    stale = notify({**state, "verified": False, "reason_codes": ["stale_evidence"]})
    assert stale["status"] == "withheld" and stale["shortage"] is None
    assert stale["answer_text"] == withheld_notice("inventory_shortage", ["stale_evidence"])
    # A Decision reason added after verification still withholds the published result.
    late = notify({**state, "verified": True, "reason_codes": ["decision_unavailable"]})
    assert late["status"] == "withheld"
    assert late["answer_text"] == withheld_notice("inventory_shortage", ["decision_unavailable"])


@pytest.mark.parametrize(
    "inputs",
    [
        {"shortage_count": -1},
        {"shortage_count": 2_001},
        {"shortage_count": True},
        {"shortage_count": 1, "decision": "maybe"},
        {"sales_krw": 1, "direct_cost_krw": 0, "shortage_count": 1},
        {},
    ],
)
def test_trial_inputs_accept_one_source_and_a_bounded_decision(inputs):
    with pytest.raises(InvalidValue):
        _inputs(inputs)


def test_trial_inputs_normalize_inventory_and_decision_defaults():
    assert _inputs({"shortage_count": 3, "decision": "no"}) == {
        "shortage_count": 3,
        "incomplete": False,
        "stale": False,
        "decision": "no",
    }
    assert _inputs({"sales_krw": 1, "direct_cost_krw": 0}) == {
        "sales_krw": 1,
        "direct_cost_krw": 0,
        "incomplete": False,
        "stale": False,
    }
