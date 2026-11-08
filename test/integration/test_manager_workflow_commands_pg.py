"""Chat and GUI share committed versions; stale messages cannot overwrite GUI changes."""

import json
from datetime import UTC, datetime
from importlib.metadata import version
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.store_workflow import WorkflowConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.manager_operational_terminal import (
    PublishedAnswerEndMiddleware,
)
from src.infrastructure.agents.middleware.manager_tool_policy import ManagerServiceToolMiddleware
from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool
from src.infrastructure.agents.tools.manager_workflow import build_manager_workflow_tool
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_workflow_commands import (
    PostgresManagerWorkflowCommands,
    trial_model_receipt,
)
from src.infrastructure.persistence.store_workflow_trials import PostgresStoreWorkflowTrials
from src.infrastructure.persistence.store_workflows import PostgresStoreWorkflowRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_wakeup_pg import ensure
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_message_processing_pg import claim
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, tool_call_message
from test.unit.domain.test_store_workflow import margin_definition

pytestmark = pytest.mark.integration


@pytest.fixture
def workflow_message(proposed_env):
    repository, context, env, _, _ = proposed_env
    wakeups = repository._wakeups
    access = env["access"]
    rows = env["repo"].messages(
        env["conversation"].conversation_id,
        access,
        after_sequence=0,
        high_watermark=1,
        limit=1,
        now=datetime.now(UTC),
    )
    body = env["repo"].read_content(rows[0].content.body_ref, access, now=datetime.now(UTC))
    commands = PostgresManagerWorkflowCommands(wakeups, None)
    return env, wakeups, context, commands, body


def command(commands, context, body, **options):
    return commands.command(
        context,
        source_quote=body,
        definition=options.pop("definition", None),
        tool_call_id=options.pop("tool_call_id", "workflow-call"),
        assert_runnable=lambda: None,
        **options,
    )


def follow_up(workflow_message, text, workflow_id, revision):
    """A later owner message that selects the workflow at the revision the owner saw."""
    env, wakeups, context, _, _ = workflow_message
    access, store = env["access"], context.identity.store_id
    conversation = env["repo"].load(
        env["conversation"].conversation_id, access, now=datetime.now(UTC)
    )
    receipt = env["repo"].append_text(
        conversation.conversation_id,
        access,
        text,
        client_message_id=str(uuid4()),
        expected_version=conversation.version,
        idempotency_key=str(uuid4()),
        request_hash=uuid4().hex * 2,
        now=datetime.now(UTC),
        selected_store_id=store,
        selected_workflow_id=workflow_id,
        expected_workflow_revision=revision,
    )
    message_env = {**env, "message": SimpleNamespace(message_id=receipt.message_id)}
    assert claim(message_env) is not None
    allocated = ensure(wakeups, message_env)
    return claimed_context(
        env, allocated.run_id, GucTenantScope(access.tenant_id, access.actor_id, access.role)
    )


def test_chat_create_is_visible_to_gui_and_retry_does_not_duplicate(workflow_message):
    env, _, context, commands, body = workflow_message
    definition = margin_definition()
    first = command(commands, context, body, action="create", definition=definition)
    retry = command(
        commands, context, body, action="create", definition=definition, tool_call_id="retry"
    )
    assert first == retry
    actor = ProductIdentity(
        env["access"].tenant_id,
        env["access"].actor_id,
        env["access"].role,
        context.identity.store_id,
    )
    gui = StoreWorkflowService(PostgresStoreWorkflowRepository(env["app"]))
    current = gui.get(actor, context.identity.store_id, first["workflow"]["workflow_id"])
    assert current["definition"] == definition
    assert len(gui.list(actor, context.identity.store_id)) == 1
    assert env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


def test_current_quote_and_selected_revision_are_required(workflow_message):
    _, _, context, commands, body = workflow_message
    with pytest.raises(InvalidValue, match="원문"):
        command(
            commands,
            context,
            "not in the user message",
            action="create",
            definition=margin_definition(),
        )
    with pytest.raises(InvalidValue, match="선택"):
        command(commands, context, body, action="edit", operations=[{"op": "set_title"}])
    with pytest.raises(InvalidValue, match="선택"):
        command(commands, context, body, action="execute", definition=None)


