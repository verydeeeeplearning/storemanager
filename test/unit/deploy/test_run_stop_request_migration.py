from __future__ import annotations

from pathlib import Path

SQL = Path(
    "src/infrastructure/persistence/migrations/0067_run_stop_requests.sql"
).read_text(encoding="utf-8")


def test_run_stop_request_is_durable_fenced_and_rls_inherited() -> None:
    assert "stop_requested_at timestamptz" in SQL
    assert "stop_requested_run_version integer" in SQL
    assert "graph_runs_pending_stop_idx" in SQL
    assert "graph_runs_consumed_stop_is_cancelled" in SQL
    assert "graph_runs_stop_audit_guard" in SQL
    assert "terminal graph run stop audit is immutable" in SQL


def test_generic_outbox_has_run_authority_and_dispatch_start_boundary() -> None:
    assert "ADD COLUMN run_id uuid" in SQL
    assert "dispatch_started_at timestamptz" in SQL
    assert "FOREIGN KEY (tenant_id, run_id)" in SQL
    assert "NEW.run_id" in SQL
