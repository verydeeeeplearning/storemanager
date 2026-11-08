"""Accepted execution receipts survive changed heads; new commands still require current state."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, datetime
from time import monotonic, sleep
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from src.domain.entities.store_workflow import WorkflowConflict, WorkflowDefinition
from src.domain.errors import PermissionDenied
from src.domain.services.manager_agent_policy import compile_manager_internal_authority
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES
from src.infrastructure.kernel.policy_hook import TOOL_SPECS
from src.infrastructure.persistence.manager_workflow_commands import PostgresManagerWorkflowCommands
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_store_workflow_engine_pg import engine_env as engine_env
from test.integration.test_store_workflow_pg import workflow_env as workflow_env
from test.integration.test_store_workflow_queue_pg import queue_env as queue_env
from test.integration.test_store_workflow_queue_pg import submit
from test.unit.domain.test_store_workflow import margin_definition

pytestmark = pytest.mark.integration


def test_store_workflow_accepted_run_replays_after_edit_pause_and_changed_body_rejects(queue_env):
    item = queue_env
    command = str(uuid4())
    first = submit(item, command)
    definition = margin_definition()
    definition["title"] = "다른 창에서 고친 업무"
    item.service.save_draft(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=1,
        definition=definition,
    )
    assert submit(item, command) == first
    with pytest.raises(WorkflowConflict):
        item.service.submit_run(
            item.identity,
            item.store,
            item.workflow["workflow_id"],
            command_id=command,
            draft_revision=2,
        )
    with pytest.raises(WorkflowConflict):
        submit(item)  # A new command cannot silently execute the old revision.
    item.service.activate(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        draft_revision=2,
        expected_active_revision=None,
        expected_control_version=0,
    )
    item.service.control(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_active_revision=2,
        expected_control_version=1,
        action="pause",
    )
    assert submit(item, command) == first
    with pytest.raises(WorkflowConflict):
        item.service.submit_run(
            item.identity,
            item.store,
            item.workflow["workflow_id"],
            command_id=str(uuid4()),
            draft_revision=2,
        )
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM store_workflow_runs").fetchone()["n"] == 1
    )
    assert (
        item.env["admin"]
        .execute(
            "SELECT count(*) n FROM agent_conversation_messages WHERE workflow_run_id IS NOT NULL"
        )
        .fetchone()["n"]
        == 1
    )


def test_store_workflow_run_replay_still_rechecks_current_membership(queue_env):
    item = queue_env
    command = str(uuid4())
    submit(item, command)
    item.env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (item.identity.tenant_id, item.identity.actor_id),
    )
    with pytest.raises(PermissionDenied):
        submit(item, command)
    assert (
        item.env["admin"].execute("SELECT count(*) n FROM store_workflow_runs").fetchone()["n"] == 1
    )


def test_store_workflow_submit_waiting_for_revision_update_reports_conflict_not_missing(engine_env):
    item = engine_env
    definition = margin_definition()
    definition["title"] = "동시 저장한 업무"
    parsed = WorkflowDefinition.from_dict(definition)
    admin = item.env["admin"]
    with ThreadPoolExecutor(max_workers=1) as pool:
        with admin.transaction():
            admin.execute(
                "INSERT INTO store_workflow_revisions(tenant_id,store_id,workflow_id,revision,"
                "definition,semantic_digest,created_by) VALUES(%s,%s,%s,2,%s,%s,%s)",
                (
                    item.identity.tenant_id,
                    item.store,
                    item.workflow["workflow_id"],
                    Jsonb(definition),
                    parsed.semantic_digest,
                    item.identity.actor_id,
                ),
            )
            admin.execute(
                "UPDATE store_workflows SET draft_revision=2 "
                "WHERE tenant_id=%s AND store_id=%s AND workflow_id=%s",
                (item.identity.tenant_id, item.store, item.workflow["workflow_id"]),
            )
            future = pool.submit(
                item.engine.submit, item.identity, item.store, item.workflow, str(uuid4())
            )
            deadline = monotonic() + 5
            while monotonic() < deadline:
                admin.execute("SELECT pg_stat_clear_snapshot()")
                waiting = admin.execute(
                    "SELECT 1 FROM pg_stat_activity WHERE datname=current_database() "
                    "AND pid<>pg_backend_pid() AND wait_event_type='Lock' "
                    "AND query LIKE '%%store_workflows%%'"
                ).fetchone()
                if waiting is not None:
                    break
                sleep(0.01)
            assert waiting is not None, "submit did not reach the held workflow head"
        with pytest.raises(WorkflowConflict):
            future.result(timeout=5)
    assert item.queued == []
    assert admin.execute("SELECT count(*) n FROM store_workflow_runs").fetchone()["n"] == 0


def test_store_workflow_real_queue_context_reads_frozen_revision_with_current_rls(
    queue_env, monkeypatch
):
    item = queue_env
    receipt = submit(item)
    specs = [TOOL_SPECS[name] for name in MANAGER_AGENT_TOOL_NAMES]
    previous_policy = item.wakeups._runs._policy_provider.snapshot_from_cursor

    def policy(cur, identity, **kwargs):
        authority = compile_manager_internal_authority(identity, specs)
        return replace(
            previous_policy(cur, identity, **kwargs),
            allowed_tools={spec.name: spec.action_risk_tier.value for spec in specs},
            **asdict(authority),
        )

    monkeypatch.setattr(item.wakeups._runs._policy_provider, "snapshot_from_cursor", policy)
    claim = item.env["processing"].claim(
        receipt["message_id"],
        item.env["access"],
        owner="context-worker",
        now=datetime.now(UTC),
        lease_seconds=120,
        max_attempts=3,
    )
    opened = item.wakeups.ensure_message(
        receipt["message_id"],
        item.env["access"],
        owner="context-worker",
        generation=claim.claim_generation,
        salt_version="workflow-context-v1",
    )
    context = claimed_context(
        item.env,
        opened.run_id,
        GucTenantScope(item.identity.tenant_id, item.identity.actor_id, "owner"),
    )
    changed = margin_definition()
    changed["title"] = "실행 접수 후 바뀐 작성본"
    item.service.save_draft(
        item.identity,
        item.store,
        item.workflow["workflow_id"],
        command_id=str(uuid4()),
        expected_revision=1,
        definition=changed,
    )
    commands = PostgresManagerWorkflowCommands(item.wakeups, item.engine)
    bound = json.loads(commands.context(context))
    assert bound["requested_run_id"] == receipt["run_id"]
    assert bound["workflow"]["definition_revision"] == bound["message_revision"] == 1
    assert bound["workflow"]["definition"] == item.workflow["definition"]
    assert bound["workflow"]["semantic_digest"] == item.workflow["semantic_digest"]
    assert bound["workflow"]["title"] != changed["title"]
    item.env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (item.identity.tenant_id, item.identity.actor_id),
    )
    with pytest.raises(PermissionDenied):
        commands.context(context)
