from __future__ import annotations

from pathlib import Path

from scripts.db.migrate_storeos import migration_files

_MIGRATION = Path("src/infrastructure/persistence/migrations/0066_margin_observations.sql")


def test_f05_margin_observation_migration_is_discovered() -> None:
    assert _MIGRATION.name in {path.name for path in migration_files()}


def test_f05_margin_observations_are_append_only_rls_scoped_and_least_privilege() -> None:
    source = _MIGRATION.read_text(encoding="utf-8")
    sql = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("--")
    ).lower()

    for table in ("margin_snapshots", "margin_exceptions"):
        assert f"create table {table}" in sql
    assert "foreign key (tenant_id, store_id) references stores(tenant_id, id)" in sql
    assert (
        "foreign key (tenant_id, snapshot_id, store_id)"
        " references margin_snapshots(tenant_id, id, store_id)"
    ) in sql
    assert "alter table %i force row level security" in sql
    assert "margin observations are append-only" in sql
    assert "revoke update,delete,truncate" in sql
    assert "grant select,insert" in sql
    assert "unique (tenant_id, idempotency_key)" in sql
    assert "app.current_actor_id()" in sql
    assert "app.current_actor_role()" in sql
    assert "security invoker" in sql
    assert "set search_path = pg_catalog, public, app" in sql
