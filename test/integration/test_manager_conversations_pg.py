"""Private intake persistence against a real app-role PostgreSQL connection."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation import (
    ConversationAccess,
    ConversationMessage,
    ManagerConversation,
    MessageProcessingReceipt,
    MessageProcessingStatus,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.conversation_repository import (
    PostgresManagerConversationRepository,
)

pytestmark = pytest.mark.integration


def build_conversation_env(seed_tenants, pg_admin, app_conn_factory):
    tenant = seed_tenants["tenant_a"]
    store = seed_tenants["store_a"]
    owner, other = str(uuid4()), str(uuid4())
    for actor in (owner, other):
        pg_admin.execute(
            "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner')",
            (actor, tenant),
        )
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
            "VALUES (%s,%s,%s,'owner','active')",
            (str(uuid4()), tenant, actor),
        )
    access = ConversationAccess(tenant, owner, frozenset({store}), role="owner")
    other_access = ConversationAccess(tenant, other, frozenset({store}), role="owner")
    now = datetime.now(UTC)
    conversation = ManagerConversation(
        conversation_id=str(uuid4()),
        tenant_id=tenant,
        owner_actor_id=owner,
        store_ids=(store,),
        version=1,
        last_sequence=0,
        created_at=now,
        updated_at=now,
        expires_at=now + timedelta(hours=1),
        retention_policy_ref="retention:private-intake-v1",
    )
    return dict(
        repo=PostgresManagerConversationRepository(app_conn_factory),
        conversation=conversation,
        access=access,
        other=other_access,
        now=now,
        admin=pg_admin,
        app=app_conn_factory,
        seeds=seed_tenants,
    )


@pytest.fixture
def conversation_env(seed_tenants, pg_admin, app_conn_factory):
    return build_conversation_env(seed_tenants, pg_admin, app_conn_factory)


def create(env):
    return env["repo"].create(
        env["conversation"],
        env["access"],
        idempotency_key="create-one",
        request_hash="a" * 64,
        now=env["now"],
    )


def append_text(env, **changes):
    args = dict(
        conversation_id=env["conversation"].conversation_id,
        access=env["access"],
        body="오늘 메뉴 원가를 확인해 주세요.",
        client_message_id=str(uuid4()),
        expected_version=1,
        idempotency_key="append-one",
        request_hash="b" * 64,
        now=env["now"] + timedelta(seconds=1),
    )
    args.update(changes)
    return env["repo"].append_text(**args)


def test_create_reload_and_atomic_text_intake_survive_new_repository_instance(conversation_env):
    env = conversation_env
    created = create(env)
    receipt = append_text(env)
    fresh = PostgresManagerConversationRepository(env["app"])
    loaded = fresh.load(created.conversation_id, env["access"], now=env["now"])
    assert (loaded.version, loaded.last_sequence) == (2, 1)
    messages = fresh.messages(
        loaded.conversation_id,
        env["access"],
        after_sequence=0,
        high_watermark=1,
        limit=20,
        now=env["now"],
    )
    assert len(messages) == 1 and messages[0].message_id == receipt.message_id
    assert fresh.read_content(messages[0].content.body_ref, env["access"], now=env["now"]) == (
        "오늘 메뉴 원가를 확인해 주세요."
    )
    assert receipt.processing.status is MessageProcessingStatus.PENDING
    assert (
        env["admin"].execute("SELECT count(*) AS n FROM agent_message_processing").fetchone()["n"]
        == 1
    )
    assert env["admin"].execute("SELECT count(*) AS n FROM redacted_summaries").fetchone()["n"] == 0


def test_replay_precedes_stale_cas_but_hash_includes_body_even_if_caller_lies(conversation_env):
    env = conversation_env
    create(env)
    client = str(uuid4())
    first = append_text(env, client_message_id=client)
    replay = append_text(env, client_message_id=client, now=env["now"] + timedelta(seconds=4))
    assert first == replay
    with pytest.raises(ManagerContractConflict):
        append_text(env, client_message_id=client, body="다른 내용을 저장해 주세요.")
    with pytest.raises(ManagerContractConflict):
        append_text(env, idempotency_key="different-command", client_message_id=str(uuid4()))
    assert (
        env["admin"]
        .execute("SELECT count(*) AS n FROM agent_conversation_contents")
        .fetchone()["n"]
        == 1
    )


def test_current_membership_is_rechecked_before_idempotent_replay(conversation_env):
    env = conversation_env
    create(env)
    client = str(uuid4())
    append_text(env, client_message_id=client)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (env["access"].actor_id,)
    )
    with pytest.raises(PermissionDenied):
        append_text(env, client_message_id=client)


def test_private_owner_expiry_and_role_changes_fail_closed(conversation_env):
    env = conversation_env
    item = create(env)
    for access, now in (
        (env["other"], env["now"]),
        (env["access"], item.expires_at),
        (replace(env["access"], role="hq_admin"), env["now"]),
    ):
        with pytest.raises(PermissionDenied):
            env["repo"].load(item.conversation_id, access, now=now)


def test_prepared_content_must_exist_and_match_owner_hash_time_and_retention(conversation_env):
    env = conversation_env
    item = create(env)
    body = env["repo"].prepare_content(
        item.conversation_id, env["access"], "자료를 확인합니다.", now=env["now"]
    )
    assert body.content_sha256 == sha256("자료를 확인합니다.".encode()).hexdigest()
    for forged in (
        replace(body, content_sha256="f" * 64),
        replace(body, retention_policy_ref="retention:invented"),
        replace(body, prepared_at=env["now"] - timedelta(seconds=1)),
        replace(body, body_ref=f"private-conversation:{uuid4()}"),
    ):
        mid = str(uuid4())
        message = ConversationMessage(
            item.tenant_id, item.conversation_id, mid, str(uuid4()), 1, "user", forged, env["now"]
        )
        processing = MessageProcessingReceipt(
            item.tenant_id, item.conversation_id, mid, MessageProcessingStatus.PENDING, env["now"]
        )
        with pytest.raises((PermissionDenied, InvalidValue)):
            env["repo"].append(
                message,
                processing,
                env["access"],
                expected_version=1,
                idempotency_key=str(uuid4()),
                request_hash="c" * 64,
                now=env["now"],
            )
    assert env["repo"].load(item.conversation_id, env["access"], now=env["now"]).version == 1


def test_privacy_rejection_and_append_failure_leave_no_partial_content(conversation_env):
    env = conversation_env
    item = create(env)
    for body in (" ", "owner@example.com", "연락처 010-1234-5678"):
        with pytest.raises(InvalidValue):
            append_text(env, body=body)
    with pytest.raises(ManagerContractConflict):
        append_text(env, expected_version=99)
    assert (
        env["admin"]
        .execute("SELECT count(*) AS n FROM agent_conversation_contents")
        .fetchone()["n"]
        == 0
    )
    assert env["repo"].load(item.conversation_id, env["access"], now=env["now"]).last_sequence == 0


def test_high_watermark_and_scope_snapshot_are_enforced(conversation_env):
    env = conversation_env
    item = create(env)
    append_text(env)
    second = append_text(
        env, expected_version=2, idempotency_key="append-two", client_message_id=str(uuid4())
    )
    messages = env["repo"].messages(
        item.conversation_id,
        env["access"],
        after_sequence=0,
        high_watermark=1,
        limit=20,
        now=env["now"],
    )
    assert [m.sequence for m in messages] == [1]
    assert second.sequence == 2
    with pytest.raises(PermissionDenied):
        env["repo"].load(
            item.conversation_id,
            replace(env["access"], authorized_store_ids=frozenset()),
            now=env["now"],
        )


def test_append_failure_after_message_and_processing_inserts_rolls_back_all_writes(
    conversation_env, monkeypatch
):
    env = conversation_env
    item = create(env)

    def fail_command(*args, **kwargs):
        raise RuntimeError("injected command persistence failure")

    monkeypatch.setattr(env["repo"], "_command", fail_command)
    with pytest.raises(RuntimeError, match="injected"):
        append_text(env)
    for table in (
        "agent_conversation_contents",
        "agent_conversation_messages",
        "agent_message_processing",
    ):
        assert env["admin"].execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0
    assert env["repo"].load(item.conversation_id, env["access"], now=env["now"]).version == 1


def test_two_real_connections_cannot_append_the_same_next_sequence(conversation_env):
    from concurrent.futures import ThreadPoolExecutor

    env = conversation_env
    create(env)

    def attempt(index):
        try:
            return append_text(env, idempotency_key=f"parallel-{index}")
        except ManagerContractConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt, range(2)))
    assert sum(item is not None for item in outcomes) == 1
    assert (
        env["admin"]
        .execute("SELECT count(*) AS n FROM agent_conversation_contents")
        .fetchone()["n"]
        == 1
    )


def test_processing_reader_checks_owner_and_intake_rejects_forged_initial_processing(
    conversation_env,
):
    env = conversation_env
    item = create(env)
    receipt = append_text(env)
    assert (
        env["repo"].processing_receipt(receipt.message_id, env["access"], now=env["now"])
        == receipt.processing
    )
    with pytest.raises(PermissionDenied):
        env["repo"].processing_receipt(receipt.message_id, env["other"], now=env["now"])
    body = env["repo"].prepare_content(
        item.conversation_id,
        env["access"],
        "추가 자료입니다.",
        now=env["now"] + timedelta(seconds=2),
    )
    mid = str(uuid4())
    at = env["now"] + timedelta(seconds=2)
    message = ConversationMessage(
        item.tenant_id, item.conversation_id, mid, str(uuid4()), 2, "user", body, at
    )
    forged = MessageProcessingReceipt(
        item.tenant_id,
        item.conversation_id,
        mid,
        MessageProcessingStatus.PENDING,
        at,
        error_code="injected",
    )
    with pytest.raises(InvalidValue):
        env["repo"].append(
            message,
            forged,
            env["access"],
            expected_version=2,
            idempotency_key="forged-pending",
            request_hash="d" * 64,
            now=at,
        )


def _intake_row_counts(env):
    tables = (
        "agent_conversation_contents",
        "agent_conversation_messages",
        "agent_message_processing",
    )
    return [env["admin"].execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in tables]


def test_same_key_same_body_parallel_replay_returns_one_receipt(conversation_env):
    from concurrent.futures import ThreadPoolExecutor

    env = conversation_env
    create(env)
    client = str(uuid4())

    def attempt(_):
        return append_text(env, client_message_id=client)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(attempt, range(2))
    assert first == second
    assert _intake_row_counts(env) == [1, 1, 1]


def test_append_commit_then_response_loss_replays_the_committed_receipt(
    conversation_env, monkeypatch
):
    env = conversation_env
    item = create(env)
    client = str(uuid4())
    committed = []
    deliver = env["repo"].append_text

    def lose_response_after_commit(*args, **kwargs):
        committed.append(deliver(*args, **kwargs))
        raise ConnectionError("response lost after the intake transaction committed")

    monkeypatch.setattr(env["repo"], "append_text", lose_response_after_commit)
    with pytest.raises(ConnectionError):
        append_text(env, client_message_id=client)
    fresh = dict(env, repo=PostgresManagerConversationRepository(env["app"]))
    replay = append_text(fresh, client_message_id=client, now=env["now"] + timedelta(seconds=5))
    assert committed == [replay]
    assert _intake_row_counts(env) == [1, 1, 1]
    assert fresh["repo"].load(item.conversation_id, env["access"], now=env["now"]).version == 2


def test_conversation_access_resolver_rejects_superuser_and_staff(
    conversation_env, admin_conn_factory
):
    from src.application.use_cases.product_actions import ProductIdentity
    from src.domain.errors import AgentRuntimeUnavailable
    from src.infrastructure.persistence.conversation_access import (
        PostgresManagerConversationAccess,
    )

    env = conversation_env
    tenant, store = env["access"].tenant_id, env["seeds"]["store_a"]
    owner = ProductIdentity(tenant, env["access"].actor_id, "owner")
    resolved = PostgresManagerConversationAccess(env["app"]).resolve(owner)
    assert resolved.authorized_store_ids == frozenset({store})
    with pytest.raises(AgentRuntimeUnavailable, match="app database role"):
        PostgresManagerConversationAccess(admin_conn_factory).resolve(owner)
    staff = str(uuid4())
    env["admin"].execute(
        "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'staff')", (staff, tenant)
    )
    env["admin"].execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'staff','active')",
        (str(uuid4()), tenant, staff, store),
    )
    with pytest.raises(PermissionDenied):
        PostgresManagerConversationAccess(env["app"]).resolve(
            ProductIdentity(tenant, staff, "staff", store)
        )
    item = create(env)
    with pytest.raises(PermissionDenied):
        env["repo"].load(
            item.conversation_id,
            ConversationAccess(tenant, staff, frozenset({store}), role="staff"),
            now=env["now"],
        )
