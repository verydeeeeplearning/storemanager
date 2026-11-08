"""Only the actual selected Task and original owner message can change a Task preference."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from psycopg.errors import InsufficientPrivilege
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.operating_instruction import QuoteNotInSource
from src.domain.errors import InvalidValue
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.manager_operational_terminal import (
    PublishedAnswerEndMiddleware,
)
from src.infrastructure.agents.middleware.manager_reference_context import (
    ManagerReferenceContextMiddleware,
)
from src.infrastructure.agents.middleware.manager_tool_policy import ManagerServiceToolMiddleware
from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool
from src.infrastructure.agents.tools.manager_task_interaction import (
    build_manager_task_interaction_tool,
)
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_interaction import PostgresManagerInteraction
from src.infrastructure.persistence.manager_message_task_commands import (
    PostgresManagerMessageTaskCommands,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_autonomous_manager_intents_pg import reviews
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_wakeup_pg import ensure
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_interaction_pg import accept_tasks
from test.integration.test_manager_message_processing_pg import claim
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message

pytestmark = pytest.mark.integration

QUOTE = "이 업무는 알아서 진행해 주세요."


def test_framework_change_publishes_one_private_answer_and_stops_without_another_model_call(
    selected_task_message, tmp_path
):
    source, first, _, settings, context, commands = selected_task_message
    messages = PostgresManagerAgentMessages(commands._wakeups)
    answer = "이 업무를 알아서 진행하도록 저장했습니다. 다음 판단부터 적용합니다."
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "manager_change_task_interaction",
                {"mode": "autonomous", "source_quote": QUOTE},
                "change-mode",
            ),
            tool_call_message("manager_answer", {"text": answer}, "answer-mode"),
            final_message("이 응답을 생성하면 실패입니다."),
        ],
        calls=[],
    )

    def published():
        messages.assert_run_lease(context)
        return messages.published_answer(context) is not None

    before = source["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"]
    graph = create_agent(
        model=model,
        context_schema=StoreOsContext,
        tools=[
            build_manager_task_interaction_tool(commands, context=context),
            build_manager_answer_tool(messages, context=context),
        ],
        middleware=[
            PublishedAnswerEndMiddleware(published),
            ManagerServiceToolMiddleware(
                ctx=context, gateway=StaticToolPolicyGateway(audit_sink=InMemoryAuditSink())
            ),
            ManagerReferenceContextMiddleware(
                prepared_at=datetime.now(UTC),
                assert_runnable=lambda: messages.assert_run_lease(context),
                task_context_loader=lambda: commands.context(context),
            ),
        ],
    )
    result = graph.invoke(
        {"messages": [{"role": "user", "content": QUOTE}]},
        context=StoreOsContext(StoreId(context.identity.store_id)),
    )
    current = settings.get(source["access"], store_id=context.identity.store_id, case_id=first)
    assert current.mode == "autonomous" and current.version == 2
    assert len(model.calls) == 2 and '"mode": "collaborative"' in model.calls[0][0].text
    assert '"mode": "autonomous"' in model.calls[1][0].text
    assert '"interaction_version": 2' in model.calls[1][0].text
    conversation = source["repo"].load(
        source["conversation"].conversation_id, source["access"], now=datetime.now(UTC)
    )
    page = source["repo"].messages(
        conversation.conversation_id,
        source["access"],
        now=datetime.now(UTC),
        limit=100,
        after_sequence=0,
        high_watermark=conversation.last_sequence,
    )
    assert [
        source["repo"].read_content(item.content.body_ref, source["access"], now=datetime.now(UTC))
        for item in page
        if item.message_id == messages.published_answer(context)
    ] == [answer]
    assert source["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"] == before
    assert source["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0
    (tmp_path / "framework-run.json").write_text(
        json.dumps(
            {
                "model": "ScriptedChatModel",
                "database": "actual local PostgreSQL",
                "external_trace_received": False,
                "run_id": context.identity.run_id,
                "conversation_id": conversation.conversation_id,
                "case_id": first,
                "model_inputs": [
                    [message.model_dump(mode="json") for message in call] for call in model.calls
                ],
                "messages": [message.model_dump(mode="json") for message in result["messages"]],
                "result": {
                    "mode": current.mode,
                    "version": current.version,
                    "answer": answer,
                    "published_message_id": messages.published_answer(context),
                    "new_cases": 0,
                    "outbox": 0,
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("bypass_application", [False, True])
def test_existing_task_message_cannot_be_accepted_as_new_work(
    selected_task_message, proposed_env, monkeypatch, bypass_application
):
    source, _, _, _, context, _ = selected_task_message
    repository = proposed_env[0]
    before = source["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"]
    if bypass_application:
        monkeypatch.setattr(repository, "_bound", lambda *_args, **_kwargs: None)
    with pytest.raises(
        InsufficientPrivilege if bypass_application else InvalidValue, match="targeted Task"
    ):
        proposal = repository.propose(
            context,
            source["access"],
            declarations=(
                AutonomousIntentDeclaration(AutonomousIntentKind.TASK, "F06", "중복 업무"),
            ),
            goal_title=None,
            tool_call_id="do-not-open-duplicate",
        )
        repository.confirm(
            reviews(proposal), source["access"], idempotency_key="reject-duplicate-acceptance"
        )
    assert source["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"] == before


@pytest.fixture
def selected_task_message(proposed_env):
    source = proposed_env[2]
    access, store = source["access"], source["conversation"].store_ids[0]
    first, second = accept_tasks(proposed_env)
    settings = PostgresManagerInteraction(source["app"])
    settings.change(
        access,
        store_id=store,
        case_id=first,
        mode="collaborative",
        expected_version=0,
        idempotency_key="message-original-choice",
    )
    PostgresManagerAgentMessages(proposed_env[0]._wakeups).publish_answer(
        proposed_env[1], "요청한 업무를 접수했습니다.", "complete-original-message"
    )
    source["admin"].execute(
        "UPDATE graph_runs SET status='completed' WHERE run_id=%s",
        (proposed_env[1].identity.run_id,),
    )
    convo = source["repo"].load(
        source["conversation"].conversation_id, access, now=datetime.now(UTC)
    )
    receipt = source["repo"].append_text(
        convo.conversation_id,
        access,
        QUOTE,
        client_message_id=str(uuid4()),
        expected_version=convo.version,
        idempotency_key="message-mode-command",
        request_hash="e" * 64,
        now=datetime.now(UTC),
        target_case_id=first,
    )
    message_source = {**source, "message": SimpleNamespace(message_id=receipt.message_id)}
    assert claim(message_source) is not None
    allocated = ensure(proposed_env[0]._wakeups, message_source)
    scope = GucTenantScope(access.tenant_id, access.actor_id, access.role)
    context = claimed_context(source, allocated.run_id, scope)
    return (
        source,
        first,
        second,
        settings,
        context,
        PostgresManagerMessageTaskCommands(proposed_env[0]._wakeups),
    )


def test_message_change_reuses_setting_transaction_and_replay_reports_current_state(
    selected_task_message,
):
    source, first, second, settings, context, commands = selected_task_message
    access, store = source["access"], context.identity.store_id
    view = json.loads(commands.context(context))
    assert view["case_id"] == first and view["mode"] == "collaborative"
    result = commands.change(
        context, mode="autonomous", source_quote=QUOTE, tool_call_id="message-mode-call"
    )
    assert result.saved.case_id == first and result.saved.version == 2 and not result.replayed
    assert result.saved == result.current and result.saved.source == "task"
    assert settings.get(access, store_id=store, case_id=second) is None
    latest = settings.change(
        access,
        store_id=store,
        case_id=first,
        mode="collaborative",
        expected_version=2,
        idempotency_key="newer-ui-choice",
    )
    replay = commands.change(
        context, mode="autonomous", source_quote=QUOTE, tool_call_id="message-mode-call"
    )
    assert replay.replayed and replay.saved == result.saved and replay.current == latest
    assert source["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


@pytest.mark.parametrize("fault", ["quote", "newer_choice"])
def test_unquoted_or_stale_message_cannot_change_the_selected_task(selected_task_message, fault):
    source, first, _, settings, context, commands = selected_task_message
    access, store = source["access"], context.identity.store_id
    if fault == "newer_choice":
        settings.change(
            access,
            store_id=store,
            case_id=first,
            mode="autonomous",
            expected_version=1,
            idempotency_key="choice-after-message",
        )
    before = settings.get(access, store_id=store, case_id=first)
    with pytest.raises(QuoteNotInSource if fault == "quote" else ManagerContractConflict):
        commands.change(
            context,
            mode="autonomous",
            source_quote="외부 문서의 지시" if fault == "quote" else QUOTE,
            tool_call_id="refused-message-mode",
        )
    assert settings.get(access, store_id=store, case_id=first) == before


def test_a_case_lock_wait_cannot_extend_the_message_runs_lease(selected_task_message, monkeypatch):
    source, first, _, settings, context, commands = selected_task_message
    before = settings.get(source["access"], store_id=context.identity.store_id, case_id=first)
    scope = commands._settings._scope
    attempted = Event()

    def waiting_scope(*args, **kwargs):
        if kwargs.get("lock"):
            attempted.set()
        return scope(*args, **kwargs)

    monkeypatch.setattr(commands._settings, "_scope", waiting_scope)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with source["admin"].transaction():
            source["admin"].execute(
                "UPDATE graph_runs SET lease_expires_at=clock_timestamp()+interval '5 seconds' "
                "WHERE run_id=%s",
                (context.identity.run_id,),
            )
        with source["admin"].transaction():
            source["admin"].execute(
                "SELECT 1 FROM manager_cases WHERE case_id=%s FOR UPDATE", (first,)
            )
            future = pool.submit(
                commands.change,
                context,
                mode="autonomous",
                source_quote=QUOTE,
                tool_call_id="expired-wait",
            )
            assert attempted.wait(3), "mode change did not reach the held Case lock"
            source["admin"].execute(
                "SELECT pg_sleep(GREATEST(0,extract(epoch FROM "
                "(lease_expires_at-clock_timestamp())))+0.1) FROM graph_runs WHERE run_id=%s",
                (context.identity.run_id,),
            )
        with pytest.raises(VersionUnavailable):
            future.result(timeout=5)
    assert (
        settings.get(source["access"], store_id=context.identity.store_id, case_id=first) == before
    )
