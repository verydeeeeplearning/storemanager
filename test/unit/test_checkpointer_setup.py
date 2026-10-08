"""PostgresSaver.setup()은 콜드스타트마다가 아니라 배포 1회만 (PLAN_38 setup-once).

감사 docs-core-9: app import 경로에서 매번 saver.setup()을 호출하면 콜드스타트 DDL 경합.
공식 권고(langgraph-persistence)는 배포 1회. STOREOS_RUN_CHECKPOINTER_SETUP=1(또는 명시 인자)
일 때만 setup()을 돌리고, 평시 build는 skip한다. psycopg/PostgresSaver를 fake로 패치해 PG 불요.
"""

from dataclasses import dataclass
from typing import Any, ClassVar

import pytest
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


# ── PLAN_70 D-33: 값 1은 서빙 프로세스에서 켤 수 없다 ────────────────────────────────


def _serving_environment(monkeypatch, flag: str) -> None:  # noqa: ANN001
    """DSN이 없는 개발 환경에서 서빙 런타임을 조립하는 상태를 만든다."""
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("STOREOS_RUN_CHECKPOINTER_SETUP", flag)
    monkeypatch.delenv("MANAGER_RUN_ADMISSION", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STOREOS_APP_DSN", raising=False)


@pytest.mark.parametrize("value", ["1", "true", "on", "ON"])
def test_serving_runtime_refuses_to_start_when_setup_flag_is_on(monkeypatch, value):
    """체크포인트 DDL은 테넌트 결속 연결과 함께 못 돈다 - 첫 run에서 터지지 않고 기동에서 거부한다.

    거부는 DSN 확인보다 앞서야 하므로 DSN이 없어도 오류가 나야 한다.
    """
    from src.infrastructure.composition import build_tick_runtime

    _serving_environment(monkeypatch, value)

    with pytest.raises(RuntimeError, match="STOREOS_RUN_CHECKPOINTER_SETUP"):
        build_tick_runtime()


@pytest.mark.parametrize("value", ["", "0", "false", "off", "1", "true", "on"])
def test_serving_runtime_start_follows_the_real_setup_predicate(monkeypatch, value):
    """대조: 거부 조건은 정본 술어와 같다. 꺼진 값까지 막는 과잉 차단을 잡는다."""
    from src.infrastructure.composition import build_tick_runtime

    _serving_environment(monkeypatch, value)

    if cp._run_setup_default():
        with pytest.raises(RuntimeError, match="STOREOS_RUN_CHECKPOINTER_SETUP"):
            build_tick_runtime()
    else:
        assert build_tick_runtime() is None  # DSN 없음 -> /tick 503, 기동은 성공


def test_explicit_setup_with_tenant_binding_is_still_rejected():
    """고정용: 값 1을 허용하는 쪽으로 잘못 고치면 실패한다. 연결 전에 던지므로 PG가 필요 없다."""
    import uuid

    with pytest.raises(ValueError, match="must be separate"):
        cp.build_graph_checkpointer(
            "postgresql://unused",
            tenant_id=str(uuid.uuid4()),
            run_setup=True,
            require_durable=False,
        )
