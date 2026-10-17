"""Authored only: exact producer role and canonical current store scope on CHECK recovery."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_message_processing import (
    PostgresManagerMessageProcessingRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_conversations_pg import (
    append_text,
    build_conversation_env,
    create,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def env(seed_tenants, pg_admin, app_conn_factory, admin_conn_factory, request):
    value = build_conversation_env(seed_tenants, pg_admin, app_conn_factory)
    role = getattr(request, "param", "owner")
    access, store_id = value["access"], value["conversation"].store_ids[0]
    pg_admin.execute("UPDATE users SET role=%s WHERE id=%s", (role, access.actor_id))
    pg_admin.execute(
        "UPDATE tenant_memberships SET role=%s,store_id=%s WHERE user_id=%s",
        (role, store_id, access.actor_id),
    )
    value["access"] = replace(access, role=role)

    def maintenance():
        conn = admin_conn_factory()
        conn.execute("SET ROLE manager_message_maintenance")
        conn.commit()
        return conn

    value["maintenance"] = maintenance
    value["processing"] = PostgresManagerMessageProcessingRepository(
        app_conn_factory, maintenance_conn_factory=maintenance
    )
    create(value)
    value["message"] = append_text(value, now=datetime.now(UTC))
    return value


@pytest.fixture
def pending(proposed_env):
    repository, _, env, _, cases = proposed_env
    proposal = propose(
        proposed_env,
        items=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.CHECK,
                "F06",
                "원 검토 시각의 확인",
                due_at=datetime.now(UTC) + timedelta(hours=1),
            ),
        ),
    )
    command = repository.confirm(reviews(proposal), env["access"], idempotency_key="pending-check")
    sources = PostgresManagerAgentOperationalSources(
        env["app"], access_resolver=PostgresManagerConversationAccess(env["app"])
    )
    tools = PostgresManagerAgentFollowups(
        env["app"],
        operational_sources=sources,
        cases=cases,
        ledger=PostgresWakeupLedger(env["app"]),
        work_sources=PostgresManagerWorkSources(env["app"], expected_grant_sources=("bizinfo",)),
        retention_policy_ref="retention:check-recovery",
        retention_seconds=86400,
    )
    return env, tools, command.outcomes[0]


def candidates(env):
    with env["app"]() as conn, conn.transaction():
        GucTenantScope(env["access"].tenant_id).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT * FROM app.pending_manager_agent_checks(%s,100)", (env["access"].tenant_id,)
            )
            return cur.fetchall()


@pytest.mark.parametrize("env", ["owner", "hq_admin", "store_manager"], indirect=True)
def test_fresh_actor_only_transaction_binds_metadata_before_signed_check_lookup(pending):
    env, tools, outcome = pending
    access, store_id = env["access"], env["conversation"].store_ids[0]
    with env["app"]() as conn, conn.transaction():
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT app.manager_repository_scope_allowed(%s,%s) AS allowed",
                (access.tenant_id, store_id),
            )
            assert cur.fetchone()["allowed"] is False
            cur.execute(
                "SELECT snapshot_id FROM agent_accepted_intent_snapshots "
                "WHERE tenant_id=%s AND snapshot_id=%s",
                (access.tenant_id, outcome.snapshot_id),
            )
            assert cur.fetchone() is None
            promise = tools.activate_accepted_check_in_transaction(
                cur, snapshot_id=outcome.snapshot_id, access=access
            )
            assert promise.subject_id == outcome.case_id
            cur.execute(
                "SELECT app.manager_repository_scope_allowed(%s,%s) AS allowed",
                (access.tenant_id, store_id),
            )
            assert cur.fetchone()["allowed"] is True


def other_store(env):
    value = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'다른 매장')",
        (value, env["access"].tenant_id),
    )
    return value


@pytest.mark.parametrize("env", ["owner", "hq_admin"], indirect=True)
def test_owner_and_hq_pinned_elsewhere_keep_original_tenant_wide_check_recovery(pending):
    env, tools, outcome = pending
    env["admin"].execute(
        "UPDATE tenant_memberships SET store_id=%s WHERE user_id=%s",
        (other_store(env), env["access"].actor_id),
    )
    [candidate] = candidates(env)
    assert candidate["role"] == env["access"].role
    assert tools.activate_pending_checks(env["access"].tenant_id) == (
        (outcome.snapshot_id, "registered"),
    )
    assert candidates(env) == []


@pytest.mark.parametrize("env", ["store_manager"], indirect=True)
def test_a_store_manager_pinned_elsewhere_has_no_recovery_candidate_or_promise(pending):
    env, tools, outcome = pending
    env["admin"].execute(
        "UPDATE tenant_memberships SET store_id=%s WHERE user_id=%s",
        (other_store(env), env["access"].actor_id),
    )
    assert candidates(env) == []
    assert tools.activate_pending_checks(env["access"].tenant_id) == ()
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_wakeup_commitments").fetchone()["n"] == 0
    )


@pytest.mark.parametrize("env", ["store_manager"], indirect=True)
def test_multiple_current_roles_never_replace_the_original_producer_role(pending):
    env, tools, outcome = pending
    env["admin"].execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'owner','active')",
        (str(uuid4()), env["access"].tenant_id, env["access"].actor_id),
    )
    [candidate] = candidates(env)
    assert candidate["role"] == "store_manager"
    assert tools.activate_pending_checks(env["access"].tenant_id) == (
        (outcome.snapshot_id, "registered"),
    )


@pytest.mark.parametrize("env", ["store_manager"], indirect=True)
def test_revoking_original_role_does_not_allow_owner_fallback_or_direct_activation(pending):
    env, tools, outcome = pending
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s AND role='store_manager'",
        (env["access"].actor_id,),
    )
    env["admin"].execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'owner','active')",
        (str(uuid4()), env["access"].tenant_id, env["access"].actor_id),
    )
    assert candidates(env) == []
    assert tools.activate_pending_checks(env["access"].tenant_id) == ()
    current_owner = replace(env["access"], role="owner")
    with env["app"]() as conn, conn.transaction():
        GucTenantScope(current_owner.tenant_id, current_owner.actor_id, current_owner.role).apply(
            conn
        )
        with conn.cursor(row_factory=dict_row) as cur, pytest.raises(PermissionDenied):
            tools.activate_accepted_check_in_transaction(
                cur, snapshot_id=outcome.snapshot_id, access=current_owner
            )
