"""Tick/checkpointer concurrency invariants.

Production isolates concurrent tick workers by giving each worker its own
PostgresSaver connection. This test suite verifies that pattern directly instead
of relying on a non-strict xfail characterization of unsafe shared connections.
"""

import os
import uuid
from threading import Barrier, Thread

import pytest
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.graph_driver import GraphRunDriver, build_ooda_graph

pytestmark = pytest.mark.integration

_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@localhost:5433/storeos"
)


def _require_durable_saver():
    saver = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    if saver.__class__.__name__ != "PostgresSaver":
        try:
            saver.conn.close()  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            pass
        pytest.skip("durable PostgresSaver unavailable")
    return saver


def test_per_connection_isolated_ticks_are_safe():
    _require_durable_saver().conn.close()
    barrier = Barrier(2)
    results: list[bool] = []

    def _tick(run_id: str) -> None:
        saver = build_graph_checkpointer(_ADMIN_DSN, run_setup=False)
        try:
            barrier.wait()
            out = GraphRunDriver(build_ooda_graph(checkpointer=saver)).drive(
                run_id, tenant_id="t"
            )
            results.append(out.done)
        finally:
            saver.conn.close()

    threads = [Thread(target=_tick, args=(str(uuid.uuid4()),)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results == [True, True]


def test_build_graph_checkpointer_returns_distinct_connections_per_call():
    first = _require_durable_saver()
    second = build_graph_checkpointer(_ADMIN_DSN, run_setup=False)
    try:
        assert first is not second
        assert first.conn is not second.conn
    finally:
        first.conn.close()
        second.conn.close()
