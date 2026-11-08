"""Server-generated standard cases decide whether a draft is safe to apply (PLAN_72 Phase 1)."""

from copy import deepcopy

import pytest
from src.domain.entities.store_workflow import WorkflowDefinition
from src.domain.services.store_workflow_checks import (
    CaseOutcome,
    assess_standard_cases,
    standard_cases,
)

from test.unit.domain.test_store_workflow import margin_definition


def threshold_definition(threshold: int = 50_000) -> dict:
    definition = margin_definition()
    definition["nodes"].insert(
        3,
        {
            "id": "low",
            "type": "condition",
            "label": "마진이 낮은가",
            "parameters": {"predicate": "amount_below", "threshold": threshold},
        },
    )
    definition["edges"] = [
        {"id": "e0", "source": "n0", "target": "n1", "branch": "next"},
        {"id": "e1", "source": "n1", "target": "n2", "branch": "next"},
        {"id": "e2", "source": "n2", "target": "low", "branch": "next"},
        {"id": "e3", "source": "low", "target": "n3", "branch": "yes"},
        {"id": "e4", "source": "low", "target": "n3", "branch": "no"},
        {"id": "e5", "source": "n3", "target": "n4", "branch": "next"},
    ]
    return definition


def outcomes_as_expected(cases):
    return {
        case.case_id: CaseOutcome(
            status=case.expected_status,
            branches=dict(case.expected_branches),
        )
        for case in cases
    }


def test_standard_cases_cover_normal_missing_and_stale_data():
    cases = standard_cases(WorkflowDefinition.from_dict(margin_definition()))
    by_id = {case.case_id: case for case in cases}
    assert set(by_id) == {"normal", "incomplete", "stale"}
    assert by_id["normal"].expected_status == "completed"
    assert by_id["incomplete"].synthetic_inputs["incomplete"] is True
    assert by_id["stale"].synthetic_inputs["stale"] is True
    assert {by_id[key].expected_status for key in ("incomplete", "stale")} == {"withheld"}
    for case in cases:
        assert case.label.strip()


@pytest.mark.parametrize(
    ("threshold", "below", "at"),
    [
        (
            50_000,
            {"sales_krw": 49_999, "direct_cost_krw": 0},
            {"sales_krw": 50_000, "direct_cost_krw": 0},
        ),
        (0, {"sales_krw": 0, "direct_cost_krw": 1}, {"sales_krw": 0, "direct_cost_krw": 0}),
    ],
)
def test_amount_conditions_add_boundary_cases(threshold, below, at):
    cases = {
        case.case_id: case
        for case in standard_cases(WorkflowDefinition.from_dict(threshold_definition(threshold)))
    }
    assert {"below:low", "at:low"} <= set(cases)
    for case_id, expected_inputs, branch in (("below:low", below, "yes"), ("at:low", at, "no")):
        case = cases[case_id]
        assert {key: case.synthetic_inputs[key] for key in expected_inputs} == expected_inputs
        assert case.synthetic_inputs["incomplete"] is False
        assert case.synthetic_inputs["stale"] is False
        assert case.expected_status == "completed"
        assert dict(case.expected_branches) == {"low": branch}


def test_matching_outcomes_pass_without_issues():
    definition = WorkflowDefinition.from_dict(threshold_definition())
    cases = standard_cases(definition)
    report = assess_standard_cases(
        definition, cases, outcomes_as_expected(cases), decision_available=True
    )
    assert report["status"] == "passed"
    assert report["blocking"] == []
    assert report["warnings"] == []
    assert len(report["cases"]) == len(cases)
    assert report["semantic_digest"] == definition.semantic_digest


def test_completion_with_missing_or_stale_data_blocks():
    definition = WorkflowDefinition.from_dict(margin_definition())
    cases = standard_cases(definition)
    outcomes = outcomes_as_expected(cases)
    outcomes["stale"] = CaseOutcome(status="completed", branches={})
    report = assess_standard_cases(definition, cases, outcomes, decision_available=True)
    assert report["status"] == "blocked"
    assert [(item["code"], item["case_id"]) for item in report["blocking"]] == [
        ("unsafe_completion", "stale")
    ]


def test_normal_data_that_never_completes_blocks():
    definition = WorkflowDefinition.from_dict(margin_definition())
    cases = standard_cases(definition)
    outcomes = outcomes_as_expected(cases)
    outcomes["normal"] = CaseOutcome(status="withheld", branches={})
    report = assess_standard_cases(definition, cases, outcomes, decision_available=True)
    assert report["status"] == "blocked"
    assert report["blocking"][0]["code"] == "normal_not_completed"


def test_failed_case_and_unexpected_branch_block():
    definition = WorkflowDefinition.from_dict(threshold_definition())
    cases = standard_cases(definition)
    outcomes = outcomes_as_expected(cases)
    outcomes["normal"] = CaseOutcome(status="failed", branches={}, error_code="KeyError")
    outcomes["at:low"] = CaseOutcome(status="completed", branches={"low": "yes"})
    codes = {
        item["code"]
        for item in assess_standard_cases(definition, cases, outcomes, decision_available=True)[
            "blocking"
        ]
    }
    assert codes == {"case_failed", "branch_mismatch"}


def test_branch_no_case_reaches_is_a_warning_not_a_block():
    definition = margin_definition()
    definition["nodes"].insert(
        2,
        {
            "id": "ok",
            "type": "condition",
            "label": "자료가 충분한가",
            "parameters": {"predicate": "data_complete"},
        },
    )
    definition["edges"] = [
        {"id": "e0", "source": "n0", "target": "n1", "branch": "next"},
        {"id": "e1", "source": "n1", "target": "ok", "branch": "next"},
        {"id": "e2", "source": "ok", "target": "n2", "branch": "yes"},
        {"id": "e3", "source": "ok", "target": "n2", "branch": "no"},
        {"id": "e4", "source": "n2", "target": "n3", "branch": "next"},
        {"id": "e5", "source": "n3", "target": "n4", "branch": "next"},
    ]
    parsed = WorkflowDefinition.from_dict(definition)
    cases = standard_cases(parsed)
    outcomes = {
        case.case_id: CaseOutcome(status=case.expected_status, branches={"ok": "yes"})
        for case in cases
    }
    report = assess_standard_cases(parsed, cases, outcomes, decision_available=True)
    assert report["status"] == "warning"
    assert report["blocking"] == []
    assert [(item["code"], item["path"]) for item in report["warnings"]] == [
        ("untested_branch", "nodes.ok.no")
    ]


def test_structural_issues_block_without_running_cases():
    definition = deepcopy(margin_definition())
    definition["edges"].pop()
    parsed = WorkflowDefinition.from_dict(definition)
    report = assess_standard_cases(parsed, (), {}, decision_available=True)
    assert report["status"] == "blocked"
    assert report["cases"] == []
    assert {item["code"] for item in report["blocking"]} == {
        issue["code"] for issue in parsed.validation()["issues"]
    }


def test_missing_outcome_is_reported_as_a_failed_case():
    definition = WorkflowDefinition.from_dict(margin_definition())
    cases = standard_cases(definition)
    outcomes = outcomes_as_expected(cases)
    del outcomes["incomplete"]
    report = assess_standard_cases(definition, cases, outcomes, decision_available=True)
    assert [(item["code"], item["case_id"]) for item in report["blocking"]] == [
        ("case_failed", "incomplete")
    ]
