"""Actual app-role metadata, current review queue and signed mixed-source keyset reads."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.application.use_cases.manager_activity import ManagerActivityService
from src.application.use_cases.product_actions import ProductAction, ProductIdentity
from src.domain.entities.manager_case import resume_manager_case_monitoring
from src.domain.errors import PermissionDenied
from src.domain.services.manager_activity_cursor import ManagerActivityCursorCodec
from src.domain.value_objects.manager import CaseLifecycle
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.api.product_approvals import PostgresProductApprovalService
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.manager_activity import PostgresManagerActivityRead
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

from test.builders import make_identity, make_policy
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import ask_owner
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration


@pytest.fixture
def activity_env(seed_tenants, pg_admin, app_conn_factory):
    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]
    actor, proposer = str(uuid4()), str(uuid4())
    for user in (actor, proposer):
        pg_admin.execute(
            "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner')", (user, tenant)
        )
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'owner','active')",
            (str(uuid4()), tenant, user, store),
        )
    identity = ProductIdentity(tenant, actor, "owner", store)
    now = datetime.now(UTC) - timedelta(seconds=2)
    opened = make_case_change(tenant, store, opened_at=now)
    case = PostgresManagerCaseRepository(app_conn_factory).create(
        replace(
            opened,
            case=replace(
                opened.case,
                title="PRIVATE reviewed goal",
                lifecycle=CaseLifecycle.MONITORING,
                next_check_at=now + timedelta(hours=1),
                run_refs=(),
            ),
        ),
        GucTenantScope(tenant),
        store_id=store,
    )
    with app_conn_factory() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(tenant).apply(conn)
        promise = PostgresWakeupLedger(app_conn_factory).schedule_case_monitoring_in_transaction(
            cur,
            case,
            source_ref=f"activity-test:{case.case_id}",
            created_by=actor,
            now=now,
        )
    run_id = str(uuid4())
    run_identity = make_identity(
        tenant_id=tenant, store_id=store, run_id=run_id, actor_id=actor, actor_role="owner"
    )
    PostgresRunStateStore(app_conn_factory).create(
        run_identity,
        make_policy(tenant_id=tenant),
        GucTenantScope(tenant),
        status=RunStatus.COMPLETED,
        capability="mon03",
    )
    approvals = PostgresProductApprovalService(app_conn_factory)
    approvals.stage(
        ProductIdentity(tenant, proposer, "owner", store),
        ProductAction("orders", "PRIVATE proposal preview", "activity-order"),
    )
    pg_admin.execute(
        "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,diff_ref) "
        "VALUES (%s,%s,%s,'manager_case_created',%s,'PRIVATE audit payload')",
        (str(uuid4()), tenant, actor, case.case_id),
    )
    repo = PostgresManagerActivityRead(app_conn_factory, approval_reader=approvals.list_pending)
    return dict(
        repo=repo,
        identity=identity,
        store=store,
        tenant=tenant,
        admin=pg_admin,
        promise=promise,
        case=case,
        run_id=run_id,
        approvals=approvals,
        app=app_conn_factory,
    )


def read(env, **changes):
    args = dict(as_of=datetime.now(UTC), before=None, limit=100, now=datetime.now(UTC))
    args.update(changes)
    return env["repo"].page(env["identity"], env["store"], **args)


def test_real_mixed_feed_uses_fixed_labels_and_future_promise_without_private_payload(activity_env):
    page = read(activity_env)
    assert {item.kind.value for item in page.items} == {
        "audit",
        "run_finished",
        "case_active",
        "followup_scheduled",
        "approval_pending",
    }
    assert "PRIVATE" not in repr(page) and activity_env["identity"].actor_id not in repr(page)
    promise = next(item for item in page.items if item.kind.value == "followup_scheduled")
    assert promise.scheduled_for == activity_env["promise"].due_at
    assert "완료" not in promise.label


def test_signed_keyset_has_no_duplicates_and_preserves_snapshot_with_same_timestamp_sources(
    activity_env,
):
    service = ManagerActivityService(
        activity_env["repo"], cursor_codec=ManagerActivityCursorCodec(b"k" * 32)
    )
    all_items = []
    cursor = None
    for _ in range(10):
        page = service.list(
            activity_env["identity"], store_id=activity_env["store"], limit=2, cursor=cursor
        )
        all_items.extend(page.items)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert len(all_items) >= 5 and len({item.entry_id for item in all_items}) == len(all_items)
    assert [(item.occurred_at, item.entry_id) for item in all_items] == sorted(
        [(item.occurred_at, item.entry_id) for item in all_items], reverse=True
    )


@pytest.mark.security
@pytest.mark.parametrize("change", ["store", "role", "revoked"])
def test_current_scope_or_role_change_refuses_activity(activity_env, change):
    env = activity_env
    if change == "store":
        env["store"] = str(uuid4())
    else:
        env["admin"].execute(
            "UPDATE tenant_memberships SET "
            + ("role='staff'" if change == "role" else "status='revoked'")
            + " WHERE user_id=%s",
            (env["identity"].actor_id,),
        )
    with pytest.raises(PermissionDenied):
        read(env)


@pytest.mark.security
def test_privileged_connection_cannot_read_activity(activity_env, admin_conn_factory):
    activity_env["repo"] = PostgresManagerActivityRead(
        admin_conn_factory, approval_reader=lambda identity: ()
    )
    with pytest.raises(PermissionDenied, match="app database role"):
        read(activity_env)


def test_cancelled_promises_are_not_presented_as_scheduled_checks(activity_env):
    env = activity_env
    env["admin"].execute(
        "UPDATE agent_wakeup_commitments SET status='cancelled',version=version+1,"
        "closed_at=clock_timestamp() WHERE commitment_id=%s",
        (env["promise"].commitment_id,),
    )
    assert all(item.kind.value != "followup_scheduled" for item in read(env).items)


def question_feed(value, *, actor=None, approval_reader=None):
    access = actor or value["env"]["access"]
    store = next(iter(access.authorized_store_ids))
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, store)
    queue = PostgresProductApprovalService(value["env"]["app"])
    repo = PostgresManagerActivityRead(
        value["env"]["app"], approval_reader=approval_reader or queue.list_pending
    )
    return ManagerActivityService(repo, cursor_codec=ManagerActivityCursorCodec(b"q" * 32)).list(
        identity, store_id=store, limit=100
    )


@pytest.mark.security
def test_actual_private_question_is_generic_and_visible_only_to_original_current_owner(
    followup_env,
):
    value = followup_env
    ask_owner(value, text="PRIVATE question instructions")
    items = question_feed(value).items
    question = next(item for item in items if item.kind.value == "owner_question")
    assert question.case_id == value["case_id"]
    assert question.label == "점주님의 확인을 기다리고 있어요."
    assert "PRIVATE" not in repr(items) and value["env"]["access"].actor_id not in repr(items)
    other = question_feed(value, actor=value["env"]["other"])
    assert all(item.kind.value != "owner_question" for item in other.items)


@pytest.mark.security
def test_expired_private_question_is_omitted_after_real_approval_queue_wait(
    followup_env, monkeypatch
):
    value = followup_env
    # Use the server's bounded retention setting; immutable notes are never rewritten.
    monkeypatch.setattr(value["tools"], "_retention_seconds", 1)
    ask_owner(value)

    def delayed_queue(identity):
        sleep(1.1)
        return ()

    assert all(
        item.kind.value != "owner_question"
        for item in question_feed(value, approval_reader=delayed_queue).items
    )


def test_question_does_not_remain_pending_after_actual_human_case_resume(followup_env):
    value = followup_env
    case = ask_owner(value)
    assert any(item.kind.value == "owner_question" for item in question_feed(value).items)
    now = datetime.now(UTC)
    change = resume_manager_case_monitoring(
        case=case,
        expected_tenant_id=case.tenant_id,
        expected_store_id=case.store_id,
        monitoring_ref="human:activity-question-reviewed",
        next_check_at=now + timedelta(hours=1),
        event_id=str(uuid4()),
        idempotency_key="resume-after-question",
        actor_ref=value["env"]["access"].actor_id,
        occurred_at=now,
    )
    value["cases"].compare_and_set(change, case.version, value["scope"], store_id=case.store_id)
    assert all(item.kind.value != "owner_question" for item in question_feed(value).items)
