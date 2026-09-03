from __future__ import annotations

from scripts.db import setup_storeos_checkpointer as setup


class _Connection:
    def __init__(self) -> None:
        self.queries: list[tuple[str, object]] = []

    def __enter__(self):
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self, query: str, params: object = None):
        self.queries.append((query, params))
        return self


class _Saver:
    def __init__(self, _conn: object) -> None:
        self.setup_calls = 0

    def setup(self) -> None:
        self.setup_calls += 1


def test_deploy_setup_runs_saver_then_rls_and_verifies(monkeypatch) -> None:
    import langgraph.checkpoint.postgres as postgres
    import psycopg

    conn = _Connection()
    saver = _Saver(conn)
    order: list[str] = []
    monkeypatch.setattr(psycopg, "connect", lambda *_a, **_kw: conn)
    monkeypatch.setattr(postgres, "PostgresSaver", lambda _conn: saver)
    monkeypatch.setattr(
        setup,
        "install_checkpoint_rls",
        lambda _conn: order.append("rls"),
    )
    monkeypatch.setattr(
        setup,
        "checkpoint_schema_ready",
        lambda _conn: order.append("verify") or True,
    )

    setup.setup_checkpointer("postgresql://migration")

    assert saver.setup_calls == 1
    assert order == ["rls", "verify"]
    assert conn.queries[0][0] == "SELECT pg_advisory_lock(%s)"
    assert conn.queries[-1][0] == "SELECT pg_advisory_unlock(%s)"


def test_deploy_setup_fails_when_rls_verification_is_not_green(monkeypatch) -> None:
    import langgraph.checkpoint.postgres as postgres
    import psycopg

    conn = _Connection()
    monkeypatch.setattr(psycopg, "connect", lambda *_a, **_kw: conn)
    monkeypatch.setattr(postgres, "PostgresSaver", _Saver)
    monkeypatch.setattr(setup, "install_checkpoint_rls", lambda _conn: None)
    monkeypatch.setattr(setup, "checkpoint_schema_ready", lambda _conn: False)

    import pytest

    with pytest.raises(RuntimeError, match="tenant RLS verification failed"):
        setup.setup_checkpointer("postgresql://migration")
    assert conn.queries[-1][0] == "SELECT pg_advisory_unlock(%s)"
