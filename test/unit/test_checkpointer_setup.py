"""PostgresSaver.setup()은 콜드스타트마다가 아니라 배포 1회만 (PLAN_38 setup-once).

감사 docs-core-9: app import 경로에서 매번 saver.setup()을 호출하면 콜드스타트 DDL 경합.
공식 권고(langgraph-persistence)는 배포 1회. STOREOS_RUN_CHECKPOINTER_SETUP=1(또는 명시 인자)
일 때만 setup()을 돌리고, 평시 build는 skip한다. psycopg/PostgresSaver를 fake로 패치해 PG 불요.
"""
import src.infrastructure.runtime.checkpointer as cp


class _FakeSaver:
    def __init__(self, conn: object) -> None:
        self.setup_calls = 0

    def setup(self) -> None:
        self.setup_calls += 1


class _FakeConn:
    def close(self) -> None:
        pass


def _patch_pg(monkeypatch, savers: list) -> None:  # noqa: ANN001
    import langgraph.checkpoint.postgres as pg
    import psycopg

    monkeypatch.setattr(psycopg, "connect", lambda *_a, **_k: _FakeConn())

    def _factory(conn: object) -> _FakeSaver:
        saver = _FakeSaver(conn)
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
