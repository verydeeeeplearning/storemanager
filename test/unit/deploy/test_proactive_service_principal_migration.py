from pathlib import Path

SQL = Path(
    "src/infrastructure/persistence/migrations/0069_proactive_service_principals.sql"
).read_text(encoding="utf-8")


def test_principal_migration_has_current_identity_and_append_only_audit() -> None:
    assert "CREATE TABLE proactive_service_principals" in SQL
    assert "CREATE TABLE proactive_service_principal_audit" in SQL
    assert "NEW.revocation_epoch <> OLD.revocation_epoch + 1" in SQL
    assert "credential rotation requires a new version" in SQL
    assert "proactive service principal audit is append-only" in SQL
    assert "BEFORE UPDATE OR DELETE ON proactive_service_principal_audit" in SQL
    assert "credential_secret" not in SQL
    assert "credential_ref" not in SQL


def test_principal_tables_are_tenant_read_only_for_app_role() -> None:
    assert SQL.count("ENABLE ROW LEVEL SECURITY") == 2
    assert SQL.count("FORCE ROW LEVEL SECURITY") == 2
    assert SQL.count("tenant_id = app.current_tenant_id()") == 2
    assert (
        "REVOKE ALL ON proactive_service_principals,\n"
        "  proactive_service_principal_audit FROM PUBLIC, app, authenticated;"
    ) in SQL
    assert (
        "GRANT SELECT ON proactive_service_principals,\n"
        "  proactive_service_principal_audit TO app;"
    ) in SQL
    assert "GRANT INSERT" not in SQL
    assert "GRANT UPDATE" not in SQL
    assert "GRANT DELETE" not in SQL


def test_read_only_app_locks_current_principal_only_through_tenant_checked_function() -> None:
    assert "FUNCTION app.lock_proactive_service_principal" in SQL
    assert "SECURITY DEFINER" in SQL
    assert "current_setting('app.tenant_id', true)" in SQL
    assert "FOR SHARE OF p" in SQL
    assert (
        "GRANT EXECUTE ON FUNCTION app.lock_proactive_service_principal(uuid) TO app;"
        in SQL
    )
