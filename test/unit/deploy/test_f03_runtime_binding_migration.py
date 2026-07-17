from __future__ import annotations

from pathlib import Path

from scripts.migrate_storeos import migration_files

MIGRATION = Path(
    "src/infrastructure/persistence/migrations/0068_f03_runtime_aggregate_binding.sql"
)


def test_f03_runtime_binding_migration_is_discovered() -> None:
    assert MIGRATION.name in {path.name for path in migration_files()}


def test_f03_runtime_binding_is_immutable_rls_scoped_and_exact() -> None:
    source = MIGRATION.read_text(encoding="utf-8")

    assert "CREATE TABLE schedule_approval_runtime_links" in source
    assert "UNIQUE (tenant_id, run_id)" in source
    assert "REFERENCES graph_runs(tenant_id, run_id)" in source
    assert "CREATE TABLE schedule_confirmations" in source
    assert "UNIQUE (tenant_id, preparation_id)" in source
    assert "UNIQUE (tenant_id, approval_request_id)" in source
    assert "CREATE UNIQUE INDEX shifts_schedule_assignment_once_idx" in source
    assert source.count("FORCE ROW LEVEL SECURITY") == 2
    assert source.count("BEFORE UPDATE OR DELETE") == 2
    assert "REVOKE UPDATE,DELETE,TRUNCATE" in source


def test_f03_cycle_trigger_admits_only_draft_cas_or_exact_confirmation_cas() -> None:
    source = MIGRATION.read_text(encoding="utf-8")

    assert "CREATE OR REPLACE FUNCTION app.validate_schedule_cycle_update()" in source
    assert "NEW.current_draft_version = OLD.current_draft_version + 1" in source
    assert "NEW.confirmed_version = OLD.current_draft_version" in source
    assert "NEW.status = 'confirmed'" in source
    assert "schedule cycle update is not an allowed draft or confirmation CAS" in source
