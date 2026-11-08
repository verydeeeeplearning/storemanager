"""Real app-role change-set ledger: captured base versions, CAS, replay, undo and scope."""

from datetime import date
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.entities.store_workflow import WorkflowConflict, WorkflowDefinition
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.store_workflow_changes import PostgresStoreWorkflowChanges
from src.infrastructure.persistence.store_workflows import PostgresStoreWorkflowRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.store_workflow_evaluator import SyntheticWorkflowEvaluator

from test.integration.test_store_workflow_pg import create_workflow
from test.integration.test_store_workflow_pg import workflow_env as workflow_env
from test.unit.domain.test_store_workflow import margin_definition
from test.unit.domain.test_store_workflow_edits import LOW

pytestmark = pytest.mark.integration

DAY = date(2026, 10, 25)
INSERT = [{"op": "add_node", "node": LOW, "insert_after": {"source": "n2", "branch": "next"}}]


def changes_service(env):
    return StoreWorkflowService(
        PostgresStoreWorkflowRepository(env["app"]),
        evaluator=SyntheticWorkflowEvaluator(),
        changes=PostgresStoreWorkflowChanges(env["app"]),
    )


def submit(service, identity, store, workflow, operations=INSERT, command=None):
    return service.change(
        identity,
        store,
        workflow,
        command_id=command or str(uuid4()),
        operations=operations,
        business_date=DAY,
        origin="manager",
        source_message_id=None,
    )


def test_applied_change_saves_the_draft_and_captures_base_versions(workflow_env):
    env, identity, store, _ = workflow_env
    service = changes_service(env)
    workflow = create_workflow(workflow_env)["workflow_id"]
    service.activate(
        identity,
        store,
        workflow,
        command_id=str(uuid4()),
        draft_revision=1,
        expected_active_revision=None,
        expected_control_version=0,
    )
    receipt = submit(service, identity, store, workflow)
    assert receipt["status"] == "applied"
    assert (receipt["base_draft_revision"], receipt["result_revision"]) == (1, 2)
    assert (receipt["base_active_revision"], receipt["base_control_version"]) == (1, 1)
    assert receipt["check"]["status"] == "passed"
    head = service.get(identity, store, workflow)
    assert head["draft_revision"] == 2 and head["active_revision"] == 1
    assert {node["id"] for node in head["definition"]["nodes"]} >= {"low"}
    assert head["semantic_digest"] == receipt["proposed_semantic_digest"]
    assert service.changes(identity, store, workflow)[0]["change_id"] == receipt["change_id"]


def test_blocked_change_keeps_the_draft_and_can_only_be_cancelled(workflow_env):
    env, identity, store, _ = workflow_env
    service = changes_service(env)
    workflow = create_workflow(workflow_env)["workflow_id"]
    blocked = submit(service, identity, store, workflow, [{"op": "remove_node", "node_id": "n3"}])
    assert blocked["status"] == "blocked" and blocked["result_revision"] is None
    assert blocked["check"]["blocking"]
    assert service.get(identity, store, workflow)["draft_revision"] == 1
    with pytest.raises(WorkflowConflict):
        service.undo_change(
            identity, store, workflow, blocked["change_id"], command_id=str(uuid4())
        )
    command = str(uuid4())
    cancelled = service.cancel_change(
        identity, store, workflow, blocked["change_id"], command_id=command
    )
    assert cancelled["status"] == "cancelled"
    assert (
        service.cancel_change(identity, store, workflow, blocked["change_id"], command_id=command)
        == cancelled
    )
    with pytest.raises(WorkflowConflict):
        service.cancel_change(
            identity, store, workflow, blocked["change_id"], command_id=str(uuid4())
        )


