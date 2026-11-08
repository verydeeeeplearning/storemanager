"""Studio-only admission, health, singleton and queue recovery against isolated PostgreSQL."""

import os
from datetime import UTC, datetime
from threading import Event
from uuid import uuid4

import pytest
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.store_workflow_worker import (
    PostgresWorkflowWorkerHealth,
    ScopedWorkflowMessageProcessing,
    workflow_worker_singleton,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.store_workflow_worker import WorkflowWorkerScope

from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_store_workflow_engine_pg import submit
from test.integration.test_store_workflow_queue_pg import queue_env as queue_env

pytestmark = pytest.mark.integration


def processing(item, workflow_ids=None):
    return ScopedWorkflowMessageProcessing(
        item.env["app"],
        maintenance_conn_factory=item.env["maintenance"],
        scope=WorkflowWorkerScope(item.identity.tenant_id, (item.store,), workflow_ids),
        stop=Event(),
    )


def test_discovery_excludes_ordinary_messages_other_workflows_and_empty_allowlist(queue_env):
    item = queue_env
    receipt = submit(item)
    selected = processing(item)
    due = selected.due_messages(tenant_id=item.identity.tenant_id, limit=100)
    assert [row.message_id for row in due] == [receipt["message_id"]]
    assert item.env["message"].message_id not in [row.message_id for row in due]
    for ids in ((), (str(uuid4()),)):
        assert (
            processing(item, ids).due_messages(tenant_id=item.identity.tenant_id, limit=100) == ()
        )


def test_only_linked_scoped_manager_run_is_eligible_and_queue_cleanup_is_scoped(queue_env):
    item = queue_env
    receipt = submit(item)
    selected = processing(item)
    claim = selected.claim(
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
    assert selected.run_ids() == (opened.run_id,)
    ordinary = str(uuid4())
    item.env["admin"].execute(
        "INSERT INTO graph_runs(run_id,tenant_id,status) VALUES(%s,%s,'created')",
        (ordinary, item.identity.tenant_id),
    )
    item.env["admin"].execute(
        "UPDATE graph_runs SET lease_owner='unrelated-worker',"
        "lease_expires_at=clock_timestamp()-interval '2 minutes' WHERE run_id=%s",
        (ordinary,),
    )
    queue = PostgresRunQueue(item.env["app"])
    claims = queue.claim_due(
        "studio", GucTenantScope(item.identity.tenant_id), include_run_ids=selected.run_ids()
    )
    assert [row.run_id for row in claims] == [opened.run_id]
    row = (
        item.env["admin"]
        .execute("SELECT status,lease_owner FROM graph_runs WHERE run_id=%s", (ordinary,))
        .fetchone()
    )
    assert row["status"] == "created" and row["lease_owner"] == "unrelated-worker"
    health = PostgresWorkflowWorkerHealth(item.env["app"], item.env["maintenance"])
    health.record(selected.scope, running=True, success=False, error=None)
    item.env["admin"].execute(
        "UPDATE store_workflow_worker_health SET "
        "last_poll_at=clock_timestamp()-interval '2 minutes'"
    )
    assert health.status(item.identity, item.store)["status"] == "busy"
    item.env["admin"].execute(
        "UPDATE graph_runs SET lease_expires_at=clock_timestamp()-interval '2 minutes' "
        "WHERE run_id=%s",
        (opened.run_id,),
    )
    assert health.status(item.identity, item.store)["status"] == "stale"


def test_health_is_scoped_sanitized_and_idle_staleness_is_real(queue_env):
    item = queue_env
    health = PostgresWorkflowWorkerHealth(item.env["app"], item.env["maintenance"])
    scope = WorkflowWorkerScope(item.identity.tenant_id, (item.store,))
    assert health.status(item.identity, item.store)["status"] == "stopped"
    health.record(scope, running=True, success=True, error=None)
    value = health.status(item.identity, item.store)
    assert value["status"] == "running"
    assert set(value) == {"status", "last_poll_at", "last_success_at", "last_error", "workflow_ids"}
    assert value["workflow_ids"] is None
    selected = WorkflowWorkerScope(item.identity.tenant_id, (item.store,), (str(uuid4()),))
    health.record(selected, running=True, success=True, error=None)
    assert health.status(item.identity, item.store)["workflow_ids"] == list(selected.workflow_ids)
    item.env["admin"].execute(
        "UPDATE store_workflow_worker_health SET "
        "last_poll_at=clock_timestamp()-interval '2 minutes'"
    )
    assert health.status(item.identity, item.store)["status"] == "stale"
    health.record(scope, running=False, success=False, error=None)
    assert health.status(item.identity, item.store)["status"] == "stopped"


def test_db_singleton_survives_transaction_and_releases_on_exit(queue_env):
    item = queue_env
    with workflow_worker_singleton(item.env["app"], item.identity.tenant_id):
        with pytest.raises(RuntimeError, match="already_running"):
            with workflow_worker_singleton(item.env["app"], item.identity.tenant_id):
                pytest.fail("second worker acquired the same tenant singleton")
    with workflow_worker_singleton(item.env["app"], item.identity.tenant_id):
        pass


def test_real_scoped_factory_assembles_native_runtime_and_polls_without_any_model(
    queue_env, monkeypatch
):
    from scripts.dev.run_manager_demo import enable_manager_demo
    from src.infrastructure.composition import config, parts, runtime
    from src.infrastructure.composition.store_workflow_worker import build_store_workflow_worker

    item = queue_env
    with item.env["app"]() as conn:
        app_dsn = conn.info.dsn
    environment = dict(os.environ)
    environment.update({"APP_ENV": "dev", "DATABASE_URL": app_dsn, "STOREOS_TRACE_SINK": "none"})
    for key in ("RUNTIME_ARTIFACT_MANIFEST_JSON", "SERVICE_VERSION", "RUNTIME_CANARY_SALT_VERSION"):
        environment.pop(key, None)
    monkeypatch.setattr(os, "environ", environment)
    enable_manager_demo()
    monkeypatch.setattr(config, "_conn_factory", lambda dsn: item.env["app"])
    monkeypatch.setattr(parts, "manager_maintenance_connector", lambda: item.env["maintenance"])

    class NoModel:
        def complete(self, *args, **kwargs):
            pytest.fail("factory/idle scoped poll cannot call a model")

    monkeypatch.setattr(runtime, "_build_tick_model_gateway", lambda connect: NoModel())
    worker, exporter = build_store_workflow_worker(
        WorkflowWorkerScope(item.identity.tenant_id, (item.store,)),
        schedules=parts.build_store_workflow_schedules(item.env["app"]),
        budget_limits={
            "max_turns": 8,
            "max_output_tokens_per_call": 2048,
            "max_output_tokens": 16384,
            "max_cost_krw": 300,
        },
    )
    try:
        assert worker.poll()["errors"] == []
        assert (
            PostgresWorkflowWorkerHealth(item.env["app"], item.env["maintenance"]).status(
                item.identity, item.store
            )["status"]
            == "running"
        )
    finally:
        worker.stop.set()
        exporter.force_flush()
        exporter.shutdown()
        config.close_connection_pools()

    cleanup = []

    class AssemblyExporter:
        def force_flush(self):
            cleanup.append("flush")
            raise RuntimeError("flush_failure")

        def shutdown(self):
            cleanup.append("shutdown")

    def fail_timing():
        raise ValueError("assembly_failure")

    monkeypatch.setattr(parts, "build_trace_exporter", lambda: AssemblyExporter())
    monkeypatch.setattr(parts, "_outer_run_timing_from_env", fail_timing)
    monkeypatch.setattr(config, "close_connection_pools", lambda: cleanup.append("pools"))
    with pytest.raises(ValueError, match="assembly_failure"):
        build_store_workflow_worker(
            WorkflowWorkerScope(item.identity.tenant_id, (item.store,)),
            schedules=parts.build_store_workflow_schedules(item.env["app"]),
        )
    assert cleanup == ["flush", "shutdown", "pools"]
