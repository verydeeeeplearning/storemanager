"""Atomic workflow -> private message -> existing claimed mgr01 -> actual read-only graph."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.entities.store_workflow import WorkflowConflict
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.store_workflow_queue import PostgresStoreWorkflowQueue
from src.infrastructure.persistence.store_workflows import PostgresStoreWorkflowRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.store_workflow_engine import PostgresStoreWorkflowEngine

from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_store_workflow_engine_pg import source, submit
from test.unit.domain.test_store_workflow import margin_definition

pytestmark = pytest.mark.integration


@pytest.fixture
def queue_env(wakeups, env):
    store = env["conversation"].store_ids[0]
    identity = ProductIdentity(env["access"].tenant_id, env["access"].actor_id, "owner", store)
    queue = PostgresStoreWorkflowQueue(
        env["app"], retention_policy_ref="workflow-test-v1", retention_seconds=3600
    )
    engine = PostgresStoreWorkflowEngine(env["app"], enqueue=queue)
    service = StoreWorkflowService(
        PostgresStoreWorkflowRepository(env["app"]), engine.submit, run_reader=engine.runs
    )
    workflow = service.create(
        identity, store, command_id=str(uuid4()), definition=margin_definition()
    )
    env["admin"].execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES(%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), identity.tenant_id),
    )
    return SimpleNamespace(
        env=env,
        identity=identity,
        store=store,
        service=service,
        workflow=workflow,
        engine=engine,
        queue=queue,
        wakeups=wakeups,
    )


def test_actual_queue_deduplicates_and_existing_message_worker_executes_pinned_run(queue_env):
    item = queue_env
    command = str(uuid4())
    receipt = submit(item, command)
    assert submit(item, command) == receipt
    source(item, receipt)
    messages = (
        item.env["admin"]
        .execute(
            "SELECT * FROM agent_conversation_messages WHERE workflow_run_id=%s",
            (receipt["run_id"],),
        )
        .fetchall()
    )
    assert len(messages) == 1
    message = messages[0]
    assert str(message["message_id"]) == receipt["message_id"]
    assert str(message["selected_workflow_id"]) == item.workflow["workflow_id"]
    assert message["expected_workflow_revision"] == receipt["revision"] == 1
    assert str(message["selected_store_id"]) == item.store
    claim = item.env["processing"].claim(
        receipt["message_id"],
        item.env["access"],
        owner="workflow-worker",
        now=datetime.now(UTC),
        lease_seconds=120,
        max_attempts=3,
    )
    opened = item.wakeups.ensure_message(
        receipt["message_id"],
        item.env["access"],
        owner="workflow-worker",
        generation=claim.claim_generation,
        salt_version="workflow-routing-v1",
    )
    assert opened.status == "created"
    scope = GucTenantScope(item.identity.tenant_id, item.identity.actor_id, "owner")
    context = claimed_context(item.env, opened.run_id, scope)
    published = PostgresManagerAgentMessages(item.wakeups)

    def guard():
        item.wakeups.assert_current(context)
        published.assert_run_lease(context)

    assert "저장된 버전" in item.wakeups.load_input(context)
    with pytest.raises(WorkflowConflict):
        published.publish_answer(context, "이미 완료했습니다.", "before-execution")
    assert (
        item.env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_publications")
        .fetchone()["n"]
        == 0
    )
    result = item.engine.execute(context, receipt["run_id"], assert_runnable=guard)
    assert result["status"] == "completed"
    assert result["agent_run_id"] == opened.run_id
    assert result["result"]["margin"]["total_direct_cost_margin_krw"] == 70000
    assert item.engine.execute(context, receipt["run_id"], assert_runnable=guard) == result
    [readback] = item.service.runs(item.identity, item.store, item.workflow["workflow_id"])
    assert len(readback["steps"]) == 5
    import json

    from langchain_core.messages import AIMessage, ToolMessage
    from src.infrastructure.agents.tools.manager_margin_grounding import (
        MarginClaimArgument,
        withheld_margin_response,
    )

    state = {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "execute",
                        "name": "manager_workflow",
                        "args": {"action": "execute"},
                    }
                ],
            ),
            ToolMessage(
                name="manager_workflow", tool_call_id="execute", content=json.dumps(result)
            ),
        ]
    }
    answer = result["result"]["answer_text"]
    claims = [MarginClaimArgument(**claim) for claim in result["result"]["answer_claims"]]
    assert withheld_margin_response(state, answer, claims, context=context) is None
    answer_id = published.publish_answer(context, answer, "after-execution")
    assert answer_id
    assert item.env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


def test_queue_failure_after_message_insert_rolls_back_all_owned_rows(queue_env):
    item = queue_env
    before = item.env["admin"].execute("SELECT count(*) n FROM agent_conversations").fetchone()["n"]

    def fail_after_append(cur, identity, store, run_id):
        item.queue(cur, identity, store, run_id)
        raise RuntimeError("failed after append before commit")

    item.engine._enqueue = fail_after_append
    with pytest.raises(RuntimeError):
        submit(item)
    assert item.service.runs(item.identity, item.store, item.workflow["workflow_id"]) == []
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM agent_conversations").fetchone()["n"]
        == before
    )
    assert (
        item.env["admin"]
        .execute(
            "SELECT count(*) n FROM agent_conversation_messages WHERE workflow_run_id IS NOT NULL"
        )
        .fetchone()["n"]
        == 0
    )


def test_queue_rechecks_current_membership_even_on_command_replay(queue_env):
    item = queue_env
    command = str(uuid4())
    submit(item, command)
    item.env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (item.identity.tenant_id, item.identity.actor_id),
    )
    with pytest.raises(PermissionDenied):
        submit(item, command)


def test_actual_processing_failure_retires_queued_run_without_claiming_execution(queue_env):
    item = queue_env
    receipt = submit(item)
    claimed = item.env["processing"].claim(
        receipt["message_id"],
        item.env["access"],
        owner="failing-worker",
        now=datetime.now(UTC),
        lease_seconds=120,
        max_attempts=1,
    )
    item.env["processing"].fail(
        receipt["message_id"],
        item.env["access"],
        owner="failing-worker",
        expected_generation=claimed.claim_generation,
        now=datetime.now(UTC),
        error_code="budget_exhausted",
        max_attempts=1,
    )
    [result] = item.service.runs(item.identity, item.store, item.workflow["workflow_id"])
    assert result["status"] == "failed"
    assert result["error_code"] == "budget_exhausted"
    assert result["result"]["execution_started"] is False
    assert result["steps"] == []