def test_gui_edit_between_read_and_save_records_a_save_failure(workflow_env):
    env, identity, store, _ = workflow_env
    service = changes_service(env)
    workflow = create_workflow(workflow_env)["workflow_id"]
    stale = service.get(identity, store, workflow)
    gui = margin_definition()
    gui["title"] = "화면에서 바꾼 이름"
    service.save_draft(
        identity, store, workflow, command_id=str(uuid4()), expected_revision=1, definition=gui
    )
    proposed = WorkflowDefinition.from_dict(stale["definition"]).to_dict()
    proposed["title"] = "대화에서 바꾼 이름"
    receipt = PostgresStoreWorkflowChanges(env["app"]).record(
        identity,
        store,
        workflow,
        command_id=str(uuid4()),
        origin="manager",
        source_message_id=None,
        base_draft_revision=1,
        operations=[{"op": "set_title", "title": "대화에서 바꾼 이름"}],
        summary=["업무 이름 변경: '대화에서 바꾼 이름'"],
        proposed_definition=proposed,
        check_report={
            "status": "passed",
            "blocking": [],
            "warnings": [],
            "cases": [],
            "semantic_digest": WorkflowDefinition.from_dict(proposed).semantic_digest,
        },
        outcome="applied",
    )
    assert receipt["status"] == "save_failed"
    assert receipt["failure_code"] == "draft_changed"
    head = service.get(identity, store, workflow)
    assert (head["draft_revision"], head["title"]) == (2, "화면에서 바꾼 이름")


def test_same_command_replays_and_a_different_request_conflicts(workflow_env):
    env, identity, store, _ = workflow_env
    service = changes_service(env)
    workflow = create_workflow(workflow_env)["workflow_id"]
    command = str(uuid4())
    first = submit(service, identity, store, workflow, command=command)
    assert submit(service, identity, store, workflow, command=command) == first
    assert len(service.revisions(identity, store, workflow)) == 2
    with pytest.raises(WorkflowConflict):
        submit(
            service,
            identity,
            store,
            workflow,
            [{"op": "set_title", "title": "다른 요청"}],
            command=command,
        )


def test_undo_restores_the_base_definition_as_a_new_revision_and_keeps_history(workflow_env):
    env, identity, store, _ = workflow_env
    service = changes_service(env)
    created = create_workflow(workflow_env)
    workflow = created["workflow_id"]
    applied = submit(service, identity, store, workflow)
    command = str(uuid4())
    undone = service.undo_change(
        identity, store, workflow, applied["change_id"], command_id=command
    )
    assert undone["status"] == "undone" and undone["undo_revision"] == 3
    head = service.get(identity, store, workflow)
    assert head["draft_revision"] == 3
    assert head["semantic_digest"] == created["semantic_digest"]
    assert [row["revision"] for row in service.revisions(identity, store, workflow)] == [3, 2, 1]
    assert (
        service.undo_change(identity, store, workflow, applied["change_id"], command_id=command)
        == undone
    )
    later = submit(service, identity, store, workflow)
    service.save_draft(
        identity,
        store,
        workflow,
        command_id=str(uuid4()),
        expected_revision=later["result_revision"],
        definition=margin_definition(),
    )
    with pytest.raises(WorkflowConflict):
        service.undo_change(identity, store, workflow, later["change_id"], command_id=str(uuid4()))


def test_other_store_and_tenant_cannot_read_or_write_change_sets(workflow_env):
    env, identity, store, _ = workflow_env
    service = changes_service(env)
    workflow = create_workflow(workflow_env)["workflow_id"]
    receipt = submit(service, identity, store, workflow)
    with pytest.raises(PermissionDenied):
        service.changes(identity, env["seeds"]["store_b"], workflow)
    with env["app"]() as conn:
        GucTenantScope(env["seeds"]["tenant_b"]).apply(conn)
        assert conn.execute("SELECT change_id FROM store_workflow_change_sets").fetchall() == []
    with env["app"]() as conn:
        GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
        with pytest.raises(InsufficientPrivilege):
            conn.execute(
                "DELETE FROM store_workflow_change_sets WHERE change_id=%s", (receipt["change_id"],)
            )
