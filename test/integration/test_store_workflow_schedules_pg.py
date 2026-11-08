"""Real PostgreSQL schedule/control races reuse the accepted workflow queue transaction."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.store_workflow import WorkflowConflict
from src.infrastructure.persistence.store_workflow_schedules import PostgresStoreWorkflowSchedules
from src.infrastructure.persistence.store_workflows import PostgresStoreWorkflowRepository

from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_store_workflow_queue_pg import queue_env as queue_env
from test.unit.domain.test_store_workflow import margin_definition

pytestmark = pytest.mark.integration


def activate(item, **trigger_changes):
    definition = margin_definition()
    definition["trigger"] = {
        "kind": "daily",
        "time": "09:00",
        "timezone": "Asia/Seoul",
        **trigger_changes,
    }
    repository = PostgresStoreWorkflowRepository(item.env["app"])
    repository.command(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        operation="draft",
        payload={
            "expected_revision": 1,
            "definition": definition,
        },
    )
    return repository.command(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        operation="activate",
        payload={
            "draft_revision": 2,
            "expected_active_revision": None,
            "expected_control_version": 0,
            "scheduling_configured": True,
        },
    )


def due(item, *, days_ago=1):
    # A frozen future clock avoids a real wall-clock minute boundary in concurrency tests.
    now = datetime(2050, 3, 15, 0, 1, tzinfo=UTC)
    first = now.replace(minute=0) - timedelta(days=days_ago)
    item.env["admin"].execute(
        "UPDATE store_workflows SET next_due_at=%s WHERE workflow_id=%s",
        (first, item.workflow["workflow_id"]),
    )
    return now, first


def consumer(item, now, submit=None):
    return PostgresStoreWorkflowSchedules(
        item.env["app"], submit or item.engine.submit_scheduled, clock=lambda: now
    )


def run(item, scheduler, **changes):
    return scheduler.run_once(item.identity.tenant_id, store_ids=(item.store,), **changes)


def test_schedule_parallel_consumers_restart_and_draft_preserve_one_pinned_run(queue_env):
    item = queue_env
    active = activate(item)
    changed = margin_definition()
    changed["title"] = "Unapplied draft must not replace active schedule"
    item.service.save_draft(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=2,
        definition=changed,
    )
    now, first = due(item, days_ago=30)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run(item, consumer(item, now)), range(2)))
    assert sum(result["queued"] for result in results) == 1, results
    assert not any(result["errors"] for result in results)
    rows = item.env["admin"].execute("SELECT * FROM store_workflow_runs").fetchall()
    assert len(rows) == 1
    row = rows[0]
    assert row["revision"] == active["active_revision"] == 2
    assert row["scheduled_for_at"] == now.replace(minute=0)
    assert row["coalesced_from_at"] == first
    assert row["business_date"].isoformat() == "2050-03-14"
    assert str(row["activation_command_id"]) == active["schedule"]["activation_command_id"]
    assert run(item, consumer(item, now))["queued"] == 0
    message = (
        item.env["admin"]
        .execute(
            "SELECT content_id FROM agent_conversation_messages WHERE workflow_run_id=%s",
            (row["run_id"],),
        )
        .fetchone()
    )
    assert message
    # The saved queue binding is enough for the existing model/worker path; no model is called here.
    head = item.service.get(item.identity, item.store, item.workflow["workflow_id"])
    assert head["draft_revision"] == 3 and head["active_revision"] == 2
    assert head["schedule"]["next_due_at"] is not None


def test_schedule_queue_failure_rolls_back_and_retries_once_after_backoff(queue_env):
    item = queue_env
    activate(item)
    now, first = due(item)
    before = item.env["admin"].execute("SELECT count(*) n FROM agent_conversations").fetchone()["n"]

    def failed(cur, identity, **kwargs):
        item.engine.submit_scheduled(cur, identity, **kwargs)
        raise RuntimeError("simulated worker crash before commit")

    report = run(item, consumer(item, now, failed))
    assert report["queued"] == 0 and report["errors"]
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM store_workflow_runs").fetchone()["n"] == 0
    )
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM agent_conversations").fetchone()["n"]
        == before
    )
    head = item.service.get(item.identity, item.store, item.workflow["workflow_id"])
    assert datetime.fromisoformat(head["schedule"]["next_due_at"]) == first
    assert head["schedule"]["last_error"] == "schedule_submission_failed"
    assert run(item, consumer(item, now + timedelta(seconds=59)))["scanned"] == 0
    assert run(item, consumer(item, now + timedelta(seconds=60)))["queued"] == 1
    assert (
        item.service.get(item.identity, item.store, item.workflow["workflow_id"])["schedule"][
            "last_error"
        ]
        is None
    )


def test_schedule_original_membership_revocation_and_rejoin_never_reauthorize(queue_env):
    item = queue_env
    activate(item)
    now, _ = due(item)
    item.env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (item.identity.tenant_id, item.identity.actor_id),
    )
    item.env["admin"].execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES(%s,%s,%s,'owner','active')",
        (str(uuid4()), item.identity.tenant_id, item.identity.actor_id),
    )
    report = run(item, consumer(item, now))
    assert report["queued"] == 0
    assert report["errors"] == [(item.workflow["workflow_id"], "activation_membership_revoked")]
    head = item.service.get(item.identity, item.store, item.workflow["workflow_id"])
    assert head["schedule"]["last_error"] == "activation_membership_revoked"
    assert head["schedule"]["next_due_at"] is None
    assert run(item, consumer(item, now + timedelta(hours=1)))["scanned"] == 0
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM store_workflow_runs").fetchone()["n"] == 0
    )


def test_schedule_scope_is_applied_before_callback_and_due_cursor_changes(queue_env):
    item = queue_env
    activate(item)
    now, first = due(item)
    assert run(item, consumer(item, now), workflow_ids=(str(uuid4()),))["scanned"] == 0
    report = consumer(item, now).run_once(
        item.identity.tenant_id, store_ids=(item.env["seeds"]["store_b"],)
    )
    assert report["scanned"] == 0
    head = item.service.get(item.identity, item.store, item.workflow["workflow_id"])
    assert datetime.fromisoformat(head["schedule"]["next_due_at"]) == first
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM store_workflow_runs").fetchone()["n"] == 0
    )


def test_control_cas_fences_aba_and_preserves_epoch_on_revision_activation(queue_env):
    item = queue_env
    active = activate(item)
    repository = PostgresStoreWorkflowRepository(item.env["app"])

    def control(action, version, **changes):
        return repository.command(
            item.identity,
            item.store,
            item.workflow["workflow_id"],
            command_id=str(uuid4()),
            operation="control",
            payload={
                "expected_active_revision": 2,
                "expected_control_version": version,
                "action": action,
                "scheduling_configured": True,
                **changes,
            },
        )

    paused = control("pause", active["control_version"])
    assert paused["cancellation_epoch"] == 1 and paused["schedule"]["next_due_at"] is None
    resumed = control("resume", paused["control_version"])
    assert resumed["cancellation_epoch"] == 1
    assert (
        resumed["schedule"]["activation_command_id"] != active["schedule"]["activation_command_id"]
    )
    assert datetime.fromisoformat(resumed["schedule"]["next_due_at"]) > datetime.now(UTC)
    with pytest.raises(WorkflowConflict):
        control("stop", active["control_version"])
    with pytest.raises(WorkflowConflict):
        control("stop", resumed["control_version"], expected_draft_revision=1)
    changed = margin_definition()
    item.service.save_draft(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=2,
        definition=changed,
    )
    new = repository.command(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        operation="activate",
        payload={
            "draft_revision": 3,
            "expected_active_revision": 2,
            "expected_control_version": resumed["control_version"],
            "scheduling_configured": True,
        },
    )
    assert new["control_version"] == resumed["control_version"] + 1
    assert new["cancellation_epoch"] == resumed["cancellation_epoch"]
