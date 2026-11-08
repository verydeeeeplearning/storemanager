"""Chat edits go through the change-set ledger; the model never supplies version values."""

from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.entities.store_workflow import WorkflowConflict
from src.domain.errors import InvalidValue
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_workflow_commands import (
    PostgresManagerWorkflowCommands,
)
from src.infrastructure.persistence.store_workflows import PostgresStoreWorkflowRepository

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_workflow_commands_pg import command, follow_up
from test.integration.test_manager_workflow_commands_pg import (
    workflow_message as workflow_message,
)
from test.unit.domain.test_store_workflow import margin_definition
from test.unit.domain.test_store_workflow_blocks import decision_flow
from test.unit.domain.test_store_workflow_edits import LOW

pytestmark = pytest.mark.integration

INSERT = [{"op": "add_node", "node": LOW, "insert_after": {"source": "n2", "branch": "next"}}]


def created_workflow(workflow_message):
    env, wakeups, context, commands, body = workflow_message
    workflow = command(commands, context, body, action="create", definition=margin_definition())[
        "workflow"
    ]
    PostgresManagerAgentMessages(wakeups).publish_answer(context, "업무를 저장했습니다.", "saved")
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed' WHERE run_id=%s", (context.identity.run_id,)
    )
    return workflow


def gui(workflow_message):
    env, _, context, _, _ = workflow_message
    access = env["access"]
    identity = ProductIdentity(
        access.tenant_id, access.actor_id, access.role, context.identity.store_id
    )
    return identity, StoreWorkflowService(PostgresStoreWorkflowRepository(env["app"]))


def finish(workflow_message, context):
    env, wakeups, _, _, _ = workflow_message
    PostgresManagerAgentMessages(wakeups).publish_answer(context, "처리했습니다.", str(uuid4()))
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed' WHERE run_id=%s", (context.identity.run_id,)
    )


def test_chat_edit_applies_a_checked_change_without_version_arguments(workflow_message):
    env, _, _, commands, _ = workflow_message
    workflow = created_workflow(workflow_message)
    text = "마진이 낮은지 확인하는 조건을 추가해 주세요."
    context = follow_up(workflow_message, text, workflow["workflow_id"], 1)
    receipt = command(commands, context, text, action="edit", operations=INSERT)
    assert receipt["outcome"] == "changed"
    assert receipt["change"]["status"] == "applied"
    assert receipt["change"]["draft_revision"] == 2
    assert receipt["change"]["check"]["status"] == "passed"
    assert receipt["change"]["summary"] == ["'마진이 낮은가' 단계를 'calculate' 다음에 추가"]
    identity, service = gui(workflow_message)
    head = service.get(identity, context.identity.store_id, workflow["workflow_id"])
    assert head["draft_revision"] == 2 and head["active_revision"] is None
    row = (
        env["admin"]
        .execute("SELECT source_message_id,origin FROM store_workflow_change_sets")
        .fetchone()
    )
    assert str(row["source_message_id"]) == context.identity.authority_context["manager_message_id"]
    assert row["origin"] == "manager"
    # A retried tool call with a new call id replays the same change set.
    again = command(
        commands, context, text, action="edit", operations=INSERT, tool_call_id="retried-call"
    )
    assert again["change"]["change_id"] == receipt["change"]["change_id"]
    assert len(service.revisions(identity, context.identity.store_id, workflow["workflow_id"])) == 2


def test_gui_edit_after_the_message_is_kept_and_the_chat_edit_is_a_save_failure(workflow_message):
    _, _, _, commands, _ = workflow_message
    workflow = created_workflow(workflow_message)
    text = "업무 이름을 새 마감 점검으로 바꿔 주세요."
    context = follow_up(workflow_message, text, workflow["workflow_id"], 1)
    identity, service = gui(workflow_message)
    changed = margin_definition()
    changed["title"] = "화면에서 먼저 고친 이름"
    service.save_draft(
        identity,
        context.identity.store_id,
        workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=1,
        definition=changed,
    )
    receipt = command(
        commands,
        context,
        text,
        action="edit",
        operations=[{"op": "set_title", "title": "새 마감 점검"}],
    )
    assert receipt["outcome"] == "save_failed"
    assert receipt["change"]["failure_code"] == "draft_changed"
    head = service.get(identity, context.identity.store_id, workflow["workflow_id"])
    assert head["title"] == "화면에서 먼저 고친 이름"


