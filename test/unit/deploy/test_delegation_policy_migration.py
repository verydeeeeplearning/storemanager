from pathlib import Path

MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "src/infrastructure/persistence/migrations/0064_delegation_policy_versions.sql"
)


def test_delegation_policy_migration_is_append_only_rls_and_cas() -> None:
    sql = MIGRATION.read_text(encoding="utf-8")

    assert "CREATE TABLE delegation_policy_versions" in sql
    assert "FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)" in sql
    assert "delegation_policy_scope_version_unique" in sql
    assert "FORCE ROW LEVEL SECURITY" in sql
    assert "delegation_policy_versions_append_only" in sql
    assert "delegation_policy_insert_cas" in sql
    assert "next-version CAS" in sql
    assert "GRANT SELECT,INSERT ON delegation_policy_versions TO app" in sql
    assert "GRANT SELECT ON delegation_policy_revocations TO app" in sql
    assert "GRANT INSERT ON delegation_policy_revocations TO app" not in sql
    assert sql.count("SECURITY INVOKER") == 3
    assert sql.count("SET search_path = pg_catalog, public, app") == 3
