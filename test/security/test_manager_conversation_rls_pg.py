"""Raw app-role SQL must not bypass private ownership or current membership."""

from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation, InsufficientPrivilege
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_conversations_pg import (
    append_text,
    build_conversation_env,
    create,
)

pytestmark = pytest.mark.security
_PRIVATE_TABLES = (
    "agent_conversations",
    "agent_conversation_stores",
    "agent_conversation_contents",
    "agent_conversation_messages",
    "agent_message_processing",
    "agent_conversation_commands",
)


@pytest.fixture
def conversation_env(seed_tenants, pg_admin, app_conn_factory):
    return build_conversation_env(seed_tenants, pg_admin, app_conn_factory)


def test_private_tables_force_rls_and_other_owner_cannot_read(conversation_env):
    env = conversation_env
    create(env)
    append_text(env)
    for table in _PRIVATE_TABLES:
        flags = (
            env["admin"]
            .execute(
                "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid=%s::regclass",
                (table,),
            )
            .fetchone()
        )
        assert flags["relrowsecurity"] and flags["relforcerowsecurity"]
        with env["app"]() as conn, conn.transaction():
            GucTenantScope(env["other"].tenant_id, env["other"].actor_id, env["other"].role).apply(
                conn
            )
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_raw_sql_checks_revocation_expiry_and_current_role(conversation_env):
    env = conversation_env
    create(env)
    append_text(env)
    for mutation in ("role", "revoked", "expired"):
        if mutation == "role":
            role = "hq_admin"
        else:
            role = env["access"].role
        if mutation == "revoked":
            env["admin"].execute(
                "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
                (env["access"].actor_id,),
            )
        if mutation == "expired":
            env["admin"].execute(
                "UPDATE tenant_memberships SET status='active' WHERE user_id=%s",
                (env["access"].actor_id,),
            )
            env["admin"].execute(
                "UPDATE agent_conversations SET expires_at=%s WHERE conversation_id=%s",
                (env["now"] + timedelta(microseconds=1), env["conversation"].conversation_id),
            )
        with env["app"]() as conn, conn.transaction():
            GucTenantScope(env["access"].tenant_id, env["access"].actor_id, role).apply(conn)
            assert (
                conn.execute("SELECT count(*) FROM agent_conversation_contents").fetchone()[0] == 0
            )


def test_raw_app_cannot_extend_retention_or_change_private_owner(conversation_env):
    env = conversation_env
    item = create(env)
    for assignment, value in (
        ("owner_actor_id", env["other"].actor_id),
        ("expires_at", item.expires_at + timedelta(days=1)),
    ):
        with pytest.raises(InsufficientPrivilege):
            with env["app"]() as conn, conn.transaction():
                GucTenantScope(
                    env["access"].tenant_id, env["access"].actor_id, env["access"].role
                ).apply(conn)
                conn.execute(
                    f"UPDATE agent_conversations SET {assignment}=%s WHERE conversation_id=%s",
                    (value, item.conversation_id),
                )


def test_missing_guc_and_cross_tenant_store_scope_are_denied(conversation_env):
    env = conversation_env
    item = create(env)
    with env["app"]() as conn, conn.transaction():
        assert conn.execute("SELECT count(*) FROM agent_conversations").fetchone()[0] == 0
    foreign = replace(item, conversation_id=str(uuid4()), store_ids=(env["seeds"]["store_b"],))
    with pytest.raises(PermissionDenied):
        env["repo"].create(
            foreign,
            env["access"],
            idempotency_key="foreign-store",
            request_hash="a" * 64,
            now=env["now"],
        )


def test_repository_rejects_bypassrls_connection_even_for_the_correct_private_owner(
    conversation_env,
):
    import psycopg
    from src.infrastructure.persistence.conversation_repository import (
        PostgresManagerConversationRepository,
    )

    from test.conftest import _ADMIN_DSN

    env = conversation_env
    item = create(env)
    unsafe = PostgresManagerConversationRepository(lambda: psycopg.connect(_ADMIN_DSN))
    with pytest.raises(PermissionDenied, match="RLS role"):
        unsafe.load(item.conversation_id, env["access"], now=env["now"])


