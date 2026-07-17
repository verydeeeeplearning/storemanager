"""Real PostgreSQL RLS for LangGraph checkpoint tables (PLAN_39 M0.4)."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import psycopg
import pytest
from src.infrastructure.runtime.checkpointer import (
    build_graph_checkpointer,
    checkpoint_schema_ready,
    install_checkpoint_rls,
)
from src.infrastructure.runtime.graph_driver import GraphRunDriver, build_ooda_graph

pytestmark = [pytest.mark.security]

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = (
    _ROOT / "src" / "infrastructure" / "persistence" / "migrations" / "0028_checkpoint_rls.sql"
)
_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
)
_APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos")
_TENANT_A = "11111111-1111-1111-1111-111111111111"
_TENANT_B = "22222222-2222-2222-2222-222222222222"


def _setup_checkpoint_schema() -> None:
    saver = build_graph_checkpointer(_ADMIN_DSN, require_durable=True, run_setup=True)
    saver.conn.close()


def test_checkpoint_rls_migration_is_post_setup_and_fail_closed() -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")

    assert "storeos_install_checkpoint_rls" in sql
    assert "storeos_checkpoint_thread_tenant" in sql
    assert "ALTER ROLE app NOBYPASSRLS" in sql
    assert "REVOKE ALL ON FUNCTION public.storeos_install_checkpoint_rls() FROM PUBLIC" in sql
    for table in ("checkpoints", "checkpoint_writes", "checkpoint_blobs"):
        assert table in sql
    assert "ENABLE ROW LEVEL SECURITY" in sql
    assert "FORCE ROW LEVEL SECURITY" in sql
    assert "WITH CHECK" in sql


def test_invalid_tenant_binding_is_rejected_before_connect() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        build_graph_checkpointer(
            "postgresql://unused", tenant_id="not-a-uuid", require_durable=True
        )


def test_tenant_binding_and_setup_never_degrade_without_postgres() -> None:
    with pytest.raises(RuntimeError, match="PostgreSQL DSN"):
        build_graph_checkpointer(None, tenant_id=_TENANT_A, require_durable=False)
    with pytest.raises(RuntimeError, match="PostgreSQL DSN"):
        build_graph_checkpointer(None, run_setup=True, require_durable=False)


def test_setup_connection_cannot_masquerade_as_tenant_bound(pg_migrated: bool) -> None:
    with pytest.raises(PermissionError, match="BYPASSRLS|superuser"):
        build_graph_checkpointer(
            _ADMIN_DSN,
            tenant_id=_TENANT_A,
            require_durable=True,
            run_setup=False,
        )


def test_post_setup_installer_is_idempotent_and_forces_rls(pg_admin) -> None:
    _setup_checkpoint_schema()
    install_checkpoint_rls(pg_admin)
    install_checkpoint_rls(pg_admin)

    rows = pg_admin.execute(
        """
        SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
          AND c.relname = ANY(%s)
        ORDER BY c.relname
        """,
        (["checkpoints", "checkpoint_writes", "checkpoint_blobs"],),
    ).fetchall()
    actual = [(row["relname"], row["relrowsecurity"], row["relforcerowsecurity"]) for row in rows]
    assert actual == [
        ("checkpoint_blobs", True, True),
        ("checkpoint_writes", True, True),
        ("checkpoints", True, True),
    ]

    policies = pg_admin.execute(
        """
        SELECT tablename, policyname
        FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = ANY(%s)
        ORDER BY tablename, policyname
        """,
        (["checkpoints", "checkpoint_writes", "checkpoint_blobs"],),
    ).fetchall()
    assert [(row["tablename"], row["policyname"]) for row in policies] == [
        ("checkpoint_blobs", "storeos_checkpoint_tenant_isolation"),
        ("checkpoint_writes", "storeos_checkpoint_tenant_isolation"),
        ("checkpoints", "storeos_checkpoint_tenant_isolation"),
    ]

    role = pg_admin.execute(
        "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'app'"
    ).fetchone()
    assert role == {"rolsuper": False, "rolbypassrls": False}


def test_checkpoint_readiness_requires_forced_rls_policy(pg_admin) -> None:
    _setup_checkpoint_schema()
    assert checkpoint_schema_ready(pg_admin) is True

    pg_admin.execute("ALTER TABLE checkpoints DISABLE ROW LEVEL SECURITY")
    try:
        assert checkpoint_schema_ready(pg_admin) is False
    finally:
        install_checkpoint_rls(pg_admin)


def test_checkpoint_thread_parser_accepts_only_canonical_pair(pg_admin) -> None:
    _setup_checkpoint_schema()
    run_id = str(uuid.uuid4())

    assert pg_admin.execute(
        "SELECT storeos_checkpoint_thread_tenant(%s)", (f"{_TENANT_A}:{run_id}",)
    ).fetchone()["storeos_checkpoint_thread_tenant"] == uuid.UUID(_TENANT_A)

    malformed = (
        run_id,
        f"not-a-uuid:{run_id}",
        f"{_TENANT_A}:not-a-uuid",
        f"{_TENANT_A}:{run_id}:extra",
        f" {_TENANT_A}:{run_id}",
        f"AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA:{run_id}",
        "",
    )
    for thread_id in malformed:
        assert (
            pg_admin.execute(
                "SELECT storeos_checkpoint_thread_tenant(%s) IS NULL AS denied", (thread_id,)
            ).fetchone()["denied"]
            is True
        )


def test_app_checkpoint_connection_is_tenant_bound(pg_admin) -> None:
    _setup_checkpoint_schema()
    run_id = str(uuid.uuid4())
    thread_a = f"{_TENANT_A}:{run_id}"
    thread_b = f"{_TENANT_B}:{run_id}"

    saver_a = build_graph_checkpointer(
        _APP_DSN, tenant_id=_TENANT_A, require_durable=True, run_setup=False
    )
    saver_b = build_graph_checkpointer(
        _APP_DSN, tenant_id=_TENANT_B, require_durable=True, run_setup=False
    )
    try:
        graph_a = build_ooda_graph(checkpointer=saver_a)
        graph_b = build_ooda_graph(checkpointer=saver_b)
        assert GraphRunDriver(graph_a).drive(run_id, tenant_id=_TENANT_A).done is True
        assert GraphRunDriver(graph_b).drive(run_id, tenant_id=_TENANT_B).done is True

        assert graph_a.get_state({"configurable": {"thread_id": thread_a}}).created_at is not None
        assert graph_b.get_state({"configurable": {"thread_id": thread_b}}).created_at is not None
        assert graph_a.get_state({"configurable": {"thread_id": thread_b}}).created_at is None
        assert graph_b.get_state({"configurable": {"thread_id": thread_a}}).created_at is None

        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            GraphRunDriver(graph_a).drive(str(uuid.uuid4()), tenant_id=_TENANT_B)
    finally:
        saver_a.conn.close()
        saver_b.conn.close()

    rows = pg_admin.execute(
        "SELECT DISTINCT thread_id FROM checkpoints WHERE thread_id = ANY(%s) ORDER BY thread_id",
        ([thread_a, thread_b],),
    ).fetchall()
    assert [row["thread_id"] for row in rows] == [thread_a, thread_b]


def test_missing_or_malformed_thread_fails_closed_for_app_role(pg_admin) -> None:
    _setup_checkpoint_schema()
    saver = build_graph_checkpointer(
        _APP_DSN, tenant_id=_TENANT_A, require_durable=True, run_setup=False
    )
    try:
        graph = build_ooda_graph(checkpointer=saver)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            GraphRunDriver(graph).drive(str(uuid.uuid4()))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            GraphRunDriver(graph).drive(str(uuid.uuid4()), tenant_id="malformed")
    finally:
        saver.conn.close()
