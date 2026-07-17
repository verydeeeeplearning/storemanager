"""PostgresSaver.setup()은 콜드스타트마다가 아니라 배포 1회만 (PLAN_38 setup-once).

감사 docs-core-9: app import 경로에서 매번 saver.setup()을 호출하면 콜드스타트 DDL 경합.
공식 권고(langgraph-persistence)는 배포 1회. STOREOS_RUN_CHECKPOINTER_SETUP=1(또는 명시 인자)
일 때만 setup()을 돌리고, 평시 build는 skip한다. psycopg/PostgresSaver를 fake로 패치해 PG 불요.
"""

from dataclasses import dataclass
from typing import Any, ClassVar

import src.infrastructure.runtime.checkpointer as cp
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer


class _FakeSaver:
    def __init__(self, conn: object, *, serde: Any = None) -> None:
        self.setup_calls = 0
        self.serde = serde

    def setup(self) -> None:
        self.setup_calls += 1


class _FakeConn:
    def close(self) -> None:
        pass


class _Rows:
    def __init__(self, row: object) -> None:
        self._row = row

    def fetchone(self) -> object:
        return self._row


class _SchemaConn:
    def __init__(self, row: object) -> None:
        self.row = row
        self.queries: list[str] = []

    def execute(self, query: str, params: object = None) -> _Rows:
        self.queries.append(query)
        if query.startswith("SELECT to_regclass"):
            return _Rows(self.row)
        return _Rows((1,))


@dataclass
class _UntrustedCheckpointValue:
    value: str
    constructions: ClassVar[int] = 0

    def __post_init__(self) -> None:
        type(self).constructions += 1


def _patch_pg(monkeypatch, savers: list) -> None:  # noqa: ANN001
    import langgraph.checkpoint.postgres as pg
    import psycopg

    monkeypatch.setattr(psycopg, "connect", lambda *_a, **_k: _FakeConn())

    def _factory(conn: object, *, serde: Any = None) -> _FakeSaver:
        saver = _FakeSaver(conn, serde=serde)
        savers.append(saver)
        return saver

    monkeypatch.setattr(pg, "PostgresSaver", _factory)


def test_setup_skipped_on_cold_start_by_default(monkeypatch):
    monkeypatch.delenv("STOREOS_RUN_CHECKPOINTER_SETUP", raising=False)
    savers: list = []
    _patch_pg(monkeypatch, savers)

    cp.build_graph_checkpointer("postgresql://x/y", require_durable=False)

    assert savers and savers[0].setup_calls == 0  # 평시 import는 setup 미호출


def test_setup_runs_when_env_flag_set(monkeypatch):
    monkeypatch.setenv("STOREOS_RUN_CHECKPOINTER_SETUP", "1")
    savers: list = []
    _patch_pg(monkeypatch, savers)

    cp.build_graph_checkpointer("postgresql://x/y", require_durable=False)

    assert savers[0].setup_calls == 1  # 배포 step(flag)에서만 setup


def test_setup_runs_when_param_true(monkeypatch):
    monkeypatch.delenv("STOREOS_RUN_CHECKPOINTER_SETUP", raising=False)
    savers: list = []
    _patch_pg(monkeypatch, savers)

    cp.build_graph_checkpointer("postgresql://x/y", require_durable=False, run_setup=True)

    assert savers[0].setup_calls == 1  # 명시 인자 우선


def test_postgres_saver_blocks_untrusted_msgpack_object_reconstruction(monkeypatch):
    savers: list[_FakeSaver] = []
    _patch_pg(monkeypatch, savers)

    saver = cp.build_graph_checkpointer("postgresql://x/y", require_durable=False)
    assert isinstance(saver.serde, JsonPlusSerializer)
    assert saver.serde._allowed_msgpack_modules is None

    crafted = JsonPlusSerializer(allowed_msgpack_modules=True).dumps_typed(
        _UntrustedCheckpointValue("tampered")
    )
    _UntrustedCheckpointValue.constructions = 0

    assert saver.serde.loads_typed(crafted) == {"value": "tampered"}
    assert _UntrustedCheckpointValue.constructions == 0


def test_schema_ready_requires_checkpoint_tables():
    conn = _SchemaConn(("checkpoints", None, "checkpoint_blobs"))

    assert cp.checkpoint_schema_ready(conn) is False
    assert conn.queries == ["SELECT to_regclass(%s), to_regclass(%s), to_regclass(%s)"]


def test_schema_ready_checks_tables_are_readable():
    conn = _SchemaConn(("checkpoints", "checkpoint_writes", "checkpoint_blobs"))

    assert cp.checkpoint_schema_ready(conn) is True
    assert "SELECT 1 FROM checkpoints LIMIT 1" in conn.queries
    assert "SELECT 1 FROM checkpoint_writes LIMIT 1" in conn.queries
    assert "SELECT 1 FROM checkpoint_blobs LIMIT 1" in conn.queries