def _app_execute(env, sql, params=(), *, scope=None):
    tenant, actor, role = scope or (
        env["access"].tenant_id,
        env["access"].actor_id,
        env["access"].role,
    )
    with env["app"]() as conn, conn.transaction():
        GucTenantScope(tenant, actor, role).apply(conn)
        return conn.execute(sql, params).rowcount


def _visible_rows(env, tenant, actor, role):
    """Row counts an app-role session sees; the superuser is never the visibility judge."""
    counts = {}
    with env["app"]() as conn, conn.transaction():
        GucTenantScope(tenant, actor, role).apply(conn)
        for table in _PRIVATE_TABLES:
            counts[table] = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    return counts


def _seed_member(env, *, role, tenant=None, store_id=None):
    tenant, actor = tenant or env["access"].tenant_id, str(uuid4())
    env["admin"].execute(
        "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,%s)", (actor, tenant, role)
    )
    env["admin"].execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,%s,'active')",
        (str(uuid4()), tenant, actor, store_id, role),
    )
    return actor


def _admin_count(env, table):
    """Superuser row-count oracle only; it never decides what the app role may see."""
    return env["admin"].execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]


def _owner_sees_everything(env):
    owner = env["access"]
    visible = _visible_rows(env, owner.tenant_id, owner.actor_id, owner.role)
    # Positive control: the zero rows asserted next are about scope, not an empty table.
    assert all(count >= 1 for count in visible.values()), visible


def test_other_owner_raw_insert_and_update_are_rejected_by_rls(conversation_env):
    env = conversation_env
    item = create(env)
    receipt = append_text(env)
    other = (env["other"].tenant_id, env["other"].actor_id, env["other"].role)
    content = (
        env["admin"]
        .execute(
            "SELECT content_id,content_sha256 FROM agent_conversation_messages WHERE message_id=%s",
            (receipt.message_id,),
        )
        .fetchone()
    )
    with pytest.raises(InsufficientPrivilege, match="row-level security"):
        _app_execute(
            env,
            "INSERT INTO agent_conversation_messages(tenant_id,conversation_id,message_id,"
            "client_message_id,sequence,role,content_id,content_sha256,created_at) "
            "VALUES (%s,%s,%s,%s,2,'user',%s,%s,statement_timestamp())",
            (
                item.tenant_id,
                item.conversation_id,
                str(uuid4()),
                str(uuid4()),
                content["content_id"],
                content["content_sha256"],
            ),
            scope=other,
        )
    body = "남의 대화에 끼워 넣기"
    with pytest.raises(InsufficientPrivilege, match="row-level security"):
        _app_execute(
            env,
            "INSERT INTO agent_conversation_contents(tenant_id,conversation_id,content_id,"
            "owner_actor_id,body,content_sha256,retention_policy_ref,created_at,expires_at) "
            "VALUES (%s,%s,%s,%s,%s,encode(sha256(convert_to(%s,'UTF8')),'hex'),%s,%s,%s)",
            (
                item.tenant_id,
                item.conversation_id,
                str(uuid4()),
                env["other"].actor_id,
                body,
                body,
                item.retention_policy_ref,
                env["now"],
                item.expires_at,
            ),
            scope=other,
        )
    updated = _app_execute(
        env,
        "UPDATE agent_conversations SET version=version+1,updated_at=statement_timestamp() "
        "WHERE conversation_id=%s",
        (item.conversation_id,),
        scope=other,
    )
    assert updated == 0
    assert _admin_count(env, "agent_conversation_messages") == 1
    assert _admin_count(env, "agent_conversation_contents") == 1
    assert env["repo"].load(item.conversation_id, env["access"], now=env["now"]).version == 2


def test_cross_tenant_actor_sees_no_rows_even_with_forged_tenant_guc(conversation_env):
    env = conversation_env
    create(env)
    append_text(env)
    _owner_sees_everything(env)
    tenant_b = env["seeds"]["tenant_b"]
    foreign = _seed_member(env, role="owner", tenant=tenant_b)
    for tenant in (tenant_b, env["access"].tenant_id):
        assert set(_visible_rows(env, tenant, foreign, "owner").values()) == {0}, tenant


