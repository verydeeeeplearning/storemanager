"""The shared authoring service runs server-generated cases through the evaluator port."""

from copy import deepcopy
from datetime import date

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.entities.store_workflow import (
    WorkflowConflict,
    WorkflowDefinition,
    WorkflowUnavailable,
)
from src.domain.errors import PermissionDenied

from test.unit.domain.test_store_workflow import margin_definition
from test.unit.domain.test_store_workflow_blocks import decision_flow
from test.unit.domain.test_store_workflow_checks import threshold_definition

STORE = "22222222-2222-4222-8222-222222222222"
WORKFLOW = "33333333-3333-4333-8333-333333333333"
OWNER = ProductIdentity(
    tenant_id="11111111-1111-1111-1111-111111111111",
    actor_id="00000000-0000-4000-8000-0000000000a1",
    role="owner",
    store_id=STORE,
)
DAY = date(2026, 10, 25)


class Repository:
    def __init__(self, head: dict, revisions: dict[int, dict] | None = None) -> None:
        self.head = head
        self.revisions = revisions or {}

    def get(self, identity, store_id, workflow_id, *, active=False):
        definition = WorkflowDefinition.from_dict(self.head)
        return {
            "workflow_id": workflow_id,
            "draft_revision": 3,
            "definition": definition.to_dict(),
            "semantic_digest": definition.semantic_digest,
            "validation": definition.validation(),
        }

    def revision(self, identity, store_id, workflow_id, revision):
        if revision not in self.revisions:
            raise WorkflowConflict("missing revision")
        definition = WorkflowDefinition.from_dict(self.revisions[revision])
        return {"definition": definition.to_dict(), "semantic_digest": definition.semantic_digest}