def test_framework_authoring_saves_then_publishes_the_actual_receipt(workflow_message):
    env, wakeups, context, commands, body = workflow_message
    messages = PostgresManagerAgentMessages(wakeups)
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "manager_workflow",
                {"action": "create", "source_quote": body, "definition": margin_definition()},
                "save-workflow",
            ),
            tool_call_message(
                "manager_answer", {"text": "업무 흐름을 저장했습니다."}, "saved-answer"
            ),
        ],
        calls=[],
    )
    graph = create_agent(
        model=model,
        context_schema=StoreOsContext,
        tools=[
            build_manager_workflow_tool(
                commands,
                context=context,
                assert_runnable=lambda: messages.assert_run_lease(context),
            ),
            build_manager_answer_tool(messages, context=context),
        ],
        middleware=[
            PublishedAnswerEndMiddleware(lambda: messages.published_answer(context) is not None),
            ManagerServiceToolMiddleware(
                ctx=context, gateway=StaticToolPolicyGateway(audit_sink=InMemoryAuditSink())
            ),
        ],
    )
    graph.invoke(
        {"messages": [{"role": "user", "content": body}]},
        context=StoreOsContext(StoreId(context.identity.store_id)),
    )
    assert len(model.calls) == 2
    assert messages.published_answer(context) is not None
    assert (
        env["admin"].execute("SELECT count(*) n FROM store_workflow_revisions").fetchone()["n"] == 1
    )


