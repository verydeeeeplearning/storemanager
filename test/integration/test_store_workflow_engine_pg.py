"""Real RLS, canonical finance and LangGraph; manager model/lease guard are isolated."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.store_workflow import WorkflowConflict
from src.domain.errors import PermissionDenied
from src.infrastructure.api.finance import MenuCostEntryBody, SalesEntryBody
from src.infrastructure.runtime.store_workflow_engine import PostgresStoreWorkflowEngine

from test.integration.test_store_workflow_pg import workflow_env as workflow_env
from test.unit.domain.test_store_workflow import margin_definition

pytestmark = pytest.mark.integration


@pytest.fixture
def engine_env(workflow_env):
    env, identity, store, service = workflow_env
    time = {"now": datetime.now(UTC)}
    queued = []

    def enqueue(cur, actor, store_id, run_id):
        receipt = {"conversation_id": str(uuid4()), "message_id": str(uuid4())}
        queued.append(receipt)
        return receipt

    engine = PostgresStoreWorkflowEngine(env["app"], enqueue=enqueue, clock=lambda: time["now"])
    workflow = service.create(
        identity, store, command_id=str(uuid4()), definition=margin_definition()
    )
    service.run_submitter, service.run_reader = engine.submit, engine.runs
    env["admin"].execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES(%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), identity.tenant_id),
    )
    return SimpleNamespace(
        env=env,
        identity=identity,
        store=store,
        service=service,
        engine=engine,
        workflow=workflow,
        queued=queued,
        time=time,
    )


def submit(item, command=None):
    return item.service.submit_run(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=command or str(uuid4()),
        draft_revision=1,
    )


def context(item, receipt):
    return SimpleNamespace(
        capability="mgr01",
        identity=SimpleNamespace(
            tenant_id=item.identity.tenant_id,
            store_id=item.store,
            actor_role="platform_service_account",
            auth_type="platform_service_account",
            caller_actor_id=item.identity.actor_id,
            run_id=str(uuid4()),
            authority_context={
                "manager_stage": "agent",
                "acting_for_actor_id": item.identity.actor_id,
                "acting_for_role": "owner",
                "manager_message_id": receipt["message_id"],
                "manager_conversation_id": receipt["conversation_id"],
            },
        ),
    )


def source(item, receipt):
    item.engine._finance.record_menu_cost(
        item.identity,
        MenuCostEntryBody(
            store_id=item.store,
            menu_id="synthetic-margin",
            name="합성 메뉴",
            unit_cost_krw=3000,
            sell_price_krw=10000,
            effective_from=receipt["business_date"],
        ),
    )
    item.engine._finance.record_sales_entry(
        item.identity,
        SalesEntryBody(
            store_id=item.store,
            business_date=receipt["business_date"],
            menu_id="synthetic-margin",
            units_sold=10,
            idempotency_key="workflow-source-" + receipt["run_id"],
        ),
    )


def test_workflow_submit_is_atomic_idempotent_and_pins_revision(engine_env):
    item = engine_env
    command = str(uuid4())
    first = submit(item, command)
    assert first["status"] == "queued"
    assert submit(item, command) == first
    assert len(item.queued) == 1
    forged = {**item.workflow, "semantic_digest": "a" * 64}
    with pytest.raises(WorkflowConflict):
        item.engine.submit(item.identity, item.store, forged, command)
    changed = margin_definition()
    changed["title"] = "새로 편집한 업무"
    item.service.save_draft(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=1,
        definition=changed,
    )
    source(item, first)
    result = item.engine.execute(
        context(item, first), first["run_id"], assert_runnable=lambda: None
    )
    assert result["revision"] == 1
    assert result["semantic_digest"] == first["semantic_digest"]
    assert result["status"] == "completed"


def test_workflow_executes_real_finance_and_persists_one_step_per_node(engine_env):
    item = engine_env
    receipt = submit(item)
    source(item, receipt)
    ctx = context(item, receipt)
    result = item.engine.execute(ctx, receipt["run_id"], assert_runnable=lambda: None)
    assert result["status"] == "completed"
    assert result["result"]["verified"] is True
    assert result["result"]["margin"]["total_direct_cost_margin_krw"] == 70000
    assert result["result"]["margin"]["direct_cost_margin_rate"] == 0.7
    assert result["result"]["external_effect_count"] == 0
    assert item.engine.execute(ctx, receipt["run_id"], assert_runnable=lambda: None) == result
    fresh = PostgresStoreWorkflowEngine(item.env["app"])
    [stored] = fresh.runs(item.identity, item.store, item.workflow["workflow_id"])
    assert [step["node_type"] for step in stored["steps"]] == [
        "start",
        "read",
        "calculate",
        "verify",
        "notify",
    ]
    assert stored["result"] == result["result"]
    assert item.env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0


def test_stale_sources_are_persisted_as_withheld_without_fabricated_margin(engine_env):
    item = engine_env
    receipt = submit(item)
    source(item, receipt)
    item.time["now"] += timedelta(days=2)
    result = item.engine.execute(
        context(item, receipt), receipt["run_id"], assert_runnable=lambda: None
    )
    assert result["status"] == "withheld"
    assert "stale_evidence" in result["result"]["reason_codes"]
    assert result["result"]["margin"] is None


def test_pause_cancels_queued_workflow_before_any_step(engine_env):
    item = engine_env
    item.service.activate(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        draft_revision=1,
        expected_active_revision=None,
        expected_control_version=0,
    )
    receipt = submit(item)
    item.service.control(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_active_revision=1,
        expected_control_version=1,
        action="pause",
    )
    result = item.engine.execute(
        context(item, receipt), receipt["run_id"], assert_runnable=lambda: None
    )
    assert result["status"] == "cancelled"
    assert (
        item.engine.runs(item.identity, item.store, item.workflow["workflow_id"])[0]["steps"] == []
    )


def test_current_membership_and_bound_message_are_enforced(engine_env):
    item = engine_env
    receipt = submit(item)
    ctx = context(item, receipt)
    ctx.identity.authority_context["manager_message_id"] = str(uuid4())
    with pytest.raises(PermissionDenied):
        item.engine.execute(ctx, receipt["run_id"], assert_runnable=lambda: None)
    item.env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (item.identity.tenant_id, item.identity.actor_id),
    )
    with pytest.raises(PermissionDenied):
        item.engine.runs(item.identity, item.store, item.workflow["workflow_id"])
    with pytest.raises(PermissionDenied):
        item.engine.execute(context(item, receipt), receipt["run_id"], assert_runnable=lambda: None)


def test_queue_failure_rolls_back_run_and_schedule_stays_closed(engine_env):
    item = engine_env

    def fail(*args):
        raise RuntimeError("queue unavailable")

    enqueue = item.engine._enqueue
    item.engine._enqueue = fail
    with pytest.raises(RuntimeError):
        submit(item)
    assert item.engine.runs(item.identity, item.store, item.workflow["workflow_id"]) == []
    definition = margin_definition()
    definition["trigger"] = {"kind": "daily", "time": "18:00", "timezone": "Asia/Seoul"}
    daily = item.service.create(
        item.identity, item.store, command_id=str(uuid4()), definition=definition
    )
    item.engine._enqueue = enqueue
    receipt = item.engine.submit(item.identity, item.store, daily, str(uuid4()))
    assert receipt["status"] == "queued"
    assert item.service.get(item.identity, item.store, daily["workflow_id"])["state"] == "draft"
    assert item.service.scheduling_configured is False


def test_source_change_between_read_and_verification_withholds(engine_env):
    item = engine_env
    receipt = submit(item)
    source(item, receipt)
    calls = []

    def guard():
        calls.append(True)
        if len(calls) == 5:
            item.time["now"] += timedelta(seconds=1)
            item.engine._finance.record_sales_entry(
                item.identity,
                SalesEntryBody(
                    store_id=item.store,
                    business_date=receipt["business_date"],
                    menu_id="synthetic-margin",
                    units_sold=1,
                    idempotency_key="workflow-source-change-" + receipt["run_id"],
                ),
            )

    result = item.engine.execute(context(item, receipt), receipt["run_id"], assert_runnable=guard)
    assert result["status"] == "withheld"
    assert "source_changed" in result["result"]["reason_codes"]


def test_recovery_replays_receipts_but_rechecks_current_source_before_completion(engine_env):
    item = engine_env
    receipt = submit(item)
    source(item, receipt)
    calls = []

    def guard():
        calls.append(True)
        if len(calls) == 7:
            raise RuntimeError("request window ended after all nodes")

    ctx = context(item, receipt)
    with pytest.raises(RuntimeError):
        item.engine.execute(ctx, receipt["run_id"], assert_runnable=guard)
    assert (
        len(item.engine.runs(item.identity, item.store, item.workflow["workflow_id"])[0]["steps"])
        == 5
    )

    item.time["now"] += timedelta(days=2)
    result = item.engine.execute(ctx, receipt["run_id"], assert_runnable=lambda: None)
    assert result["status"] == "withheld"
    assert "stale_evidence" in result["result"]["reason_codes"]
    assert (
        len(item.engine.runs(item.identity, item.store, item.workflow["workflow_id"])[0]["steps"])
        == 5
    )


def test_pause_resume_cannot_revive_queued_run_from_old_epoch(engine_env):
    item = engine_env
    item.service.activate(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        draft_revision=1,
        expected_active_revision=None,
        expected_control_version=0,
    )
    receipt = submit(item)
    item.service.control(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_active_revision=1,
        expected_control_version=1,
        action="pause",
    )
    item.service.control(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_active_revision=1,
        expected_control_version=2,
        action="resume",
    )
    result = item.engine.execute(
        context(item, receipt), receipt["run_id"], assert_runnable=lambda: None
    )
    assert result["status"] == "cancelled"
    assert result["cancellation_epoch"] == 0
    assert (
        item.engine.runs(item.identity, item.store, item.workflow["workflow_id"])[0]["steps"] == []
    )


@pytest.mark.parametrize("trigger", ["manual", "schedule"])
def test_new_activation_preserves_accepted_old_revision(engine_env, trigger):
    item = engine_env
    definition = margin_definition()
    if trigger == "schedule":
        definition["trigger"] = {"kind": "daily", "time": "18:00", "timezone": "Asia/Seoul"}
        item.service.scheduling_configured = True
        item.workflow = item.service.create(
            item.identity, item.store, command_id=str(uuid4()), definition=definition
        )
    activation = str(uuid4())
    item.service.activate(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=activation,
        draft_revision=1,
        expected_active_revision=None,
        expected_control_version=0,
    )
    if trigger == "manual":
        receipt = submit(item)
    else:
        with item.engine._session(item.identity, item.store) as cur:
            receipt = item.engine.submit_scheduled(
                cur,
                item.identity,
                store_id=item.store,
                workflow_id=item.workflow["workflow_id"],
                revision=1,
                activation_command_id=activation,
                scheduled_for_at=item.time["now"],
                business_date=item.time["now"].date() - timedelta(days=1),
                cancellation_epoch=0,
            )
    source(item, receipt)
    definition["title"] = "새 버전"
    item.service.save_draft(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=1,
        definition=definition,
    )
    item.service.activate(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        draft_revision=2,
        expected_active_revision=1,
        expected_control_version=1,
    )
    result = item.engine.execute(
        context(item, receipt), receipt["run_id"], assert_runnable=lambda: None
    )
    assert result["status"] == "completed" and result["revision"] == 1


def test_scheduled_run_does_not_regain_authority_after_membership_rejoin(engine_env):
    item = engine_env
    activation = str(uuid4())
    item.service.activate(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=activation,
        draft_revision=1,
        expected_active_revision=None,
        expected_control_version=0,
    )
    with item.engine._session(item.identity, item.store) as cur:
        receipt = item.engine.submit_scheduled(
            cur,
            item.identity,
            store_id=item.store,
            workflow_id=item.workflow["workflow_id"],
            revision=1,
            activation_command_id=activation,
            scheduled_for_at=item.time["now"],
            business_date=item.time["now"].date(),
            cancellation_epoch=0,
        )
    item.env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (item.identity.tenant_id, item.identity.actor_id),
    )
    item.env["admin"].execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES(%s,%s,%s,'owner','active')",
        (str(uuid4()), item.identity.tenant_id, item.identity.actor_id),
    )
    result = item.engine.execute(
        context(item, receipt), receipt["run_id"], assert_runnable=lambda: None
    )
    assert result["status"] == "cancelled"
    assert result["error_code"] == "activation_membership_changed"
    assert (
        item.engine.runs(item.identity, item.store, item.workflow["workflow_id"])[0]["steps"] == []
    )