def test_store_manager_cannot_see_conversation_spanning_unowned_store(conversation_env):
    env = conversation_env
    store, extra = env["seeds"]["store_a"], str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'second store')",
        (extra, env["access"].tenant_id),
    )
    owner = replace(env["access"], authorized_store_ids=frozenset({store, extra}))
    single = create(env)
    spanning = env["repo"].create(
        replace(env["conversation"], conversation_id=str(uuid4()), store_ids=(store, extra)),
        owner,
        idempotency_key="create-spanning",
        request_hash="e" * 64,
        now=env["now"],
    )
    env["admin"].execute(
        "UPDATE tenant_memberships SET role='store_manager',store_id=%s "
        "WHERE tenant_id=%s AND user_id=%s",
        (store, owner.tenant_id, owner.actor_id),
    )
    with env["app"]() as conn, conn.transaction():
        GucTenantScope(owner.tenant_id, owner.actor_id, "store_manager").apply(conn)
        visible = [
            str(row[0]) for row in conn.execute("SELECT conversation_id FROM agent_conversations")
        ]
        spanning_scope = conn.execute(
            "SELECT count(*) FROM agent_conversation_stores WHERE conversation_id=%s",
            (spanning.conversation_id,),
        ).fetchone()[0]
    # The single-store conversation stays visible, so the hidden one is a store-scope decision.
    assert visible == [single.conversation_id]
    assert spanning_scope == 0


def test_hq_admin_cannot_read_another_actors_private_conversation(conversation_env):
    env = conversation_env
    create(env)
    append_text(env)
    _owner_sees_everything(env)
    hq = _seed_member(env, role="hq_admin")
    assert set(_visible_rows(env, env["access"].tenant_id, hq, "hq_admin").values()) == {0}


def test_staff_role_sees_no_private_rows(conversation_env):
    env = conversation_env
    create(env)
    append_text(env)
    _owner_sees_everything(env)
    owner, store = env["access"], env["seeds"]["store_a"]
    staff = _seed_member(env, role="staff", store_id=store)
    assert set(_visible_rows(env, owner.tenant_id, staff, "staff").values()) == {0}
    # The same owner demoted to staff loses even the conversation they created.
    env["admin"].execute(
        "UPDATE tenant_memberships SET role='staff',store_id=%s WHERE tenant_id=%s AND user_id=%s",
        (store, owner.tenant_id, owner.actor_id),
    )
    assert set(_visible_rows(env, owner.tenant_id, owner.actor_id, "staff").values()) == {0}


def test_raw_app_cannot_update_or_delete_intake_rows(conversation_env):
    env = conversation_env
    create(env)
    append_text(env)
    for table, column in (
        ("agent_conversation_stores", "store_id"),
        ("agent_conversation_contents", "body"),
        ("agent_conversation_messages", "client_message_id"),
        ("agent_conversation_commands", "response"),
    ):
        before = _admin_count(env, table)
        assert before >= 1, table
        for sql in (f"UPDATE {table} SET {column}={column}", f"DELETE FROM {table}"):
            with pytest.raises(InsufficientPrivilege, match="permission denied"):
                _app_execute(env, sql)
            assert _admin_count(env, table) == before, (table, sql)


def _claim_processing(env, message_id, *, milliseconds=60000):
    return _app_execute(
        env,
        "UPDATE agent_message_processing SET status='processing',"
        "claim_generation=claim_generation+1,"
        "attempts=attempts+1,lease_owner='worker-one',"
        "lease_until=statement_timestamp() + %s * interval '1 millisecond',error_code=NULL "
        "WHERE message_id=%s",
        (milliseconds, message_id),
    )


