"""Standard checks run the live node semantics on synthetic data without any persistence."""

from datetime import date

import pytest
from src.domain.entities.store_workflow import WorkflowDefinition
from src.domain.errors import InvalidValue
from src.domain.services.store_workflow_checks import (
    CaseOutcome,
    assess_standard_cases,
    standard_cases,
)
from src.infrastructure.runtime.store_workflow_evaluator import SyntheticWorkflowEvaluator

from test.unit.domain.test_store_workflow import margin_definition
from test.unit.domain.test_store_workflow_checks import threshold_definition

DAY = date(2026, 10, 25)


def evaluate(definition, **inputs):
    return SyntheticWorkflowEvaluator().evaluate(
        definition,
        synthetic_inputs={
            "sales_krw": 100_000,
            "direct_cost_krw": 30_000,
            "incomplete": False,
            "stale": False,
            **inputs,
        },
        business_date=DAY,
    )


def test_complete_data_completes_and_bad_data_is_withheld():
    assert evaluate(margin_definition()) == {
        "status": "completed",
        "branches": {},
        "error_code": None,
    }
    assert evaluate(margin_definition(), incomplete=True)["status"] == "withheld"
    assert evaluate(margin_definition(), stale=True)["status"] == "withheld"


@pytest.mark.parametrize(("sales", "branch"), [(49_999, "yes"), (50_000, "no")])
def test_amount_condition_reports_the_branch_it_took(sales, branch):
    result = evaluate(threshold_definition(), sales_krw=sales, direct_cost_krw=0)
    assert result == {"status": "completed", "branches": {"low": branch}, "error_code": None}


def test_bad_data_takes_the_no_branch_of_an_amount_condition():
    result = evaluate(threshold_definition(), sales_krw=0, direct_cost_krw=0, stale=True)
    assert result["status"] == "withheld"
    assert result["branches"] == {"low": "no"}


def test_invalid_definition_is_refused_before_execution():
    broken = margin_definition()
    broken["edges"].pop()
    with pytest.raises(InvalidValue):
        evaluate(broken)


@pytest.mark.parametrize("definition", [margin_definition(), threshold_definition(0)])
def test_real_node_semantics_pass_every_standard_case(definition):
    parsed = WorkflowDefinition.from_dict(definition)
    cases = standard_cases(parsed)
    outcomes = {}
    for case in cases:
        raw = SyntheticWorkflowEvaluator().evaluate(
            parsed.to_dict(), synthetic_inputs=dict(case.synthetic_inputs), business_date=DAY
        )
        outcomes[case.case_id] = CaseOutcome(raw["status"], raw["branches"], raw["error_code"])
    report = assess_standard_cases(parsed, cases, outcomes, decision_available=True)
    assert report["status"] == "passed", report
