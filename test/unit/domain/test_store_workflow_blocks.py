"""PLAN_72 Phase 6: inventory and Decision blocks keep the same typed data-flow rules."""

import pytest
from src.domain.entities.store_workflow import (
    NODE_PARAMETERS,
    WorkflowDefinition,
    withheld_notice,
)
from src.domain.entities.store_workflow_change import change_outcome
from src.domain.errors import InvalidValue
from src.domain.services.store_workflow_checks import (
    CaseOutcome,
    assess_standard_cases,
    decision_availability_warnings,
    standard_cases,
)
from src.domain.services.store_workflow_edits import apply_edits

READ_INVENTORY = {"source": "store_inventory"}
SHORTAGE = {"operation": "inventory_shortage"}
QUESTION = {"question": "오늘 점주가 바로 확인해야 하는 재고 상황인가요?"}


def node(node_id, kind, parameters=None):
    params = NODE_PARAMETERS[kind] if parameters is None else parameters
    return {"id": node_id, "type": kind, "label": node_id, "parameters": dict(params)}


def edge(source, target, branch="next"):
    return {"id": f"e_{source}_{branch}", "source": source, "target": target, "branch": branch}


def definition(nodes, edges):
    return {
        "schema_version": 1,
        "title": "재고 부족 확인",
        "trigger": {"kind": "manual"},
        "nodes": nodes,
        "edges": edges,
    }


def inventory_flow():
    """start → read(inventory) → shortage → count_above → (yes|no) verify → notify."""
    return definition(
        [
            node("start", "start"),
            node("read", "read", READ_INVENTORY),
            node("short", "calculate", SHORTAGE),
            node("many", "condition", {"predicate": "count_above", "threshold": 2}),
            node("check", "verify"),
            node("tell", "notify"),
        ],
        [
            edge("start", "read"),
            edge("read", "short"),
            edge("short", "many"),
            edge("many", "check", "yes"),
            edge("many", "check", "no"),
            edge("check", "tell"),
        ],
    )


def decision_flow(read=READ_INVENTORY, calculate=SHORTAGE):
    """start → read → calculate → verify → decide → (yes|no) notify."""
    return definition(
        [
            node("start", "start"),
            node("read", "read", read),
            node("calc", "calculate", calculate),
            node("check", "verify"),
            node("ask", "decide", QUESTION),
            node("urgent", "notify"),
            node("later", "notify"),
        ],
        [
            edge("start", "read"),
            edge("read", "calc"),
            edge("calc", "check"),
            edge("check", "ask"),
            edge("ask", "urgent", "yes"),
            edge("ask", "later", "no"),
        ],
    )


def codes(payload):
    return {i["code"] for i in WorkflowDefinition.from_dict(payload).validation()["issues"]}


def test_inventory_and_decision_flows_are_valid_complete_graphs():
    assert WorkflowDefinition.from_dict(inventory_flow()).validation()["valid"] is True
    assert WorkflowDefinition.from_dict(decision_flow()).validation()["valid"] is True
    margin = decision_flow({"source": "store_margin"}, {"operation": "direct_cost_margin"})
    assert WorkflowDefinition.from_dict(margin).validation()["valid"] is True


@pytest.mark.parametrize(
    ("node_id", "parameters"),
    [
        ("read", {"source": "store_orders"}),
        ("read", {"source": "store_inventory", "sku": "A"}),
        ("short", {"operation": "inventory_forecast"}),
        ("many", {"predicate": "count_above", "threshold": -1}),
        ("many", {"predicate": "count_above", "threshold": 1_001}),
        ("many", {"predicate": "count_above", "threshold": 1.5}),
        ("many", {"predicate": "count_above"}),
        ("many", {"predicate": "data_complete", "threshold": 1}),
    ],
)
def test_block_parameters_reject_values_outside_the_catalog(node_id, parameters):
    payload = inventory_flow()
    next(item for item in payload["nodes"] if item["id"] == node_id)["parameters"] = parameters
    with pytest.raises(InvalidValue):
        WorkflowDefinition.from_dict(payload)


@pytest.mark.parametrize(
    "parameters",
    [{}, {"question": ""}, {"question": "가" * 201}, {"question": "확인?", "model": "x"}],
)
def test_decision_question_is_bounded_text_only(parameters):
    payload = decision_flow()
    next(item for item in payload["nodes"] if item["id"] == "ask")["parameters"] = parameters
    with pytest.raises(InvalidValue):
        WorkflowDefinition.from_dict(payload)


def test_calculations_and_conditions_require_the_matching_source():
    payload = inventory_flow()
    payload["nodes"][2]["parameters"] = {"operation": "direct_cost_margin"}
    assert "missing_input" in codes(payload)
    payload = inventory_flow()
    payload["nodes"][3]["parameters"] = {"predicate": "amount_below", "threshold": 1}
    assert "missing_input" in codes(payload)
    margin = decision_flow({"source": "store_margin"}, {"operation": "direct_cost_margin"})
    margin["nodes"].insert(
        3, node("many", "condition", {"predicate": "count_above", "threshold": 0})
    )
    margin["edges"][2] = edge("calc", "many")
    margin["edges"] += [edge("many", "check", "yes"), edge("many", "check", "no")]
    assert "missing_input" in codes(margin)


def test_decision_needs_a_calculated_result_and_both_branches():
    payload = decision_flow()
    payload["edges"][1] = edge("read", "ask")
    payload["edges"][2:4] = [edge("calc", "check")]
    assert "missing_input" in codes(payload)
    payload = decision_flow()
    payload["edges"] = [item for item in payload["edges"] if item["branch"] != "no"]
    assert "branches" in codes(payload)


