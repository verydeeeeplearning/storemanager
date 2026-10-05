"""Real private intake -> leased worker -> atomic result, including restart fences."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.domain.entities.manager_conversation import ConversationMessage, MessageProcessingStatus
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.persistence.manager_message_processing import (
    PostgresManagerMessageProcessingRepository,
)

from test.integration.test_manager_conversations_pg import (
    append_text,
    build_conversation_env,
    create,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def env(seed_tenants, pg_admin, app_conn_factory, admin_conn_factory):
    value = build_conversation_env(seed_tenants, pg_admin, app_conn_factory)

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


def claim(env, **changes):
    values = dict(owner="worker-one", now=datetime.now(UTC), lease_seconds=30, max_attempts=3)
    values.update(changes)
    return env["processing"].claim(env["message"].message_id, env["access"], **values)


def result(env, **changes):
    now = datetime.now(UTC)
    item = env["repo"].load(env["conversation"].conversation_id, env["access"], now=now)
    content = env["repo"].prepare_content(
        item.conversation_id, env["access"], "원가 자료를 확인할 수 있습니다.", now=now
    )
    message = ConversationMessage(
        item.tenant_id,
        item.conversation_id,
        str(uuid4()),
        str(uuid4()),
        item.last_sequence + 1,
        "assistant",
        content,
        now,
    )
    return replace(message, **changes)


def complete(env, message, generation=1, **changes):
    values = dict(owner="worker-one", expected_generation=generation, now=datetime.now(UTC))
    values.update(changes)
    return env["processing"].complete(env["message"].message_id, env["access"], message, **values)


def test_fast_worker_clock_cannot_claim_a_database_future_retry(env):
    sleep(0.3)
    first = claim(env)
    retry_at = env["admin"].execute("SELECT clock_timestamp() AS now").fetchone()[
        "now"
    ] + timedelta(seconds=1)
    env["processing"].fail(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        expected_generation=first.claim_generation,
        now=datetime.now(UTC),
        error_code="retryable_source",
        max_attempts=3,
        retry_at=retry_at,
    )
    assert claim(env, owner="worker-two", now=retry_at + timedelta(seconds=1)) is None
    sleep(1.1)
    recovered = claim(env, owner="worker-two")
    assert recovered.claim_generation == first.claim_generation + 1
    assert recovered.lease_owner == "worker-two"


def test_two_workers_claim_once_and_new_instance_publishes_one_atomic_result(env):
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(lambda _: claim(env), range(2)))
    assert sum(item is not None for item in claims) == 1
    claimed = next(item for item in claims if item is not None)
    assert (claimed.claim_generation, claimed.attempts) == (1, 1)
    env["processing"] = PostgresManagerMessageProcessingRepository(
        env["app"], maintenance_conn_factory=env["maintenance"]
    )
    answer = result(env)
    receipt = complete(env, answer)
    assert receipt.status is MessageProcessingStatus.COMPLETED
    assert receipt.result_message_id == answer.message_id
    assert (
        env["repo"].processing_receipt(
            env["message"].message_id, env["access"], now=datetime.now(UTC)
        )
        == receipt
    )
    conversation = env["repo"].load(answer.conversation_id, env["access"], now=datetime.now(UTC))
    assert (conversation.version, conversation.last_sequence) == (3, 2)
    assert (
        env["repo"].processing_receipt(answer.message_id, env["access"], now=datetime.now(UTC))
        is None
    )
    with pytest.raises(IllegalTransition):
        complete(env, answer)
    assert claim(env) is None


def test_expired_worker_is_fenced_after_reclaim(env):
    first = claim(env, lease_seconds=1)
    old_answer = result(env)
    sleep(1.1)
    second = claim(env, owner="worker-two")
    assert second.claim_generation == first.claim_generation + 1
    with pytest.raises(IllegalTransition):
        complete(env, old_answer, generation=first.claim_generation)
    new_answer = result(env)
    settled = complete(env, new_answer, generation=second.claim_generation, owner="worker-two")
    assert settled.result_message_id == new_answer.message_id
    assert (
        env["admin"]
        .execute("SELECT count(*) AS n FROM agent_conversation_messages WHERE role='assistant'")
        .fetchone()["n"]
        == 1
    )


@pytest.mark.parametrize("change", ["role", "sequence", "body_hash", "content_owner"])
def test_invalid_result_rolls_back_without_settling_or_advancing_conversation(env, change):
    claim(env)
    answer = result(env)
    if change == "role":
        answer = replace(answer, role="user")
    elif change == "sequence":
        answer = replace(answer, sequence=answer.sequence + 1)
    elif change == "body_hash":
        answer = replace(answer, content=replace(answer.content, content_sha256="a" * 64))
    else:
        other = replace(env["conversation"], conversation_id=str(uuid4()))
        env["repo"].create(
            other,
            env["access"],
            idempotency_key="other-conversation",
            request_hash="c" * 64,
            now=datetime.now(UTC),
        )
        content = env["repo"].prepare_content(
            other.conversation_id, env["access"], "다른 대화의 자료입니다.", now=datetime.now(UTC)
        )
        answer = replace(answer, content=content, created_at=datetime.now(UTC))
    with pytest.raises((InvalidValue, PermissionDenied)):
        complete(env, answer)
    receipt = env["repo"].processing_receipt(
        env["message"].message_id, env["access"], now=datetime.now(UTC)
    )
    assert receipt.status is MessageProcessingStatus.PROCESSING
    assert (
        env["repo"].load(answer.conversation_id, env["access"], now=datetime.now(UTC)).last_sequence
        == 1
    )


def test_retry_and_exhaustion_preserve_original_message_and_bounded_error(env):
    first = claim(env, max_attempts=2)
    now = datetime.now(UTC)
    retry = env["processing"].fail(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        expected_generation=first.claim_generation,
        now=now,
        error_code="model_timeout",
        max_attempts=2,
        retry_at=now + timedelta(seconds=1),
    )
    assert retry.status is MessageProcessingStatus.PENDING
    assert claim(env, max_attempts=2) is None
    sleep(1.1)
    second = claim(env, max_attempts=2)
    failed = env["processing"].fail(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        expected_generation=second.claim_generation,
        now=datetime.now(UTC),
        error_code="model_timeout",
        max_attempts=2,
        retry_at=datetime.now(UTC) + timedelta(seconds=1),
    )
    assert failed.status is MessageProcessingStatus.FAILED
    assert failed.attempts == 2 and failed.result_message_id is None
    assert claim(env) is None


def test_retry_that_becomes_due_during_database_round_trips_still_commits(env):
    claimed = claim(env)
    now = datetime.now(UTC)
    due = now + timedelta(microseconds=1)
    retry = env["processing"].fail(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        expected_generation=claimed.claim_generation,
        now=now,
        error_code="model_timeout",
        max_attempts=3,
        retry_at=due,
    )
    assert retry.status is MessageProcessingStatus.PENDING
    assert retry.available_at >= due
    assert retry == env["repo"].processing_receipt(
        env["message"].message_id, env["access"], now=datetime.now(UTC)
    )
    resumed = claim(env)
    assert resumed.claim_generation == claimed.claim_generation + 1


def test_attempt_limit_after_crash_settles_without_publishing(env):
    claim(env, lease_seconds=1, max_attempts=1)
    sleep(1.1)
    assert claim(env, max_attempts=1) is None
    receipt = env["repo"].processing_receipt(
        env["message"].message_id, env["access"], now=datetime.now(UTC)
    )
    assert (
        receipt.status is MessageProcessingStatus.FAILED and receipt.error_code == "attempt_limit"
    )


def test_other_owner_cannot_claim_or_complete_even_with_valid_result_reference(env):
    with pytest.raises(PermissionDenied):
        env["processing"].claim(
            env["message"].message_id,
            env["other"],
            owner="worker-one",
            now=datetime.now(UTC),
            lease_seconds=30,
            max_attempts=3,
        )
    claim(env)
    answer = result(env)
    with pytest.raises(PermissionDenied):
        env["processing"].complete(
            env["message"].message_id,
            env["other"],
            answer,
            owner="worker-one",
            expected_generation=1,
            now=datetime.now(UTC),
        )


def test_revoked_owner_cannot_publish_and_maintenance_only_retires_metadata(env):
    claimed = claim(env)
    answer = result(env)
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (env["access"].tenant_id, env["access"].actor_id),
    )
    with pytest.raises(PermissionDenied):
        complete(env, answer)
    retired = env["processing"].retire_unprocessable(
        tenant_id=env["access"].tenant_id,
        message_id=env["message"].message_id,
        now=datetime.now(UTC),
    )
    assert retired.status is MessageProcessingStatus.FAILED
    assert retired.error_code == "access_revoked"
    assert retired.claim_generation == claimed.claim_generation + 1
    assert (
        env["processing"].retire_unprocessable(
            tenant_id=env["access"].tenant_id,
            message_id=env["message"].message_id,
            now=datetime.now(UTC),
        )
        is None
    )
    with env["maintenance"]() as conn:
        with pytest.raises(InsufficientPrivilege) as error:
            conn.execute("SELECT body FROM public.agent_conversation_contents")
        assert "permission denied" in str(error.value)


def test_maintenance_uses_database_condition_not_callers_future_time(env):
    assert (
        env["processing"].retire_unprocessable(
            tenant_id=env["access"].tenant_id,
            message_id=env["message"].message_id,
            now=datetime.now(UTC) + timedelta(days=90),
        )
        is None
    )
    assert claim(env) is not None


def test_expired_retention_retires_without_access_to_private_content(env):
    claim(env)
    env["admin"].execute(
        "UPDATE agent_conversations SET created_at=%s,expires_at=%s WHERE conversation_id=%s",
        (
            datetime.now(UTC) - timedelta(hours=2),
            datetime.now(UTC) - timedelta(seconds=1),
            env["conversation"].conversation_id,
        ),
    )
    retired = env["processing"].retire_unprocessable(
        tenant_id=env["access"].tenant_id,
        message_id=env["message"].message_id,
        now=datetime.now(UTC),
    )
    assert retired.status is MessageProcessingStatus.FAILED
    assert retired.error_code == "retention_expired"


def test_app_role_cannot_invoke_maintenance_function(env):
    with env["app"]() as conn:
        with pytest.raises(InsufficientPrivilege) as error:
            conn.execute(
                "SELECT * FROM app.retire_manager_message(%s,%s)",
                (env["access"].tenant_id, env["message"].message_id),
            )
        assert "permission denied" in str(error.value)


@pytest.mark.parametrize("code", ["access_revoked", "retention_expired", "attempt_limit"])
def test_failure_cannot_forge_a_reserved_lifecycle_reason(env, code):
    claimed = claim(env)
    with pytest.raises(InvalidValue):
        env["processing"].fail(
            env["message"].message_id,
            env["access"],
            owner="worker-one",
            expected_generation=claimed.claim_generation,
            now=datetime.now(UTC),
            error_code=code,
            max_attempts=3,
        )
    assert (
        env["repo"]
        .processing_receipt(env["message"].message_id, env["access"], now=datetime.now(UTC))
        .status
        is MessageProcessingStatus.PROCESSING
    )


def test_store_scoped_membership_loss_retires_even_if_other_membership_remains(env):
    tenant, actor = env["access"].tenant_id, env["access"].actor_id
    store = next(iter(env["access"].authorized_store_ids))
    env["admin"].execute(
        "UPDATE tenant_memberships SET role='store_manager',store_id=%s "
        "WHERE tenant_id=%s AND user_id=%s",
        (store, tenant, actor),
    )
    env["access"] = replace(env["access"], role="store_manager")
    assert (
        env["processing"].retire_unprocessable(
            tenant_id=tenant, message_id=env["message"].message_id, now=datetime.now(UTC)
        )
        is None
    )
    claim(env)
    answer = result(env)
    other_store = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'other')", (other_store, tenant)
    )
    env["admin"].execute(
        "UPDATE tenant_memberships SET store_id=%s WHERE tenant_id=%s AND user_id=%s",
        (other_store, tenant, actor),
    )
    with pytest.raises(PermissionDenied):
        complete(env, answer)
    retired = env["processing"].retire_unprocessable(
        tenant_id=tenant, message_id=env["message"].message_id, now=datetime.now(UTC)
    )
    assert retired.error_code == "access_revoked"


def test_owner_to_hq_role_change_keeps_currently_authorized_message_available(env):
    env["admin"].execute(
        "UPDATE tenant_memberships SET role='hq_admin' WHERE tenant_id=%s AND user_id=%s",
        (env["access"].tenant_id, env["access"].actor_id),
    )
    assert (
        env["processing"].retire_unprocessable(
            tenant_id=env["access"].tenant_id,
            message_id=env["message"].message_id,
            now=datetime.now(UTC),
        )
        is None
    )
    with pytest.raises(PermissionDenied):
        claim(env)
    env["access"] = replace(env["access"], role="hq_admin")
    assert claim(env) is not None


def test_wrong_tenant_or_terminal_retirement_does_not_return_private_metadata(env):
    assert (
        env["processing"].retire_unprocessable(
            tenant_id=env["seeds"]["tenant_b"],
            message_id=env["message"].message_id,
            now=datetime.now(UTC),
        )
        is None
    )
    claim(env)
    complete(env, result(env))
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env["access"].actor_id,),
    )
    assert (
        env["processing"].retire_unprocessable(
            tenant_id=env["access"].tenant_id,
            message_id=env["message"].message_id,
            now=datetime.now(UTC),
        )
        is None
    )


def test_composition_maintenance_role_does_not_leak_into_a_reused_connection(env, monkeypatch):
    from src.infrastructure.composition import parts

    # Reuse one real PG session with the production context-manager shape to
    # check transaction-local role reset rather than only an SQL-string fake.
    conn = env["admin"]
    original = conn.execute("SELECT current_user AS role").fetchone()["role"]

    @contextmanager
    def factory():
        yield conn

    monkeypatch.setenv("MANAGER_MESSAGE_PROCESSING_ENABLED", "1")
    monkeypatch.setenv("MANAGER_MESSAGE_MAINTENANCE_DSN", "test-context-maintenance")
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "test-context-app")
    monkeypatch.setattr(parts.config, "_conn_factory", lambda _: factory)
    repository = parts.build_manager_message_processing_repository()
    with repository._maintenance_connect() as narrowed:
        assert narrowed.execute("SELECT current_user AS role").fetchone()["role"] == (
            "manager_message_maintenance"
        )
    assert conn.execute("SELECT current_user AS role").fetchone()["role"] == original


def database_now(env):
    return env["admin"].execute("SELECT clock_timestamp() AS now").fetchone()["now"]


def acquire_step(env, *, generation=0, **changes):
    values = dict(
        owner="worker-one",
        expected_generation=generation,
        now=datetime.now(UTC),
        lease_seconds=30,
        max_attempts=3,
    )
    values.update(changes)
    return env["processing"].claim_or_renew(env["message"].message_id, env["access"], **values)


@pytest.mark.parametrize("skew", [-900, 900])
def test_atomic_acquire_pending_uses_actual_database_lease_clock(env, skew):
    before = database_now(env)
    acquired = acquire_step(env, now=before + timedelta(seconds=skew))
    after = database_now(env)
    assert acquired is not None
    assert (acquired.claim_generation, acquired.attempts) == (1, 1)
    assert before + timedelta(seconds=30) <= acquired.lease_until <= after + timedelta(seconds=30)


@pytest.mark.parametrize("skew", [-900, 900])
def test_atomic_acquire_live_same_owner_renews_without_an_attempt(env, skew):
    first = claim(env, lease_seconds=10)
    before = database_now(env)
    renewed = acquire_step(
        env, generation=first.claim_generation, now=before + timedelta(seconds=skew)
    )
    after = database_now(env)
    assert renewed is not None
    assert (renewed.claim_generation, renewed.attempts, renewed.available_at) == (
        first.claim_generation,
        first.attempts,
        first.available_at,
    )
    assert before + timedelta(seconds=30) <= renewed.lease_until <= after + timedelta(seconds=30)


def test_atomic_acquire_expired_same_owner_reclaims_and_fences_old_generation(env):
    first = claim(env, lease_seconds=1)
    sleep(1.1)
    recovered = acquire_step(
        env, generation=first.claim_generation, now=database_now(env) - timedelta(minutes=15)
    )
    assert recovered is not None
    assert (recovered.claim_generation, recovered.attempts) == (2, 2)
    for operation in ("renew", "fail"):
        values = dict(
            owner="worker-one", expected_generation=first.claim_generation, now=database_now(env)
        )
        if operation == "renew":
            values["lease_seconds"] = 30
        else:
            values.update(error_code="model_timeout", max_attempts=3)
        with pytest.raises(IllegalTransition):
            getattr(env["processing"], operation)(
                env["message"].message_id, env["access"], **values
            )
    assert (
        env["processing"].processing_receipt(
            env["message"].message_id, env["access"], now=database_now(env)
        )
        == recovered
    )


def test_two_same_owner_atomic_acquires_from_one_observed_generation_claim_once(env):
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: acquire_step(env, generation=0), range(2)))
    assert sum(receipt is not None for receipt in results) == 1
    winner = next(receipt for receipt in results if receipt is not None)
    assert (winner.claim_generation, winner.attempts) == (1, 1)
    assert claim(env) is None, "the legacy direct claim must not become an implicit renew"


def test_atomic_acquire_neither_adopts_changed_generation_nor_steals_live_owner(env):
    first = claim(env, owner="worker-two")
    assert acquire_step(env, generation=0) is None
    assert (
        acquire_step(
            env, generation=first.claim_generation, now=database_now(env) + timedelta(days=2)
        )
        is None
    )
    assert (
        env["processing"].processing_receipt(
            env["message"].message_id, env["access"], now=database_now(env)
        )
        == first
    )


def test_atomic_acquire_fast_host_cannot_claim_absolute_future_retry(env):
    first = claim(env)
    requested_at = database_now(env)
    retry_at = requested_at + timedelta(minutes=1)
    retried = env["processing"].fail(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        expected_generation=first.claim_generation,
        now=requested_at,
        error_code="model_timeout",
        max_attempts=3,
        retry_at=retry_at,
    )
    assert retried.available_at == retry_at
    assert (
        acquire_step(
            env, generation=retried.claim_generation, now=requested_at + timedelta(minutes=15)
        )
        is None
    )


@pytest.mark.parametrize("skew", [-900, 900])
def test_direct_renew_uses_db_time_even_when_host_disagrees(env, skew):
    first = claim(env, lease_seconds=10)
    before = database_now(env)
    renewed = env["processing"].renew(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        expected_generation=first.claim_generation,
        now=before + timedelta(seconds=skew),
        lease_seconds=30,
    )
    after = database_now(env)
    assert before + timedelta(seconds=30) <= renewed.lease_until <= after + timedelta(seconds=30)
    assert (renewed.claim_generation, renewed.attempts) == (first.claim_generation, first.attempts)


@pytest.mark.parametrize("operation", ["renew", "fail"])
def test_direct_write_expired_actual_lease_denies_slow_host(env, operation):
    first = claim(env, lease_seconds=1)
    sleep(1.1)
    values = dict(
        owner="worker-one",
        expected_generation=first.claim_generation,
        now=database_now(env) - timedelta(minutes=15),
    )
    if operation == "renew":
        values["lease_seconds"] = 30
    else:
        values.update(error_code="model_timeout", max_attempts=3)
    with pytest.raises(IllegalTransition):
        getattr(env["processing"], operation)(env["message"].message_id, env["access"], **values)
    assert (
        env["processing"].processing_receipt(
            env["message"].message_id, env["access"], now=database_now(env)
        )
        == first
    )


def test_fail_future_absolute_retry_uses_original_request_not_db_lease_clock(env):
    first = claim(env)
    requested_at = database_now(env) + timedelta(minutes=15)
    retry_at = requested_at + timedelta(microseconds=1)
    retried = env["processing"].fail(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        expected_generation=first.claim_generation,
        now=requested_at,
        error_code="model_timeout",
        max_attempts=3,
        retry_at=retry_at,
    )
    assert retried.status is MessageProcessingStatus.PENDING and retried.available_at == retry_at


def test_worker_db_receipt_read_retains_archived_terminal_and_current_authority(env):
    first = claim(env)
    failed = env["processing"].fail(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        expected_generation=first.claim_generation,
        now=database_now(env),
        error_code="model_failed",
        max_attempts=3,
    )
    # No archive API is implemented. The fixture still obeys the actual monotonic
    # version/timestamp guard instead of bypassing it to manufacture terminal history.
    archived = (
        env["admin"]
        .execute(
            "UPDATE agent_conversations SET status='archived',version=version+1,"
            "updated_at=clock_timestamp() WHERE conversation_id=%s RETURNING version,status",
            (env["conversation"].conversation_id,),
        )
        .fetchone()
    )
    assert (archived["version"], archived["status"]) == (3, "archived")
    assert (
        env["processing"].processing_receipt(
            env["message"].message_id, env["access"], now=database_now(env) + timedelta(days=2)
        )
        == failed
    )
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env["access"].actor_id,),
    )
    with pytest.raises(PermissionDenied):
        env["processing"].processing_receipt(
            env["message"].message_id, env["access"], now=database_now(env)
        )


def test_atomic_acquire_denies_revoked_current_membership(env):
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env["access"].actor_id,),
    )
    with pytest.raises(PermissionDenied):
        acquire_step(env)
    row = (
        env["admin"]
        .execute(
            "SELECT claim_generation,attempts,status FROM agent_message_processing "
            "WHERE message_id=%s",
            (env["message"].message_id,),
        )
        .fetchone()
    )
    assert (row["claim_generation"], row["attempts"], row["status"]) == (0, 0, "pending")


@pytest.fixture
def short_retention_env(seed_tenants, pg_admin, app_conn_factory, admin_conn_factory):
    value = build_conversation_env(seed_tenants, pg_admin, app_conn_factory)
    value["conversation"] = replace(
        value["conversation"], expires_at=value["now"] + timedelta(seconds=3)
    )
    create(value)
    value["message"] = append_text(value, now=value["now"])
    value["processing"] = PostgresManagerMessageProcessingRepository(
        app_conn_factory, maintenance_conn_factory=admin_conn_factory
    )
    return value


def test_worker_receipt_slow_host_cannot_read_naturally_expired_retention(short_retention_env):
    env = short_retention_env
    sleep(3.1)
    with pytest.raises(PermissionDenied):
        env["processing"].processing_receipt(
            env["message"].message_id, env["access"], now=env["now"]
        )


def test_atomic_acquire_rechecks_actual_retention_after_conversation_lock_wait(short_retention_env):
    env = short_retention_env
    connected = Event()
    worker_pid = []

    @contextmanager
    def app():
        with env["app"]() as conn:
            # app_conn_factory has the default tuple row factory until _session
            # creates its dict cursor. Check this actual connection, not the blocker.
            pid, role, superuser, bypass = conn.execute(
                "SELECT pg_backend_pid(),current_user,rolsuper,rolbypassrls "
                "FROM pg_roles WHERE rolname=current_user"
            ).fetchone()
            assert role == "app" and not superuser and not bypass
            worker_pid.append(pid)
            conn.commit()
            connected.set()
            yield conn

    env["processing"] = PostgresManagerMessageProcessingRepository(
        app, maintenance_conn_factory=lambda: None
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        with env["admin"].transaction():
            blocker_pid = env["admin"].execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
            env["admin"].execute(
                "SELECT conversation_id FROM agent_conversations "
                "WHERE conversation_id=%s FOR UPDATE",
                (env["conversation"].conversation_id,),
            )
            future = pool.submit(acquire_step, env, generation=0, now=env["now"])
            start_deadline = monotonic() + 5
            while not connected.wait(0.01):
                if future.done():
                    future.result()  # Surface a startup exception rather than a barrier timeout.
                    pytest.fail("worker finished before reaching the actual lock path")
                assert monotonic() < start_deadline, "worker connection did not reach the lock path"
            deadline = monotonic() + 5
            blocked = False
            while monotonic() < deadline:
                blocked = (
                    env["admin"]
                    .execute(
                        "SELECT %s=ANY(pg_blocking_pids(%s)) AS blocked",
                        (blocker_pid, worker_pid[0]),
                    )
                    .fetchone()["blocked"]
                )
                if blocked:
                    break
                if future.done():
                    future.result()
                    pytest.fail("worker finished before the actual database lock wait")
                sleep(0.01)
            assert blocked, "the expiry test must observe the actual database lock wait"
            expiry_deadline = monotonic() + 5
            while database_now(env) < env["conversation"].expires_at:
                assert monotonic() < expiry_deadline, "actual database retention did not expire"
                sleep(0.01)
        with pytest.raises(PermissionDenied):
            future.result(timeout=5)
    row = (
        env["admin"]
        .execute(
            "SELECT claim_generation,attempts,status FROM agent_message_processing "
            "WHERE message_id=%s",
            (env["message"].message_id,),
        )
        .fetchone()
    )
    assert (row["claim_generation"], row["attempts"], row["status"]) == (0, 0, "pending")
