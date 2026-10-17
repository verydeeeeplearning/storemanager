"""An accepted, due inventory task must get a tick before evaluation can finish."""

from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from scripts.dev.r1_live_trace_eval import runs_terminal


@pytest.mark.parametrize("open_runs,due,expected", [(0, 1, False), (0, 0, True), (1, 0, False)])
def test_terminal_graphs_do_not_hide_due_inventory_work(monkeypatch, open_runs, due, expected):
    queries = []

    class Connection:
        def execute(self, sql, params=()):
            queries.append(sql)
            row = (1, open_runs) if "FROM graph_runs" in sql else (due,)
            return SimpleNamespace(fetchone=lambda: row)

    @contextmanager
    def connect(_):
        yield Connection()

    monkeypatch.setattr("psycopg.connect", connect)
    assert runs_terminal("synthetic", include_due_inventory_tasks=True) is expected
    if not open_runs:
        assert "c.feature_id='F07'" in queries[1]
        assert "w.status='active'" in queries[1]
        assert "w.due_at<=clock_timestamp()" in queries[1]
    queries.clear()
    assert runs_terminal("synthetic") is (open_runs == 0)
    assert len(queries) == 1