class Evaluator:
    """Answers like the real node semantics: bad data withholds, conditions use the margin."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def evaluate(self, definition, *, synthetic_inputs, business_date):
        self.calls.append(
            {
                "definition": deepcopy(definition),
                "inputs": dict(synthetic_inputs),
                "day": business_date,
            }
        )
        bad = synthetic_inputs["incomplete"] or synthetic_inputs["stale"]
        margin = synthetic_inputs["sales_krw"] - synthetic_inputs["direct_cost_krw"]
        branches = {
            node["id"]: "yes" if not bad and margin < node["parameters"]["threshold"] else "no"
            for node in definition["nodes"]
            if node["type"] == "condition" and node["parameters"]["predicate"] == "amount_below"
        }
        return {
            "status": "withheld" if bad else "completed",
            "branches": branches,
            "error_code": None,
        }


def service(repository, evaluator=None):
    return StoreWorkflowService(repository, evaluator=evaluator)


def test_check_runs_every_standard_case_on_the_requested_revision():
    evaluator = Evaluator()
    report = service(Repository(threshold_definition()), evaluator).check(
        OWNER, STORE, WORKFLOW, draft_revision=3, business_date=DAY
    )
    assert report["status"] == "passed"
    assert report["draft_revision"] == 3
    assert len(evaluator.calls) == len(report["cases"]) == 5
    assert {call["day"] for call in evaluator.calls} == {DAY}


def test_check_uses_the_immutable_revision_when_the_draft_moved_on():
    evaluator = Evaluator()
    older = threshold_definition(10_000)
    report = service(Repository(margin_definition(), {2: older}), evaluator).check(
        OWNER, STORE, WORKFLOW, draft_revision=2, business_date=DAY
    )
    assert report["draft_revision"] == 2
    assert report["semantic_digest"] == WorkflowDefinition.from_dict(older).semantic_digest
    assert {node["id"] for node in evaluator.calls[0]["definition"]["nodes"]} >= {"low"}


def test_invalid_structure_blocks_without_calling_the_evaluator():
    evaluator = Evaluator()
    broken = margin_definition()
    broken["edges"].pop()
    report = service(Repository(broken), evaluator).check(
        OWNER, STORE, WORKFLOW, draft_revision=3, business_date=DAY
    )
    assert report["status"] == "blocked"
    assert evaluator.calls == []


def test_evaluator_errors_become_failed_cases_instead_of_crashing():
    class Broken(Evaluator):
        def evaluate(self, definition, *, synthetic_inputs, business_date):
            if synthetic_inputs["stale"]:
                raise RuntimeError("graph failed")
            return super().evaluate(
                definition, synthetic_inputs=synthetic_inputs, business_date=business_date
            )

    report = service(Repository(margin_definition()), Broken()).check(
        OWNER, STORE, WORKFLOW, draft_revision=3, business_date=DAY
    )
    assert [(item["code"], item["case_id"]) for item in report["blocking"]] == [
        ("case_failed", "stale")
    ]


def test_check_requires_an_evaluator_and_management_role():
    with pytest.raises(WorkflowUnavailable):
        service(Repository(margin_definition())).check(
            OWNER, STORE, WORKFLOW, draft_revision=3, business_date=DAY
        )
    staff = ProductIdentity(OWNER.tenant_id, OWNER.actor_id, "staff", STORE)
    with pytest.raises(PermissionDenied):
        service(Repository(margin_definition()), Evaluator()).check(
            staff, STORE, WORKFLOW, draft_revision=3, business_date=DAY
        )


class DecidingEvaluator(Evaluator):
    """Also answers Decision steps from the synthetic answer, as the real evaluator does."""

    def evaluate(self, definition, *, synthetic_inputs, business_date):
        result = super().evaluate(
            definition, synthetic_inputs=synthetic_inputs, business_date=business_date
        )
        answer = synthetic_inputs.get("decision", "yes")
        bad = synthetic_inputs["incomplete"] or synthetic_inputs["stale"]
        for node in definition["nodes"]:
            if node["type"] == "decide":
                result["branches"][node["id"]] = "yes" if answer == "yes" and not bad else "no"
        if answer == "unavailable":
            result["status"] = "withheld"
        return result


class Listing(Repository):
    def page(self, identity, store_id):
        return []


MARGIN_DECISION = decision_flow({"source": "store_margin"}, {"operation": "direct_cost_margin"})


def test_check_warns_on_decision_branches_while_this_server_cannot_use_decision():
    def checked(available):
        return StoreWorkflowService(
            Repository(MARGIN_DECISION),
            evaluator=DecidingEvaluator(),
            decision_available=available,
        ).check(OWNER, STORE, WORKFLOW, draft_revision=3, business_date=DAY)

    unavailable, available = checked(lambda: False), checked(lambda: True)

    assert unavailable["status"] == "warning"
    assert [(i["code"], i["path"]) for i in unavailable["warnings"]] == [
        ("decision_not_available", "nodes.ask")
    ]
    assert available["status"] == "passed"


def test_an_unwired_decision_supplier_counts_as_unavailable():
    # The engine without a Decision port withholds, so an unknown supplier must warn too.
    report = service(Repository(MARGIN_DECISION), DecidingEvaluator()).check(
        OWNER, STORE, WORKFLOW, draft_revision=3, business_date=DAY
    )
    assert "decision_not_available" in {item["code"] for item in report["warnings"]}


def test_capabilities_and_notices_follow_the_decision_supplier():
    on = StoreWorkflowService(Listing(MARGIN_DECISION), decision_available=lambda: True)
    off = StoreWorkflowService(Listing(MARGIN_DECISION))

    assert on.capabilities(OWNER, STORE)["decision_available"] is True
    assert off.capabilities(OWNER, STORE)["decision_available"] is False
    assert on.decision_notices(MARGIN_DECISION) == []
    assert [item["path"] for item in off.decision_notices(MARGIN_DECISION)] == ["nodes.ask"]
    assert off.decision_notices(margin_definition()) == []


def test_check_rejects_a_revision_that_does_not_exist():
    with pytest.raises(WorkflowConflict):
        service(Repository(margin_definition()), Evaluator()).check(
            OWNER, STORE, WORKFLOW, draft_revision=9, business_date=DAY
        )