@pytest.mark.parametrize("authoring", ["create", "edit"])
def test_native_agent_creates_trials_and_activates_own_revision_in_one_turn(
    workflow_message, authoring, tmp_path
):
    env, wakeups, context, _, body = workflow_message
    commands = PostgresManagerWorkflowCommands(
        wakeups,
        None,
        trial_service=PostgresStoreWorkflowTrials(env["app"]),
        scheduling_configured=True,
    )
    created = None
    if authoring == "edit":
        created = command(commands, context, body, action="create", definition=margin_definition())[
            "workflow"
        ]
    PostgresManagerAgentMessages(wakeups).publish_answer(context, "요청을 확인했습니다.", "saved")
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed' WHERE run_id=%s", (context.identity.run_id,)
    )
    access = env["access"]
    conversation = env["repo"].load(
        env["conversation"].conversation_id, access, now=datetime.now(UTC)
    )
    body = (
        "매일 마진을 점검하는 업무를 만들고 합성 자료로 시험한 뒤 적용해 주세요."
        if created is None
        else "매일 마진을 점검하도록 바꾸고 합성 자료로 시험한 뒤 적용해 주세요."
    )
    receipt = env["repo"].append_text(
        conversation.conversation_id,
        access,
        body,
        client_message_id=str(uuid4()),
        expected_version=conversation.version,
        idempotency_key="native-workflow-edit",
        request_hash="b" * 64,
        now=datetime.now(UTC),
        selected_store_id=context.identity.store_id,
        selected_workflow_id=created["workflow_id"] if created else None,
        expected_workflow_revision=1 if created else None,
    )
    edit_env = {**env, "message": SimpleNamespace(message_id=receipt.message_id)}
    assert claim(edit_env) is not None
    allocated = ensure(wakeups, edit_env)
    context = claimed_context(
        env, allocated.run_id, GucTenantScope(access.tenant_id, access.actor_id, access.role)
    )
    messages = PostgresManagerAgentMessages(wakeups)
    definition = margin_definition()
    definition["trigger"] = {"kind": "daily", "time": "18:00", "timezone": "Asia/Seoul"}
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "manager_workflow",
                {"action": "create", "source_quote": body, "definition": definition}
                if authoring == "create"
                else {
                    "action": "edit",
                    "source_quote": body,
                    "operations": [{"op": "set_trigger", "trigger": definition["trigger"]}],
                },
                "author",
            ),
            tool_call_message(
                "manager_workflow",
                {
                    "action": "trial",
                    "source_quote": body,
                    "synthetic_inputs": {"sales_krw": 100000, "direct_cost_krw": 30000},
                    "business_date": "2026-10-24",
                },
                "trial",
            ),
            tool_call_message(
                "manager_workflow",
                {"action": "activate", "source_quote": body},
                "activate",
            ),
            tool_call_message(
                "manager_answer",
                {"text": "합성 시험을 마치고 매일 실행하도록 적용했습니다."},
                "answer",
            ),
        ],
        calls=[],
    )
    graph = create_agent(
        model=model,
        context_schema=StoreOsContext,
        tools=[
            build_manager_workflow_tool(
                commands,
                context=context,
                assert_runnable=lambda: messages.assert_run_lease(context),
            ),
            build_manager_answer_tool(messages, context=context),
        ],
        middleware=[
            PublishedAnswerEndMiddleware(lambda: messages.published_answer(context) is not None),
            ManagerServiceToolMiddleware(
                ctx=context, gateway=StaticToolPolicyGateway(audit_sink=InMemoryAuditSink())
            ),
        ],
    )
    result = graph.invoke(
        {"messages": [{"role": "user", "content": body}]},
        context=StoreOsContext(StoreId(context.identity.store_id)),
    )
    assert len(model.calls) == 4
    receipts = [
        json.loads(m.content)
        for m in result["messages"]
        if m.type == "tool" and m.name == "manager_workflow"
    ]
    authored = "saved" if authoring == "create" else "changed"
    assert [r["outcome"] for r in receipts] == [authored, "trial", "activated"], receipts
    workflow_id = (
        receipts[0]["workflow"]["workflow_id"]
        if authoring == "create"
        else receipts[0]["change"]["workflow_id"]
    )
    assert receipts[1]["simulation_only"] is True
    assert receipts[2]["workflow"]["schedule"]["next_due_at"] is not None
    access = env["access"]
    identity = ProductIdentity(
        access.tenant_id, access.actor_id, access.role, context.identity.store_id
    )
    stored = commands._trials.list(identity, context.identity.store_id, workflow_id)
    assert len(stored) == 1 and trial_model_receipt(stored[0]) == receipts[1]["trial"]
    assert stored[0]["definition"] == definition
    assert stored[0]["steps"][1]["output"]["source"]["source_evidence"]
    if authoring == "edit":
        assert receipts[2]["workflow"]["active_revision"] == 2
        status = command(commands, context, body, action="status")
        assert status["latest_trial"] == receipts[1]["trial"]
        assert "trials" not in status
    (tmp_path / "native-workflow-trace.json").write_text(
        json.dumps(
            {
                "boundary": "real PG/framework; scripted model; synthetic inputs; provider off",
                "run_id": context.identity.run_id,
                "source_message_id": context.identity.authority_context["manager_message_id"],
                "versions": {p: version(p) for p in ("langchain", "langgraph", "langchain-core")},
                "authoring": authoring,
                "messages": [m.model_dump(mode="json") for m in result["messages"]],
                "persisted_trial": stored[0],
                "workflow_head": receipts[2]["workflow"],
                "published_answer": messages.published_answer(context),
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )
    assert env["admin"].execute("SELECT count(*) n FROM store_workflow_runs").fetchone()["n"] == 0
    assert env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


@pytest.mark.parametrize("withdrawal", ["source", "lease"])
def test_trial_command_rejects_archived_source_or_lost_lease(workflow_message, withdrawal):
    env, wakeups, context, _, body = workflow_message
    commands = PostgresManagerWorkflowCommands(
        wakeups, None, trial_service=PostgresStoreWorkflowTrials(env["app"])
    )
    command(commands, context, body, action="create", definition=margin_definition())
    if withdrawal == "source":
        env["admin"].execute(
            "UPDATE agent_conversations SET status='archived',version=version+1 "
            "WHERE conversation_id=%s",
            (env["conversation"].conversation_id,),
        )
    else:
        env["admin"].execute(
            "UPDATE graph_runs SET lease_owner='other-worker' WHERE run_id=%s",
            (context.identity.run_id,),
        )
    with pytest.raises(PermissionDenied if withdrawal == "source" else VersionUnavailable):
        command(
            commands,
            context,
            body,
            action="trial",
            synthetic_inputs={"sales_krw": 100, "direct_cost_krw": 10},
            business_date="2026-10-24",
        )
    assert env["admin"].execute("SELECT count(*) n FROM store_workflow_trials").fetchone()["n"] == 0


def test_own_create_receipt_cannot_authorize_a_later_gui_edit(workflow_message):
    env, wakeups, context, commands, _ = workflow_message
    PostgresManagerAgentMessages(wakeups).publish_answer(context, "확인했습니다.", "seen")
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed' WHERE run_id=%s", (context.identity.run_id,)
    )
    text = "마감 점검 업무를 만들고 적용해 주세요."
    context = follow_up(workflow_message, text, None, None)
    created = command(commands, context, text, action="create", definition=margin_definition())[
        "workflow"
    ]
    access = env["access"]
    identity = ProductIdentity(
        access.tenant_id, access.actor_id, access.role, context.identity.store_id
    )
    gui = StoreWorkflowService(PostgresStoreWorkflowRepository(env["app"]))
    changed = margin_definition()
    changed["title"] = "다른 화면에서 저장한 버전"
    gui.save_draft(
        identity,
        context.identity.store_id,
        created["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=1,
        definition=changed,
    )
    # The message's own revision is 1; the server never moves it to the GUI's revision 2.
    with pytest.raises(WorkflowConflict):
        command(commands, context, text, action="activate")
    edit = command(
        commands, context, text, action="edit", operations=[{"op": "set_title", "title": "x"}]
    )
    assert edit["outcome"] == "save_failed"
    assert gui.get(identity, context.identity.store_id, created["workflow_id"])["title"] == (
        "다른 화면에서 저장한 버전"
    )


def test_chat_status_preserves_the_worker_health_and_workflow_allowlist(workflow_message):
    _, wakeups, context, _, body = workflow_message
    health = {"status": "running", "workflow_ids": [str(uuid4())], "last_error": None}
    observed = []
    commands = PostgresManagerWorkflowCommands(
        wakeups,
        None,
        worker_status=lambda identity, store: observed.append((identity, store)) or health,
    )
    result = command(commands, context, body, action="status", definition=None)
    assert result["capabilities"]["execution_worker"] == health
    assert observed[0][0].actor_id == context.identity.authority_context["acting_for_actor_id"]
    assert observed[0][1] == context.identity.store_id
