"""Return and retention enumeration use exact tenant/store scope on real workflow records."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.errors import PermissionDenied
from src.infrastructure.governance.manager_data import bind_manager_reader, enumerate_refs
from src.infrastructure.governance.return_artifact import capture_resource
from src.infrastructure.governance.store import PostgresGovernanceService
from src.infrastructure.persistence.store_workflow_changes import PostgresStoreWorkflowChanges
from src.infrastructure.persistence.store_workflow_trials import PostgresStoreWorkflowTrials
from src.infrastructure.persistence.store_workflows import PostgresStoreWorkflowRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.store_workflow_evaluator import SyntheticWorkflowEvaluator

from test.harness.test_store_workflow_governance import TABLES
from test.integration.test_store_workflow_pg import workflow_env as workflow_env
from test.unit.domain.test_store_workflow import margin_definition

pytestmark = pytest.mark.integration


def seed_workflow(env, service, identity, store):
    workflow = service.create(
        identity, store, command_id=str(uuid4()), definition=margin_definition()
    )
    service.activate(
        identity,
        store,
        workflow["workflow_id"],
        command_id=str(uuid4()),
        draft_revision=1,
        expected_active_revision=None,
        expected_control_version=0,
    )
    run = str(uuid4())
    env["admin"].execute(
        "INSERT INTO store_workflow_runs(tenant_id,store_id,run_id,workflow_id,revision,"
        "semantic_digest,requested_by,command_id,business_date) "
        "VALUES(%s,%s,%s,%s,1,%s,%s,%s,current_date)",
        (
            identity.tenant_id,
            store,
            run,
            workflow["workflow_id"],
            workflow["semantic_digest"],
            identity.actor_id,
            str(uuid4()),
        ),
    )
    env["admin"].execute(
        "INSERT INTO store_workflow_run_steps(tenant_id,store_id,run_id,node_id,"
        "node_type,ordinal,output) "
        "VALUES(%s,%s,%s,'n0','start',1,'{}')",
        (identity.tenant_id, store, run),
    )
    PostgresStoreWorkflowTrials(env["app"]).submit(
        identity,
        store,
        workflow["workflow_id"],
        command_id=str(uuid4()),
        draft_revision=1,
        synthetic_inputs={"sales_krw": 123456, "direct_cost_krw": 23456},
        business_date="2026-10-24",
    )
    # A blocked change set adds one decision record without a new revision.
    StoreWorkflowService(
        PostgresStoreWorkflowRepository(env["app"]),
        evaluator=SyntheticWorkflowEvaluator(),
        changes=PostgresStoreWorkflowChanges(env["app"]),
    ).change(
        identity,
        store,
        workflow["workflow_id"],
        command_id=str(uuid4()),
        operations=[{"op": "remove_node", "node_id": "n3"}],
        business_date="2026-10-24",
        origin="manager",
    )
    env["admin"].execute(
        "INSERT INTO store_workflow_worker_health(tenant_id,store_id,workflow_ids,running,"
        "last_poll_at,last_success_at) VALUES(%s,%s,%s,true,clock_timestamp(),clock_timestamp())",
        (identity.tenant_id, store, [workflow["workflow_id"]]),
    )
    return workflow["workflow_id"], run


def test_store_workflow_governance_return_and_enumeration_exclude_other_store_and_tenant(
    workflow_env,
):
    env, identity, store, service = workflow_env
    own_workflow, own_run = seed_workflow(env, service, identity, store)
    second = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(tenant_id,id,name) VALUES(%s,%s,'다른 지점')",
        (identity.tenant_id, second),
    )
    second_workflow, second_run = seed_workflow(env, service, identity, second)
    foreign_actor = str(uuid4())
    foreign_tenant, foreign_store = env["seeds"]["tenant_b"], env["seeds"]["store_b"]
    env["admin"].execute(
        "INSERT INTO users(tenant_id,id,role) VALUES(%s,%s,'owner')",
        (foreign_tenant, foreign_actor),
    )
    env["admin"].execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES(%s,%s,%s,'owner','active')",
        (str(uuid4()), foreign_tenant, foreign_actor),
    )
    foreign = ProductIdentity(foreign_tenant, foreign_actor, "owner", foreign_store)
    foreign_workflow, foreign_run = seed_workflow(env, service, foreign, foreign_store)
    with env["app"]() as conn, conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
        bind_manager_reader(cur, identity, store)
        captured = capture_resource(
            cur,
            identity.tenant_id,
            store,
            datetime.now(UTC) + timedelta(seconds=1),
            "manager_intents",
        )
    rows = captured["rows"]
    assert {row["sourceTable"] for row in rows} == TABLES
    assert {str(row["store_id"]) for row in rows} == {store}
    returned = str(rows)
    assert own_workflow in returned and own_run in returned
    assert not any(
        value in returned for value in (second_workflow, second_run, foreign_workflow, foreign_run)
    )
    # Enumeration reads identifiers only through the trusted governance cursor, never deletion.
    with env["admin"].cursor() as cur:
        own = enumerate_refs(cur, "manager_intent", tenant_id=identity.tenant_id, store_id=store)
        tenant = enumerate_refs(cur, "manager_intent", tenant_id=identity.tenant_id, store_id=None)
    # head, revision, create+activate commands, activation, run, step, trial, change set
    assert len(own) == 9
    assert f"workflow/{own_workflow}" in own and f"workflow_run/{own_run}" in own
    assert f"workflow/{second_workflow}" not in own
    assert f"workflow/{second_workflow}" in tenant
    assert f"workflow/{foreign_workflow}" not in tenant
    assert any(ref.startswith("workflow_trial/") for ref in own)
    assert any(ref.startswith("workflow_change/") for ref in own)


def test_store_workflow_offboarding_returns_definitions_and_steps_through_download(
    workflow_env, admin_conn_factory
):
    env, identity, store, service = workflow_env
    workflow, run = seed_workflow(env, service, identity, store)
    second = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(tenant_id,id,name) VALUES(%s,%s,'반환 제외 지점')",
        (identity.tenant_id, second),
    )
    other_workflow, other_run = seed_workflow(env, service, identity, second)
    governance = PostgresGovernanceService(env["app"], admin_conn_factory)
    cutoff = datetime.now(UTC)
    request = governance.request_store_offboarding(
        identity,
        store_id=store,
        effective_at=cutoff,
        return_cutoff_at=cutoff,
        return_kinds=("manager_intents",),
        authority_ref="synthetic://workflow-return",
    )
    selected = next(item for item in request["items"] if item["resourceKind"] == "manager_intents")
    assert selected["included"] is True and selected["rowCount"] == 9
    assert 1 <= len(selected["resourceTable"].strip()) <= 100
    assert (
        "workflows/revisions/layouts/commands/activations/runs/steps" in selected["resourceTable"]
    )
    governance.approve_store_offboarding(identity, request["requestId"])
    governance.activate_store_offboarding(identity, request["requestId"])
    artifact = governance.prepare_return_artifact(
        identity,
        request["requestId"],
        idempotency_key="workflow-full-return",
    )
    data = governance.download_return_artifact(
        identity, request["requestId"], artifact["artifactId"]
    )
    assert sha256(data).hexdigest() == artifact["contentSha256"]
    payload = json.loads(data)
    rows = payload["resources"]["manager_intents"]["rows"]
    assert artifact["rowCounts"]["manager_intents"] == len(rows) == 9
    assert {row["sourceTable"] for row in rows} == TABLES
    assert {row["store_id"] for row in rows} == {store}
    revision = next(row for row in rows if row["sourceTable"] == "store_workflow_revisions")
    assert revision["workflow_id"] == workflow and revision["definition"] == margin_definition()
    step = next(row for row in rows if row["sourceTable"] == "store_workflow_run_steps")
    assert step["run_id"] == run and step["node_id"] == "n0" and step["output"] == {}
    head = next(row for row in rows if row["sourceTable"] == "store_workflows")
    assert head["control_version"] == 1 and head["cancellation_epoch"] == 0
    assert head["current_activation_command_id"] and head["next_due_at"] is None
    activation = next(row for row in rows if row["sourceTable"] == "store_workflow_activations")
    assert activation["acting_for_role"] == "owner" and activation["membership_ref"]
    execution = next(row for row in rows if row["sourceTable"] == "store_workflow_runs")
    assert execution["trigger_kind"] == "manual" and execution["cancellation_epoch"] == 0
    assert execution["activation_command_id"] is execution["scheduled_for_at"] is None
    assert execution["coalesced_from_at"] is None
    trial = next(row for row in rows if row["sourceTable"] == "store_workflow_trials")
    assert trial["workflow_id"] == workflow and trial["simulation_only"] is True
    assert trial["definition"] == margin_definition()
    assert trial["input_snapshot"]["sales_krw"] == 123456
    assert trial["simulation_result"]["margin"]["total_direct_cost_margin_krw"] == 100000
    assert trial["runtime"] == "langgraph" and trial["runtime_version"]
    change = next(row for row in rows if row["sourceTable"] == "store_workflow_change_sets")
    assert change["status"] == "blocked" and change["base_draft_revision"] == 1
    assert change["operations"] == [{"op": "remove_node", "node_id": "n3"}]
    assert change["check_report"]["status"] == "blocked"
    assert other_workflow.encode() not in data and other_run.encode() not in data
    assert (
        governance.prepare_return_artifact(
            identity,
            request["requestId"],
            idempotency_key="workflow-full-return",
        )
        == artifact
    )
    with pytest.raises(PermissionDenied):
        governance.download_return_artifact(
            replace(identity, store_id=second),
            request["requestId"],
            artifact["artifactId"],
        )


def test_store_workflow_scheduled_provenance_and_cancel_fence_survive_return(workflow_env):
    env, identity, store, service = workflow_env
    workflow, _ = seed_workflow(env, service, identity, store)
    definition = margin_definition()
    definition["trigger"] = {"kind": "daily", "time": "09:00", "timezone": "Asia/Seoul"}
    service.save_draft(
        identity,
        store,
        workflow,
        command_id=str(uuid4()),
        expected_revision=1,
        definition=definition,
    )
    service.scheduling_configured = True
    active = service.activate(
        identity,
        store,
        workflow,
        command_id=str(uuid4()),
        draft_revision=2,
        expected_active_revision=1,
        expected_control_version=1,
    )
    paused = service.control(
        identity,
        store,
        workflow,
        command_id=str(uuid4()),
        action="pause",
        expected_active_revision=2,
        expected_control_version=active["control_version"],
    )
    resumed = service.control(
        identity,
        store,
        workflow,
        command_id=str(uuid4()),
        action="resume",
        expected_active_revision=2,
        expected_control_version=paused["control_version"],
    )
    scheduled = datetime.now(UTC).replace(microsecond=0) - timedelta(days=1)
    coalesced = scheduled - timedelta(days=2)
    run_id = str(uuid4())
    env["admin"].execute(
        "INSERT INTO store_workflow_runs(tenant_id,store_id,run_id,workflow_id,revision,"
        "semantic_digest,requested_by,command_id,business_date,trigger_kind,activation_command_id,"
        "scheduled_for_at,cancellation_epoch,coalesced_from_at) "
        "VALUES(%s,%s,%s,%s,2,%s,%s,%s,%s,'schedule',%s,%s,%s,%s)",
        (
            identity.tenant_id,
            store,
            run_id,
            workflow,
            resumed["semantic_digest"],
            identity.actor_id,
            str(uuid4()),
            scheduled.date() - timedelta(days=1),
            resumed["schedule"]["activation_command_id"],
            scheduled,
            resumed["cancellation_epoch"],
            coalesced,
        ),
    )
    env["admin"].execute(
        "UPDATE store_workflows SET last_schedule_error='schedule_submission_failed',"
        "last_schedule_checked_at=clock_timestamp() WHERE workflow_id=%s",
        (workflow,),
    )
    with env["app"]() as conn, conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
        bind_manager_reader(cur, identity, store)
        captured = capture_resource(
            cur,
            identity.tenant_id,
            store,
            datetime.now(UTC) + timedelta(seconds=1),
            "manager_intents",
        )
    rows = captured["rows"]
    head = next(row for row in rows if row["sourceTable"] == "store_workflows")
    assert head["control_version"] == 4 and head["cancellation_epoch"] == 1
    assert head["last_schedule_error"] == "schedule_submission_failed"
    assert head["last_schedule_checked_at"] and head["next_due_at"]
    assert (
        str(head["current_activation_command_id"]) == resumed["schedule"]["activation_command_id"]
    )
    execution = next(
        row
        for row in rows
        if row["sourceTable"] == "store_workflow_runs" and str(row["run_id"]) == run_id
    )
    assert execution["trigger_kind"] == "schedule" and execution["cancellation_epoch"] == 1
    assert execution["activation_command_id"] == head["current_activation_command_id"]
    assert execution["scheduled_for_at"] == scheduled
    assert execution["coalesced_from_at"] == coalesced
