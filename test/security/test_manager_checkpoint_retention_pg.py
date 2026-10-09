"""An expired private source prunes terminal checkpoints without deleting work references."""

import os
from datetime import UTC, datetime, timedelta
from time import sleep

import pytest
from langgraph.checkpoint.base import empty_checkpoint
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource
from src.infrastructure.runtime.checkpoint_retention import PostgresCheckpointSweeper
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

from test.integration.test_manager_agent_publication_pg import live_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = [pytest.mark.security, pytest.mark.integration]

_APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos")


@pytest.fixture(autouse=True)
def checkpoint_schema(pg_admin):
    del pg_admin
    # Fixture DDL precedes private intake and uses the explicit admin connection.
    # The application's tenant-bound saver continues to run with setup disabled.
    saver = build_graph_checkpointer(
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
        ),
        require_durable=True,
        run_setup=True,
    )
    saver.conn.close()


def retained_source(wakeups, env, *, terminal: bool, ttl_seconds: int):
    wakeups._inputs = PostgresManagerMessageInputSource(
        env["processing"], input_ttl_seconds=ttl_seconds
    )
    context = live_context(wakeups, env)
    if terminal:
        PostgresManagerAgentMessages(wakeups).publish_answer(
            context, "확인 결과입니다.", "answer-one"
        )
        env["admin"].execute(
            "UPDATE graph_runs SET status='completed',lease_owner=NULL,lease_expires_at=NULL "
            "WHERE run_id=%s",
            (context.identity.run_id,),
        )
    config = {
        "configurable": {
            "thread_id": f"{context.identity.tenant_id}:{context.identity.run_id}",
            "checkpoint_ns": "",
        }
    }
    saver = build_graph_checkpointer(
        _APP_DSN, tenant_id=context.identity.tenant_id, require_durable=True
    )
    try:
        checkpoint = empty_checkpoint()
        checkpoint["channel_values"] = {"messages": ["private source text"]}
        checkpoint["channel_versions"] = {"messages": "1"}
        saver.put(
            config, checkpoint, {"source": "update", "step": 0, "parents": {}}, {"messages": "1"}
        )
    finally:
        saver.conn.close()
    return context, config


def sweep(env, **changes):
    return PostgresCheckpointSweeper(
        env["app"],
        lambda tenant: build_graph_checkpointer(_APP_DSN, tenant_id=tenant, require_durable=True),
    ).sweep(env["access"].tenant_id, **changes)


def checkpoints(env, config):
    return (
        env["admin"]
        .execute(
            "SELECT count(*) n FROM checkpoints WHERE thread_id=%s",
            (config["configurable"]["thread_id"],),
        )
        .fetchone()["n"]
    )


def test_recent_terminal_private_checkpoint_expires_with_frozen_source_and_keeps_refs(wakeups, env):
    _, config = retained_source(wakeups, env, terminal=True, ttl_seconds=3)
    assert checkpoints(env, config) > 0
    sleep(3.1)
    assert sweep(env).deleted_threads == 1
    assert checkpoints(env, config) == 0
    # The canonical source/run/result metadata is not checkpoint state. Accepted
    # work and idempotent publication references have independent lifetimes.
    assert env["admin"].execute("SELECT count(*) n FROM agent_manager_wakeups").fetchone()["n"] == 1
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_publications")
        .fetchone()["n"]
        == 1
    )
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_conversation_messages").fetchone()["n"]
        == 2
    )
    assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == 1


def test_expired_source_does_not_allow_pruning_a_running_or_leased_thread(wakeups, env):
    _, config = retained_source(wakeups, env, terminal=False, ttl_seconds=3)
    sleep(3.1)
    assert sweep(env).deleted_threads == 0
    assert checkpoints(env, config) > 0


def test_recent_unexpired_terminal_source_stays_retained_and_other_tenant_cannot_prune(
    wakeups, env
):
    _, config = retained_source(wakeups, env, terminal=True, ttl_seconds=300)
    assert sweep(env).deleted_threads == 0
    other = PostgresCheckpointSweeper(
        env["app"], lambda _tenant: pytest.fail("cross-tenant saver opened")
    )
    assert other.sweep(env["seeds"]["tenant_b"]).deleted_threads == 0
    assert checkpoints(env, config) > 0


def test_future_worker_clock_cannot_manufacture_private_source_expiry(wakeups, env):
    _, config = retained_source(wakeups, env, terminal=True, ttl_seconds=300)
    # Still below the normal 30-day cutoff; private expiry must use the DB clock.
    assert sweep(env, now=datetime.now(UTC) + timedelta(minutes=10)).deleted_threads == 0
    assert checkpoints(env, config) > 0