@pytest.mark.parametrize(
    "assignment",
    [
        "version=version-1",
        "version=version+2",
        "last_sequence=last_sequence-1,version=version+1",
        "last_sequence=last_sequence+2,version=version+1",
    ],
)
def test_raw_conversation_counter_guard_rejects_rewinds_and_skipped_versions(
    conversation_env,
    assignment,
):
    env = conversation_env
    item = create(env)
    append_text(env, now=env["now"])
    with pytest.raises(CheckViolation):
        _app_execute(
            env,
            f"UPDATE agent_conversations SET {assignment} WHERE conversation_id=%s",
            (item.conversation_id,),
        )


def test_raw_processing_guard_forbids_terminal_reset_and_result_replacement(conversation_env):
    env = conversation_env
    item = create(env)
    receipt = append_text(env, now=env["now"])
    result_id = str(uuid4())
    replacement_id = str(uuid4())
    # Controlled durable result rows; no real worker/model completion is claimed here.
    for sequence, mid in ((2, result_id), (3, replacement_id)):
        _app_execute(
            env,
            "INSERT INTO agent_conversation_messages(tenant_id,conversation_id,message_id,"
            "client_message_id,sequence,role,content_id,content_sha256,created_at) "
            "SELECT tenant_id,conversation_id,%s,%s,%s,'assistant',content_id,content_sha256,"
            "statement_timestamp() FROM agent_conversation_messages WHERE message_id=%s",
            (mid, str(uuid4()), sequence, receipt.message_id),
        )
        _app_execute(
            env,
            "UPDATE agent_conversations SET version=version+1,last_sequence=%s,"
            "updated_at=statement_timestamp() WHERE conversation_id=%s",
            (sequence, item.conversation_id),
        )
    _claim_processing(env, receipt.message_id)
    _app_execute(
        env,
        "UPDATE agent_message_processing SET status='completed',lease_owner=NULL,"
        "lease_until=NULL,result_message_id=%s WHERE message_id=%s",
        (result_id, receipt.message_id),
    )
    for sql, params in (
        (
            "UPDATE agent_message_processing SET status='pending',result_message_id=NULL,"
            "claim_generation=0,attempts=0 WHERE message_id=%s",
            (receipt.message_id,),
        ),
        (
            "UPDATE agent_message_processing SET result_message_id=%s WHERE message_id=%s",
            (replacement_id, receipt.message_id),
        ),
    ):
        with pytest.raises(CheckViolation):
            _app_execute(env, sql, params)


@pytest.mark.parametrize("counter", ["claim_generation", "attempts"])
def test_raw_processing_guard_rejects_counter_rewind_inside_nonterminal_state(
    conversation_env, counter
):
    import time

    env = conversation_env
    create(env)
    receipt = append_text(env, now=env["now"])
    _claim_processing(env, receipt.message_id, milliseconds=10)
    time.sleep(0.03)  # Exercise actual lease expiry, not an application retry.
    _claim_processing(env, receipt.message_id)
    with pytest.raises(CheckViolation):
        _app_execute(
            env,
            f"UPDATE agent_message_processing SET {counter}={counter}-1 WHERE message_id=%s",
            (receipt.message_id,),
        )


def test_processing_guard_allows_domain_fail_retry_and_metadata_retirement(conversation_env):
    env = conversation_env
    create(env)
    receipt = append_text(env, now=env["now"])
    _claim_processing(env, receipt.message_id)
    _app_execute(
        env,
        "UPDATE agent_message_processing SET status='pending',lease_owner=NULL,"
        "lease_until=NULL,available_at=statement_timestamp()+interval '10 minutes',"
        "error_code='provider_unavailable' WHERE message_id=%s",
        (receipt.message_id,),
    )
    # Domain retirement is a metadata-only fence, including before the retry is due.
    # The future trusted worker separately verifies the actual revocation/expiry.
    _app_execute(
        env,
        "UPDATE agent_message_processing SET status='failed',claim_generation=claim_generation+1,"
        "error_code='access_revoked' WHERE message_id=%s",
        (receipt.message_id,),
    )
    with pytest.raises(CheckViolation):
        _app_execute(
            env,
            "UPDATE agent_message_processing SET status='pending',error_code=NULL "
            "WHERE message_id=%s",
            (receipt.message_id,),
        )
