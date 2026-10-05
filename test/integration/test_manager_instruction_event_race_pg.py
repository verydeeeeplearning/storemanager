"""First-head reassignment fences using actual app-role transactions.

The parent owns PG execution. Only the production writer's commit boundary is
paused; its signed SQL write, Case lock, and the direct Case writes remain real.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from psycopg.errors import SerializationFailure
from src.domain.entities.manager_case import assign_manager_case
from src.domain.interfaces.ports.manager_instruction_conflicts import ReassignHeadState
from src.domain.value_objects.manager import CaseOwnerKind
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_events_pg import event_env as event_env
from test.integration.test_manager_instruction_conflicts_pg import (
    assert_unchanged,
    command,
)
from test.integration.test_manager_instruction_conflicts_pg import (
    reassign_env as reassign_env,
)

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("isolation", ["READ COMMITTED", "REPEATABLE READ"])
@pytest.mark.parametrize("operation", ["case_event", "case_update"])
def test_first_pending_head_rejects_unprepared_case_write_after_case_lock_wait(
    reassign_env, monkeypatch, isolation, operation
):
    env = reassign_env
    writer = env["repo"]
    assert (
        env["admin"]
        .execute(
            "SELECT count(*) n FROM manager_reassign_heads WHERE tenant_id=%s AND case_id=%s",
            (env["tenant"], env["case"].case_id),
        )
        .fetchone()["n"]
        == 0
    )
    change = assign_manager_case(
        case=env["case"],
        expected_tenant_id=env["tenant"],
        expected_store_id=env["store"],
        owner_kind=CaseOwnerKind.OWNER,
        owner_ref=env["actors"]["owner"].principal_id,
        event_id=str(uuid4()),
        idempotency_key="assign:first-head-unprepared-event",
        actor_ref=env["actors"]["owner"].principal_id,
        occurred_at=datetime.now(UTC),
    )
    head_written, allow_commit, write_started = Event(), Event(), Event()
    backend_pids = {}
    write_name = f"k08-first-head-{operation}-{uuid4().hex[:16]}"
    actual_commit = writer._commit

    def pause_after_signed_write(cur, operation, body):
        result = actual_commit(cur, operation, body)
        assert operation == "reassign_record"
        backend_pids["writer"] = cur.connection.info.backend_pid
        head_written.set()
        if not allow_commit.wait(12):
            raise TimeoutError("first-head writer commit was not released")
        return result

    monkeypatch.setattr(writer, "_commit", pause_after_signed_write)

    def write_unprepared_case():
        with env["app"]() as conn, conn.transaction():
            conn.execute(f"SET TRANSACTION ISOLATION LEVEL {isolation}")
            GucTenantScope(env["tenant"]).apply(conn)
            conn.execute("SELECT set_config('application_name',%s,true)", (write_name,))
            conn.execute("SET LOCAL statement_timeout='8s'")
            backend_pids["case_writer"] = conn.info.backend_pid
            write_started.set()
            if operation == "case_event":
                with conn.cursor() as cur:
                    env["cases"]._insert_event(cur, change.event)
            else:
                conn.execute(
                    "UPDATE manager_cases SET owner_kind='owner',owner_ref=%s,"
                    "version=version+1,lifecycle='assessing' WHERE tenant_id=%s AND case_id=%s",
                    (env["actors"]["owner"].principal_id, env["tenant"], env["case"].case_id),
                )

    with ThreadPoolExecutor(max_workers=2) as pool:
        record_future = pool.submit(writer.record, env["identities"]["owner"], command(env))
        try:
            assert head_written.wait(3), "production signed head write did not finish"
            # A separate connection cannot see this first, still-uncommitted head.
            assert (
                env["admin"]
                .execute(
                    "SELECT count(*) n FROM manager_reassign_heads "
                    "WHERE tenant_id=%s AND case_id=%s",
                    (env["tenant"], env["case"].case_id),
                )
                .fetchone()["n"]
                == 0
            )
            write_future = pool.submit(write_unprepared_case)
            assert write_started.wait(3), "direct app Case write did not start"
            deadline = monotonic() + 3
            while monotonic() < deadline:
                # Inspect only lock metadata, never statement text or message bodies.
                waiting = (
                    env["admin"]
                    .execute(
                        "SELECT wait_event_type,wait_event,"
                        "%s=ANY(pg_blocking_pids(pid)) AS blocked_by_writer "
                        "FROM pg_stat_activity WHERE pid=%s AND application_name=%s",
                        (backend_pids["writer"], backend_pids["case_writer"], write_name),
                    )
                    .fetchone()
                )
                if (
                    waiting
                    and waiting["wait_event_type"] == "Lock"
                    and waiting["wait_event"] is not None
                    and waiting["blocked_by_writer"]
                ):
                    break
                assert not write_future.done(), "direct Case write did not wait on the head writer"
                sleep(0.01)
            else:
                pytest.fail("direct Case write did not reach the actual Case/FK lock wait")
        finally:
            # Assertion failures must release the real transaction before pool cleanup.
            allow_commit.set()

        head = record_future.result(timeout=5)
        assert head.revision == 1 and head.state is ReassignHeadState.COMPATIBLE
        # A timeout or unrelated privilege error is not an acceptable fence rejection.
        with pytest.raises(SerializationFailure):
            write_future.result(timeout=5)

    assert_unchanged(env, 1)
    assert (
        env["cases"].load(env["case"].case_id, GucTenantScope(env["tenant"]), store_id=env["store"])
        == env["case"]
    )
    row = (
        env["admin"]
        .execute(
            "SELECT state,head_version,apply_txid,apply_actor,apply_event_id "
            "FROM manager_reassign_heads WHERE tenant_id=%s AND case_id=%s",
            (env["tenant"], env["case"].case_id),
        )
        .fetchone()
    )
    assert row == dict(
        state="compatible", head_version=1, apply_txid=None, apply_actor=None, apply_event_id=None
    )
    assert (
        env["admin"]
        .execute(
            "SELECT count(*) n FROM manager_reassign_audit WHERE tenant_id=%s AND case_id=%s",
            (env["tenant"], env["case"].case_id),
        )
        .fetchone()["n"]
        == 1
    )