def test_one_workflow_reads_one_kind_of_source():
    payload = inventory_flow()
    payload["nodes"].insert(2, node("read2", "read", {"source": "store_margin"}))
    payload["edges"][1] = edge("read", "read2")
    payload["edges"].insert(2, edge("read2", "short"))
    assert "mixed_sources" in codes(payload)


def test_manager_edits_can_add_a_decision_block_with_its_default_question():
    proposed, summary = apply_edits(
        WorkflowDefinition.from_dict(inventory_flow()),
        [
            {
                "op": "add_node",
                "node": {"id": "ask", "type": "decide", "label": "바로 알릴까"},
                "insert_after": {"source": "check", "branch": "next"},
            },
        ],
    )
    added = next(item for item in proposed.payload["nodes"] if item["id"] == "ask")
    assert added["parameters"] == NODE_PARAMETERS["decide"]
    branches = {item["branch"] for item in proposed.payload["edges"] if item["source"] == "ask"}
    assert branches == {"yes", "no"}
    assert proposed.validation()["valid"] is True
    assert summary[0].startswith("'바로 알릴까' 단계를")


def test_standard_cases_cover_shortage_boundaries_and_decision_outcomes():
    parsed = WorkflowDefinition.from_dict(inventory_flow())
    cases = {case.case_id: case for case in standard_cases(parsed)}
    assert cases["normal"].synthetic_inputs["shortage_count"] >= 0
    assert "sales_krw" not in cases["normal"].synthetic_inputs
    assert cases["at:many"].synthetic_inputs["shortage_count"] == 2
    assert cases["at:many"].expected_branches == {"many": "no"}
    assert cases["above:many"].synthetic_inputs["shortage_count"] == 3
    assert cases["above:many"].expected_branches == {"many": "yes"}

    decided = WorkflowDefinition.from_dict(decision_flow())
    cases = {case.case_id: case for case in standard_cases(decided)}
    assert cases["normal"].synthetic_inputs["decision"] == "yes"
    assert cases["normal"].expected_branches == {"ask": "yes"}
    assert cases["decision_no"].expected_branches == {"ask": "no"}
    assert cases["decision_no"].expected_status == "completed"
    assert cases["decision_unavailable"].synthetic_inputs["decision"] == "unavailable"
    assert cases["decision_unavailable"].expected_status == "withheld"


def test_unreached_decision_branch_is_a_warning_and_completed_unavailable_is_blocking():
    decided = WorkflowDefinition.from_dict(decision_flow())
    cases = standard_cases(decided)
    reached = {
        case.case_id: CaseOutcome(case.expected_status, dict(case.expected_branches))
        for case in cases
    }
    reached["decision_no"] = CaseOutcome("completed", {})
    report = assess_standard_cases(decided, cases, reached, decision_available=True)
    assert report["status"] == "warning"
    assert {item["path"] for item in report["warnings"]} == {"nodes.ask.no"}
    reached["decision_unavailable"] = CaseOutcome("completed", {"ask": "no"})
    report = assess_standard_cases(decided, cases, reached, decision_available=True)
    assert report["status"] == "blocked"
    assert any(item["code"] == "unsafe_completion" for item in report["blocking"])


def reached_as_expected(parsed):
    cases = standard_cases(parsed)
    return cases, {
        case.case_id: CaseOutcome(case.expected_status, dict(case.expected_branches))
        for case in cases
    }


def test_a_decision_branch_warns_while_this_server_cannot_use_decision():
    # PLAN_72 Phase 8: the run would withhold every result; the owner hears it before applying.
    decided = WorkflowDefinition.from_dict(decision_flow())
    cases, reached = reached_as_expected(decided)

    unavailable = assess_standard_cases(decided, cases, reached, decision_available=False)
    available = assess_standard_cases(decided, cases, reached, decision_available=True)

    assert unavailable["status"] == "warning" and unavailable["blocking"] == []
    assert [(i["code"], i["path"]) for i in unavailable["warnings"]] == [
        ("decision_not_available", "nodes.ask")
    ]
    assert "결과가 보류" in unavailable["warnings"][0]["message"]
    assert change_outcome(unavailable) == "applied"
    assert available["status"] == "passed" and available["warnings"] == []


def test_a_workflow_without_a_decision_branch_never_gets_the_decision_warning():
    parsed = WorkflowDefinition.from_dict(inventory_flow())
    cases, reached = reached_as_expected(parsed)
    report = assess_standard_cases(parsed, cases, reached, decision_available=False)
    assert report["status"] == "passed"
    assert decision_availability_warnings(parsed, decision_available=False) == []
    decided = WorkflowDefinition.from_dict(decision_flow())
    assert decision_availability_warnings(decided, decision_available=True) == []


def test_withheld_notice_names_the_actual_reason():
    margin = withheld_notice("direct_cost_margin", ["stale_evidence"])
    assert margin == "자료가 오래되었거나 빠진 내용이 있어 마진 결과를 확정하지 않았습니다."
    inventory = withheld_notice("inventory_shortage", ["incomplete_evidence"])
    assert "재고" in inventory and "마진" not in inventory
    decision = withheld_notice("inventory_shortage", ["decision_unavailable"])
    assert "Decision" in decision and "자료가 오래" not in decision
    both = withheld_notice("direct_cost_margin", ["stale_evidence", "decision_uncertain"])
    assert both == margin
