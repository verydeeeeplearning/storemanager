"""Real app-role persistence, current membership, CAS and immutable receipt checks."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.entities.store_workflow import WorkflowConflict, WorkflowUnavailable
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.store_workflows import PostgresStoreWorkflowRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_conversations_pg import build_conversation_env
from test.unit.domain.test_store_workflow import margin_definition

pytestmark = pytest.mark.integration


@pytest.fixture
def workflow_env(seed_tenants, pg_admin, app_conn_factory):
    env = build_conversation_env(seed_tenants, pg_admin, app_conn_factory)
    store = env["conversation"].store_ids[0]
    identity = ProductIdentity(env["access"].tenant_id, env["access"].actor_id, "owner", store)
    return (
        env,
        identity,
        store,
        StoreWorkflowService(PostgresStoreWorkflowRepository(app_conn_factory)),
    )


def create_workflow(value, **changes):
    _, identity, store, service = value
    args = {"command_id": str(uuid4()), "definition": margin_definition()}
    args.update(changes)
    return service.create(identity, store, **args)


def test_store_workflow_pg_durable_replay_and_body_conflict(workflow_env):
    env, identity, store, service = workflow_env
    command = str(uuid4())
    first = create_workflow(workflow_env, command_id=command)
    fresh = StoreWorkflowService(PostgresStoreWorkflowRepository(env["app"]))
    assert fresh.get(identity, store, first["workflow_id"]) == first
    assert create_workflow(workflow_env, command_id=command) == first
    changed = margin_definition()
    changed["title"] = "다른 업무"
    with pytest.raises(WorkflowConflict):
        create_workflow(workflow_env, command_id=command, definition=changed)
    assert len(service.list(identity, store)) == 1


def test_store_workflow_pg_layout_is_separate_and_draft_cas_preserves_active(workflow_env):
    _, identity, store, service = workflow_env
    first = create_workflow(workflow_env)
    workflow = first["workflow_id"]
    active = service.activate(
        identity,
        store,
        workflow,
        command_id=str(uuid4()),
        draft_revision=1,
        expected_active_revision=None,
        expected_control_version=0,
    )
    saved = service.save_layout(
        identity,
        store,
        workflow,
        command_id=str(uuid4()),
        expected_revision=1,
        layout={"positions": [{"node_id": "n1", "x": 20, "y": 50}]},
    )
    assert saved["draft_revision"] == active["active_revision"] == 1
    assert saved["layout_revision"] == 2
    assert saved["semantic_digest"] == active["semantic_digest"]
    changed = margin_definition()
    changed["title"] = "수정한 업무"
    saved = service.save_draft(
        identity, store, workflow, command_id=str(uuid4()), expected_revision=1, definition=changed
    )
    assert (saved["draft_revision"], saved["active_revision"]) == (2, 1)
    assert service.get_active(identity, store, workflow)["definition"]["title"] == first["title"]
    with pytest.raises(WorkflowConflict):
        service.save_draft(
            identity,
            store,
            workflow,
            command_id=str(uuid4()),
            expected_revision=1,
            definition=changed,
        )
    assert len(service.revisions(identity, store, workflow)) == 2


def test_store_workflow_pg_parallel_create_retry_and_draft_cas(workflow_env):
    _, identity, store, service = workflow_env
    command = str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda _: create_workflow(workflow_env, command_id=command), range(2))
        )
    assert results[0] == results[1]
    workflow = results[0]["workflow_id"]

    def edit(title):
        definition = margin_definition()
        definition["title"] = title
        try:
            return service.save_draft(
                identity,
                store,
                workflow,
                command_id=str(uuid4()),
                expected_revision=1,
                definition=definition,
            )["draft_revision"]
        except WorkflowConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(edit, ["동시 수정 하나", "동시 수정 둘"]))
    assert sorted(map(str, results)) == ["2", "conflict"]


def test_store_workflow_pg_current_membership_rechecked_on_receipt_replay(workflow_env):
    env, identity, store, service = workflow_env
    command = str(uuid4())
    created = create_workflow(workflow_env, command_id=command)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (identity.tenant_id, identity.actor_id),
    )
    with pytest.raises(PermissionDenied):
        create_workflow(workflow_env, command_id=command)
    with pytest.raises(PermissionDenied):
        service.get(identity, store, created["workflow_id"])


def test_store_workflow_pg_store_tenant_and_immutable_revision_permissions(workflow_env):
    env, identity, store, service = workflow_env
    created = create_workflow(workflow_env)
    with pytest.raises(PermissionDenied):
        service.list(identity, env["seeds"]["store_b"])
    with env["app"]() as conn:
        GucTenantScope(env["seeds"]["tenant_b"]).apply(conn)
        assert conn.execute("SELECT workflow_id FROM store_workflows").fetchall() == []
    with env["app"]() as conn:
        GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
        with pytest.raises(InsufficientPrivilege):
            conn.execute(
                "UPDATE store_workflow_revisions SET semantic_digest=%s WHERE workflow_id=%s",
                ("a" * 64, created["workflow_id"]),
            )


def test_store_workflow_pg_invalid_graph_and_unconfigured_schedule_never_activate(workflow_env):
    _, identity, store, service = workflow_env
    invalid = margin_definition()
    invalid["edges"][2]["target"] = "n4"
    draft = create_workflow(workflow_env, definition=invalid)
    assert draft["validation"]["valid"] is False
    with pytest.raises(InvalidValue):
        service.activate(
            identity,
            store,
            draft["workflow_id"],
            command_id=str(uuid4()),
            draft_revision=1,
            expected_active_revision=None,
            expected_control_version=0,
        )
    definition = margin_definition()
    definition["trigger"] = {"kind": "daily", "time": "18:00", "timezone": "Asia/Seoul"}
    draft = create_workflow(workflow_env, definition=definition)
    with pytest.raises(WorkflowUnavailable, match="매일 실행 예약"):
        service.activate(
            identity,
            store,
            draft["workflow_id"],
            command_id=str(uuid4()),
            draft_revision=1,
            expected_active_revision=None,
            expected_control_version=0,
        )
    unchanged = service.get(identity, store, draft["workflow_id"])
    assert unchanged["state"] == "draft" and unchanged["active_revision"] is None


def test_store_workflow_pg_pause_resume_stop_are_persisted_transitions(workflow_env):
    env, identity, store, service = workflow_env
    created = create_workflow(workflow_env)
    workflow = created["workflow_id"]
    service.activate(
        identity,
        store,
        workflow,
        command_id=str(uuid4()),
        draft_revision=1,
        expected_active_revision=None,
        expected_control_version=0,
    )
    for control_version, (action, state) in enumerate(
        [("pause", "paused"), ("resume", "active"), ("stop", "stopped")], start=1
    ):
        result = service.control(
            identity,
            store,
            workflow,
            command_id=str(uuid4()),
            expected_active_revision=1,
            expected_control_version=control_version,
            action=action,
        )
        assert result["state"] == state
    with pytest.raises(WorkflowConflict):
        service.control(
            identity,
            store,
            workflow,
            command_id=str(uuid4()),
            expected_active_revision=1,
            expected_control_version=4,
            action="resume",
        )
    assert (
        env["admin"].execute("SELECT count(*) n FROM store_workflow_activations").fetchone()["n"]
        == 4
    )


def test_store_workflow_pg_source_guard_rechecked_before_commit_rolls_back(workflow_env):
    env, identity, store, _ = workflow_env
    calls = []

    def current(cur):
        calls.append(cur)
        if len(calls) == 2:
            raise PermissionDenied("source lease was revoked")

    service = StoreWorkflowService(
        PostgresStoreWorkflowRepository(env["app"], assert_current=current)
    )
    with pytest.raises(PermissionDenied, match="revoked"):
        service.create(identity, store, command_id=str(uuid4()), definition=margin_definition())
    assert len(calls) == 2 and calls[0] is calls[1]
    assert env["admin"].execute("SELECT count(*) n FROM store_workflows").fetchone()["n"] == 0
    assert (
        env["admin"].execute("SELECT count(*) n FROM store_workflow_commands").fetchone()["n"] == 0
    )
