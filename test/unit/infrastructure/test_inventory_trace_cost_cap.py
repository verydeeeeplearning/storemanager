"""Aggregate evaluation cost is scoped and reduces canonical gateway admission room."""

from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace

import pytest
from scripts.dev import r3b_apportion_trace_eval as script
from src.domain.interfaces.ports.runtime_control import TokenBudget


@pytest.mark.parametrize("charged,expected", [(100, 400), (500, 0), (600, 0)])
def test_current_run_and_child_costs_share_the_remaining_evaluation_room(
    monkeypatch, charged, expected
):
    monkeypatch.setattr(script.evaluation, "spent_so_far", lambda _: 9500.0)
    monkeypatch.setenv("DATABASE_URL", "postgresql://app:app@127.0.0.1:55570/storeos_dev")
    sql = []

    class Connection:
        def execute(self, query, params):
            sql.append((query, params))
            return SimpleNamespace(fetchone=lambda: (Decimal(charged),))

    @contextmanager
    def connect(dsn):
        assert "55570/storeos_dev" in dsn
        yield Connection()

    monkeypatch.setattr("psycopg.connect", connect)
    budgets = []
    gateway = script.CappedRecordingGateway(
        SimpleNamespace(
            complete=lambda r, p, b: (
                budgets.append(b)
                or SimpleNamespace(
                    decision="ALLOW", output_ref="synthetic", tool_calls=(), usage={}, reason=None
                )
            )
        )
    )
    request = SimpleNamespace(
        identity=SimpleNamespace(tenant_id="synthetic-tenant"), raw_payload={"messages": []}
    )
    gateway.complete(request, object(), TokenBudget(1000, 1000, 4000))
    assert budgets[0].max_cost_krw == expected
    assert "set_config('app.tenant_id'" in sql[0][0]
    assert sql[0][1] == ("synthetic-tenant",)
    assert "tenant_id=%s" in sql[1][0] and sql[1][1][0] == "synthetic-tenant"