def test_blocked_edit_is_never_activated_and_can_be_left_as_is(workflow_message):
    _, _, _, commands, _ = workflow_message
    workflow = created_workflow(workflow_message)
    text = "결과 확인 단계를 지우고 적용해 주세요."
    context = follow_up(workflow_message, text, workflow["workflow_id"], 1)
    receipt = command(
        commands, context, text, action="edit", operations=[{"op": "remove_node", "node_id": "n3"}]
    )
    assert receipt["outcome"] == "blocked"
    assert receipt["change"]["check"]["blocking"]
    with pytest.raises(InvalidValue, match="막힌"):
        command(commands, context, text, action="activate")
    cancelled = command(commands, context, text, action="cancel")
    assert cancelled["outcome"] == "cancelled"
    identity, service = gui(workflow_message)
    head = service.get(identity, context.identity.store_id, workflow["workflow_id"])
    assert head["draft_revision"] == 1 and head["state"] == "draft"


def test_activation_needs_an_explicit_request_in_the_message(workflow_message):
    _, _, _, commands, _ = workflow_message
    workflow = created_workflow(workflow_message)
    text = "마진 조건만 추가해 주세요."
    context = follow_up(workflow_message, text, workflow["workflow_id"], 1)
    command(commands, context, text, action="edit", operations=INSERT)
    with pytest.raises(InvalidValue, match="적용"):
        command(commands, context, text, action="activate")


def test_activation_uses_the_versions_captured_when_the_message_first_changed(workflow_message):
    _, _, _, commands, _ = workflow_message
    workflow = created_workflow(workflow_message)
    text = "마진이 낮은지 확인하는 조건을 추가하고 적용해 주세요."
    context = follow_up(workflow_message, text, workflow["workflow_id"], 1)
    command(commands, context, text, action="edit", operations=INSERT)
    identity, service = gui(workflow_message)
    # The owner applies the new draft from the screen before the manager does.
    service.activate(
        identity,
        context.identity.store_id,
        workflow["workflow_id"],
        command_id=str(uuid4()),
        draft_revision=2,
        expected_active_revision=None,
        expected_control_version=0,
    )
    with pytest.raises(WorkflowConflict):
        command(commands, context, text, action="activate")


def test_activation_after_a_clear_request_applies_the_changed_revision(workflow_message):
    _, _, _, commands, _ = workflow_message
    workflow = created_workflow(workflow_message)
    text = "마진이 낮은지 확인하는 조건을 추가하고 적용해 주세요."
    context = follow_up(workflow_message, text, workflow["workflow_id"], 1)
    command(commands, context, text, action="edit", operations=INSERT)
    activated = command(commands, context, text, action="activate")
    assert activated["outcome"] == "activated"
    assert activated["workflow"]["active_revision"] == 2
    assert activated["workflow"]["state"] == "active"


@pytest.mark.parametrize("available", [False, True])
def test_activating_a_decision_branch_tells_the_owner_while_decision_is_unavailable(
    workflow_message, available
):
    # PLAN_72 Phase 8: activation is allowed; the receipt carries the notice the owner must hear.
    env, wakeups, context, _, body = workflow_message
    commands = PostgresManagerWorkflowCommands(wakeups, None, decision_available=lambda: available)
    margin_decision = decision_flow({"source": "store_margin"}, {"operation": "direct_cost_margin"})
    workflow = command(commands, context, body, action="create", definition=margin_decision)[
        "workflow"
    ]
    finish(workflow_message, context)
    text = "이 업무를 운영에 적용해 주세요."
    later = follow_up(workflow_message, text, workflow["workflow_id"], 1)

    status = command(commands, later, text, action="status")
    activated = command(commands, later, text, action="activate")

    assert status["capabilities"]["decision_available"] is available
    assert activated["outcome"] == "activated"
    assert activated["workflow"]["state"] == "active"
    if available:
        assert "notices" not in activated
    else:
        assert [(item["code"], item["path"]) for item in activated["notices"]] == [
            ("decision_not_available", "nodes.ask")
        ]


def test_undo_in_a_later_message_restores_the_previous_definition(workflow_message):
    _, _, _, commands, _ = workflow_message
    workflow = created_workflow(workflow_message)
    text = "마진이 낮은지 확인하는 조건을 추가해 주세요."
    context = follow_up(workflow_message, text, workflow["workflow_id"], 1)
    command(commands, context, text, action="edit", operations=INSERT)
    finish(workflow_message, context)
    undo_text = "방금 바꾼 내용을 되돌려 주세요."
    later = follow_up(workflow_message, undo_text, workflow["workflow_id"], 2)
    undone = command(commands, later, undo_text, action="undo")
    assert undone["outcome"] == "undone"
    assert undone["change"]["draft_revision"] == 3
    identity, service = gui(workflow_message)
    head = service.get(identity, later.identity.store_id, workflow["workflow_id"])
    assert head["semantic_digest"] == workflow["semantic_digest"]
    status = command(commands, later, undo_text, action="status")
    assert status["recent_changes"][0]["status"] == "undone"
