"""The service turns edit operations into a checked change set before anything is stored."""

from datetime import date

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.entities.store_workflow import WorkflowDefinition, WorkflowUnavailable
from src.domain.errors import InvalidValue, PermissionDenied

from test.unit.application.test_store_workflow_checks_service import (
    OWNER,
    STORE,
    WORKFLOW,
    Evaluator,
    Repository,
)
from test.unit.domain.test_store_workflow import margin_definition
from test.unit.domain.test_store_workflow_edits import LOW

DAY = date(2026, 10, 25)
COMMAND = "44444444-4444-4444-8444-444444444444"
CHANGE = "55555555-5555-4555-8555-555555555555"
MESSAGE = "66666666-6666-4666-8666-666666666666"
INSERT = [{"op": "add_node", "node": LOW, "insert_after": {"source": "n2", "branch": "next"}}]


class Changes:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def replay(self, identity, store_id, workflow_id, **kwargs):
        return None

    def record(self, identity, store_id, workflow_id, **kwargs):
        self.calls.append(("record", {"store_id": store_id, "workflow_id": workflow_id, **kwargs}))
        return {"change_id": CHANGE, "status": kwargs["outcome"]}

    def cancel(self, identity, store_id, workflow_id, change_id, *, command_id):
        self.calls.append(("cancel", {"change_id": change_id, "command_id": command_id}))
        return {"change_id": change_id, "status": "cancelled"}

    def undo(self, identity, store_id, workflow_id, change_id, *, command_id):
        self.calls.append(("undo", {"change_id": change_id, "command_id": command_id}))
        return {"change_id": change_id, "status": "undone"}

    def list(self, identity, store_id, workflow_id):
        return []


def service(changes=None, evaluator=None):
    return StoreWorkflowService(
        Repository(margin_definition()),
        evaluator=Evaluator() if evaluator is None else evaluator,
        changes=changes,
    )


def change(target, operations=INSERT, identity=OWNER):
    return target.change(
        identity,
        STORE,
        WORKFLOW,
        command_id=COMMAND,
        operations=operations,
        business_date=DAY,
        origin="manager",
        source_message_id=MESSAGE,
    )


def test_clean_edit_is_checked_then_recorded_as_applied():
    changes = Changes()
    evaluator = Evaluator()
    receipt = change(service(changes, evaluator))
    assert receipt == {"change_id": CHANGE, "status": "applied"}
    [(kind, recorded)] = changes.calls
    assert kind == "record"
    assert recorded["base_draft_revision"] == 3
    assert recorded["outcome"] == "applied"
    assert recorded["check_report"]["status"] == "passed"
    assert recorded["summary"] == ["'마진이 낮은가' 단계를 'calculate' 다음에 추가"]
    assert recorded["operations"] == INSERT
    assert recorded["origin"] == "manager" and recorded["source_message_id"] == MESSAGE
    proposed = WorkflowDefinition.from_dict(recorded["proposed_definition"])
    assert recorded["check_report"]["semantic_digest"] == proposed.semantic_digest
    # Every check case ran on the proposed definition, not on the stored draft.
    assert {node["id"] for call in evaluator.calls for node in call["definition"]["nodes"]} >= {
        "low"
    }


def test_edit_that_breaks_the_graph_is_recorded_as_blocked_without_evaluation():
    changes = Changes()
    evaluator = Evaluator()
    change(service(changes, evaluator), [{"op": "remove_node", "node_id": "n3"}])
    [(_, recorded)] = changes.calls
    assert recorded["outcome"] == "blocked"
    assert recorded["check_report"]["blocking"]
    assert evaluator.calls == []


def test_invalid_operations_and_roles_record_nothing():
    changes = Changes()
    with pytest.raises(InvalidValue):
        change(service(changes), [{"op": "rewrite_everything"}])
    staff = ProductIdentity(OWNER.tenant_id, OWNER.actor_id, "staff", STORE)
    with pytest.raises(PermissionDenied):
        change(service(changes), identity=staff)
    with pytest.raises(InvalidValue):
        service(changes).change(
            OWNER,
            STORE,
            WORKFLOW,
            command_id=COMMAND,
            operations=INSERT,
            business_date=DAY,
            origin="somewhere",
        )
    assert changes.calls == []


def test_change_requires_the_ledger_and_the_evaluator():
    with pytest.raises(WorkflowUnavailable):
        change(service(None))
    target = StoreWorkflowService(Repository(margin_definition()), changes=Changes())
    with pytest.raises(WorkflowUnavailable):
        change(target)


def test_cancel_and_undo_delegate_with_normalized_ids():
    changes = Changes()
    target = service(changes)
    assert (
        target.cancel_change(OWNER, STORE, WORKFLOW, CHANGE.upper(), command_id=COMMAND)["status"]
        == "cancelled"
    )
    assert (
        target.undo_change(OWNER, STORE, WORKFLOW, CHANGE, command_id=COMMAND)["status"] == "undone"
    )
    assert [call[1]["change_id"] for call in changes.calls] == [CHANGE, CHANGE]
    with pytest.raises(InvalidValue):
        target.undo_change(OWNER, STORE, WORKFLOW, "not-a-uuid", command_id=COMMAND)


def test_expected_revision_edits_the_revision_the_owner_saw_and_keeps_it_as_base():
    changes = Changes()
    older = margin_definition()
    older["title"] = "점주가 본 버전"
    target = StoreWorkflowService(
        Repository(margin_definition(), {2: older}), evaluator=Evaluator(), changes=changes
    )
    target.change(
        OWNER,
        STORE,
        WORKFLOW,
        command_id=COMMAND,
        operations=[{"op": "update_node", "node_id": "n4", "label": "앱 알림"}],
        business_date=DAY,
        origin="manager",
        expected_draft_revision=2,
    )
    [(_, recorded)] = changes.calls
    # The adapter compares this base with the locked head and records a save failure.
    assert recorded["base_draft_revision"] == 2
    assert recorded["proposed_definition"]["title"] == "점주가 본 버전"
